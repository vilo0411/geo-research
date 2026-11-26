#!/usr/bin/env python3
"""GEO tracker: measure how ChatGPT mentions and cites a securities brand.

Two sources, kept in separate data folders (data/<month>/<source>/):
  codex   - automated. Every planned run is asked through `codex exec` in an isolated,
            ephemeral session. A proxy for ChatGPT web, NOT identical to it.
  chatgpt - small manual sample asked on chatgpt.com, read from the account data export.
            Used to calibrate how far the codex proxy is from the real web experience.

Monthly workflow (see README.md):
  python geo.py codex-run  --month 2026-12        -> exports/2026-12/codex/*.json, then parse
  python geo.py checklist  --month 2026-12        -> ~20 runs to ask by hand on chatgpt.com
  python geo.py parse      exports/2026-12/conversations.json --month 2026-12
  python geo.py report     --month 2026-12 [--source chatgpt]
  python geo.py calibrate  --month 2026-12        -> codex vs chatgpt gap on the same prompts
  python geo.py judge      --month 2026-12        -> LLM labels: sentiment, list position, recommendation,
                                                     attributes, claims (isolated codex, no web search)
  python geo.py judge-check --month 2026-12       -> re-judge a sample, measure label agreement

Standard library only. The ChatGPT export format is undocumented, so extraction is defensive
(recursive search for url/query fields) and `inspect` exists to verify it.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config"
# GEO_WORKDIR lets tests write outputs somewhere other than the real data folders
WORK = Path(os.environ.get("GEO_WORKDIR", ROOT))
DATA = WORK / "data"
EXPORTS = WORK / "exports"
REPORTS = WORK / "reports"
REVIEW = WORK / "review"
PROFILES = ROOT / "profiles"
PROFILE = ""


def set_profile(name: str) -> None:
    """Use profiles/<name>/ for config overrides and for all outputs (empty name = default layout)."""
    global PROFILE, DATA, EXPORTS, REPORTS, REVIEW
    PROFILE = name or ""
    base = WORK / "profiles" / PROFILE if PROFILE else WORK
    DATA, EXPORTS, REPORTS, REVIEW = (base / d for d in ("data", "exports", "reports", "review"))


def config_path(name: str) -> Path:
    """Config file: the active profile's own copy if it has one, else the shared file in config/."""
    if PROFILE:
        own = PROFILES / PROFILE / "config" / name
        if own.exists():
            return own
    return CONFIG / name


SOURCES = ("codex", "chatgpt")
SOURCE_LABEL = {"codex": "Codex CLI (tự động)", "chatgpt": "ChatGPT web (hỏi tay)"}


def data_dir(month: str, source: str) -> Path:
    return DATA / month / source

TITLE_RE = re.compile(r"^\s*([A-Z]\d{3})\s*-\s*r(\d+)\b", re.IGNORECASE)
CITE_MARKER_RE = re.compile(r".*?", re.DOTALL)  # inline citation tokens
PUA_RE = re.compile(r"[-]")
MD_LINK_RE = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+)\)")
URL_RE = re.compile(r"https?://[^\s)\]>\"']+")
QUERY_IN_TEXT_RE = re.compile(r'"q"\s*:\s*"((?:[^"\\]|\\.)+)"')
REF_TOKEN_RE = re.compile(r"turn\d+(?:search|news|view|fetch|image)\d+")  # codex/chatgpt source ids
REVIEW_GROUPS = {"3_phi_margin", "6_xac_minh", "7_van_hanh"}

# ---------------------------------------------------------------- config


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig so Excel opens Vietnamese text correctly
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def load_brand() -> dict:
    return json.loads((config_path("brand.json")).read_text(encoding="utf-8"))


def render(text: str, brand: dict) -> str:
    for k, v in brand.items():
        if isinstance(v, str):
            text = text.replace("{" + k + "}", v)
    return text


def load_prompts(brand: dict) -> dict[str, dict]:
    out = {}
    for r in read_csv(config_path("prompts.csv")):
        r["question"] = render(r["question"], brand)
        r["runs_target"] = int(r.get("runs_target") or 3)
        out[r["prompt_id"].upper()] = r
    return out


def load_entities(brand: dict) -> list[dict]:
    ents = []
    for r in read_csv(config_path("entities.csv")):
        name = render(r["entity"], brand)
        aliases = [render(a, brand).strip() for a in r["aliases"].split("|") if a.strip()]
        if r["is_brand"] == "1":
            aliases += brand.get("BRAND_ALIASES", [])
        # accept "https://www.x.vn/" as well as bare "x.vn"
        domains = [domain_of(d if "://" in d else "https://" + d)
                   for d in (render(d, brand).strip() for d in r["domains"].split("|")) if d]
        aliases = sorted(set(a for a in aliases if a and "{" not in a), key=len, reverse=True)
        ents.append({
            "entity": name,
            "is_brand": r["is_brand"] == "1",
            "patterns": [re.compile(r"(?<!\w)" + re.escape(a) + r"(?!\w)", re.IGNORECASE) for a in aliases],
            "domains": [d for d in domains if "{" not in d],
        })
    return ents


def load_source_types() -> list[tuple[str, str]]:
    return [(r["domain"].lower(), r["source_type"]) for r in read_csv(config_path("source_types.csv"))]


def load_page_types() -> list[tuple[str, list[str]]]:
    return [(r["page_type"], [k for k in r["url_keywords"].split("|") if k])
            for r in read_csv(config_path("page_types.csv"))]


# ---------------------------------------------------------------- url helpers


def normalize_url(url: str) -> str:
    url = url.strip().rstrip(".,;")
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith("utm_")]
    host = parts.netloc.lower()
    host = host[4:] if host.startswith("www.") else host  # same page with/without www
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", host, path, urlencode(query), ""))


def domain_of(url: str) -> str:
    host = urlsplit(url).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def domain_match(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def suffix_type(host: str) -> str:
    """Fallback source type from the domain suffix when source_types.csv has no entry."""
    if host.endswith(".gov.vn"):
        return "co_quan_nha_nuoc"
    if host.endswith(".gov") or ".gov." in host or host.endswith(".europa.eu"):
        return "co_quan_nuoc_ngoai"
    if host.endswith((".edu", ".edu.vn")) or ".edu." in host or host.endswith(".ac.uk"):
        return "giao_duc"
    return "khac"


class Classifier:
    def __init__(self, entities, source_types, page_types):
        self.entities, self.source_types, self.page_types = entities, source_types, page_types

    def entity_for(self, host: str):
        for e in self.entities:
            if any(domain_match(host, d) for d in e["domains"]):
                return e
        return None

    def classify(self, url: str) -> dict:
        host = domain_of(url)
        ent = self.entity_for(host)
        if ent:
            stype = "chinh_chu" if ent["is_brand"] else "doi_thu_ctck"
        else:
            stype = next((t for d, t in self.source_types if domain_match(host, d)), None) or suffix_type(host)
        path = urlsplit(url).path.lower()
        if path.strip("/") == "":
            ptype = "trang_chu"
        else:
            ptype = next((p for p, kws in self.page_types if any(k in path for k in kws)), "khac")
        return {
            "url": url, "domain": host, "source_type": stype, "page_type": ptype,
            "entity": ent["entity"] if ent else "", "is_brand": int(bool(ent and ent["is_brand"])),
        }


# ---------------------------------------------------------------- export parsing


def load_export(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):  # some exports wrap the list
        data = data.get("conversations") or list(data.values())
    return data


def active_branch(conv: dict) -> list[dict]:
    """Messages on the branch the user last saw (current_node back to root)."""
    mapping = conv.get("mapping") or {}
    node_id = conv.get("current_node")
    if node_id not in mapping:  # fallback: deepest leaf
        leaves = [k for k, v in mapping.items() if not v.get("children")]
        node_id = leaves[-1] if leaves else None
    chain = []
    while node_id and node_id in mapping:
        node = mapping[node_id]
        if node.get("message"):
            chain.append(node["message"])
        node_id = node.get("parent")
    return list(reversed(chain))


def msg_text(msg: dict) -> str:
    content = msg.get("content") or {}
    parts = content.get("parts")
    if isinstance(parts, list):
        return "\n".join(p for p in parts if isinstance(p, str))
    if isinstance(content.get("text"), str):
        return content["text"]
    return ""


def role(msg: dict) -> str:
    return (msg.get("author") or {}).get("role", "")


def collect_urls(obj) -> list[str]:
    """Recursively collect values of url-like keys."""
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("url", "safe_url", "link") and isinstance(v, str) and v.startswith("http"):
                found.append(v)
            elif k in ("safe_urls", "urls") and isinstance(v, list):
                found += [u for u in v if isinstance(u, str) and u.startswith("http")]
            else:
                found += collect_urls(v)
    elif isinstance(obj, list):
        for v in obj:
            found += collect_urls(v)
    return found


def collect_queries(obj) -> list[str]:
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("q", "query") and isinstance(v, str):
                found.append(v)
            elif k == "queries" and isinstance(v, list):
                found += [q for q in v if isinstance(q, str)]
                found += collect_queries([q for q in v if not isinstance(q, str)])
            else:
                found += collect_queries(v)
    elif isinstance(obj, list):
        for v in obj:
            found += collect_queries(v)
    return found


def dedupe(seq):
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def extract_run(conv: dict) -> dict:
    msgs = active_branch(conv)
    question = next((msg_text(m) for m in msgs if role(m) == "user"), "")
    answers = [m for m in msgs if role(m) == "assistant" and m.get("recipient", "all") == "all"
               and (m.get("content") or {}).get("content_type", "text") == "text" and msg_text(m).strip()]
    final = answers[-1] if answers else None
    answer = msg_text(final) if final else ""
    meta = (final or {}).get("metadata") or {}

    # Cited = sources attached to the final answer (+ inline markdown links)
    cited = collect_urls(meta.get("content_references")) + collect_urls(meta.get("citations"))
    cited += [m.group(2) for m in MD_LINK_RE.finditer(answer)]
    cited = dedupe(normalize_url(u) for u in cited)

    # Retrieved = every search result seen on the branch
    retrieved, queries = [], []
    for m in msgs:
        md = m.get("metadata") or {}
        retrieved += collect_urls(md.get("search_result_groups"))
        for key in ("search_queries", "search_model_queries"):
            queries += collect_queries(md.get(key))
        if role(m) == "assistant" and m.get("recipient", "all") != "all":  # tool call
            for q in QUERY_IN_TEXT_RE.findall(msg_text(m)):
                try:
                    queries.append(json.loads('"' + q + '"'))  # undo JSON escaping
                except json.JSONDecodeError:
                    queries.append(q)
    retrieved = dedupe(normalize_url(u) for u in retrieved + cited)
    return {
        "question": question.strip(),
        "answer": answer,
        "cited": cited,
        "retrieved": retrieved,
        "queries": dedupe(q.strip() for q in queries if q.strip()),
        "has_search": int(bool(retrieved or queries)),
        "model": meta.get("model_slug") or meta.get("default_model_slug") or "",
    }


def clean_answer(text: str) -> str:
    """Answer text with citation tokens and URLs removed, for mention matching."""
    text = CITE_MARKER_RE.sub(" ", text)
    text = PUA_RE.sub(" ", text)
    text = REF_TOKEN_RE.sub(" ", text)
    text = MD_LINK_RE.sub(lambda m: m.group(1), text)
    return URL_RE.sub(" ", text)


SENT_END_RE = re.compile(r"(?<=[.!?:])\s+|\n+")


def sentence_at(text: str, pos: int, limit: int = 200) -> str:
    """The sentence (or line) containing character `pos`, trimmed to `limit` chars."""
    start = max((m.end() for m in SENT_END_RE.finditer(text, 0, pos)), default=0)
    m = SENT_END_RE.search(text, pos)
    s = re.sub(r"\s+", " ", text[start:m.start() if m else len(text)]).strip(" |*-#")
    return s if len(s) <= limit else s[: limit - 1] + "…"


def find_mentions(text: str, entities: list[dict]) -> list[dict]:
    """Entities named in the answer, ordered by first occurrence.

    Each hit: entity, pos (first char offset), offset_pct (pos / answer length), count, context,
    only_in_link (1 when the name appears only as the anchor text of a cited link).
    """
    clean = clean_answer(text)
    # same text with link anchors removed: a name that only survives as "[Biểu phí PHS](...)" is a source label
    no_anchor = URL_RE.sub(" ", MD_LINK_RE.sub(" ", REF_TOKEN_RE.sub(" ", PUA_RE.sub(" ", CITE_MARKER_RE.sub(" ", text)))))
    hits = []
    for e in entities:
        # overlapping aliases ("SSI" inside "Chứng khoán SSI") must count once
        spans = sorted({(m.start(), m.end()) for p in e["patterns"] for m in p.finditer(clean)})
        merged = []
        for s, t in spans:
            if merged and s < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(t, merged[-1][1]))
            else:
                merged.append((s, t))
        if merged:
            pos = merged[0][0]
            hits.append({"entity": e, "pos": pos, "offset_pct": round(pos / max(len(clean), 1), 3),
                         "count": len(merged), "context": sentence_at(clean, pos),
                         "only_in_link": int(not any(p.search(no_anchor) for p in e["patterns"]))})
    hits.sort(key=lambda h: h["pos"])
    return hits


def branded_prompts() -> set[str]:
    """Prompt ids whose question already names the brand ({BRAND} placeholder)."""
    return {r["prompt_id"].upper() for r in read_csv(config_path("prompts.csv")) if "{BRAND" in r["question"]}


def month_of(conv: dict) -> str:
    ts = conv.get("create_time")
    if not ts:
        return "unknown"
    return dt.datetime.fromtimestamp(float(ts)).strftime("%Y-%m")


