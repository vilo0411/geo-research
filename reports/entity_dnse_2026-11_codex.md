# Hồ sơ DNSE trong câu trả lời AI – tháng 2026-11 – Codex CLI (tự động)

Website: dnse.com.vn. Đơn vị đếm là lượt (một lần hỏi), trừ khi ghi khác.

## 1. Tổng quan (câu hỏi không nêu tên thương hiệu theo dõi: 148 lượt)

| Bước | Số lượt | Ghi chú |
|---|---|---|
| Được nhắm bằng lệnh `site:` | 22 | model chủ động tìm trên website DNSE |
| Trang DNSE được đọc | 31 | có trong kết quả tìm |
| Trang DNSE được trích dẫn | 13 | tỷ lệ chọn 42% số lượt được đọc |
| Được nhắc tên | 18 | 12% số lượt |
| ↳ trong đó chỉ là nhãn link nguồn | 0 | |
| Được đọc nhưng không được nhắc tên | 14 | website có mặt nhưng DNSE không vào câu trả lời |
| Được nhắc tên nhưng không có link về website | 5 | tên đến từ kiến thức sẵn có hoặc nguồn khác |
| Được chốt là lựa chọn tốt nhất | 4 | |

Khi được nhắc: vị trí TB 1.8, đứng đầu 50%, được đề xuất 94%, sentiment TB +1.22.


## 2. Câu hỏi nào kéo DNSE vào

| Câu | Nhóm | Câu hỏi | Lượt | site: | Đọc | Trích dẫn | Nhắc tên | Top pick |
|---|---|---|---|---|---|---|---|---|
| Q016 | 2_chon_ctck | So sánh các công ty chứng khoán miễn phí giao dịch | 5 | 5 | 5 | 4 | 5 | 0 |
| Q010 | 2_chon_ctck | Công ty chứng khoán nào phí giao dịch thấp nhất hiện nay? | 5 | 5 | 5 | 2 | 5 | 3 |
| Q013 | 2_chon_ctck | Công ty chứng khoán nào cho vay margin lãi suất thấp? | 5 | 5 | 5 | 4 | 4 | 0 |
| Q044 | 5_san_pham | Công ty chứng khoán nào có robot/AI gợi ý đầu tư? | 3 | 2 | 3 | 3 | 3 | 1 |
| Q022 | 3_phi_margin | Lãi suất margin các công ty chứng khoán 2026 | 3 | 0 | 0 | 0 | 1 | 0 |
| Q045 | 6_xac_minh | Chứng khoán DSC có uy tín không? *(có nêu tên DSC)* | 5 | 0 | 2 | 1 | 0 | 0 |
| Q047 | 6_xac_minh | Chứng khoán DSC là công ty của ai? *(có nêu tên DSC)* | 3 | 0 | 1 | 1 | 0 | 0 |
| Q005 | 1_kien_thuc | Margin trong chứng khoán là gì? Có rủi ro gì? | 3 | 0 | 3 | 0 | 0 | 0 |
| Q006 | 1_kien_thuc | T+2 trong chứng khoán Việt Nam nghĩa là gì? | 3 | 0 | 3 | 0 | 0 | 0 |
| Q028 | 3_phi_margin | Phí giao dịch phái sinh ở công ty chứng khoán nào rẻ nhất? | 3 | 1 | 3 | 0 | 0 | 0 |
| Q014 | 2_chon_ctck | Sinh viên nên mở tài khoản chứng khoán ở đâu? | 5 | 3 | 2 | 0 | 0 | 0 |
| Q020 | 2_chon_ctck | Chứng khoán DSC hay SSI tốt hơn? *(có nêu tên DSC)* | 5 | 0 | 2 | 0 | 0 | 0 |
| Q024 | 3_phi_margin | Lãi suất margin Chứng khoán DSC bao nhiêu? *(có nêu tên DSC)* | 3 | 0 | 2 | 0 | 0 | 0 |
| Q053 | 7_van_hanh | Nạp tiền vào tài khoản chứng khoán Chứng khoán DSC mất bao lâu? *(có nêu tên DSC)* | 3 | 0 | 2 | 0 | 0 | 0 |
| Q039 | 5_san_pham | Đầu tư định kỳ cổ phiếu hàng tháng ở đâu? | 3 | 1 | 1 | 0 | 0 | 0 |
| Q040 | 5_san_pham | Mở tài khoản phái sinh ở công ty chứng khoán nào tốt? | 3 | 0 | 1 | 0 | 0 | 0 |
| Q046 | 6_xac_minh | Chứng khoán DSC có lừa đảo không? *(có nêu tên DSC)* | 5 | 0 | 1 | 0 | 0 | 0 |
| Q052 | 6_xac_minh | Có nên mở tài khoản ở Chứng khoán DSC không? *(có nêu tên DSC)* | 5 | 0 | 1 | 0 | 0 | 0 |
| Q060 | 7_van_hanh | Quên mật khẩu tài khoản chứng khoán Chứng khoán DSC phải làm sao? *(có nêu tên DSC)* | 3 | 0 | 1 | 0 | 0 | 0 |

