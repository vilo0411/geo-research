# Báo cáo GEO – Chứng khoán DSC – tháng 2026-11 – Codex CLI (tự động)

Nguồn: Codex CLI (`codex exec`), model gpt-6.1-sol. Mỗi lượt là một phiên tạm, không memory, không context dự án, tìm web live. **Đây là số đo gần đúng cho ChatGPT web, không giống hệt**: xem độ lệch ở `reports/calibration_2026-11.md`. So sánh với: không có tháng trước.

## 1. Chỉ số chính

| Chỉ số | Tháng này | Tháng trước | Thay đổi |
|---|---|---|---|
| Mention rate (lượt có nhắc tên thương hiệu) | 31% | – | – |
| Citation rate (lượt có link về website chính chủ) | 27% | – | – |
| Owned citation share (link chính chủ / tổng link, trong các lượt có nhắc tên) | 68% | – | – |
| Share of voice (lượt nhắc thương hiệu / tổng lượt nhắc mọi CTCK) | 16% | – | – |
| Tỷ lệ lượt ChatGPT có tìm web | 100% | – | – |

Tổng số lượt đo: 214

### Câu hỏi không nêu tên thương hiệu và câu hỏi có nêu tên

Câu hỏi đã chứa tên thương hiệu thì gần như luôn được nhắc tên. **Chỉ số phản ánh mức độ ChatGPT tự giới thiệu thương hiệu là ở dòng "không nêu tên".**

| Loại câu hỏi | Lượt | Mention | Δ | Citation | Δ | SoV |
|---|---|---|---|---|---|---|
| Không nêu tên thương hiệu | 148 | 1% | – | 1% | – | 0% |
| Có nêu tên thương hiệu | 66 | 100% | – | 86% | – | 93% |

## 2. Theo nhóm câu hỏi

| Nhóm | Lượt | Mention | Δ | Citation | Δ | SoV |
|---|---|---|---|---|---|---|
| 1_kien_thuc | 24 | 0% | – | 0% | – | 0% |
| 2_chon_ctck | 60 | 8% | – | 8% | – | 2% |
| 3_phi_margin | 24 | 38% | – | 38% | – | 14% |
| 4_mo_tai_khoan | 24 | 17% | – | 17% | – | 11% |
| 5_san_pham | 24 | 0% | – | 0% | – | 0% |
| 6_xac_minh | 34 | 100% | – | 74% | – | 100% |
| 7_van_hanh | 24 | 62% | – | 62% | – | 65% |

## 3. Share of voice theo CTCK

| CTCK | Lượt được nhắc | % lượt | Lần đứng đầu câu trả lời | Link trích dẫn về website |
|---|---|---|---|---|
| TCBS | 77 | 36% | 49 | 79 |
| SSI | 74 | 35% | 35 | 74 |
| Chứng khoán DSC | 67 | 31% | 67 | 106 |
| VNDIRECT | 65 | 30% | 12 | 68 |
| HSC | 20 | 9% | 5 | 17 |
| VPS | 19 | 9% | 4 | 9 |
| DNSE | 18 | 8% | 8 | 18 |
| Vietcap | 16 | 7% | 3 | 11 |
| MBS | 13 | 6% | 4 | 8 |
| Shinhan | 9 | 4% | 0 | 9 |
| VPBankS | 9 | 4% | 0 | 3 |
| KIS | 8 | 4% | 2 | 4 |
| Pinetree | 7 | 3% | 0 | 6 |
| Phú Hưng | 5 | 2% | 2 | 6 |
| Mirae Asset | 4 | 2% | 0 | 0 |

## 4. Domain được trích dẫn nhiều nhất