def norm_q(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


# ---------------------------------------------------------------- competitor discovery

FIRM_PREFIX_RE = re.compile(r"chứng\s+khoán\s+", re.IGNORECASE)
SECURITIES_RE = re.compile(r"((?:[A-Z][\w&.\-]*\s+){1,3})Securities\b")
ACRONYM_RE = re.compile(r"(?<![\w/+.-])([A-Z][A-Z0-9]{1,5})(?![\w/+-])")
# words after "chứng khoán" that do not start a firm name
NOT_FIRM_START = {"việt", "nhà", "nam", "phái", "cơ", "quốc", "mỹ", "châu", "hà", "tp", "thành", "tại", "là",
                  "và", "hoặc", "của", "online", "trực", "top", "uy", "giá", "lớn", "nhỏ"}
# context before "chứng khoán" that marks an authority or market, not a broker
NOT_FIRM_CONTEXT = re.compile(r"(ủy ban|uỷ ban|sở giao dịch|lưu ký|luật|thị trường|mã|ngành|quỹ)\s*$", re.IGNORECASE)
# common upper-case tokens in Vietnamese finance answers that are not firms
NOT_FIRM_ACRONYM = {
    "ETF", "HOSE", "HNX", "UPCOM", "VSDC", "VSD", "UBCKNN", "VND", "USD", "CCQ", "CW", "API", "OTP", "KYC",
    "EKYC", "CMND", "CCCD", "AI", "CTCK", "NĐT", "NDT", "ROE", "ROA", "EPS", "IPO", "VN", "TP", "HCM", "HN",
    "FAQ", "PDF", "URL", "SMS", "QR", "ATM", "TK", "CK", "TTCK", "VNI", "VNINDEX", "VN30", "HNX30", "GTGT",
    "TNCN", "VAT", "NAV", "ROI", "PE", "PB", "SLA", "CSKH", "TPDN", "TPCP", "IB", "ID", "OK", "BCTC", "ĐHĐCĐ",
    "CEO", "CFO", "KRX", "ESG", "GDP", "FDI", "FED", "MSCI", "FTSE", "NHNN", "BCT", "TT", "NĐ", "QĐ", "LS",
}
SEC_DOMAIN_HINT = re.compile(r"(sec|securities|chungkhoan|ck|invest)", re.IGNORECASE)


def find_candidates(answer: str, entities: list[dict]) -> list[tuple[str, str, str]]:
    """(candidate, kind, context) for securities-firm names not yet in entities.csv."""
    text = clean_answer(answer).replace("*", " ").replace("|", "\n")

    def known(s: str) -> bool:
        return any(p.search(s) for e in entities for p in e["patterns"])

    out = []
    for m in FIRM_PREFIX_RE.finditer(text):
        if NOT_FIRM_CONTEXT.search(text[max(0, m.start() - 25):m.start()]):
            continue
        tokens = []
        for raw in text[m.end():m.end() + 60].split("\n")[0].split()[:4]:
            if raw[0] in "([\"'“":
                break
            tok = raw.strip(".,;:()\"'“”")
            if not tok or not (tok[0].isupper() or tok[0].isdigit()):
                break
            tokens.append(tok)
            if raw[-1] in ".,;:)!?":  # name ends at punctuation
                break
        if not tokens or tokens[0].lower() in NOT_FIRM_START:
            continue
        name = "Chứng khoán " + " ".join(tokens)
        if not known(name):
            out.append((name, "ten_day_du", text[max(0, m.start() - 30):m.end() + 50]))
    for m in SECURITIES_RE.finditer(text):
        name = m.group(0).strip()
        if not known(name):
            out.append((name, "ten_day_du", text[max(0, m.start() - 30):m.end() + 30]))
    for m in ACRONYM_RE.finditer(text):
        tok = m.group(1)
        before = text[max(0, m.start() - 12):m.start()].lower()
        if "gói" in before or "mã" in before:  # product package or ticker, not a firm
            continue
        if tok not in NOT_FIRM_ACRONYM and not tok.isdigit() and not known(tok):
            out.append((tok, "viet_tat", text[max(0, m.start() - 40):m.end() + 40]))
    return out


def write_candidates(month: str, source: str, rows: list[dict], domains: Counter) -> list[dict]:
    """Aggregate per-run candidates; acronyms need >=2 runs because they are noisy."""
    runs, kind, example = defaultdict(set), {}, {}
    for r in rows:
        runs[r["candidate"]].add(r["run_key"])
        kind[r["candidate"]] = r["kind"]
        example.setdefault(r["candidate"], r["context"].replace("\n", " ").strip())
    out = [{"candidate": c, "kind": kind[c], "n_runs": len(k), "example": example[c]}
           for c, k in runs.items() if kind[c] != "viet_tat" or len(k) >= 2]
    out += [{"candidate": d, "kind": "domain", "n_runs": n, "example": "domain chưa phân loại"}
            for d, n in domains.items() if SEC_DOMAIN_HINT.search(d)]
    out.sort(key=lambda r: -r["n_runs"])
    write_csv(data_dir(month, source) / "entity_candidates.csv", out, ["candidate", "kind", "n_runs", "example"])
    return out


# ---------------------------------------------------------------- codex runner


def load_codex_cfg() -> dict:
    cfg = {"model": "", "reasoning_effort": "", "workers": 3, "timeout_sec": 300, "codex_home": ""}
    path = config_path("codex.json")
    if path.exists():
        cfg.update({k: v for k, v in json.loads(path.read_text(encoding="utf-8")).items()
                    if not k.startswith("_")})
    return cfg


def codex_home(cfg: dict) -> Path:
    # Dedicated CODEX_HOME: no user AGENTS.md, skills, plugins, memories or session history
    raw = os.environ.get("GEO_CODEX_HOME") or cfg.get("codex_home") or str(Path.home() / ".codex-geo")
    return Path(raw).expanduser()


def codex_command() -> list[str]:
    exe = shutil.which("codex")
    if not exe:
        raise SystemExit("Không tìm thấy lệnh `codex`. Cài Codex CLI trước.")
    if exe.lower().endswith((".cmd", ".bat", ".ps1")):
        # npm shim on Windows: call node directly so cmd.exe does not mangle quoted -c values
        js = Path(exe).parent / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
        node = shutil.which("node")
        if js.exists() and node:
            return [node, str(js)]
    return [exe]


def codex_args(cfg: dict, instructions: Path, web_search: str = "live", schema: Path | None = None) -> list[str]:
    args = [
        "exec", "--ephemeral",            # no session/rollout written
        "--ignore-user-config",           # ignore config.toml (model, MCP servers, apps...)
        "--ignore-rules", "--skip-git-repo-check",
        "-s", "read-only", "--json",
        "-c", f"model_instructions_file='{instructions.as_posix()}'",  # replace the coding-agent prompt
        "-c", f'web_search="{web_search}"',  # live search for answers, disabled for the judge
        "-c", "project_doc_max_bytes=0",  # never read AGENTS.md
        "--disable", "shell_tool", "--disable", "memories", "--disable", "apps", "--disable", "plugins",
    ]
    if schema is not None:
        args += ["--output-schema", str(schema)]  # structured final message
    if cfg.get("model"):
        args += ["-m", cfg["model"]]
    if cfg.get("reasoning_effort"):
        args += ["-c", f'model_reasoning_effort="{cfg["reasoning_effort"]}"']
    return args + ["-"]  # question comes from stdin (safe for any characters)


def parse_jsonl(text: str) -> list[dict]:
    events = []
    for line in text.split("\n"):  # split on \n only: answers may contain \r
        line = line.strip()
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return events


def codex_answer(events: list[dict]) -> str:
    msgs = [(e.get("item") or {}).get("text", "") for e in events
            if e.get("type") == "item.completed" and (e.get("item") or {}).get("type") == "agent_message"]
    msgs = [m for m in msgs if m.strip()]
    return msgs[-1] if msgs else ""


def run_codex_once(cmd: list[str], cfg: dict, home: Path, instr_text: str, question: str,
                   web_search: str = "live", schema: dict | None = None) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "CODEX_API_KEY")}  # ChatGPT login only
    env["CODEX_HOME"] = str(home)
    with tempfile.TemporaryDirectory(prefix="geo-run-") as tmp:
        tmp = Path(tmp)
        cwd = tmp / "cwd"  # fresh empty working dir: no project files in context
        cwd.mkdir()
        instructions = tmp / "instructions.md"
        instructions.write_text(instr_text, encoding="utf-8")
        schema_path = None
        if schema is not None:
            schema_path = tmp / "schema.json"
            schema_path.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
        t0 = time.time()
        try:
            p = subprocess.run(cmd + codex_args(cfg, instructions, web_search, schema_path),
                               input=question.encode("utf-8"), cwd=cwd,
                               env=env, capture_output=True, timeout=cfg["timeout_sec"])
            rc, out, err = p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
        except subprocess.TimeoutExpired as e:
            rc, out, err = -1, (e.stdout or b"").decode("utf-8", "replace"), "timeout"
    events = parse_jsonl(out)
    ok = rc == 0 and any(e.get("type") == "turn.completed" for e in events) and bool(codex_answer(events))
    errors = [json.dumps(e, ensure_ascii=False) for e in events if e.get("type") in ("error", "turn.failed")]
    return {"ok": ok, "returncode": rc, "duration_sec": round(time.time() - t0, 1), "events": events,
            "thread_id": next((e.get("thread_id") for e in events if e.get("type") == "thread.started"), ""),
            "error": ("\n".join(errors) + "\n" + err)[-3000:] if not ok else ""}


LIMIT_RE = re.compile(r"usage limit|rate limit|quota|too many requests|429", re.IGNORECASE)


def count_files(d: Path) -> int:
    return sum(1 for _ in d.rglob("*") if _.is_file()) if d.exists() else 0