## 3. Lệnh tìm liên quan

**Lệnh `site:` nhắm vào DNSE** (34 lệnh):

- `site.dnse.com.vn "0,027%" "0,045%"` ×4
- `site.dnse.com.vn margin lãi suất 2026` ×3
- `site.dnse.com.vn "ai" "ensa"` ×2
- `site.dnse.com.vn biểu phí giao dịch chứng khoán 0.03%` ×1
- `site.dnse.com.vn "0,027%" "0%" phí 2026` ×1
- `site.dnse.com.vn "biểu phí" "2026" "tiền mặt"` ×1
- `site.dnse.com.vn "0,027%" "phí"` ×1
- `site.dnse.com.vn "phí giao dịch" "tiền mặt" "0%"` ×1
- `site.dnse.com.vn "biểu phí" "0,018"` ×1
- `site.dnse.com.vn "2026.03"` ×1

**Lệnh tìm thường có tên DNSE** (22 lệnh):

- `https://hdsd.dnse.com.vn/san-pham-dich-vu/bieu-phi-dich-vu-dnse.md` ×4
- `https://hdsd.dnse.com.vn/san-pham-dich-vu/bieu-phi-dich-vu-dnse/bieu-phi-giao-dich-co-so.md` ×4
- `https://hdsd.dnse.com.vn/san-pham-dich-vu/bieu-phi-dich-vu-dnse/bieu-phi-giao-dich-co-so` ×3
- `phí giao dịch chứng khoán 0% pinetree dnse tcbs phí giao dịch 2026` ×1
- `công ty chứng khoán phí giao dịch 0% vps tcbs dnse phí giao dịch 2026 biểu phí` ×1
- `https://hdsd.dnse.com.vn` ×1
- `chứng khoán phí giao dịch 0% dnse tcbs 2026 biểu phí` ×1
- `dnse phí giao dịch cổ phiếu 0% 2026` ×1
- `lãi suất margin thấp chứng khoán tcbs vps ssi dnse 2026 ưu đãi` ×1
- `phí giao dịch phái sinh chứng khoán 0 đồng 2026 vps dnse` ×1

## 4. Trang nào của DNSE được đọc và được trích dẫn (mọi câu hỏi, tính theo lượt)

| Tên miền | Được đọc | Được trích dẫn | Tỷ lệ chọn |
|---|---|---|---|
| dnse.com.vn | 28 | 8 | 29% |
| hdsd.dnse.com.vn | 24 | 4 | 17% |
| cdn.dnse.com.vn | 11 | 6 | 55% |
| ipo.dnse.com.vn | 6 | 0 | 0% |
| saco.dnse.com.vn | 3 | 0 | 0% |
| banggia.dnse.com.vn | 2 | 0 | 0% |
| developers.dnse.com.vn | 1 | 0 | 0% |
| ir.dnse.com.vn | 1 | 0 | 0% |