- **(tất cả)**: dsc.com.vn [chinh_chu] ×100, ssi.com.vn [doi_thu_ctck] ×74, help.tcbs.com.vn [doi_thu_ctck] ×50, support.vndirect.com.vn [doi_thu_ctck] ×41, tcbs.com.vn [doi_thu_ctck] ×29
- **1_kien_thuc**: ssi.com.vn [doi_thu_ctck] ×7, investor.gov [co_quan_nuoc_ngoai] ×6, support.vndirect.com.vn [doi_thu_ctck] ×5, vsdc.vn [co_quan_nha_nuoc] ×4, xaydungchinhsach.chinhphu.vn [co_quan_nha_nuoc] ×4
- **2_chon_ctck**: help.tcbs.com.vn [doi_thu_ctck] ×38, ssi.com.vn [doi_thu_ctck] ×37, support.vndirect.com.vn [doi_thu_ctck] ×20, vndirect.com.vn [doi_thu_ctck] ×12, shinhansec.com.vn [doi_thu_ctck] ×8
- **3_phi_margin**: dsc.com.vn [chinh_chu] ×11, ssi.com.vn [doi_thu_ctck] ×8, hsc.com.vn [doi_thu_ctck] ×7, tcbs.com.vn [doi_thu_ctck] ×6, mbs.com.vn [doi_thu_ctck] ×3
- **4_mo_tai_khoan**: dsc.com.vn [chinh_chu] ×10, ssi.com.vn [doi_thu_ctck] ×7, support.vndirect.com.vn [doi_thu_ctck] ×5, vndirect.com.vn [doi_thu_ctck] ×5, help.tcbs.com.vn [doi_thu_ctck] ×4
- **5_san_pham**: tcbs.com.vn [doi_thu_ctck] ×13, ssi.com.vn [doi_thu_ctck] ×8, support.vndirect.com.vn [doi_thu_ctck] ×8, vndirect.com.vn [doi_thu_ctck] ×7, dautu.dragoncapital.com.vn [quy_dau_tu] ×3
- **6_xac_minh**: dsc.com.vn [chinh_chu] ×49, vsdc.vn [co_quan_nha_nuoc] ×14, ssc.gov.vn [co_quan_nha_nuoc] ×5, apps.apple.com [app_store] ×4, fireant.vn [du_lieu_tai_chinh] ×3
- **7_van_hanh**: dsc.com.vn [chinh_chu] ×25, ssi.com.vn [doi_thu_ctck] ×7, ssc.gov.vn [co_quan_nha_nuoc] ×3, mof.gov.vn [co_quan_nha_nuoc] ×3, trading.dsc.com.vn [chinh_chu] ×3

## 5. Loại nguồn được trích dẫn theo nhóm câu hỏi

| Nhóm | app_store | bao_chi | blog_kien_thuc | chinh_chu | co_quan_nha_nuoc | co_quan_nuoc_ngoai | doi_thu_ctck | du_lieu_tai_chinh | hiep_hoi | khac | ngan_hang_fintech | phap_ly | quy_dau_tu | toplist | xep_hang |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1_kien_thuc | 0% | 4% | 0% | 0% | 27% | 13% | 49% | 0% | 0% | 4% | 0% | 0% | 2% | 0% | 0% |
| 2_chon_ctck | 0% | 4% | 1% | 3% | 0% | 0% | 89% | 1% | 0% | 1% | 0% | 0% | 0% | 2% | 1% |
| 3_phi_margin | 0% | 3% | 2% | 18% | 3% | 0% | 69% | 0% | 0% | 2% | 0% | 0% | 0% | 3% | 0% |
| 4_mo_tai_khoan | 0% | 0% | 0% | 19% | 15% | 0% | 60% | 0% | 4% | 0% | 2% | 0% | 0% | 0% | 0% |
| 5_san_pham | 0% | 1% | 0% | 0% | 4% | 0% | 81% | 0% | 0% | 0% | 0% | 0% | 13% | 0% | 0% |
| 6_xac_minh | 7% | 9% | 1% | 55% | 22% | 0% | 2% | 3% | 0% | 1% | 0% | 0% | 0% | 0% | 0% |
| 7_van_hanh | 0% | 0% | 0% | 54% | 15% | 0% | 26% | 0% | 0% | 4% | 0% | 2% | 0% | 0% | 0% |