def cmd_codex_run(args):
    cfg = load_codex_cfg()
    if args.model:
        cfg["model"] = args.model
    if args.workers:
        cfg["workers"] = args.workers
    home = codex_home(cfg)
    if not (home / "auth.json").exists():
        print(f"Chưa đăng nhập Codex trong thư mục riêng {home}. Chạy một lần (PowerShell):\n"
              f'  $env:CODEX_HOME = "{home}"; codex login; Remove-Item Env:CODEX_HOME\n'
              "Chọn 'Sign in with ChatGPT' bằng tài khoản Plus.")
        return 1
    brand = load_brand()
    prompts = load_prompts(brand)
    only = {x.strip().upper() for x in args.only.split(",")} if args.only else None
    planned = [(pid, r) for pid, p in prompts.items() for r in range(1, p["runs_target"] + 1)
               if not only or pid in only]
    outdir = EXPORTS / args.month / "codex"
    outdir.mkdir(parents=True, exist_ok=True)

    def done(pid, r):
        f = outdir / f"{pid}-r{r}.json"
        return f.exists() and json.loads(f.read_text(encoding="utf-8")).get("ok")

    todo = [t for t in planned if args.force or not done(*t)]
    n_done = len(planned) - len(todo)
    if args.limit:
        todo = todo[: args.limit]
    bad = [pid for pid, _ in todo if "{" in prompts[pid]["question"]]
    if bad:
        print(f"Còn placeholder chưa thay trong config/brand.json: {sorted(set(bad))[:5]}")
        return 1
    instr_text = (config_path("codex_instructions.md")).read_text(encoding="utf-8")
    instr_text = instr_text.replace("{DATE}", dt.date.today().isoformat())
    (outdir / "_instructions_used.md").write_text(instr_text, encoding="utf-8")
    cmd = codex_command()
    model_label = cfg["model"] or "codex-default"
    print(f"Tháng {args.month}: chạy {len(todo)} lượt (đã có {n_done}/{len(planned)}), "
          f"{cfg['workers']} luồng, model={model_label}, CODEX_HOME={home}")
    sessions_before = count_files(home / "sessions")
    stop = threading.Event()

    def task(pid, r):
        if stop.is_set():
            return None
        q = prompts[pid]["question"]
        started = dt.datetime.now().isoformat(timespec="seconds")
        res = run_codex_once(cmd, cfg, home, instr_text, q)
        if not res["ok"] and not LIMIT_RE.search(res["error"]) and not stop.is_set():
            time.sleep(10)
            res = run_codex_once(cmd, cfg, home, instr_text, q)  # one retry for transient errors
        rec = {"source": "codex", "month": args.month, "title": f"{pid}-r{r}", "prompt_id": pid, "run": r,
               "question": q, "model": model_label, "reasoning_effort": cfg["reasoning_effort"] or "default",
               "started_at": started, **res}
        (outdir / f"{pid}-r{r}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        if not res["ok"] and LIMIT_RE.search(res["error"]):
            stop.set()
        return rec

    n_ok = n_fail = 0
    with ThreadPoolExecutor(max_workers=max(1, cfg["workers"])) as ex:
        futs = [ex.submit(task, pid, r) for pid, r in todo]
        for i, fut in enumerate(as_completed(futs), 1):
            rec = fut.result()
            if rec is None:
                continue
            if rec["ok"]:
                n_ok += 1
                x = extract_codex(rec)
                print(f"[{i}/{len(todo)}] {rec['title']} ok {rec['duration_sec']}s | "
                      f"tìm {len(x['queries'])} lệnh | {len(x['cited'])} link trích dẫn")
            else:
                n_fail += 1
                print(f"[{i}/{len(todo)}] {rec['title']} LỖI: {rec['error'].strip().splitlines()[-1][:200]}")
    leaked = count_files(home / "sessions") - sessions_before
    print(f"Xong: {n_ok} ok, {n_fail} lỗi." + (" Dừng sớm vì chạm giới hạn sử dụng; chạy lại lệnh này sau để "
                                               "làm tiếp các lượt còn thiếu." if stop.is_set() else ""))
    if leaked:
        print(f"CẢNH BÁO: Codex đã ghi {leaked} file session vào {home / 'sessions'}.")
    return cmd_parse(argparse.Namespace(export=str(outdir), month=args.month, source="codex"))


def extract_codex(rec: dict) -> dict:
    events = rec.get("events") or []
    answer = codex_answer(events)
    queries, retrieved, ref_urls = [], [], {}
    for e in events:
        it = e.get("item") or {}
        if e.get("type") != "item.completed" or it.get("type") != "web_search":
            continue
        act = it.get("action") or {}
        if isinstance(act.get("queries"), list):
            queries += [q for q in act["queries"] if isinstance(q, str)]
        elif isinstance(act.get("query"), str):
            queries.append(act["query"])
        elif isinstance(it.get("query"), str) and not it["query"].endswith("..."):
            queries.append(it["query"])
        for res in it.get("results") or []:
            if isinstance(res, dict) and str(res.get("url", "")).startswith("http"):
                retrieved.append(res["url"])
                if res.get("ref_id"):
                    ref_urls[res["ref_id"]] = res["url"]
    cited = [m.group(2) for m in MD_LINK_RE.finditer(answer)]
    cited += URL_RE.findall(MD_LINK_RE.sub(" ", answer))  # bare URLs
    cited += [u for ref, u in ref_urls.items() if ref in answer]  # citation tokens
    cited = dedupe(normalize_url(u) for u in cited)
    retrieved = dedupe(normalize_url(u) for u in retrieved + cited)
    queries = dedupe(q.strip() for q in queries if q.strip())
    return {"question": rec.get("question", ""), "answer": answer, "cited": cited, "retrieved": retrieved,
            "queries": queries, "has_search": int(bool(queries or retrieved)), "model": rec.get("model", "")}


# ---------------------------------------------------------------- commands


CALIBRATION_PRIORITY = ["2_chon_ctck", "6_xac_minh", "3_phi_margin"]


def sample_prompts(prompts: dict, n_prompts: int, seed: str) -> list[str]:
    """Stratified sample: one prompt per group first, extra prompts go to the high-value groups."""
    rng = random.Random(seed)
    by_group = defaultdict(list)
    for pid, p in prompts.items():
        by_group[p["group"]].append(pid)
    for pids in by_group.values():
        rng.shuffle(pids)
    picked = [by_group[g].pop() for g in sorted(by_group) if by_group[g]][:n_prompts]
    order = [g for g in CALIBRATION_PRIORITY if g in by_group] + sorted(set(by_group) - set(CALIBRATION_PRIORITY))
    while len(picked) < n_prompts and any(by_group.values()):
        for g in order:
            if by_group[g] and len(picked) < n_prompts:
                picked.append(by_group[g].pop())
    return sorted(picked)


def cmd_checklist(args):
    brand = load_brand()
    prompts = load_prompts(brand)
    if args.sample:
        per_prompt = 2
        pids = sample_prompts(prompts, math.ceil(args.sample / per_prompt), args.month)
        plan = [(pid, r) for pid in pids for r in range(1, min(per_prompt, prompts[pid]["runs_target"]) + 1)]
    else:
        plan = [(pid, r) for pid, p in prompts.items() for r in range(1, p["runs_target"] + 1)]
    rows = [{"chat_title": f"{pid}-r{r}", "group": prompts[pid]["group"], "question": prompts[pid]["question"],
             "done": ""} for pid, r in plan]
    out = data_dir(args.month, "chatgpt") / "checklist.csv"
    write_csv(out, rows, ["chat_title", "group", "question", "done"])
    leftover = [r["chat_title"] for r in rows if "{" in r["question"]]
    print(f"{len(rows)} lượt chat cần hỏi tay trên chatgpt.com -> {out}")
    if leftover:
        print(f"CẢNH BÁO: còn placeholder chưa thay trong config/brand.json: {leftover[:5]}...")


def planned_runs(month: str, source: str, prompts: dict) -> set[tuple[str, int]]:
    checklist = data_dir(month, source) / "checklist.csv"
    if source == "chatgpt" and checklist.exists():
        return {(m.group(1).upper(), int(m.group(2))) for r in read_csv(checklist)
                if (m := TITLE_RE.match(r["chat_title"]))}
    return {(pid, i) for pid, p in prompts.items() for i in range(1, p["runs_target"] + 1)}


def cmd_inspect(args):
    convs = load_export(Path(args.export))
    tagged = [c for c in convs if TITLE_RE.match(c.get("title") or "")]
    print(f"Tổng số chat trong export: {len(convs)} | chat có tiêu đề Qxxx-rN: {len(tagged)}")
    key_counter: Counter = Counter()

    def walk(obj, path):
        if isinstance(obj, dict):
            for k, v in obj.items():
                key_counter[path + "." + k] += 1
                walk(v, path + "." + k)
        elif isinstance(obj, list):
            for v in obj[:50]:
                walk(v, path + "[]")

    for c in tagged[: args.limit]:
        for m in active_branch(c):
            ctype = (m.get("content") or {}).get("content_type", "?")
            walk(m.get("metadata") or {}, f"{role(m)}/{ctype}:metadata")
    for k, n in sorted(key_counter.items()):
        if k.count(".") <= args.depth:
            print(f"{n:6d}  {k}")
    for c in tagged[:3]:
        r = extract_run(c)
        print(f"\n== {c.get('title')} | search={r['has_search']} | queries={len(r['queries'])} "
              f"| retrieved={len(r['retrieved'])} | cited={len(r['cited'])}")
        print("  queries:", r["queries"][:5])
        print("  cited  :", r["cited"][:5])


def iter_source(path: Path, source: str):
    """Yield (title, month, conv_id, lazy extractor) for every chat/run in an export."""
    if source == "codex":
        files = sorted(path.glob("[A-Z][0-9][0-9][0-9]-r*.json")) if path.is_dir() else [path]
        for f in files:
            rec = json.loads(f.read_text(encoding="utf-8"))
            if rec.get("ok"):
                yield rec["title"], rec.get("month", "unknown"), rec.get("thread_id", ""), \
                    (lambda rec=rec: extract_codex(rec))
    else:
        for conv in sorted(load_export(path), key=lambda c: c.get("create_time") or 0):
            yield conv.get("title") or "", month_of(conv), conv.get("id") or conv.get("conversation_id", ""), \
                (lambda conv=conv: extract_run(conv))


def cmd_parse(args):
    brand = load_brand()
    prompts = load_prompts(brand)
    entities = load_entities(brand)
    clf = Classifier(entities, load_source_types(), load_page_types())
    branded = branded_prompts()
    path = Path(args.export)
    source = getattr(args, "source", None) or ("codex" if path.is_dir() else "chatgpt")

    by_month: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    seen_runs: dict[str, set] = defaultdict(set)
    warnings = []

    for title, conv_month, conv_id, extract in iter_source(path, source):
        m = TITLE_RE.match(title)
        if not m:
            continue
        pid, run = m.group(1).upper(), int(m.group(2))
        month = args.month or conv_month
        if pid not in prompts:
            warnings.append(f"{title}: prompt_id không có trong prompts.csv")
            continue
        if (pid, run) in seen_runs[month]:
            warnings.append(f"{month} {pid}-r{run}: trùng tiêu đề, giữ bản mới nhất")
            for table in by_month[month].values():
                table[:] = [r for r in table if not (r["prompt_id"] == pid and r["run"] == run)]
        seen_runs[month].add((pid, run))
        p = prompts[pid]
        r = extract()
        if norm_q(p["question"]) not in norm_q(r["question"]):
            warnings.append(f"{pid}-r{run}: câu hỏi đã gõ khác prompts.csv -> '{r['question'][:60]}'")

        base = {"month": month, "prompt_id": pid, "group": p["group"], "run": run}
        mentions = find_mentions(r["answer"], entities)
        cited = [clf.classify(u) for u in r["cited"]]
        cited_set = set(r["cited"])
        tables = by_month[month]
        for cand, kind, ctx in find_candidates(r["answer"], entities):
            tables["candidates"].append({"candidate": cand, "kind": kind, "context": ctx, "run_key": (pid, run)})
        tables["runs"].append({
            **base, "conv_id": conv_id, "model": r["model"],
            "has_search": r["has_search"], "n_queries": len(r["queries"]),
            "n_retrieved": len(r["retrieved"]), "n_cited": len(cited),
            "brand_mentioned": int(any(h["entity"]["is_brand"] for h in mentions)),
            "brand_cited": int(any(c["is_brand"] for c in cited)),
            "n_entities_mentioned": len(mentions),
        })
        for rank, h in enumerate(mentions, 1):
            e = h["entity"]
            tables["mentions"].append({**base, "entity": e["entity"], "is_brand": int(e["is_brand"]),
                                       "rank_in_answer": rank, "mention_count": h["count"],
                                       "first_offset_pct": h["offset_pct"], "branded": int(pid in branded),
                                       "only_in_link": h["only_in_link"],
                                       "context": h["context"]})
        for c in cited:
            tables["citations"].append({**base, **c})
        for u in r["retrieved"]:
            tables["retrieved"].append({**base, **clf.classify(u), "cited": int(u in cited_set)})
        for q in r["queries"]:
            tables["queries"].append({**base, "query": q})
        tables["answers"].append({**base, "question": r["question"], "answer": r["answer"]})

    if not by_month:
        print("Không tìm thấy chat nào có tiêu đề dạng Q001-r1. Kiểm tra lại tên chat.")
        return 1

    cls_fields = ["url", "domain", "source_type", "page_type", "entity", "is_brand"]
    base_f = ["month", "prompt_id", "group", "run"]
    specs = {
        "runs": base_f + ["conv_id", "model", "has_search", "n_queries", "n_retrieved", "n_cited",
                          "brand_mentioned", "brand_cited", "n_entities_mentioned"],
        "mentions": base_f + ["entity", "is_brand", "rank_in_answer", "mention_count", "first_offset_pct",
                              "branded", "only_in_link", "context"],
        "citations": base_f + cls_fields,
        "retrieved": base_f + cls_fields + ["cited"],
        "queries": base_f + ["query"],
        "answers": base_f + ["question", "answer"],
    }
    for month, tables in sorted(by_month.items()):
        for name, fields in specs.items():
            write_csv(data_dir(month, source) / f"geo_{name}.csv", tables.get(name, []), fields)
        missing = sorted(planned_runs(month, source, prompts) - seen_runs[month])
        make_review_template(month, source, tables)
        unknown_domains = Counter(d for d, _, _ in {(r["domain"], r["prompt_id"], r["run"])
                                                    for r in tables["retrieved"] if r["source_type"] == "khac"})
        cands = write_candidates(month, source, tables["candidates"], unknown_domains)
        print(f"[{month} | {source}] {len(tables['runs'])} lượt | thiếu {len(missing)} lượt so với kế hoạch"
              + (f" (vd: {', '.join(f'{p}-r{i}' for p, i in missing[:8])})" if missing else ""))
        if cands:
            print(f"  {len(cands)} tên/domain có thể là CTCK chưa có trong entities.csv "
                  f"-> {data_dir(month, source) / 'entity_candidates.csv'}")
            print("  Nhiều nhất: " + ", ".join(f"{c['candidate']} ({c['n_runs']})" for c in cands[:10]))
    for w in warnings:
        print("CẢNH BÁO:", w)
    return 0


def make_review_template(month: str, source: str, tables: dict) -> None:
    """Runs where the brand is mentioned in fact-sensitive groups need a human accuracy check."""
    path = REVIEW / f"accuracy_{month}_{source}.csv"
    existing = {}
    if path.exists():
        existing = {(r["prompt_id"], r["run"]): r for r in read_csv(path)}
    rows = []
    for r in tables["runs"]:
        if r["brand_mentioned"] and (r["group"] in REVIEW_GROUPS or r["brand_cited"] == 0):
            key = (r["prompt_id"], str(r["run"]))
            old = existing.get(key, {})
            rows.append({"prompt_id": r["prompt_id"], "run": r["run"], "group": r["group"],
                         "is_accurate": old.get("is_accurate", ""), "wrong_fact": old.get("wrong_fact", ""),
                         "source_of_error": old.get("source_of_error", ""), "ai_claims": old.get("ai_claims", "")})
    write_csv(path, rows, REVIEW_FIELDS)


REVIEW_FIELDS = ["prompt_id", "run", "group", "is_accurate", "wrong_fact", "source_of_error", "ai_claims"]


# ---------------------------------------------------------------- LLM judge (sentiment, position, recommendation)

JUDGE_V = 3  # bump when config/judge_instructions.md or the schema changes: cached verdicts are re-judged
ANSWER_TYPES = ["danh_sach", "so_sanh", "mot_ctck", "kien_thuc", "tu_choi"]
RECO_LEVELS = ["khuyen_chon", "nam_trong_de_xuat", "chi_liet_ke", "nhac_qua", "canh_bao"]
RECO_LABEL = {"khuyen_chon": "Khuyên chọn", "nam_trong_de_xuat": "Trong nhóm đề xuất", "chi_liet_ke": "Chỉ liệt kê",
              "nhac_qua": "Nhắc qua", "canh_bao": "Bị cảnh báo"}
ANSWER_TYPE_LABEL = {"danh_sach": "Danh sách", "so_sanh": "So sánh", "mot_ctck": "Một CTCK",
                     "kien_thuc": "Kiến thức", "tu_choi": "Từ chối/né"}
JUDGE_FILES = {
    "judgments": ["month", "prompt_id", "group", "run", "entity", "is_brand", "branded", "sentiment",
                  "recommendation", "list_position", "attributes", "positioning", "best_for", "drawback",
                  "products", "evidence"],
    "answer_meta": ["month", "prompt_id", "group", "run", "answer_type", "top_pick", "n_listed",
                    "n_entities_detected", "n_entities_judged", "judge_version"],
    "claims": ["month", "prompt_id", "group", "run", "entity", "attribute", "claim", "quote"],
}


def load_attributes() -> list[dict]:
    return read_csv(config_path("attributes.csv"))


def judge_schema(names: list[str], attrs: list[str]) -> dict:
    """Strict JSON schema for one verdict; entity names are restricted to the firms detected in the answer."""
    claim = {"type": "object", "additionalProperties": False, "required": ["attribute", "claim", "quote"],
             "properties": {"attribute": {"type": "string", "enum": attrs}, "claim": {"type": "string"},
                            "quote": {"type": "string"}}}
    ent = {"type": "object", "additionalProperties": False,
           "required": ["entity", "sentiment", "evidence", "recommendation", "list_position", "attributes",
                        "positioning", "best_for", "drawback", "products", "claims"],
           "properties": {
               "entity": {"type": "string", "enum": names},
               "sentiment": {"type": "integer", "enum": [-2, -1, 0, 1, 2]},
               "evidence": {"type": "string"},
               "recommendation": {"type": "string", "enum": RECO_LEVELS},
               "list_position": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
               "attributes": {"type": "array", "items": {"type": "string", "enum": attrs}},
               "positioning": {"type": "string"},
               "best_for": {"type": "string"},
               "drawback": {"type": "string"},
               "products": {"type": "array", "items": {"type": "string"}},
               "claims": {"type": "array", "items": claim}}}
    return {"type": "object", "additionalProperties": False, "required": ["answer_type", "top_pick", "entities"],
            "properties": {"answer_type": {"type": "string", "enum": ANSWER_TYPES},
                           "top_pick": {"anyOf": [{"type": "string", "enum": names}, {"type": "null"}]},
                           "entities": {"type": "array", "items": ent}}}


def judge_prompt(question: str, answer: str, names: list[str], brand_name: str, attrs: list[dict]) -> str:
    ents = "\n".join(f"- {n}" + (" (thương hiệu theo dõi: điền claims)" if n == brand_name else "") for n in names)
    att = "\n".join(f"- {a['attribute']}: {a['label']} ({a['description']})" for a in attrs)
    return (f"## Danh sách CTCK cần chấm (dùng đúng tên này, mỗi tên một phần tử)\n{ents}\n\n"
            f"## Mã thuộc tính được dùng\n{att}\n\n"
            f"## Câu hỏi của người dùng\n{question}\n\n"
            f"## Câu trả lời cần chấm (giữa hai dòng <<< và >>>)\n<<<\n{answer}\n>>>\n")


def parse_verdict(text: str, names: list[str], attrs: list[str]) -> tuple[dict | None, list[str]]:
    """Parse and sanitise the judge's JSON. Returns (verdict or None, warnings)."""
    warns = []
    s = text.strip()
    if not s.startswith("{"):  # tolerate code fences or stray prose around the JSON
        i, j = s.find("{"), s.rfind("}")
        s = s[i:j + 1] if i >= 0 and j > i else ""
    try:
        raw = json.loads(s)
    except json.JSONDecodeError:
        return None, ["JSON không hợp lệ"]
    if not isinstance(raw, dict) or not isinstance(raw.get("entities"), list):
        return None, ["JSON thiếu entities"]
    seen, ents = set(), []
    for e in raw["entities"]:
        if not isinstance(e, dict) or e.get("entity") not in names:
            warns.append(f"bỏ CTCK lạ: {e.get('entity') if isinstance(e, dict) else e}")
            continue
        if e["entity"] in seen:
            continue
        seen.add(e["entity"])
        try:
            sent = max(-2, min(2, int(e.get("sentiment", 0))))
        except (TypeError, ValueError):
            sent = 0
        pos = e.get("list_position")
        pos = pos if isinstance(pos, int) and pos >= 1 else None
        claims = [c for c in e.get("claims") or [] if isinstance(c, dict) and str(c.get("claim", "")).strip()]
        ents.append({
            "entity": e["entity"], "sentiment": sent, "evidence": str(e.get("evidence", ""))[:300],
            "recommendation": e.get("recommendation") if e.get("recommendation") in RECO_LEVELS else "chi_liet_ke",
            "list_position": pos,
            "attributes": [a for a in dict.fromkeys(e.get("attributes") or []) if a in attrs],
            "positioning": str(e.get("positioning", "")).strip()[:200],
            "best_for": str(e.get("best_for", "")).strip()[:120],
            "drawback": str(e.get("drawback", "")).strip()[:200],
            "products": [str(x).strip() for x in dict.fromkeys(e.get("products") or []) if str(x).strip()][:10],
            "claims": [{"attribute": c.get("attribute") if c.get("attribute") in attrs else "khac",
                        "claim": str(c["claim"]).strip(), "quote": str(c.get("quote", "")).strip()} for c in claims],
        })
    missing = [n for n in names if n not in seen]
    if missing:
        warns.append("thiếu: " + ", ".join(missing))
    top = raw.get("top_pick")
    return {"answer_type": raw.get("answer_type") if raw.get("answer_type") in ANSWER_TYPES else "kien_thuc",
            "top_pick": top if top in names else None, "entities": ents}, warns


def sha1(text: str) -> str:
    import hashlib
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def judge_cfg(args) -> dict:
    """Codex settings for the judge: config/codex.json, with optional judge_model / judge_reasoning_effort."""
    cfg = load_codex_cfg()
    if cfg.get("judge_model"):
        cfg["model"] = cfg["judge_model"]
    if cfg.get("judge_reasoning_effort"):
        cfg["reasoning_effort"] = cfg["judge_reasoning_effort"]
    if getattr(args, "model", None):
        cfg["model"] = args.model
    if getattr(args, "workers", None):
        cfg["workers"] = args.workers
    return cfg


def judge_inputs(month: str, source: str) -> dict[tuple[str, str], dict] | None:
    """Runs to judge: every answer with at least one detected firm, keyed by (prompt_id, run)."""
    d = data_dir(month, source)
    if not (d / "geo_answers.csv").exists():
        return None
    names = defaultdict(list)
    for m in read_csv(d / "geo_mentions.csv"):
        names[(m["prompt_id"], m["run"])].append(m["entity"])
    out = {}
    for a in read_csv(d / "geo_answers.csv"):
        k = (a["prompt_id"], a["run"])
        if names.get(k):
            out[k] = {**a, "names": names[k], "sha": sha1(a["answer"] + "\x00" + "|".join(names[k]))}
    return out


def judge_runs(inputs: dict, keys: list, outdir: Path, cfg: dict, force: bool = False) -> tuple[int, int, bool]:
    """Judge the given runs through isolated `codex exec` (no web), caching one JSON per run in outdir."""
    home = codex_home(cfg)
    if not (home / "auth.json").exists():
        print(f"Chưa đăng nhập Codex trong {home}. Chạy: $env:CODEX_HOME = \"{home}\"; codex login; "
              "Remove-Item Env:CODEX_HOME")
        return 0, 0, True
    brand_name = load_brand()["BRAND"]
    attrs = load_attributes()
    attr_codes = [a["attribute"] for a in attrs]
    instr = (config_path("judge_instructions.md")).read_text(encoding="utf-8")
    outdir.mkdir(parents=True, exist_ok=True)

    def cached_ok(k):
        f = outdir / f"{k[0]}-r{k[1]}.json"
        if not f.exists():
            return False
        rec = json.loads(f.read_text(encoding="utf-8"))
        return rec.get("ok") and rec.get("judge_version") == JUDGE_V and rec.get("input_sha") == inputs[k]["sha"]

    todo = [k for k in keys if force or not cached_ok(k)]
    print(f"Chấm {len(todo)} lượt (đã có {len(keys) - len(todo)}/{len(keys)}), {cfg['workers']} luồng, "
          f"model={cfg['model'] or 'codex-default'}, không tìm web.")
    if not todo:
        return 0, 0, False
    cmd = codex_command()
    stop = threading.Event()

    def task(k):
        if stop.is_set():
            return None
        a = inputs[k]
        prompt = judge_prompt(a["question"], a["answer"], a["names"], brand_name, attrs)
        schema = judge_schema(a["names"], attr_codes)
        started = dt.datetime.now().isoformat(timespec="seconds")
        verdict, warns, res = None, [], {}
        for attempt in range(2):  # one retry for transient errors or malformed JSON
            res = run_codex_once(cmd, cfg, home, instr, prompt, web_search="disabled", schema=schema)
            if res["ok"]:
                verdict, warns = parse_verdict(codex_answer(res["events"]), a["names"], attr_codes)
                if verdict is not None:
                    break
                res["error"] = "; ".join(warns)
            if LIMIT_RE.search(res["error"] or "") or stop.is_set():
                break
            time.sleep(5)
        usage = next((e.get("usage") for e in res.get("events", []) if e.get("type") == "turn.completed"), None)
        rec = {"prompt_id": k[0], "run": k[1], "judge_version": JUDGE_V, "input_sha": a["sha"],
               "model": cfg["model"] or "codex-default", "started_at": started, "ok": verdict is not None,
               "duration_sec": res.get("duration_sec"), "usage": usage, "warnings": warns,
               "verdict": verdict, "error": "" if verdict is not None else res.get("error", "")}
        (outdir / f"{k[0]}-r{k[1]}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        if verdict is None and LIMIT_RE.search(rec["error"] or ""):
            stop.set()
        return rec

    n_ok = n_fail = 0
    with ThreadPoolExecutor(max_workers=max(1, cfg["workers"])) as ex:
        futs = [ex.submit(task, k) for k in todo]
        for i, fut in enumerate(as_completed(futs), 1):
            rec = fut.result()
            if rec is None:
                continue
            tag = f"[{i}/{len(todo)}] {rec['prompt_id']}-r{rec['run']}"
            if rec["ok"]:
                n_ok += 1
                v = rec["verdict"]
                print(f"{tag} ok {rec['duration_sec']}s | {ANSWER_TYPE_LABEL[v['answer_type']]} | "
                      f"top pick: {v['top_pick'] or '–'}" + (f" | {'; '.join(rec['warnings'])}" if rec["warnings"] else ""))
            else:
                n_fail += 1
                print(f"{tag} LỖI: {(rec['error'] or '').strip().splitlines()[-1][:200] if rec['error'] else '?'}")
    if stop.is_set():
        print("Dừng sớm vì chạm giới hạn sử dụng; chạy lại lệnh này sau để chấm tiếp.")
    return n_ok, n_fail, stop.is_set()


def load_verdicts(inputs: dict, outdir: Path) -> dict[tuple[str, str], dict]:
    """Valid cached verdicts (current judge version and unchanged answer)."""
    out = {}
    for k, a in inputs.items():
        f = outdir / f"{k[0]}-r{k[1]}.json"
        if f.exists():
            rec = json.loads(f.read_text(encoding="utf-8"))
            if rec.get("ok") and rec.get("judge_version") == JUDGE_V and rec.get("input_sha") == a["sha"]:
                out[k] = rec["verdict"]
    return out


def write_judgments(month: str, source: str, inputs: dict) -> dict:
    """Flatten cached verdicts into geo_judgments / geo_answer_meta / geo_claims and fill review ai_claims."""
    verdicts = load_verdicts(inputs, EXPORTS / month / source / "judge")
    brand_name = load_brand()["BRAND"]
    branded = branded_prompts()
    rows = {n: [] for n in JUDGE_FILES}
    for k, v in sorted(verdicts.items()):
        a = inputs[k]
        base = {"month": month, "prompt_id": k[0], "group": a["group"], "run": k[1]}
        rows["answer_meta"].append({**base, "answer_type": v["answer_type"], "top_pick": v["top_pick"] or "",
                                    "n_listed": sum(e["list_position"] is not None for e in v["entities"]),
                                    "n_entities_detected": len(a["names"]), "n_entities_judged": len(v["entities"]),
                                    "judge_version": JUDGE_V})
        for e in v["entities"]:
            rows["judgments"].append({**base, "entity": e["entity"], "is_brand": int(e["entity"] == brand_name),
                                      "branded": int(k[0] in branded), "sentiment": e["sentiment"],
                                      "recommendation": e["recommendation"],
                                      "list_position": e["list_position"] if e["list_position"] is not None else "",
                                      "attributes": "|".join(e["attributes"]),
                                      "positioning": e.get("positioning", ""), "best_for": e.get("best_for", ""),
                                      "drawback": e.get("drawback", ""), "products": "|".join(e.get("products", [])),
                                      "evidence": e["evidence"]})
            for c in e["claims"]:
                rows["claims"].append({**base, "entity": e["entity"], **c})
    d = data_dir(month, source)
    for n, fields in JUDGE_FILES.items():
        write_csv(d / f"geo_{n}.csv", rows[n], fields)
    # pre-fill the human accuracy review with what the AI claimed about the brand
    rv = REVIEW / f"accuracy_{month}_{source}.csv"
    if rv.exists():
        by_run = defaultdict(list)
        for c in rows["claims"]:
            if c["entity"] == brand_name:
                by_run[(c["prompt_id"], c["run"])].append(f"[{c['attribute']}] {c['claim']}")
        review = read_csv(rv)
        for r in review:
            r["ai_claims"] = " | ".join(by_run.get((r["prompt_id"], r["run"]), [])) or r.get("ai_claims", "")
        write_csv(rv, review, REVIEW_FIELDS)
    print(f"[{month} | {source}] đã chấm {len(verdicts)}/{len(inputs)} lượt có nhắc CTCK -> "
          f"geo_judgments.csv ({len(rows['judgments'])} dòng), geo_claims.csv ({len(rows['claims'])} claim)")
    return verdicts


def cmd_judge(args):
    inputs = judge_inputs(args.month, args.source)
    if inputs is None:
        print(f"Chưa có geo_answers.csv cho {args.month}/{args.source}. Chạy `parse` trước.")
        return 1
    keys = sorted(inputs)
    if args.only:
        only = {x.strip().upper() for x in args.only.split(",")}
        keys = [k for k in keys if k[0] in only]
    if args.limit:
        pending = [k for k in keys if k not in load_verdicts(inputs, EXPORTS / args.month / args.source / "judge")]
        keys = pending[: args.limit]
    _, n_fail, blocked = judge_runs(inputs, keys, EXPORTS / args.month / args.source / "judge", judge_cfg(args), args.force)
    write_judgments(args.month, args.source, inputs)
    return 1 if blocked and n_fail else 0


def cmd_judge_check(args):
    """Re-judge a random sample independently and measure agreement with the first verdicts."""
    month, source = args.month, args.source
    inputs = judge_inputs(month, source)
    if inputs is None:
        print(f"Chưa có geo_answers.csv cho {month}/{source}.")
        return 1
    first = load_verdicts(inputs, EXPORTS / month / source / "judge")
    if not first:
        print("Chưa có kết quả `judge` để đối chiếu.")
        return 1
    rng = random.Random(f"{month}-{source}-check")
    sample = sorted(rng.sample(sorted(first), min(args.sample, len(first))))
    check_dir = EXPORTS / month / source / "judge_check"
    judge_runs(inputs, sample, check_dir, judge_cfg(args))
    second = load_verdicts(inputs, check_dir)
    rows, agree = [], Counter()
    n_pairs = n_runs = 0
    for k in sample:
        if k not in second:
            continue
        n_runs += 1
        agree["top_pick"] += first[k]["top_pick"] == second[k]["top_pick"]
        agree["answer_type"] += first[k]["answer_type"] == second[k]["answer_type"]
        b = {e["entity"]: e for e in second[k]["entities"]}
        for e in first[k]["entities"]:
            if e["entity"] not in b:
                continue
            f, s = e, b[e["entity"]]
            n_pairs += 1
            agree["sentiment"] += f["sentiment"] == s["sentiment"]
            agree["sentiment_sign"] += (f["sentiment"] > 0) - (f["sentiment"] < 0) == (s["sentiment"] > 0) - (s["sentiment"] < 0)
            agree["recommendation"] += f["recommendation"] == s["recommendation"]
            agree["list_position"] += f["list_position"] == s["list_position"]
            rows.append({"prompt_id": k[0], "run": k[1], "entity": e["entity"],
                         "sentiment_1": f["sentiment"], "sentiment_2": s["sentiment"],
                         "recommendation_1": f["recommendation"], "recommendation_2": s["recommendation"],
                         "list_position_1": f["list_position"], "list_position_2": s["list_position"],
                         "evidence_1": f["evidence"], "human_ok": ""})
    if not n_pairs:
        print("Không có cặp nào để đối chiếu (lần chấm thứ hai thất bại?).")
        return 1
    rv = REVIEW / f"judge_check_{month}_{source}.csv"
    write_csv(rv, rows, ["prompt_id", "run", "entity", "sentiment_1", "sentiment_2", "recommendation_1",
                         "recommendation_2", "list_position_1", "list_position_2", "evidence_1", "human_ok"])
    summary = {"runs": n_runs, "pairs": n_pairs, "judge_version": JUDGE_V,
               **{f"{k}_agree": round(agree[k] / n_pairs, 3)
                  for k in ("sentiment", "sentiment_sign", "recommendation", "list_position")},
               **{f"{k}_agree": round(agree[k] / n_runs, 3) for k in ("top_pick", "answer_type")}}
    (data_dir(month, source) / "judge_check.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(f"Đối chiếu {n_runs} lượt / {n_pairs} cặp (lượt × CTCK):")
    for k, label in [("sentiment", "Sentiment trùng hẳn"), ("sentiment_sign", "Sentiment cùng chiều (+/0/−)"),
                     ("recommendation", "Mức khuyến nghị"), ("list_position", "Vị trí trong danh sách"),
                     ("top_pick", "Top pick"), ("answer_type", "Dạng câu trả lời")]:
        print(f"  {label}: {summary[k + '_agree']:.0%}")
    print(f"Chi tiết để duyệt tay (cột human_ok): {rv}")
    return 0


# ---------------------------------------------------------------- report


def pct(a: float, b: float) -> str:
    return f"{a / b * 100:.0f}%" if b else "–"


def ratio(a: float, b: float):
    return a / b if b else None


def delta(cur, prev) -> str:
    if cur is None or prev is None:
        return "–"
    d = (cur - prev) * 100
    return f"{d:+.0f} điểm"


def load_month(month: str, source: str) -> dict[str, list[dict]] | None:
    d = data_dir(month, source)
    if not (d / "geo_runs.csv").exists():
        return None
    t = {n: read_csv(d / f"geo_{n}.csv") for n in ("runs", "mentions", "citations", "retrieved", "queries")}
    # optional tables: answers (parse) and LLM-judge outputs (judge); empty when not produced yet
    for n in ("answers", "judgments", "answer_meta", "claims", "messages"):
        t[n] = read_csv(d / f"geo_{n}.csv") if (d / f"geo_{n}.csv").exists() else []
    return t


def core_metrics(t: dict, group: str | None = None) -> dict:
    runs = [r for r in t["runs"] if group is None or r["group"] == group]
    keys = {(r["prompt_id"], r["run"]) for r in runs}
    ments = [m for m in t["mentions"] if (m["prompt_id"], m["run"]) in keys]
    brand_runs = {(r["prompt_id"], r["run"]) for r in runs if r["brand_mentioned"] == "1"}
    cits_in_brand_runs = [c for c in t["citations"] if (c["prompt_id"], c["run"]) in brand_runs]
    n = len(runs)
    return {
        "runs": n,
        "mention_rate": ratio(sum(r["brand_mentioned"] == "1" for r in runs), n),
        "citation_rate": ratio(sum(r["brand_cited"] == "1" for r in runs), n),
        "owned_share": ratio(sum(c["is_brand"] == "1" for c in cits_in_brand_runs), len(cits_in_brand_runs)),
        "sov": ratio(sum(m["is_brand"] == "1" for m in ments), len(ments)),
        "search_rate": ratio(sum(r["has_search"] == "1" for r in runs), n),
    }


def fmt(v) -> str:
    return "–" if v is None else f"{v * 100:.0f}%"


def fnum(v, nd: int = 1, sign: bool = False) -> str:
    return "–" if v is None else (f"{v:+.{nd}f}" if sign else f"{v:.{nd}f}")


def rkey(r: dict) -> tuple[str, str]:
    return (r["prompt_id"], r["run"])


def competitive_metrics(t: dict, keys: set) -> dict[str, dict]:
    """Per-firm position, recommendation and sentiment over the given runs.

    Position = place in the answer's list/table of firms as judged by the LLM; when the answer has no
    list, the order of first mention. Sentiment/recommendation exist only for judged runs.
    """
    J = {(j["prompt_id"], j["run"], j["entity"]): j for j in t["judgments"] if rkey(j) in keys}
    meta = {rkey(m): m for m in t["answer_meta"] if rkey(m) in keys}
    own_cited = {(c["prompt_id"], c["run"], c["entity"]) for c in t["citations"] if c["entity"] and rkey(c) in keys}
    acc = defaultdict(lambda: defaultdict(list))
    for m in t["mentions"]:
        if rkey(m) not in keys:
            continue
        e, j = m["entity"], J.get((m["prompt_id"], m["run"], m["entity"]))
        pos = int(j["list_position"]) if j and j["list_position"] else int(m["rank_in_answer"])
        a = acc[e]
        a["runs"].append(rkey(m))
        a["pos"].append(pos)
        a["link_only"].append(m.get("only_in_link") == "1")
        a["own_cite"].append((m["prompt_id"], m["run"], e) in own_cited)
        if j:
            a["sent"].append(int(j["sentiment"]))
            a["reco"].append(j["recommendation"])
            a["attrs"] += [x for x in j["attributes"].split("|") if x]
    total_w = sum(1 / p for a in acc.values() for p in a["pos"])
    picks = Counter(m["top_pick"] for m in meta.values() if m["top_pick"])
    n, nj = len(keys), len(meta)
    avg = lambda xs: sum(xs) / len(xs) if xs else None  # noqa: E731
    out = {}
    for e, a in acc.items():
        nm, s, rc = len(a["runs"]), a["sent"], a["reco"]
        out[e] = {
            "mentions": nm, "mention_rate": ratio(nm, n), "avg_pos": avg(a["pos"]),
            "link_only": sum(a["link_only"]), "link_only_rate": ratio(sum(a["link_only"]), nm),
            "top1": ratio(sum(p == 1 for p in a["pos"]), nm), "top3": ratio(sum(p <= 3 for p in a["pos"]), nm),
            "w_sov": ratio(sum(1 / p for p in a["pos"]), total_w),
            "top_pick": picks[e], "top_pick_rate": ratio(picks[e], nj),
            "judged": len(s), "avg_sent": avg(s),
            "net_sent": ratio(sum(x > 0 for x in s) - sum(x < 0 for x in s), len(s)),
            "recommend": ratio(sum(r in ("khuyen_chon", "nam_trong_de_xuat") for r in rc), len(rc)),
            "warn": ratio(sum(r == "canh_bao" for r in rc), len(rc)),
            "reco_mix": Counter(rc), "sent_mix": Counter(s), "attrs": Counter(a["attrs"]),
            "own_cite": ratio(sum(a["own_cite"]), nm),
        }
    return out


def judge_note(month: str, source: str) -> str:
    f = data_dir(month, source) / "judge_check.json"
    base = ("Sentiment, mức khuyến nghị, vị trí và thuộc tính do LLM (Codex, không tìm web) chấm từ nguyên văn câu "
            "trả lời, theo hướng dẫn `config/judge_instructions.md`. Đây là nhãn tự động, cần đọc kèm trích dẫn.")
    if f.exists():
        c = json.loads(f.read_text(encoding="utf-8"))
        base += (f" Chấm lại độc lập {c['runs']} lượt: sentiment cùng chiều {c['sentiment_sign_agree']:.0%}, "
                 f"trùng hẳn {c['sentiment_agree']:.0%}; mức khuyến nghị trùng {c['recommendation_agree']:.0%}; "
                 f"top pick trùng {c['top_pick_agree']:.0%}.")
    else:
        base += " Chưa chạy `judge-check` để đo độ ổn định của nhãn."
    return base


def scorecard_rows(cm: dict[str, dict], brand_name: str, top: int) -> list[str]:
    ents = sorted(cm, key=lambda e: -cm[e]["mentions"])[:top]
    if brand_name in cm and brand_name not in ents:
        ents.append(brand_name)
    L = ["| CTCK | Lượt nhắc | Chỉ là nhãn link | % lượt | Vị trí TB | Đứng đầu | Top 3 | SoV theo vị trí | Top pick "
         "| Được đề xuất | Bị cảnh báo | Sentiment TB | Net sentiment | Có link web riêng |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for e in ents:
        m = cm[e]
        name = f"**{e}**" if e == brand_name else e
        L.append(f"| {name} | {m['mentions']} | {m['link_only']} | {fmt(m['mention_rate'])} | {fnum(m['avg_pos'])} | {fmt(m['top1'])} "
                 f"| {fmt(m['top3'])} | {fmt(m['w_sov'])} | {m['top_pick']} | {fmt(m['recommend'])} | {fmt(m['warn'])} "
                 f"| {fnum(m['avg_sent'], sign=True)} | {fmt(m['net_sent'])} | {fmt(m['own_cite'])} |")
    if brand_name not in cm:
        L.append(f"| **{brand_name}** | 0 | 0 | 0% | – | – | – | – | 0 | – | – | – | – | – |")
    return L


SCORECARD_NOTE = ("**Chỉ là nhãn link** = số lượt tên CTCK chỉ xuất hiện trong chữ của link nguồn (ví dụ "
                  "\"Biểu phí PHS\"), không được giới thiệu trong nội dung. **Vị trí** = thứ tự trong danh sách/bảng CTCK của câu trả lời (không có danh sách thì theo thứ tự "
                  "nhắc tên). **SoV theo vị trí** = tổng 1/vị trí của CTCK ÷ tổng của mọi CTCK, nên đứng đầu nặng gấp đôi "
                  "đứng thứ hai. **Top pick** = số lượt câu trả lời chốt CTCK đó là lựa chọn tốt nhất. **Được đề xuất** "
                  "và **bị cảnh báo** tính trên số lượt được nhắc. **Sentiment** từ −2 đến +2; **net** = % lượt tích cực − "
                  "% lượt tiêu cực. **Có link web riêng** = % lượt được nhắc có link về website CTCK đó.\n")


def judge_sections(t: dict, month: str, source: str, brand_name: str, ub: set, br: set, top: int,
                   n_prefix: str = "I") -> list[str]:
    """Insight sections from the LLM-judge tables: scorecard, brand image, attributes, sources behind opinions."""
    if not t["judgments"]:
        return [f"\n## {n_prefix}8–{n_prefix}11. Sentiment, vị trí, khuyến nghị\n",
                "Chưa có dữ liệu chấm. Chạy `python geo.py judge --month " + month + "` rồi tạo lại báo cáo.\n"]
    attrs = {a["attribute"]: a["label"] for a in load_attributes()}
    L = []
    add = L.append
    cm_ub = competitive_metrics(t, ub)

    # I8. Competitive scorecard on unbranded questions
    add(f"\n## {n_prefix}8. Bảng so sánh với đối thủ (câu hỏi không nêu tên, {len(ub)} lượt)\n")
    add(judge_note(month, source) + "\n")
    add(SCORECARD_NOTE)
    L += scorecard_rows(cm_ub, brand_name, top * 2)
    add("\n### Theo nhóm câu hỏi: ai được chốt là lựa chọn tốt nhất\n")
    add("| Nhóm | Lượt có danh sách/so sánh | Top pick nhiều nhất | " + brand_name + ": nhắc / đề xuất / top pick |")
    add("|---|---|---|---|")
    meta_ub = [m for m in t["answer_meta"] if rkey(m) in ub]
    for g in sorted({m["group"] for m in meta_ub}):
        ms = [m for m in meta_ub if m["group"] == g]
        cmg = competitive_metrics(t, {rkey(m) for m in t["runs"] if m["group"] == g and rkey(m) in ub})
        picks = Counter(m["top_pick"] for m in ms if m["top_pick"]).most_common(3)
        b = cmg.get(brand_name)
        bcell = f"{b['mentions']} / {sum(b['reco_mix'][r] for r in ('khuyen_chon', 'nam_trong_de_xuat'))} / {b['top_pick']}" if b else "0 / 0 / 0"
        add(f"| {g} | {sum(m['answer_type'] in ('danh_sach', 'so_sanh') for m in ms)}/{len(ms)} "
            f"| {', '.join(f'{e} ({n})' for e, n in picks) or '–'} | {bcell} |")

    # I9. Brand image on branded questions
    jb = [j for j in t["judgments"] if j["entity"] == brand_name and rkey(j) in br]
    add(f"\n## {n_prefix}9. Hình ảnh {brand_name} khi khách hỏi đích danh ({len(jb)} lượt được chấm)\n")
    if jb:
        sm = Counter(int(j["sentiment"]) for j in jb)
        rm = Counter(j["recommendation"] for j in jb)
        add("| Sentiment | −2 | −1 | 0 | +1 | +2 | TB | Net |\n|---|---|---|---|---|---|---|---|")
        s_avg = sum(int(j["sentiment"]) for j in jb) / len(jb)
        net = (sum(v for k, v in sm.items() if k > 0) - sum(v for k, v in sm.items() if k < 0)) / len(jb)
        add("| Số lượt | " + " | ".join(str(sm[k]) for k in (-2, -1, 0, 1, 2)) + f" | {s_avg:+.2f} | {net:.0%} |")
        add("\n**Mức khuyến nghị:** " + ", ".join(f"{RECO_LABEL[r]} {rm[r]}" for r in RECO_LEVELS if rm[r]) + ".\n")
        add("| Nhóm | Lượt | Sentiment TB | Tích cực | Tiêu cực | Bị cảnh báo |\n|---|---|---|---|---|---|")
        for g in sorted({j["group"] for j in jb}):
            js = [int(j["sentiment"]) for j in jb if j["group"] == g]
            warn = sum(j["recommendation"] == "canh_bao" for j in jb if j["group"] == g)
            add(f"| {g} | {len(js)} | {sum(js) / len(js):+.2f} | {sum(x > 0 for x in js)} | {sum(x < 0 for x in js)} | {warn} |")
        neg = sorted((j for j in jb if int(j["sentiment"]) < 0), key=lambda j: int(j["sentiment"]))
        add(f"\n**Câu trả lời tiêu cực về {brand_name}** ({len(neg)} lượt), trích nguyên văn:\n")
        for j in neg[: top * 3]:
            add(f"- {j['prompt_id']}-r{j['run']} ({j['sentiment']}, {RECO_LABEL[j['recommendation']]}): \"{j['evidence']}\"")
        if not neg:
            add("- Không có lượt nào bị chấm tiêu cực.")
        pos = [j for j in jb if int(j["sentiment"]) >= 1][: top]
        if pos:
            add(f"\n**Ví dụ câu trả lời tích cực:**\n")
            for j in pos:
                add(f"- {j['prompt_id']}-r{j['run']} (+{j['sentiment']}): \"{j['evidence']}\"")
    else:
        add("Chưa có lượt nào được chấm.")

    # I10. Attributes
    add(f"\n## {n_prefix}10. AI gắn mỗi CTCK với thuộc tính gì\n")
    add("% = số lượt câu trả lời gắn thuộc tính đó với CTCK ÷ số lượt CTCK được chấm. "
        f"Cột {brand_name} tính trên mọi câu hỏi (phần lớn là câu có nêu tên); đối thủ tính trên câu không nêu tên.\n")
    cm_all_brand = competitive_metrics(t, ub | br).get(brand_name)
    comps = [e for e in sorted(cm_ub, key=lambda e: -cm_ub[e]["judged"]) if e != brand_name][:5]
    cols = ([(brand_name, cm_all_brand)] if cm_all_brand else []) + [(e, cm_ub[e]) for e in comps]
    used = [a for a in attrs if any(m["attrs"][a] for _, m in cols)]
    add("| Thuộc tính | " + " | ".join(f"{e} (n={m['judged']})" for e, m in cols) + " |")
    add("|---|" + "---|" * len(cols))
    for a in used:
        add(f"| {attrs[a]} | " + " | ".join(pct(m["attrs"][a], m["judged"]) for _, m in cols) + " |")
    if jb:
        add(f"\n**Sentiment của {brand_name} theo thuộc tính được nhắc** (câu hỏi có nêu tên):\n")
        add("| Thuộc tính | Lượt | Sentiment TB | Tiêu cực |\n|---|---|---|---|")
        by_attr = defaultdict(list)
        for j in jb:
            for a in filter(None, j["attributes"].split("|")):
                by_attr[a].append(int(j["sentiment"]))
        for a, xs in sorted(by_attr.items(), key=lambda x: -len(x[1])):
            add(f"| {attrs.get(a, a)} | {len(xs)} | {sum(xs) / len(xs):+.2f} | {sum(x < 0 for x in xs)} |")
    claims = [c for c in t["claims"] if c["entity"] == brand_name]
    if claims:
        cc = Counter(c["attribute"] for c in claims)
        add(f"\nAI đưa ra **{len(claims)} khẳng định cụ thể** về {brand_name} (`geo_claims.csv`): "
            + ", ".join(f"{attrs.get(a, a)} {n}" for a, n in cc.most_common()) + ". Các khẳng định này được ghi sẵn vào "
            f"cột `ai_claims` của `review/accuracy_{month}_{source}.csv` để duyệt đúng/sai.\n")

    # I11. Sources behind the opinions
    add(f"\n## {n_prefix}11. Nguồn nào đứng sau nhận định về {brand_name} và về lựa chọn tốt nhất\n")
    sent_of = {rkey(j): int(j["sentiment"]) for j in t["judgments"] if j["entity"] == brand_name}
    buckets = {"Tiêu cực": lambda s: s < 0, "Trung tính": lambda s: s == 0, "Tích cực": lambda s: s > 0}
    add(f"Domain được trích dẫn trong các lượt nhắc {brand_name}, chia theo sentiment của lượt đó:\n")
    add("| Sentiment | Lượt | Domain được trích dẫn nhiều nhất |\n|---|---|---|")
    for lab, fn in buckets.items():
        ks = {k for k, s in sent_of.items() if fn(s)}
        doms = Counter(c["domain"] for c in t["citations"] if rkey(c) in ks)
        add(f"| {lab} | {len(ks)} | " + (", ".join(f"{d} ×{n}" for d, n in doms.most_common(6)) or "–") + " |")
    add("\nKhi một CTCK được chốt là lựa chọn tốt nhất (câu không nêu tên), câu trả lời dựa vào nguồn nào:\n")
    add("| Top pick | Lượt | Loại nguồn | Domain nhiều nhất |\n|---|---|---|---|")
    pick_runs = defaultdict(set)
    for m in meta_ub:
        if m["top_pick"]:
            pick_runs[m["top_pick"]].add(rkey(m))
    for e, ks in sorted(pick_runs.items(), key=lambda x: -len(x[1]))[:top + 1]:
        cs = [c for c in t["citations"] if rkey(c) in ks]
        st = Counter(c["source_type"] for c in cs)
        add(f"| {e} | {len(ks)} | " + ", ".join(f"{TYPE_LABEL.get(s, s)} {pct(n, len(cs))}" for s, n in st.most_common(3))
            + " | " + ", ".join(f"{d} ×{n}" for d, n in Counter(c["domain"] for c in cs).most_common(4)) + " |")

    # I12. Positioning: what each firm is said to be good at, for whom, and its drawbacks
    add(f"\n## {n_prefix}12. AI định vị từng CTCK thế nào: thông điệp, phù hợp với ai, điểm trừ\n")
    msgs = t.get("messages") or []
    if not msgs:
        add(f"Chưa gom nhóm thông điệp. Chạy `python geo.py messages --month {month}`.\n")
        return L
    add("Giám khảo tóm tắt thông điệp của từng lượt nhắc; `geo.py messages` gom các cụm cùng ý thành nhóm. "
        "% = số lượt thuộc nhóm ÷ số lượt có nêu nội dung đó. Mọi câu hỏi (DSC chủ yếu từ câu có nêu tên).\n")
    js_by = defaultdict(list)
    for j in t["judgments"]:
        js_by[j["entity"]].append(j)
    prods = {e: product_counts(js) for e, js in js_by.items()}
    by_ent = defaultdict(list)
    for m in msgs:
        by_ent[m["entity"]].append(m)
    order = sorted(by_ent, key=lambda e: -sum(int(m["n_runs"]) for m in by_ent[e] if m["kind"] == "positioning"))

    def cell(e, kind, k):
        ms = sorted((m for m in by_ent[e] if m["kind"] == kind), key=lambda m: -int(m["n_runs"]))[:k]
        return "; ".join(f"{m['theme']} ({m['n_runs']})" for m in ms) or "–"

    add("| CTCK | Thông điệp chính (số lượt) | Phù hợp với | Điểm trừ | Sản phẩm/app được nêu tên |\n|---|---|---|---|---|")
    for e in order:
        name = f"**{e}**" if e == brand_name else e
        add(f"| {name} | {cell(e, 'positioning', 3)} | {cell(e, 'best_for', 2)} | {cell(e, 'drawback', 2)} | "
            + (", ".join(f"{p} ({n})" for p, n in prods.get(e, Counter()).most_common(4)) or "–") + " |")
    return L


def available_months(source: str) -> list[str]:
    if not DATA.exists():
        return []
    return sorted(p.name for p in DATA.iterdir() if (data_dir(p.name, source) / "geo_runs.csv").exists())


def cmd_report(args):
    source = args.source
    months = available_months(source)
    if not months:
        print(f"Chưa có dữ liệu nguồn {source}. Chạy `codex-run` hoặc `parse` trước.")
        return 1
    month = args.month or months[-1]
    cur = load_month(month, source)
    if cur is None:
        print(f"Không có dữ liệu tháng {month} (nguồn {source}). Có: {months}")
        return 1
    prev_months = [m for m in months if m < month]
    prev = load_month(prev_months[-1], source) if prev_months else None
    brand = load_brand()
    L = []
    add = L.append

    add(f"# Báo cáo GEO – {brand['BRAND']} – tháng {month} – {SOURCE_LABEL[source]}\n")
    if source == "codex":
        models = sorted({r["model"] for r in cur["runs"]})
        add(f"Nguồn: Codex CLI (`codex exec`), model {', '.join(models)}. Mỗi lượt là một phiên tạm, "
            "không memory, không context dự án, tìm web live. **Đây là số đo gần đúng cho ChatGPT web, "
            "không giống hệt**: xem độ lệch ở `reports/calibration_" + month + ".md`. "
            f"So sánh với: {prev_months[-1] if prev else 'không có tháng trước'}.\n")
    else:
        add(f"Nguồn: ChatGPT (giao diện web, tài khoản Plus), file export `conversations.json`. "
            f"So sánh với: {prev_months[-1] if prev else 'không có tháng trước'}.\n")

    # 1. Headline
    c, p = core_metrics(cur), core_metrics(prev) if prev else {}
    add("## 1. Chỉ số chính\n")
    add("| Chỉ số | Tháng này | Tháng trước | Thay đổi |\n|---|---|---|---|")
    labels = [("mention_rate", "Mention rate (lượt có nhắc tên thương hiệu)"),
              ("citation_rate", "Citation rate (lượt có link về website chính chủ)"),
              ("owned_share", "Owned citation share (link chính chủ / tổng link, trong các lượt có nhắc tên)"),
              ("sov", "Share of voice (lượt nhắc thương hiệu / tổng lượt nhắc mọi CTCK)"),
              ("search_rate", "Tỷ lệ lượt ChatGPT có tìm web")]
    for k, label in labels:
        add(f"| {label} | {fmt(c[k])} | {fmt(p.get(k))} | {delta(c[k], p.get(k))} |")
    add(f"\nTổng số lượt đo: {c['runs']}" + (f" (tháng trước: {p['runs']})" if prev else "") + "\n")

    # 1b. Unbranded vs branded questions: only unbranded ones show organic visibility
    branded = branded_prompts()
    add("### Câu hỏi không nêu tên thương hiệu và câu hỏi có nêu tên\n")
    add("Câu hỏi đã chứa tên thương hiệu thì gần như luôn được nhắc tên. **Chỉ số phản ánh mức độ ChatGPT "
        "tự giới thiệu thương hiệu là ở dòng \"không nêu tên\".**\n")
    add("| Loại câu hỏi | Lượt | Mention | Δ | Citation | Δ | SoV |\n|---|---|---|---|---|---|---|")
    for label, keep in [("Không nêu tên thương hiệu", lambda pid: pid not in branded),
                        ("Có nêu tên thương hiệu", lambda pid: pid in branded)]:
        cs = core_metrics(subset(cur, {r["prompt_id"] for r in cur["runs"] if keep(r["prompt_id"])}))
        ps = core_metrics(subset(prev, {r["prompt_id"] for r in prev["runs"] if keep(r["prompt_id"])})) if prev else {}
        add(f"| {label} | {cs['runs']} | {fmt(cs['mention_rate'])} | {delta(cs['mention_rate'], ps.get('mention_rate'))} "
            f"| {fmt(cs['citation_rate'])} | {delta(cs['citation_rate'], ps.get('citation_rate'))} | {fmt(cs['sov'])} |")
    add("")

    # 2. By group
    add("## 2. Theo nhóm câu hỏi\n")
    add("| Nhóm | Lượt | Mention | Δ | Citation | Δ | SoV |\n|---|---|---|---|---|---|---|")
    for g in sorted({r["group"] for r in cur["runs"]}):
        cg = core_metrics(cur, g)
        pg = core_metrics(prev, g) if prev else {}
        add(f"| {g} | {cg['runs']} | {fmt(cg['mention_rate'])} | {delta(cg['mention_rate'], pg.get('mention_rate'))} "
            f"| {fmt(cg['citation_rate'])} | {delta(cg['citation_rate'], pg.get('citation_rate'))} | {fmt(cg['sov'])} |")

    # 3. Share of voice by entity
    add("\n## 3. Share of voice theo CTCK\n")
    n_runs = len(cur["runs"])
    ment_runs = defaultdict(set)
    first_rank = Counter()
    for m in cur["mentions"]:
        ment_runs[m["entity"]].add((m["prompt_id"], m["run"]))
        if m["rank_in_answer"] == "1":
            first_rank[m["entity"]] += 1
    cit_count = Counter(c["entity"] for c in cur["citations"] if c["entity"])
    add("| CTCK | Lượt được nhắc | % lượt | Lần đứng đầu câu trả lời | Link trích dẫn về website |\n|---|---|---|---|---|")
    for ent, runs_set in sorted(ment_runs.items(), key=lambda x: -len(x[1]))[:15]:
        add(f"| {ent} | {len(runs_set)} | {pct(len(runs_set), n_runs)} | {first_rank[ent]} | {cit_count[ent]} |")

    # 4. Top cited domains per group
    add("\n## 4. Domain được trích dẫn nhiều nhất\n")
    by_group = defaultdict(Counter)
    stype = {}
    for cdx in cur["citations"]:
        by_group["(tất cả)"][cdx["domain"]] += 1
        by_group[cdx["group"]][cdx["domain"]] += 1
        stype[cdx["domain"]] = cdx["source_type"]
    for g in ["(tất cả)"] + sorted(k for k in by_group if k != "(tất cả)"):
        top = ", ".join(f"{d} [{stype[d]}] ×{n}" for d, n in by_group[g].most_common(args.top))
        add(f"- **{g}**: {top}")

    # 5. Source types per group (who owns the answer)
    add("\n## 5. Loại nguồn được trích dẫn theo nhóm câu hỏi\n")
    types = sorted({cdx["source_type"] for cdx in cur["citations"]})
    add("| Nhóm | " + " | ".join(types) + " |\n|---|" + "---|" * len(types))
    for g in sorted({cdx["group"] for cdx in cur["citations"]}):
        cnt = Counter(cdx["source_type"] for cdx in cur["citations"] if cdx["group"] == g)
        tot = sum(cnt.values())
        add(f"| {g} | " + " | ".join(pct(cnt[t], tot) for t in types) + " |")

    # 6. Page types on securities-firm sites: retrieved vs cited (like B7 in the source study)
    add("\n## 6. Loại trang trên website CTCK: được đọc so với được trích dẫn\n")
    ret = Counter()
    cit = Counter()
    for r in cur["retrieved"]:
        if r["source_type"] in ("chinh_chu", "doi_thu_ctck"):
            ret[r["page_type"]] += 1
            cit[r["page_type"]] += r["cited"] == "1"
    add("| Loại trang | Xuất hiện | Được trích dẫn | Tỷ lệ |\n|---|---|---|---|")
    for pt, n in ret.most_common():
        add(f"| {pt} | {n} | {cit[pt]} | {pct(cit[pt], n)} |")
    if not ret:
        add("| (chưa có dữ liệu kết quả tìm kiếm trong export) | | | |")

    # 7. Brand pages cited
    add("\n## 7. Trang của thương hiệu được trích dẫn\n")
    own = Counter(cdx["url"] for cdx in cur["citations"] if cdx["is_brand"] == "1")
    if own:
        for u, n in own.most_common(args.top * 2):
            add(f"- {u} ×{n}")
    else:
        add("- Chưa có trang nào của thương hiệu được trích dẫn.")

    # 8. Top search queries (fan-out)
    if cur["queries"]:
        add("\n## 8. Lệnh tìm (query fan-out) ChatGPT dùng nhiều nhất\n")
        for q, n in Counter(q["query"].lower() for q in cur["queries"]).most_common(args.top * 2):
            add(f"- `{q}` ×{n}")

    # 9. Accuracy review
    add("\n## 9. Kiểm tra độ chính xác\n")
    rv = REVIEW / f"accuracy_{month}_{source}.csv"
    rows = read_csv(rv) if rv.exists() else []
    done = [r for r in rows if r["is_accurate"].strip()]
    wrong = [r for r in done if r["is_accurate"].strip().lower() in ("0", "no", "sai", "khong", "không")]
    add(f"Cần duyệt: {len(rows)} lượt | đã duyệt: {len(done)} | sai thông tin: {len(wrong)} "
        f"(file `review/{rv.name}`).\n")
    for r in wrong:
        add(f"- {r['prompt_id']}-r{r['run']} ({r['group']}): {r['wrong_fact']} | nguồn gây sai: {r['source_of_error']}")

    # 10. Completeness
    prompts = load_prompts(brand)
    have = {(r["prompt_id"], int(r["run"])) for r in cur["runs"]}
    planned = planned_runs(month, source, prompts)
    add(f"\n## 10. Độ đầy đủ dữ liệu\n\nĐã đo {len(have & planned)}/{len(planned)} lượt theo kế hoạch. "
        "Câu trả lời dao động giữa các lượt, nên chênh dưới 10 điểm % giữa hai tháng chưa đủ để kết luận.\n")

    # 11-12. LLM-judge metrics: brand headline vs last month, then the competitive scorecard
    bname = brand["BRAND"]
    add("\n## 11. Sentiment, vị trí và khuyến nghị của thương hiệu\n")
    if not cur["judgments"]:
        add(f"Chưa có dữ liệu chấm. Chạy `python geo.py judge --month {month} --source {source}`.\n")
    else:
        add(judge_note(month, source) + "\n")

        def brand_cm(t, keep):
            if not t or not t["judgments"]:
                return {}
            return competitive_metrics(t, {rkey(r) for r in t["runs"] if keep(r["prompt_id"])}).get(bname, {})

        add("| Chỉ số | Không nêu tên | Δ | Có nêu tên | Δ |\n|---|---|---|---|---|")
        cu = brand_cm(cur, lambda p: p not in branded)
        cb = brand_cm(cur, lambda p: p in branded)
        pu = brand_cm(prev, lambda p: p not in branded)
        pb = brand_cm(prev, lambda p: p in branded)
        for k, label, f_ in [("avg_sent", "Sentiment TB (−2…+2)", lambda v: fnum(v, 2, True)),
                             ("net_sent", "Net sentiment", fmt), ("recommend", "Được đề xuất / lượt được nhắc", fmt),
                             ("warn", "Bị cảnh báo / lượt được nhắc", fmt), ("top_pick", "Số lượt là top pick", str),
                             ("avg_pos", "Vị trí TB khi được nhắc", fnum), ("w_sov", "SoV theo vị trí", fmt)]:
            def d_(a, b):
                if a.get(k) is None or b.get(k) is None:
                    return "–"
                return delta(a[k], b[k]) if f_ is fmt else fnum(a[k] - b[k], 2, True)
            add(f"| {label} | {f_(cu.get(k)) if cu else '–'} | {d_(cu, pu)} | {f_(cb.get(k)) if cb else '–'} | {d_(cb, pb)} |")
        add("\n## 12. Bảng so sánh với đối thủ (câu hỏi không nêu tên)\n")
        add(SCORECARD_NOTE)
        L.extend(scorecard_rows(competitive_metrics(cur, {rkey(r) for r in cur["runs"] if r["prompt_id"] not in branded}),
                                bname, args.top * 2))
        add("\nPhân tích chi tiết (thuộc tính, trích dẫn tiêu cực, nguồn đứng sau nhận định): "
            f"`reports/geo_insights_{month}_{source}.md`, mục I8–I11.\n")

    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"geo_report_{month}_{source}.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Đã ghi {out}")
    return 0


SITE_Q_RE = re.compile(r"site[:.]\s*([\w.-]+)", re.IGNORECASE)
NEG_RE = re.compile(r"xử phạt|bị phạt|thanh tra|vi phạm|sai phạm|khởi tố|khởi kiện|bị kiện", re.IGNORECASE)
NUM_RE = re.compile(r"(?<![\d.,])\d{1,2}(?:[.,]\d+)?\s*%")  # rates like 0,1% or 13,5%


VI_CHARS_RE = re.compile(r"[ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]", re.IGNORECASE)
TYPE_LABEL = {
    "chinh_chu": "Website thương hiệu", "doi_thu_ctck": "Website CTCK khác", "co_quan_nha_nuoc": "Cơ quan nhà nước VN",
    "co_quan_nuoc_ngoai": "Cơ quan nước ngoài", "phap_ly": "Văn bản pháp luật", "bao_chi": "Báo chí",
    "blog_kien_thuc": "Blog kiến thức", "toplist": "Toplist/review", "xep_hang": "Bảng xếp hạng",
    "ngan_hang_fintech": "Ngân hàng/fintech", "quy_dau_tu": "Quỹ đầu tư", "du_lieu_tai_chinh": "Dữ liệu tài chính",
    "giao_duc": "Giáo dục (.edu)", "wiki": "Wikipedia", "dien_dan": "Diễn đàn", "app_store": "App store",
    "hiep_hoi": "Hiệp hội", "trung_ten": "Công ty trùng tên", "khac": "Khác",
    "kien_thuc_quoc_te": "Kiến thức quốc tế", "mang_xa_hoi": "Mạng xã hội", "moi_gioi_ca_nhan": "Môi giới cá nhân",
    "tai_lieu_khac": "Tài liệu khác", "video": "Video",
}


def group_patterns(t: dict, clf, top: int) -> list[str]:
    """How each question group is answered: search behaviour, sources read vs cited, answer shape."""
    L = ["## I0. ChatGPT trả lời từng nhóm câu hỏi như thế nào\n",
         "**Đọc** = trang có trong kết quả tìm. **Trích dẫn** = link trong câu trả lời. "
         "**Tỷ lệ chọn** = số trang được trích dẫn / số trang được đọc. Tỷ lệ chọn cao nghĩa là ChatGPT tin loại nguồn đó.\n"]
    for g in sorted({r["group"] for r in t["runs"]}):
        runs = [r for r in t["runs"] if r["group"] == g]
        n = len(runs)
        qs = [q["query"] for q in t["queries"] if q["group"] == g]
        site_q = [q for q in qs if SITE_Q_RE.search(q)]
        url_q = [q for q in qs if q.startswith("http")]
        en_q = [q for q in qs if not VI_CHARS_RE.search(q) and not q.startswith("http") and re.search(r"[a-z]{3,}", q.lower())]
        site_types = Counter()
        for q in site_q:
            for h in SITE_Q_RE.findall(q):
                site_types[clf.classify("https://" + h.lower().removeprefix("www.") + "/")["source_type"]] += 1
        ret = [r for r in t["retrieved"] if r["group"] == g]
        cit = [c for c in t["citations"] if c["group"] == g]
        rt, ct = Counter(r["source_type"] for r in ret), Counter(c["source_type"] for c in cit)
        sel = Counter(r["source_type"] for r in ret if r["cited"] == "1")
        L.append(f"### {g} ({n} lượt)\n")
        L.append(f"- **Tìm:** trung bình {len(qs) / n:.1f} lệnh tìm mỗi lượt. Lệnh `site:` chiếm {pct(len(site_q), len(qs))}, "
                 f"mở thẳng một URL chiếm {pct(len(url_q), len(qs))}, tìm bằng tiếng Anh chiếm {pct(len(en_q), len(qs))}.")
        if site_types:
            L.append("- **Lệnh `site:` nhắm vào:** " + ", ".join(
                f"{TYPE_LABEL.get(k, k)} {pct(v, sum(site_types.values()))}" for k, v in site_types.most_common(4)) + ".")
        L.append(f"- **Đọc** {len(ret) / n:.0f} trang mỗi lượt, **trích dẫn** {len(cit) / n:.1f} link mỗi lượt. "
                 f"Trung bình nhắc {sum(int(r['n_entities_mentioned']) for r in runs) / n:.1f} CTCK mỗi câu trả lời.")
        ex = [q for q in qs if not SITE_Q_RE.search(q) and not q.startswith("http")][:3] or qs[:3]
        if ex:
            L.append("- **Ví dụ lệnh tìm:** " + " · ".join(f"`{q[:80]}`" for q in ex))
        L.append("\n| Loại nguồn | % trang được đọc | % link trích dẫn | Tỷ lệ chọn |\n|---|---|---|---|")
        for k in sorted(set(rt) | set(ct), key=lambda k: -(ct[k] * 3 + rt[k]))[:7]:
            L.append(f"| {TYPE_LABEL.get(k, k)} | {pct(rt[k], len(ret))} | {pct(ct[k], len(cit))} | {pct(sel[k], rt[k])} |")
        topd = Counter(c["domain"] for c in cit).most_common(top)
        L.append("\nĐược trích dẫn nhiều nhất: " + ", ".join(f"{d} ×{k}" for d, k in topd) + "\n")
    return L


def cmd_insights(args):
    """Quangsilic-style evidence tables: funnel per firm, query fan-out, page read vs cited, consistency, risk."""
    source, month = args.source, args.month
    t = load_month(month, source)
    if t is None:
        print(f"Không có dữ liệu tháng {month} (nguồn {source}).")
        return 1
    brand = load_brand()
    clf = Classifier(load_entities(brand), load_source_types(), load_page_types())
    questions = {pid: p["question"] for pid, p in load_prompts(brand).items()}
    branded = branded_prompts()
    key = lambda r: (r["prompt_id"], r["run"])  # noqa: E731
    ub = {key(r) for r in t["runs"] if r["prompt_id"] not in branded}
    br = {key(r) for r in t["runs"] if r["prompt_id"] in branded}
    L = []
    add = L.append
    add(f"# Bảng phân tích GEO – {brand['BRAND']} – tháng {month} – {SOURCE_LABEL[source]}\n")
    add(f"Câu hỏi **không nêu tên** thương hiệu: {len(ub)} lượt. Câu hỏi **có nêu tên**: {len(br)} lượt. "
        "Đơn vị đếm là **lượt** (một lần hỏi), trừ khi ghi khác.\n")
    L += group_patterns(t, clf, args.top)

    # I1. Funnel per firm on unbranded questions
    site_runs, ret_runs, cit_runs, named_runs = (defaultdict(set) for _ in range(4))
    n_q = n_site = 0
    for q in t["queries"]:
        if key(q) not in ub:
            continue
        n_q += 1
        hosts = SITE_Q_RE.findall(q["query"])
        n_site += bool(hosts)
        for h in hosts:
            ent = clf.entity_for(h.lower().removeprefix("www."))
            if ent:
                site_runs[ent["entity"]].add(key(q))
    for r in t["retrieved"]:
        if key(r) in ub and r["entity"]:
            ret_runs[r["entity"]].add(key(r))
            if r["cited"] == "1":
                cit_runs[r["entity"]].add(key(r))
    for m in t["mentions"]:
        if key(m) in ub:
            named_runs[m["entity"]].add(key(m))
    add("## I1. Phễu hiển thị của từng CTCK (câu hỏi không nêu tên)\n")
    add("- **site:** = số lượt có lệnh tìm nhắm thẳng vào domain CTCK đó, tức CTCK đã nằm trong danh sách ứng viên trước khi tìm.\n"
        "- **Được đọc** = trang của CTCK có trong kết quả tìm.\n"
        "- **Được trích dẫn** = có link về website CTCK.\n"
        "- **Nhắc tên** = tên xuất hiện trong câu trả lời.\n")
    add(f"{n_site}/{n_q} lệnh tìm ({pct(n_site, n_q)}) là lệnh `site:`.\n")
    add("| CTCK | site: | Được đọc | Được trích dẫn | Nhắc tên | Nhắc tên nhưng không có link |\n|---|---|---|---|---|---|")
    ents = sorted(set(named_runs) | set(ret_runs) | {e["entity"] for e in clf.entities if e["is_brand"]},
                  key=lambda e: (-len(named_runs[e]), -len(ret_runs[e])))
    for e in ents[: args.top * 3]:
        mark = " **(thương hiệu)**" if e == brand["BRAND"] else ""
        add(f"| {e}{mark} | {len(site_runs[e])} | {len(ret_runs[e])} | {len(cit_runs[e])} | {len(named_runs[e])} "
            f"| {len(named_runs[e] - cit_runs[e])} |")

    # I2. Consideration set per prompt in high-value groups
    add("\n## I2. Danh sách CTCK được nhắc theo từng câu hỏi (câu không nêu tên, số lượt nhắc / số lượt hỏi)\n")
    runs_per = Counter(r["prompt_id"] for r in t["runs"])
    per_prompt = defaultdict(Counter)
    for m in t["mentions"]:
        if key(m) in ub:
            per_prompt[m["prompt_id"]][m["entity"]] += 1
    groups = {r["prompt_id"]: r["group"] for r in t["runs"]}
    add("| Câu | Nhóm | Câu hỏi | CTCK được nhắc |\n|---|---|---|---|")
    for pid in sorted(per_prompt):
        if groups[pid] in ("2_chon_ctck", "3_phi_margin", "4_mo_tai_khoan", "5_san_pham"):
            top = ", ".join(f"{e} {n}/{runs_per[pid]}" for e, n in per_prompt[pid].most_common(6))
            add(f"| {pid} | {groups[pid]} | {questions[pid]} | {top} |")

    # I3. Intermediary share per group
    add("\n## I3. Link trích dẫn trỏ về đâu, theo nhóm câu hỏi\n")
    add("| Nhóm | Số link | Website thương hiệu | Website CTCK khác | Nguồn trung gian (báo, toplist, cơ quan nhà nước…) |\n|---|---|---|---|---|")
    for g in sorted({c["group"] for c in t["citations"]}):
        cs = [c for c in t["citations"] if c["group"] == g]
        own = sum(c["source_type"] == "chinh_chu" for c in cs)
        comp = sum(c["source_type"] == "doi_thu_ctck" for c in cs)
        add(f"| {g} | {len(cs)} | {pct(own, len(cs))} | {pct(comp, len(cs))} | {pct(len(cs) - own - comp, len(cs))} |")

    # I4. Brand URLs read vs cited
    add("\n## I4. Trang của thương hiệu: được đọc so với được trích dẫn (tính theo lượt)\n")
    add("Trang được đọc nhiều nhưng ít được trích dẫn là trang ChatGPT đã thấy mà không chọn. "
        "Cần xem trang đó thiếu gì: con số cụ thể, ngày hiệu lực, hay câu trả lời thẳng.\n")
    rr, rc = defaultdict(set), defaultdict(set)
    for r in t["retrieved"]:
        if r["is_brand"] == "1":
            u = r["url"].split("?")[0]
            rr[u].add(key(r))
            if r["cited"] == "1":
                rc[u].add(key(r))
    add("| Trang | Được đọc | Được trích dẫn | Tỷ lệ | Ghi chú |\n|---|---|---|---|---|")
    for u in sorted(rr, key=lambda u: -len(rr[u]))[: args.top * 5]:
        note = "PDF" if u.lower().endswith(".pdf") else ("bản tiếng Anh" if "/en/" in u else "")
        add(f"| {u} | {len(rr[u])} | {len(rc[u])} | {pct(len(rc[u]), len(rr[u]))} | {note} |")

    # I5. Page format on all securities-firm sites
    add("\n## I5. Định dạng trang trên website CTCK: được đọc so với được trích dẫn\n")
    fmt_ret, fmt_cit = Counter(), Counter()
    for r in t["retrieved"]:
        if r["source_type"] in ("chinh_chu", "doi_thu_ctck"):
            f = "PDF" if r["url"].lower().split("?")[0].endswith(".pdf") else (
                "Bản tiếng Anh (/en/)" if "/en/" in r["url"] else "HTML tiếng Việt")
            fmt_ret[f] += 1
            fmt_cit[f] += r["cited"] == "1"
    add("| Định dạng | Được đọc | Được trích dẫn | Tỷ lệ |\n|---|---|---|---|")
    for f, n in fmt_ret.most_common():
        add(f"| {f} | {n} | {fmt_cit[f]} | {pct(fmt_cit[f], n)} |")

    # I6. Consistency of brand facts across runs (percentages quoted)
    add("\n## I6. Con số về thương hiệu có nhất quán giữa các lượt không (câu hỏi có nêu tên)\n")
    add("Một câu hỏi mà mỗi lượt trả lời một con số khác nhau thường do website thương hiệu không nêu rõ con số, "
        "nên ChatGPT phải lấy từ nguồn khác.\n")
    add("| Câu | Câu hỏi | Các con số % theo từng lượt |\n|---|---|---|")
    by_pid = defaultdict(list)
    for a in t["answers"]:
        if a["prompt_id"] in branded:
            by_pid[a["prompt_id"]].append(a)
    for pid in sorted(by_pid):
        nums = [sorted(set(n.replace(" ", "") for n in NUM_RE.findall(a["answer"])))[:6] for a in by_pid[pid]]
        if any(nums) and len({tuple(n) for n in nums}) > 1:
            add(f"| {pid} | {questions[pid]} | " + " / ".join(", ".join(n) or "(không nêu số)" for n in nums) + " |")

    # I7. Reputation risk
    add("\n## I7. Rủi ro danh tiếng: câu trả lời nhắc xử phạt, thanh tra hoặc vi phạm (câu hỏi có nêu tên)\n")
    hits = [a for a in t["answers"] if a["prompt_id"] in branded and NEG_RE.search(a["answer"])]
    hk = {key(a) for a in hits}
    add(f"{len(hits)}/{len(br)} lượt. Theo câu: " + ", ".join(f"{p} ({n})" for p, n in Counter(a['prompt_id'] for a in hits).most_common()) + ".\n")
    src = Counter(c["domain"] for c in t["citations"] if key(c) in hk and c["is_brand"] != "1")
    add("Nguồn bên ngoài được trích dẫn trong các lượt này: " + ", ".join(f"{d} ×{n}" for d, n in src.most_common(8)) + "\n")
    if t["judgments"]:
        add("Lưu ý: I7 chỉ dò từ khoá trong cả câu trả lời. Mức độ tiêu cực thật sự về thương hiệu xem ở I9.\n")

    L += judge_sections(t, month, source, brand["BRAND"], ub, br, args.top)

    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"geo_insights_{month}_{source}.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Đã ghi {out}")
    return 0


# ---------------------------------------------------------------- messages (positioning themes per firm)

MSG_V = 1
MSG_KINDS = {"positioning": "Thông điệp", "best_for": "Phù hợp với", "drawback": "Điểm trừ"}
MSG_INSTR = """Bạn gom nhóm các cụm từ mô tả cách một trợ lý AI nói về một công ty chứng khoán.

Mỗi danh sách gồm các cụm từ đã đánh số, cùng một loại (thông điệp chính / nhóm khách phù hợp / điểm trừ).
Gom các cụm cùng ý vào một nhóm. Mỗi loại tối đa 6 nhóm; ý hiếm gộp vào nhóm "Khác".
Mỗi số thứ tự phải nằm trong đúng một nhóm của loại tương ứng. Tên nhóm ngắn (≤ 10 từ), tiếng Việt,
diễn đạt ý chung, không thêm thông tin không có trong các cụm từ. Chỉ trả JSON theo schema.
"""


def slug(name: str) -> str:
    return re.sub(r"\W+", "-", name.lower()).strip("-")


def msg_inputs(t: dict, top: int, brand_name: str) -> dict[str, dict[str, list]]:
    """Non-empty positioning / best_for / drawback phrases per firm: {entity: {kind: [(phrase, run_key)]}}."""
    by = defaultdict(lambda: defaultdict(list))
    for j in t["judgments"]:
        for k in MSG_KINDS:
            if j.get(k, "").strip():
                by[j["entity"]][k].append((j[k].strip(), rkey(j)))
    ranked = sorted(by, key=lambda e: -len(by[e]["positioning"]))
    keep = [e for e in ranked if len(by[e]["positioning"]) >= 3][:top]
    if brand_name in by and brand_name not in keep:
        keep.append(brand_name)
    return {e: by[e] for e in keep}


def cmd_messages(args):
    """Cluster each firm's free-text positioning into a few themes (codex, no web); counts are computed here."""
    month, source = args.month, args.source
    t = load_month(month, source)
    if t is None or not t["judgments"] or "positioning" not in t["judgments"][0]:
        print("Chưa có geo_judgments.csv có cột positioning. Chạy `judge` trước.")
        return 1
    brand_name = load_brand()["BRAND"]
    inputs = msg_inputs(t, args.top, brand_name)
    cfg = judge_cfg(args)
    home = codex_home(cfg)
    cmd = codex_command()
    outdir = EXPORTS / month / source / "messages"
    outdir.mkdir(parents=True, exist_ok=True)
    schema = {"type": "object", "additionalProperties": False, "required": ["groups"],
              "properties": {"groups": {"type": "array", "items": {
                  "type": "object", "additionalProperties": False, "required": ["kind", "theme", "members"],
                  "properties": {"kind": {"type": "string", "enum": list(MSG_KINDS)}, "theme": {"type": "string"},
                                 "members": {"type": "array", "items": {"type": "integer"}}}}}}}

    def task(ent):
        lists = inputs[ent]
        prompt = f"## Công ty: {ent}\n"
        for k, label in MSG_KINDS.items():
            prompt += f"\n## Loại `{k}` ({label})\n" + "\n".join(f"{i}. {p}" for i, (p, _) in enumerate(lists[k])) + "\n"
        h = sha1(prompt + str(MSG_V))
        f = outdir / f"{slug(ent)}.json"
        if f.exists() and not args.force:
            rec = json.loads(f.read_text(encoding="utf-8"))
            if rec.get("input_sha") == h and rec.get("ok"):
                return ent, rec, True
        res, groups = {}, None
        for _ in range(2):
            res = run_codex_once(cmd, cfg, home, MSG_INSTR, prompt, web_search="disabled", schema=schema)
            if res["ok"]:
                try:
                    groups = json.loads(codex_answer(res["events"]))["groups"]
                    break
                except (json.JSONDecodeError, KeyError, TypeError):
                    res["error"] = "JSON không hợp lệ"
            if LIMIT_RE.search(res.get("error") or ""):
                break
        rec = {"entity": ent, "input_sha": h, "ok": groups is not None, "groups": groups or [],
               "error": res.get("error", "") if groups is None else ""}
        f.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        return ent, rec, False

    results = {}
    with ThreadPoolExecutor(max_workers=max(1, cfg["workers"])) as ex:
        for ent, rec, cached in ex.map(task, list(inputs)):
            results[ent] = rec
            print(f"{ent}: {'(đã có) ' if cached else ''}{'ok' if rec['ok'] else 'LỖI ' + rec['error'][-150:]}")
    rows = []
    for ent, rec in results.items():
        if not rec["ok"]:
            continue
        lists = inputs[ent]
        seen = {k: set() for k in MSG_KINDS}
        for g in rec["groups"]:
            k = g["kind"]
            idx = [i for i in g["members"] if 0 <= i < len(lists[k]) and i not in seen[k]]
            seen[k].update(idx)
            if not idx:
                continue
            runs = {lists[k][i][1] for i in idx}
            n_all = len({rk for _, rk in lists[k]})
            rows.append({"month": month, "entity": ent, "is_brand": int(ent == brand_name), "kind": k,
                         "theme": g["theme"].strip(), "n_runs": len(runs), "share": round(len(runs) / n_all, 3),
                         "examples": " | ".join(dict.fromkeys(lists[k][i][0] for i in idx))[:400],
                         "prompt_ids": " ".join(sorted({rk[0] for rk in runs}))})
        missing = sum(len(lists[k]) - len(seen[k]) for k in MSG_KINDS)
        if missing:
            print(f"  {ent}: {missing} cụm từ chưa được gom nhóm")
    write_csv(data_dir(month, source) / "geo_messages.csv", rows,
              ["month", "entity", "is_brand", "kind", "theme", "n_runs", "share", "examples", "prompt_ids"])
    print(f"Đã ghi {data_dir(month, source) / 'geo_messages.csv'} ({len(rows)} nhóm, {len(results)} CTCK)")
    return 0


def product_counts(judgments: list[dict]) -> Counter:
    """Products named per run, merged case-insensitively; shown under their most frequent spelling."""
    forms, n = defaultdict(Counter), Counter()
    for j in judgments:
        for p in dict.fromkeys(filter(None, j.get("products", "").split("|"))):
            k = re.sub(r"\s+", " ", p.lower()).strip()
            forms[k][p] += 1
            n[k] += 1
    return Counter({forms[k].most_common(1)[0][0]: c for k, c in n.items()})


def find_entity(name: str, entities: list[dict]) -> dict | None:
    n = name.strip().lower()
    for e in entities:
        if e["entity"].lower() == n or any(p.fullmatch(name.strip()) for p in e["patterns"]):
            return e
    return None


def entity_profile(t: dict, ent: dict, clf, questions: dict, branded: set, top: int) -> list[str]:
    """Drill-down for one firm: which questions pull it in, which searches target it, pages read vs cited, what is said."""
    name = ent["entity"]
    L = []
    add = L.append
    runs = {rkey(r): r for r in t["runs"]}
    ub = {k for k in runs if k[0] not in branded}
    site, read, cited, named = (defaultdict(set) for _ in range(4))
    site_q, name_q = Counter(), Counter()
    for q in t["queries"]:
        hosts = [h.lower().removeprefix("www.") for h in SITE_Q_RE.findall(q["query"])]
        if any(any(domain_match(h, d) for d in ent["domains"]) for h in hosts):
            site[q["prompt_id"]].add(rkey(q))
            site_q[q["query"].lower()] += 1
        elif any(p.search(q["query"]) for p in ent["patterns"]):
            name_q[q["query"].lower()] += 1
    for r in t["retrieved"]:
        if r["entity"] == name:
            read[r["prompt_id"]].add(rkey(r))
            if r["cited"] == "1":
                cited[r["prompt_id"]].add(rkey(r))
    ment = {}
    for m in t["mentions"]:
        if m["entity"] == name:
            named[m["prompt_id"]].add(rkey(m))
            ment[rkey(m)] = m
    picks = defaultdict(set)
    for m in t["answer_meta"]:
        if m["top_pick"] == name:
            picks[m["prompt_id"]].add(rkey(m))
    flat = lambda d, keep=None: set().union(*d.values()) & (keep if keep is not None else set(runs)) if d else set()  # noqa: E731
    S, R, C, N, P = (flat(d, ub) for d in (site, read, cited, named, picks))
    cm = competitive_metrics(t, ub).get(name, {})

    add(f"## 1. Tổng quan (câu hỏi không nêu tên thương hiệu theo dõi: {len(ub)} lượt)\n")
    add("| Bước | Số lượt | Ghi chú |\n|---|---|---|")
    add(f"| Được nhắm bằng lệnh `site:` | {len(S)} | model chủ động tìm trên website {name} |")
    add(f"| Trang {name} được đọc | {len(R)} | có trong kết quả tìm |")
    add(f"| Trang {name} được trích dẫn | {len(C)} | tỷ lệ chọn {pct(len(C), len(R))} số lượt được đọc |")
    lo = {k for k in N if ment[k].get("only_in_link") == "1"}
    add(f"| Được nhắc tên | {len(N)} | {pct(len(N), len(ub))} số lượt |")
    add(f"| ↳ trong đó chỉ là nhãn link nguồn | {len(lo)} | tên chỉ nằm trong chữ của link, ví dụ \"{ment[next(iter(lo))]['context'][:60]}\" |"
        if lo else "| ↳ trong đó chỉ là nhãn link nguồn | 0 | |")
    add(f"| Được đọc nhưng không được nhắc tên | {len(R - N)} | website có mặt nhưng {name} không vào câu trả lời |")
    add(f"| Được nhắc tên nhưng không có link về website | {len(N - C)} | tên đến từ kiến thức sẵn có hoặc nguồn khác |")
    add(f"| Được chốt là lựa chọn tốt nhất | {len(P)} | |")
    if cm:
        add(f"\nKhi được nhắc: vị trí TB {fnum(cm['avg_pos'])}, đứng đầu {fmt(cm['top1'])}, được đề xuất {fmt(cm['recommend'])}, "
            f"sentiment TB {fnum(cm['avg_sent'], 2, True)}.\n")

    add("\n## 2. Câu hỏi nào kéo " + name + " vào\n")
    add("| Câu | Nhóm | Câu hỏi | Lượt | site: | Đọc | Trích dẫn | Nhắc tên | Top pick |\n|---|---|---|---|---|---|---|---|---|")
    n_per = Counter(k[0] for k in runs)
    pids = sorted(set(site) | set(read) | set(named), key=lambda p: (-len(named[p]), -len(cited[p]), -len(read[p]), p))
    for p in pids:
        mark = " *(có nêu tên DSC)*" if p in branded else ""
        add(f"| {p} | {runs[next(k for k in runs if k[0] == p)]['group']} | {questions.get(p, '')}{mark} | {n_per[p]} "
            f"| {len(site[p])} | {len(read[p])} | {len(cited[p])} | {len(named[p])} | {len(picks[p])} |")

    add("\n## 3. Lệnh tìm liên quan\n")
    add(f"**Lệnh `site:` nhắm vào {name}** ({sum(site_q.values())} lệnh):\n")
    for q, n in site_q.most_common(top * 2):
        add(f"- `{q}` ×{n}")
    if not site_q:
        add("- Không có.")
    add(f"\n**Lệnh tìm thường có tên {name}** ({sum(name_q.values())} lệnh):\n")
    for q, n in name_q.most_common(top * 2):
        add(f"- `{q}` ×{n}")
    if not name_q:
        add("- Không có.")

    add(f"\n## 4. Trang nào của {name} được đọc và được trích dẫn (mọi câu hỏi, tính theo lượt)\n")
    host_r, host_c, url_r, url_c, ptype = defaultdict(set), defaultdict(set), defaultdict(set), defaultdict(set), {}
    for r in t["retrieved"]:
        if r["entity"] != name:
            continue
        u = r["url"].split("?")[0]
        url_r[u].add(rkey(r))
        host_r[r["domain"]].add(rkey(r))
        ptype[u] = r["page_type"]
        if r["cited"] == "1":
            url_c[u].add(rkey(r))
            host_c[r["domain"]].add(rkey(r))
    add("| Tên miền | Được đọc | Được trích dẫn | Tỷ lệ chọn |\n|---|---|---|---|")
    for h in sorted(host_r, key=lambda h: -len(host_r[h])):
        add(f"| {h} | {len(host_r[h])} | {len(host_c[h])} | {pct(len(host_c[h]), len(host_r[h]))} |")
    add("\n| Trang | Loại trang | Được đọc | Được trích dẫn | Tỷ lệ chọn |\n|---|---|---|---|---|")
    for u in sorted(url_r, key=lambda u: (-len(url_c[u]), -len(url_r[u])))[: top * 4]:
        note = " (PDF)" if u.lower().endswith(".pdf") else (" (/en/)" if "/en/" in u else "")
        add(f"| {u}{note} | {ptype[u]} | {len(url_r[u])} | {len(url_c[u])} | {pct(len(url_c[u]), len(url_r[u]))} |")

    add(f"\n## 5. Nguồn bên ngoài được trích dẫn khi {name} được nhắc tên\n")
    nk = flat(named)
    ext = [c for c in t["citations"] if rkey(c) in nk and c["entity"] != name]
    add(f"Trong {len(nk)} lượt nhắc tên {name}, có {len(ext)} link trỏ ra ngoài website {name}:\n")
    st = Counter(c["source_type"] for c in ext)
    add("- Theo loại nguồn: " + (", ".join(f"{TYPE_LABEL.get(s, s)} {n}" for s, n in st.most_common(6)) or "–"))
    add("- Domain nhiều nhất: " + (", ".join(f"{d} ×{n}" for d, n in Counter(c['domain'] for c in ext).most_common(8)) or "–"))
    third = [c for c in ext if c["source_type"] not in ("doi_thu_ctck", "chinh_chu")]
    if third:
        add("- Trang bên thứ ba (không phải website CTCK) được trích dẫn: " + ", ".join(
            f"{u} ×{n}" for u, n in Counter(c['url'] for c in third).most_common(top)))

    add(f"\n## 6. AI nói gì về {name}\n")
    js = [j for j in t["judgments"] if j["entity"] == name]
    if not js:
        add("Chưa có dữ liệu chấm.")
        return L
    sm = Counter(int(j["sentiment"]) for j in js)
    rm = Counter(j["recommendation"] for j in js)
    add(f"{len(js)} lượt được chấm. Sentiment: " + ", ".join(f"{k:+d}: {sm[k]}" for k in (-2, -1, 0, 1, 2) if sm[k])
        + ". Khuyến nghị: " + ", ".join(f"{RECO_LABEL[r]} {rm[r]}" for r in RECO_LEVELS if rm[r]) + ".\n")
    msgs = [m for m in t.get("messages", []) if m["entity"] == name]
    if msgs:
        for k, label in MSG_KINDS.items():
            ms = sorted((m for m in msgs if m["kind"] == k), key=lambda m: -int(m["n_runs"]))
            if ms:
                add(f"**{label}:**\n")
                for m in ms:
                    add(f"- {m['theme']}: {m['n_runs']} lượt ({fmt(float(m['share']))}). Ví dụ: "
                        f"\"{m['examples'].split(' | ')[0]}\"")
                add("")
    elif "positioning" in js[0]:
        add("**Thông điệp (nguyên văn do giám khảo tóm tắt, chưa gom nhóm; chạy `geo.py messages` để gom):**\n")
        for p, n in Counter(j["positioning"] for j in js if j["positioning"]).most_common(top * 2):
            add(f"- {p} ×{n}")
    if js and "products" in js[0]:
        prods = product_counts(js)
        if prods:
            add("**Sản phẩm, app, gói được nêu tên:** " + ", ".join(f"{p} ×{n}" for p, n in prods.most_common(12)) + "\n")
    add("**Trích dẫn nguyên văn tiêu biểu:**\n")
    for j in sorted(js, key=lambda j: (j["recommendation"] != "khuyen_chon", -abs(int(j["sentiment"]))))[:top]:
        add(f"- {j['prompt_id']}-r{j['run']} ({RECO_LABEL[j['recommendation']]}, {int(j['sentiment']):+d}): \"{j['evidence']}\"")
    return L


def cmd_entity(args):
    month, source = args.month, args.source
    t = load_month(month, source)
    if t is None:
        print(f"Không có dữ liệu tháng {month} (nguồn {source}).")
        return 1
    brand = load_brand()
    entities = load_entities(brand)
    clf = Classifier(entities, load_source_types(), load_page_types())
    questions = {pid: p["question"] for pid, p in load_prompts(brand).items()}
    branded = branded_prompts()
    REPORTS.mkdir(parents=True, exist_ok=True)
    for raw in args.name:
        ent = find_entity(raw, entities)
        if not ent:
            print(f"Không tìm thấy '{raw}' trong config/entities.csv.")
            continue
        L = [f"# Hồ sơ {ent['entity']} trong câu trả lời AI – tháng {month} – {SOURCE_LABEL[source]}\n",
             f"Website: {', '.join(ent['domains']) or '(chưa khai báo domain trong entities.csv)'}. "
             "Đơn vị đếm là lượt (một lần hỏi), trừ khi ghi khác.\n"]
        L += entity_profile(t, ent, clf, questions, branded, args.top)
        out = REPORTS / f"entity_{slug(ent['entity'])}_{month}_{source}.md"
        out.write_text("\n".join(L) + "\n", encoding="utf-8")
        print(f"Đã ghi {out}")
    return 0


def subset(t: dict, pids: set[str]) -> dict:
    # tables not keyed by run (e.g. messages, aggregated per firm) are kept whole
    return {k: [r for r in rows if r["prompt_id"] in pids] if rows and "prompt_id" in rows[0] else rows
            for k, rows in t.items()}


def jaccard(a: set, b: set):
    return len(a & b) / len(a | b) if a | b else None


def cmd_calibrate(args):
    """Compare the codex proxy with real chatgpt.com answers on the prompts asked in both."""
    month = args.month
    cx, gp = load_month(month, "codex"), load_month(month, "chatgpt")
    if cx is None or gp is None:
        print(f"Cần dữ liệu cả hai nguồn cho tháng {month}: codex={'có' if cx else 'thiếu'}, "
              f"chatgpt={'có' if gp else 'thiếu'}.")
        return 1
    pids = {r["prompt_id"] for r in gp["runs"]} & {r["prompt_id"] for r in cx["runs"]}
    if not pids:
        print("Không có câu hỏi nào được đo ở cả hai nguồn.")
        return 1
    cx, gp = subset(cx, pids), subset(gp, pids)
    L = []
    add = L.append
    add(f"# Đối chiếu Codex với ChatGPT web – tháng {month}\n")
    add(f"So trên {len(pids)} câu hỏi được đo ở cả hai nguồn: ChatGPT web {len(gp['runs'])} lượt, "
        f"Codex {len(cx['runs'])} lượt.\n")

    add("## 1. Chỉ số chính trên cùng bộ câu hỏi\n")
    add("| Chỉ số | ChatGPT web | Codex | Codex lệch |\n|---|---|---|---|")
    mg, mc = core_metrics(gp), core_metrics(cx)
    for k, label in [("mention_rate", "Mention rate"), ("citation_rate", "Citation rate"),
                     ("sov", "Share of voice"), ("search_rate", "Tỷ lệ có tìm web")]:
        add(f"| {label} | {fmt(mg[k])} | {fmt(mc[k])} | {delta(mc[k], mg[k])} |")

    def per_prompt(t, key):
        out = defaultdict(set)
        for r in t[key]:
            if key == "mentions":
                out[r["prompt_id"]].add(r["entity"])
            else:
                out[r["prompt_id"]].add(r["domain"])
        return out

    ent_g, ent_c = per_prompt(gp, "mentions"), per_prompt(cx, "mentions")
    dom_g, dom_c = per_prompt(gp, "citations"), per_prompt(cx, "citations")

    def brand_rate(t, pid):
        runs = [r for r in t["runs"] if r["prompt_id"] == pid]
        return f"{sum(r['brand_mentioned'] == '1' for r in runs)}/{len(runs)}"

    add("\n## 2. Từng câu hỏi\n")
    add("Độ trùng = số phần tử chung / tổng số phần tử khác nhau của hai nguồn (1 = giống hệt, 0 = không trùng).\n")
    add("| Câu | Nhóm | Nhắc thương hiệu (web) | Nhắc thương hiệu (Codex) | Trùng CTCK được nhắc | Trùng domain trích dẫn |")
    add("|---|---|---|---|---|---|")
    groups = {r["prompt_id"]: r["group"] for r in gp["runs"]}
    agree, ej, dj = 0, [], []
    for pid in sorted(pids):
        e, d = jaccard(ent_g[pid], ent_c[pid]), jaccard(dom_g[pid], dom_c[pid])
        ej += [e] if e is not None else []
        dj += [d] if d is not None else []
        bg = any(r["brand_mentioned"] == "1" for r in gp["runs"] if r["prompt_id"] == pid)
        bc = any(r["brand_mentioned"] == "1" for r in cx["runs"] if r["prompt_id"] == pid)
        agree += bg == bc
        add(f"| {pid} | {groups[pid]} | {brand_rate(gp, pid)} | {brand_rate(cx, pid)} | {fmt(e)} | {fmt(d)} |")

    add("\n## 3. CTCK được nhắc: % lượt ở mỗi nguồn\n")
    add("| CTCK | ChatGPT web | Codex |\n|---|---|---|")
    share_g = Counter(m["entity"] for m in {(m["prompt_id"], m["run"], m["entity"]): m for m in gp["mentions"]}.values())
    share_c = Counter(m["entity"] for m in {(m["prompt_id"], m["run"], m["entity"]): m for m in cx["mentions"]}.values())
    for ent in sorted(set(share_g) | set(share_c), key=lambda e: -(share_g[e] + share_c[e]))[:15]:
        add(f"| {ent} | {pct(share_g[ent], len(gp['runs']))} | {pct(share_c[ent], len(cx['runs']))} |")

    avg = lambda xs: sum(xs) / len(xs) if xs else None  # noqa: E731
    add("\n## 4. Kết luận nhanh\n")
    add(f"- Hai nguồn cùng kết luận \"có/không nhắc {load_brand()['BRAND']}\" ở {agree}/{len(pids)} câu hỏi.")
    add(f"- Độ trùng trung bình của danh sách CTCK được nhắc: {fmt(avg(ej))}. Độ trùng domain trích dẫn: {fmt(avg(dj))}.")
    add("- Mẫu đối chiếu nhỏ (khoảng 20 lượt), nên chỉ dùng để thấy xu hướng lệch. Cần theo dõi qua nhiều tháng; "
        "đừng hiệu chỉnh số liệu Codex bằng một hệ số cố định.")

    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"calibration_{month}.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Đã ghi {out}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="GEO tracker: ChatGPT mentions/citations for a securities brand")
    ap.add_argument("--profile", default=os.environ.get("GEO_PROFILE", ""),
                    help="use profiles/<name>/ (own config overrides + separate data/exports/reports)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("codex-run", help="ask every planned run through isolated `codex exec`, then parse")
    s.add_argument("--month", required=True, help="YYYY-MM")
    s.add_argument("--only", help="comma-separated prompt ids, e.g. Q009,Q010")
    s.add_argument("--limit", type=int, help="max runs this time (resumable)")
    s.add_argument("--workers", type=int, help="parallel runs (default from config/codex.json)")
    s.add_argument("--model", help="override config/codex.json model")
    s.add_argument("--force", action="store_true", help="re-ask runs that already succeeded")
    s = sub.add_parser("checklist", help="list of chats to ask by hand on chatgpt.com (calibration sample)")
    s.add_argument("--month", required=True, help="YYYY-MM")
    s.add_argument("--sample", type=int, default=20, help="number of runs; 0 = full plan")
    s = sub.add_parser("inspect", help="show which metadata fields a ChatGPT export contains")
    s.add_argument("export")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--depth", type=int, default=3)
    s = sub.add_parser("parse", help="parse a ChatGPT conversations.json or a codex run folder into CSV tables")
    s.add_argument("export")
    s.add_argument("--month", help="force month YYYY-MM (default: chat create_time)")
    s.add_argument("--source", choices=SOURCES, help="default: codex for a folder, chatgpt for a file")
    s = sub.add_parser("report", help="write the monthly markdown report")
    s.add_argument("--month")
    s.add_argument("--source", choices=SOURCES, default="codex")
    s.add_argument("--top", type=int, default=5)
    s = sub.add_parser("calibrate", help="compare codex with chatgpt.com on the same prompts")
    s.add_argument("--month", required=True)
    s = sub.add_parser("insights", help="evidence tables: funnel per firm, fan-out, pages read vs cited, risk")
    s.add_argument("--month", required=True)
    s.add_argument("--source", choices=SOURCES, default="codex")
    s.add_argument("--top", type=int, default=5)
    s = sub.add_parser("judge", help="LLM judge via isolated codex (no web): sentiment, position, recommendation")
    s.add_argument("--month", required=True)
    s.add_argument("--source", choices=SOURCES, default="codex")
    s.add_argument("--only", help="comma-separated prompt ids")
    s.add_argument("--limit", type=int, help="max new runs to judge this time (resumable)")
    s.add_argument("--workers", type=int)
    s.add_argument("--model", help="override judge model")
    s.add_argument("--force", action="store_true", help="re-judge runs that already have a verdict")
    s = sub.add_parser("judge-check", help="re-judge a random sample and measure judge agreement")
    s.add_argument("--month", required=True)
    s.add_argument("--source", choices=SOURCES, default="codex")
    s.add_argument("--sample", type=int, default=20)
    s.add_argument("--workers", type=int)
    s.add_argument("--model")
    s = sub.add_parser("messages", help="group each firm's positioning / best-for / drawback into themes (codex)")
    s.add_argument("--month", required=True)
    s.add_argument("--source", choices=SOURCES, default="codex")
    s.add_argument("--top", type=int, default=12, help="number of firms (brand always included)")
    s.add_argument("--workers", type=int)
    s.add_argument("--model")
    s.add_argument("--force", action="store_true")
    s = sub.add_parser("entity", help="drill-down profile of one or more firms")
    s.add_argument("name", nargs="+", help='firm name or alias, e.g. "Phú Hưng" DNSE')
    s.add_argument("--month", required=True)
    s.add_argument("--source", choices=SOURCES, default="codex")
    s.add_argument("--top", type=int, default=5)
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.profile:
        if not (PROFILES / args.profile / "config").is_dir():
            print(f"Không có profile '{args.profile}' (cần thư mục profiles/{args.profile}/config/).")
            return 1
        set_profile(args.profile)
        print(f"Profile: {args.profile} -> {DATA.parent}")
    return {"codex-run": cmd_codex_run, "checklist": cmd_checklist, "inspect": cmd_inspect, "parse": cmd_parse,
            "report": cmd_report, "calibrate": cmd_calibrate, "insights": cmd_insights,
            "judge": cmd_judge, "judge-check": cmd_judge_check, "messages": cmd_messages,
            "entity": cmd_entity}[args.cmd](args) or 0


if __name__ == "__main__":
    sys.exit(main())