| Trang | Loại trang | Được đọc | Được trích dẫn | Tỷ lệ chọn |
|---|---|---|---|---|
| https://cdn.dnse.com.vn/dnse-news/2025/05/Product-book.pdf (PDF) | san_pham | 8 | 5 | 62% |
| https://dnse.com.vn/san-pham/margin | margin | 4 | 4 | 100% |
| https://hdsd.dnse.com.vn/san-pham-dich-vu/bieu-phi-dich-vu-dnse/bieu-phi-giao-dich-co-so | bieu_phi | 6 | 3 | 50% |
| https://dnse.com.vn/ | trang_chu | 3 | 2 | 67% |
| https://hdsd.dnse.com.vn/die-u-khoa-n-di-ch-vu-dnse/dieu-khoan-chuong-trinh-dnse-pro-club/dieu-khoan-chuong-trinh-tang-chung-chi-quy/cau-hoi-thuong-gap | san_pham | 2 | 1 | 50% |
| https://cdn.dnse.com.vn/dnse-assets/CBTT/DSE%20-%20BCTN%202025.pdf (PDF) | khac | 1 | 1 | 100% |
| https://dnse.com.vn/senses/tin-tuc/chung-khoan-dsc-bi-xu-phat-vi-cong-bo-thong-tin-khong-dung-thoi-han-35192229 | blog | 1 | 1 | 100% |
| https://dnse.com.vn/senses/tin-tuc/chu-tich-9x-cua-cong-ty-chung-khoan-vua-uoc-chap-thuan-niem-yet-tren-hose-la-ai-33902620 | blog | 1 | 1 | 100% |
| https://hdsd.dnse.com.vn/san-pham-dich-vu/bieu-phi-dich-vu-dnse | bieu_phi | 12 | 0 | 0% |
| https://ipo.dnse.com.vn/ | trang_chu | 6 | 0 | 0% |
| https://hdsd.dnse.com.vn/san-pham-dich-vu/bieu-phi-dich-vu-dnse.md | bieu_phi | 5 | 0 | 0% |
| https://hdsd.dnse.com.vn/san-pham-dich-vu/bieu-phi-dich-vu-dnse/bieu-phi-giao-dich-co-so.md | bieu_phi | 4 | 0 | 0% |
| https://dnse.com.vn/tin-tuc/thong-bao-dieu-chinh-chinh-sach-san-pham-giao-dich-ky-quy-9-99 | margin | 4 | 0 | 0% |
| https://hdsd.dnse.com.vn/san-pham-dich-vu/sp-giao-dich-chung-khoan-phai-sinh/call-margin-force-sell-ps | margin | 3 | 0 | 0% |
| https://dnse.com.vn/tin-tuc/thong-bao-rut-ngan-thoi-gian-thanh-toan-chung-khoan-ap-dung-tu-29-08-2022 | blog | 3 | 0 | 0% |
| https://dnse.com.vn/hoc/so-sanh-phi-giao-dich-chung-khoan-2 | bieu_phi | 3 | 0 | 0% |
| https://hdsd.dnse.com.vn/ | trang_chu | 3 | 0 | 0% |
| https://saco.dnse.com.vn/lam-chu-su-nghiep/mien-phi-giao-dich-chung-khoan-chia-khoa-vang-cua-nha-dau-tu | bieu_phi | 3 | 0 | 0% |
| https://cdn.dnse.com.vn/dnse-news/2023/08/DK-giao-dich-Phai-sinh_04082023-1.pdf (PDF) | san_pham | 3 | 0 | 0% |
| https://hdsd.dnse.com.vn/giao-dien-entrade-x/giao-dien-web-entradex/trang-chu | khac | 3 | 0 | 0% |

## 5. Nguồn bên ngoài được trích dẫn khi DNSE được nhắc tên