## 6. Loại trang trên website CTCK: được đọc so với được trích dẫn

| Loại trang | Xuất hiện | Được trích dẫn | Tỷ lệ |
|---|---|---|---|
| khac | 1111 | 134 | 12% |
| bieu_phi | 442 | 117 | 26% |
| blog | 324 | 48 | 15% |
| mo_tai_khoan | 166 | 30 | 18% |
| margin | 164 | 39 | 24% |
| san_pham | 157 | 28 | 18% |
| trang_chu | 80 | 21 | 26% |
| lien_he | 44 | 16 | 36% |
| gioi_thieu | 35 | 4 | 11% |

## 7. Trang của thương hiệu được trích dẫn

- https://dsc.com.vn/bieu-phi ×15
- https://dsc.com.vn/bieu-phi/bieu-phi-giao-dich-chung-khoan-niem-yet ×12
- https://dsc.com.vn/ ×12
- https://dsc.com.vn/dich-vu/chinh-sach-dich-vu-giao-dich-ky-quy ×11
- https://dsc.com.vn/huong-dan ×7
- https://dsc.com.vn/dich-vu/mo-tai-khoan ×5
- https://dsc.com.vn/huong-dan/mo-tai-khoan-chung-khoan ×4
- https://dsc.com.vn/mo-tai-khoan ×3
- https://dsc.com.vn/tin-tuc/dsc-dai-hoi-2026 ×3
- https://dsc.com.vn/huong-dan/huong-dan-tai-app-dsc-trading-ios-va-android ×3

## 8. Lệnh tìm (query fan-out) ChatGPT dùng nhiều nhất

- `https://dsc.com.vn/bieu-phi` ×7
- `site.hsx.vn lô lẻ 1 99 cổ phiếu lô chẵn 100` ×5
- `https://539770798-files.gitbook.io/~/files/v0/b/gitbook-x-prod.appspot.com/o/spaces%2f-mj0-9tzhtqir6mnymqv%2fuploads%2flcd1rw5s2a2vblt7c9gb%2fbieu%20phi%20dv_2026.03.png?alt=media&token=dcfba3a8-e854-4167-a6d7-d659ac3541c7` ×5
- `site.tcbs.com.vn lãi suất margin 2026` ×5
- `site.vps.com.vn biểu phí giao dịch chứng khoán cơ sở 2026` ×5
- `site.vndirect.com.vn biểu phí giao dịch chứng khoán cơ sở` ×4
- `site.tcbs.com.vn phí giao dịch cổ phiếu 0.03%` ×4
- `site.vps.com.vn biểu phí giao dịch chứng khoán cơ sở` ×4
- `https://www.ssi.com.vn/khach-hang-ca-nhan/bieu-phi/bieu-gia-dich-vu-giao-dich-chu-dong` ×4
- `site.dnse.com.vn "0,027%" "0,045%"` ×4

## 9. Kiểm tra độ chính xác

Cần duyệt: 58 lượt | đã duyệt: 0 | sai thông tin: 0 (file `review/accuracy_2026-11_codex.csv`).


## 10. Độ đầy đủ dữ liệu

Đã đo 214/214 lượt theo kế hoạch. Câu trả lời dao động giữa các lượt, nên chênh dưới 10 điểm % giữa hai tháng chưa đủ để kết luận.


## 11. Sentiment, vị trí và khuyến nghị của thương hiệu

Sentiment, mức khuyến nghị, vị trí và thuộc tính do LLM (Codex, không tìm web) chấm từ nguyên văn câu trả lời, theo hướng dẫn `config/judge_instructions.md`. Đây là nhãn tự động, cần đọc kèm trích dẫn. Chấm lại độc lập 20 lượt: sentiment cùng chiều 96%, trùng hẳn 85%; mức khuyến nghị trùng 92%; top pick trùng 100%.

| Chỉ số | Không nêu tên | Δ | Có nêu tên | Δ |
|---|---|---|---|---|
| Sentiment TB (−2…+2) | +0.00 | – | +0.41 | – |
| Net sentiment | 0% | – | 39% | – |
| Được đề xuất / lượt được nhắc | 0% | – | 38% | – |
| Bị cảnh báo / lượt được nhắc | 0% | – | 0% | – |
| Số lượt là top pick | 0 | – | 4 | – |
| Vị trí TB khi được nhắc | 1.0 | – | 1.0 | – |
| SoV theo vị trí | 0% | – | 96% | – |

## 12. Bảng so sánh với đối thủ (câu hỏi không nêu tên)

**Chỉ là nhãn link** = số lượt tên CTCK chỉ xuất hiện trong chữ của link nguồn (ví dụ "Biểu phí PHS"), không được giới thiệu trong nội dung. **Vị trí** = thứ tự trong danh sách/bảng CTCK của câu trả lời (không có danh sách thì theo thứ tự nhắc tên). **SoV theo vị trí** = tổng 1/vị trí của CTCK ÷ tổng của mọi CTCK, nên đứng đầu nặng gấp đôi đứng thứ hai. **Top pick** = số lượt câu trả lời chốt CTCK đó là lựa chọn tốt nhất. **Được đề xuất** và **bị cảnh báo** tính trên số lượt được nhắc. **Sentiment** từ −2 đến +2; **net** = % lượt tích cực − % lượt tiêu cực. **Có link web riêng** = % lượt được nhắc có link về website CTCK đó.

| CTCK | Lượt nhắc | Chỉ là nhãn link | % lượt | Vị trí TB | Đứng đầu | Top 3 | SoV theo vị trí | Top pick | Được đề xuất | Bị cảnh báo | Sentiment TB | Net sentiment | Có link web riêng |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TCBS | 77 | 4 | 52% | 1.6 | 66% | 96% | 29% | 19 | 79% | 0% | +1.1 | 77% | 92% |
| SSI | 69 | 17 | 47% | 1.7 | 45% | 99% | 23% | 3 | 59% | 0% | +0.7 | 58% | 87% |
| VNDIRECT | 65 | 16 | 44% | 2.9 | 18% | 83% | 14% | 0 | 62% | 0% | +0.6 | 60% | 88% |
| HSC | 20 | 4 | 14% | 3.2 | 25% | 75% | 5% | 0 | 55% | 0% | +0.6 | 55% | 80% |
| VPS | 19 | 1 | 13% | 2.7 | 37% | 89% | 5% | 0 | 63% | 0% | +0.6 | 58% | 47% |
| DNSE | 18 | 0 | 12% | 1.8 | 50% | 94% | 6% | 4 | 94% | 0% | +1.2 | 94% | 72% |
| Vietcap | 16 | 5 | 11% | 3.6 | 19% | 56% | 3% | 0 | 44% | 0% | +0.4 | 44% | 62% |
| MBS | 13 | 1 | 9% | 4.6 | 31% | 46% | 3% | 0 | 46% | 0% | +0.4 | 38% | 62% |
| Shinhan | 9 | 0 | 6% | 2.9 | 0% | 78% | 2% | 0 | 89% | 0% | +0.9 | 89% | 100% |
| VPBankS | 9 | 1 | 6% | 7.3 | 0% | 22% | 1% | 0 | 67% | 0% | +0.7 | 67% | 33% |
| **Chứng khoán DSC** | 1 | 0 | 1% | 1.0 | 100% | 100% | 0% | 0 | 0% | 0% | +0.0 | 0% | 100% |

Phân tích chi tiết (thuộc tính, trích dẫn tiêu cực, nguồn đứng sau nhận định): `reports/geo_insights_2026-11_codex.md`, mục I8–I11.