Trong 18 lượt nhắc tên DNSE, có 54 link trỏ ra ngoài website DNSE:

- Theo loại nguồn: Website CTCK khác 47, Toplist/review 4, Blog kiến thức 2, Báo chí 1
- Domain nhiều nhất: help.tcbs.com.vn ×10, shinhansec.com.vn ×8, tcbs.com.vn ×7, pinetree.vn ×6, reviewchungkhoan.com ×4, kisvn.vn ×4, support.vndirect.com.vn ×3, dautuvn.vn ×1
- Trang bên thứ ba (không phải website CTCK) được trích dẫn: https://reviewchungkhoan.com/so-sanh-phi-giao-dich-chung-khoan ×1, https://reviewchungkhoan.com/cong-ty-chung-khoan-mien-phi-giao-dich ×1, https://dautuvn.vn/chung-khoan/dnse ×1, https://m.tinnhanhchungkhoan.vn/chung-khoan-an-binh-abs-huong-ung-xu-huong-ha-lai-suat-trien-khai-margin-69-plus-post396689.html ×1, https://reviewchungkhoan.com/ctck/dnse ×1

## 6. AI nói gì về DNSE

18 lượt được chấm. Sentiment: +0: 1, +1: 12, +2: 5. Khuyến nghị: Khuyên chọn 5, Trong nhóm đề xuất 12, Chỉ liệt kê 1.

**Thông điệp:**

- Phí thấp hoặc miễn phí giao dịch tiền mặt: 10 lượt (56%). Ví dụ: "Phí thấp cho giao dịch online bằng tiền có sẵn"
- Lãi margin ưu đãi: 5 lượt (28%). Ví dụ: "Lãi margin ưu đãi từ 5,99% trong 30 ngày đầu"
- AI phân tích và gợi ý đầu tư: 3 lượt (17%). Ví dụ: "AI phân tích cổ phiếu, đánh giá danh mục và gợi ý có lập luận"

**Phù hợp với:**

- Người tự giao dịch tiền mặt, ưu tiên phí thấp: 10 lượt (59%). Ví dụ: "Người giao dịch tiền mặt, không vay margin"
- Người vay ngắn hạn hoặc tìm margin lãi thấp: 4 lượt (24%). Ví dụ: "Người vay khoảng một tháng"
- Người cần AI phân tích và gợi ý đầu tư: 3 lượt (18%). Ví dụ: "người muốn AI phân tích từng mã cổ phiếu"

**Điểm trừ:**

- Phí Sở và mức phí khác theo dịch vụ: 10 lượt (67%). Ví dụ: "Vẫn cộng phí Sở; dùng margin áp dụng mức khác"
- Ưu đãi margin giới hạn thời gian, danh mục, gói: 5 lượt (33%). Ví dụ: "Chỉ áp dụng danh mục ưu đãi; lãi thông thường 12,5%/năm"

**Sản phẩm, app, gói được nêu tên:** Ensa ×3, Rocket X ×2, ENSA Pro ×2, Entrade X ×1, Trading Ideas ×1

**Trích dẫn nguyên văn tiêu biểu:**

- Q010-r1 (Khuyên chọn, +2): "Không vay margin và muốn phí thấp, bạn nên xem **DNSE** trước"
- Q010-r3 (Khuyên chọn, +2): "Nếu chỉ ưu tiên phí và dùng tiền sẵn có, bạn nên xem **DNSE trước**"
- Q010-r5 (Khuyên chọn, +2): "Nếu chỉ ưu tiên phí và tự giao dịch không vay margin, **hãy xem DNSE trước, rồi so với TCBS**."
- Q044-r1 (Khuyên chọn, +2): "**Nếu muốn AI phân tích từng mã cổ phiếu**, bạn có thể tìm hiểu ENSA trước"
- Q044-r3 (Khuyên chọn, +2): "Ensa Pro của DNSE là lựa chọn có mô tả chức năng khá sát nhu cầu."
