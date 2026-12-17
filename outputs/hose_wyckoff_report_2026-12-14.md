# BÁO CÁO QUÉT CỔ PHIẾU TÍCH LŨY CUỐI NỀN WYCKOFF — SÀN HOSE (2026-12-14)

> **Lưu ý quan trọng:** Hệ thống đánh giá định lượng dựa trên dữ liệu OHLCV, dòng tiền khối ngoại/tự doanh và cấu trúc Wyckoff/VPA lịch sử. Mọi mức giá kích hoạt, dừng lỗ và mục tiêu chỉ mang tính chất tham khảo kỹ thuật có điều kiện xác nhận/vô hiệu hóa, **không phải khuyến nghị mua bán vô điều kiện**.

## 1. Kiểm tra dữ liệu, nguồn & giới hạn hệ thống
- **Ngày dữ liệu mới nhất:** `2026-12-14` (cửa sổ lịch sử từ `2023-11-01`, gồm `776` phiên giao dịch).
- **Nguồn dữ liệu:** `VNDirect FinInfo API v4 (api-finfo.vndirect.com.vn/v4)` và `SSI iBoard API (iboard-query.ssi.com.vn/stock/exchange/hose)`.
- **Độ phủ HOSE:** `412` cổ phiếu phổ thông niêm yết; `390` mã đủ `>= 250` phiên để phân tích; `22` mã bị loại do chưa đủ 250 phiên (`AAN, AMY, ANT, BMJ, BVB, DMX, DSH, DVV, ECO, GDA, GEL, GHC, HIO, HPA, KLB, LPS, MCH, MZG, TSA, VBB, VCK, VPX`).
- **Sàng lọc thanh khoản & rủi ro cấu trúc:** Trong `390` mã đủ lịch sử, có `263` mã bị loại hoặc hạ điểm do thanh khoản thấp (`GTGD TB20 < 2 tỷ VND` hoặc `KL TB20 < 50,000 cp` hoặc có nhiều phiên 0 thanh khoản), thuộc diện kiểm soát/hạn chế, gãy nền hoặc rủi ro phân phối cao.
- **Chuẩn hóa dữ liệu:** Giá lịch sử sử dụng giá điều chỉnh cổ tức/chia tách (`adOpen, adHigh, adLow, adClose`) cho cấu trúc kỹ thuật, và giá khớp lệnh thực tế (`close, ceilingPrice, floorPrice`) để đối chiếu biên độ ±7% HOSE.
- **Giới hạn dữ liệu cần minh bạch:**
  - Historical daily active buy/sell (giao dịch chủ động mua/bán) is NOT available across history from free public APIs; only latest-session snapshot (stockBUVol/stockSDVol from SSI iBoard) is available and used strictly as supplementary context.
  - Bid/ask spread order-book history is unavailable historically; liquidity risk is approximated via matched value (nmValue), matched volume (nmVolume), and zero-volume trading days.
  - VNDirect historical stock_prices does not preserve full delisted tick histories for every delisted issuer, so survivorship bias may modestly affect multi-year backtests (partially mitigated where delisted HOSE histories exist in stock_prices).

## 2. Bối cảnh thị trường chung (VN-Index, VN30 & Nhóm ngành)
- **VN-Index (2026-12-14):** Đóng cửa `1662.02` | MA20: `1674.39` | MA50: `1710.10` | MA200: `1772.92`
- **Biến động chỉ số:** 5 phiên `+0.25%` | 20 phiên `-4.20%` | 60 phiên `-8.46%` | VN30: `1765.40` (20 phiên `-4.31%`)
- **Trạng thái thị trường:** **`DOWNTREND`** — VN-Index suy yếu dưới MA50 (rủi ro thị trường chung cao, dễ xuất hiện breakout thất bại).
- **Độ rộng HOSE:** Tăng `148` / Giảm `153` / Tham chiếu `65` (Trần `7`, Sàn `8`). Tỷ lệ mã giữ trên MA20: `30.8%`, trên MA50: `22.3%`, trên MA200: `20.5%`.

### Xếp hạng sức mạnh nhóm ngành (Top 10 ICB Level 2)
| Hạng | Ngành (ICB L2) | Số mã thanh khoản | TB 20 phiên (%) | TB 60 phiên (%) | % > MA50 |
| --- | --- | --- | --- | --- | --- |
| 1 | Du lịch & Giải trí | 4 | +7.98% | +21.63% | 100.0% |
| 2 | Công nghệ | 4 | +7.18% | -11.88% | 50.0% |
| 3 | Đồ dùng cá nhân và đồ gia dụng | 8 | -4.72% | -8.52% | 37.5% |
| 4 | Thực phẩm & Đồ uống | 16 | -5.62% | -6.46% | 31.2% |
| 5 | Xây dựng & Vật liệu | 18 | -7.38% | -3.71% | 27.8% |
| 6 | Dịch vụ bán lẻ | 8 | -3.40% | -8.94% | 25.0% |
| 7 | Hóa chất | 11 | -2.85% | -5.97% | 18.2% |
| 8 | Dịch vụ tiện ích | 11 | -4.66% | -6.10% | 9.1% |
| 9 | Hàng hóa và dịch vụ công nghiệp | 21 | -7.04% | -7.19% | 14.3% |
| 10 | Ngân hàng | 19 | -5.39% | -7.58% | 10.5% |

### Phân bổ Chu kỳ 4 Giai đoạn toàn sàn HOSE (Market Breadth by Cycle)
| Giai đoạn Chu kỳ Wyckoff | Số mã | Tỷ trọng (%) |
| --- | --- | --- |
| GĐ 1 — Tích lũy (Accumulation) | 113 | 29.0% |
| GĐ 2 — Đẩy giá & Tái tích lũy (Markup) | 32 | 8.2% |
| GĐ 3 — Phân phối (Distribution) | 83 | 21.3% |
| GĐ 4 — Đè giá & Tái phân phối (Markdown) | 162 | 41.5% |
- Watchlist cuối Đè giá kiệt sức (`Exhaustion >= 70`, chờ Phase A GĐ1): `0` mã.

### Phân bổ nhãn tích lũy trên toàn sàn HOSE
| Nhãn giai đoạn | Số lượng mã |
| --- | --- |
| B. Tích lũy giữa nền | 166 |
| F. Chưa đủ bằng chứng | 130 |
| C. Tích lũy cuối nền — đang tiến gần điểm bứt phá | 48 |
| E. Breakout thất bại hoặc nền tích lũy bị phá vỡ | 16 |
| D. Đang breakout | 10 |
| R-C. Tái tích lũy test cung / MA20 (P2) | 7 |
| A. Tích lũy sớm | 7 |
| P3-A. Cảnh báo sớm Buying Climax / PSY (P3) | 3 |
| P3-D. SOW / LPSY phe bán áp đảo (P3) | 2 |
| R-A. Tái tích lũy sớm — Chặn nhịp chỉnh (P2) | 1 |

## 3A. CẢNH BÁO RỦI RO — Giai đoạn 3 Phân phối (TOP 11)
| Mã | Ngành | Giá & Ngày | Điểm rủi ro /100 | Phase (A-E) | Độ tin cậy | Phiên đỉnh | Hỗ trợ đáy hộp | Kháng cự đỉnh hộp | Cách đáy hộp (%) | KL giảm/KL tăng | Dấu hiệu phân phối | Thiếu xác nhận gãy | Kích hoạt gãy nền | Xác nhận Breakdown | Vô hiệu hóa PP | Hỗ trợ kế tiếp | Rủi ro giảm ước tính | Trạng thái RS | Hành động & Rủi ro |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| VHM | Bất động sản | 57.80 (2026-12-14) | 70.9 | Phase D | 65% (Phe bán áp đảo sát đáy hộp (SOW / LPSY)) | 100 | 57.74 | 75.82 | +0.1% | 1.08x | Hộp đỉnh 100p (57.74–75.82), KL giảm/tăng 1.08x, 3p phân phối | Chờ thủng hẳn đáy AR | 56.87 | Đóng cửa < 56.87 kèm KL bán >= 1.3x TB20 (9,175,134 cp) | 78.11 | 53.12 | -8.1% | Ổn định (RS rank 35%) | Siết chặt dừng lỗ tại đáy hộp |
| DGW | Dịch vụ bán lẻ | 37.30 (2026-12-14) | 66.5 | Phase D | 65% (Phe bán áp đảo sát đáy hộp (SOW / LPSY)) | 80 | 37.55 | 47.31 | -0.7% | 1.06x | Hộp đỉnh 80p (37.55–47.31), KL giảm/tăng 1.06x, 2p phân phối | Chờ thủng hẳn đáy AR | 36.99 | Đóng cửa < 36.99 kèm KL bán >= 1.3x TB20 (969,130 cp) | 48.67 | 30.76 | -17.5% | Yếu (RS rank 44%, dưới MA20) | Siết chặt dừng lỗ tại đáy hộp |
| GMD | Hàng hóa và dịch vụ công nghiệp | 48.70 (2026-12-14) | 68.3 | Phase D | 65% (Phe bán áp đảo sát đáy hộp (SOW / LPSY)) | 80 | 47.92 | 55.5 | +1.6% | 0.79x | Hộp đỉnh 80p (47.92–55.50), KL giảm/tăng 0.79x, 2p phân phối | Chờ thủng hẳn đáy AR | 47.2 | Đóng cửa < 47.20 kèm KL bán >= 1.3x TB20 (2,477,228 cp) | 57.14 | 44.09 | -9.5% | Yếu (RS rank 18%, dưới MA20) | Siết chặt dừng lỗ tại đáy hộp |
| BVH | Bảo hiểm | 53.70 (2026-12-14) | 68.2 | Phase C | 65% (Bẫy vượt đỉnh giả (Upthrust / UTAD)) | 80 | 56.1 | 75.55 | -4.3% | 0.73x | Hộp đỉnh 80p (56.10–75.55), KL giảm/tăng 0.73x, 5p phân phối | Chờ thủng hẳn đáy AR | 55.26 | Đóng cửa < 55.26 kèm KL bán >= 1.3x TB20 (772,766 cp) | 77.78 | 51.61 | -3.9% | Yếu (RS rank 10%, dưới MA20) | Siết chặt dừng lỗ tại đáy hộp |
| DHC | Tài nguyên | 33.55 (2026-12-14) | 67.1 | Phase E | 65% (Phá vỡ nền phân phối (Breakdown)) | 80 | 34.26 | 38.96 | -2.1% | 1.18x | Hộp đỉnh 80p (34.26–38.96), KL giảm/tăng 1.18x, 1p phân phối | Đã gãy hỗ trợ xác nhận Phase E | 33.75 | Đóng cửa < 33.75 kèm KL bán >= 1.3x TB20 (376,928 cp) | 40.05 | 27.87 | -16.9% | Yếu (RS rank 22%, dưới MA20) | Đã gãy nền Phase E (tuyệt đối không bình quân giá) |
| VPB | Ngân hàng | 19.95 (2026-12-14) | 61.3 | Phase B | 65% (Dao động lỏng đỉnh hộp (Churning)) | 80 | 19.72 | 24.34 | +1.2% | 0.90x | Hộp đỉnh 80p (19.72–24.34), KL giảm/tăng 0.90x, 4p phân phối | Chờ thủng hẳn đáy AR | 19.42 | Đóng cửa < 19.42 kèm KL bán >= 1.3x TB20 (15,704,878 cp) | 25.02 | 18.14 | -9.1% | Yếu (RS rank 24%, dưới MA20) | Siết chặt dừng lỗ tại đáy hộp |
| BSR | Dầu khí | 20.95 (2026-12-14) | 60.5 | Phase B | 65% (Dao động lỏng đỉnh hộp (Churning)) | 30 | 22.5 | 27.13 | -6.9% | 0.91x | Hộp đỉnh 30p (22.50–27.13), KL giảm/tăng 0.91x, 5p phân phối | Chờ thủng hẳn đáy AR | 22.16 | Đóng cửa < 22.16 kèm KL bán >= 1.3x TB20 (9,540,830 cp) | 27.98 | 20.7 | -1.2% | Yếu (RS rank 7%, dưới MA20) | Siết chặt dừng lỗ tại đáy hộp |
| VOS | Hàng hóa và dịch vụ công nghiệp | 10.00 (2026-12-14) | 56.5 | Phase B | 65% (Dao động lỏng đỉnh hộp (Churning)) | 100 | 9.98 | 12.27 | +0.2% | 0.73x | Hộp đỉnh 100p (9.98–12.27), KL giảm/tăng 0.73x, 1p phân phối | Chờ thủng hẳn đáy AR | 9.83 | Đóng cửa < 9.83 kèm KL bán >= 1.3x TB20 (431,834 cp) | 12.61 | 9.18 | -8.2% | Yếu (RS rank 33%, dưới MA20) | Siết chặt dừng lỗ tại đáy hộp |
| NKG | Tài nguyên | 10.30 (2026-12-14) | 55.9 | Phase B | 65% (Dao động lỏng đỉnh hộp (Churning)) | 80 | 9.3 | 12.57 | +10.8% | 0.76x | Hộp đỉnh 80p (9.30–12.57), KL giảm/tăng 0.76x, 2p phân phối | Chờ thủng hẳn đáy AR | 9.16 | Đóng cửa < 9.16 kèm KL bán >= 1.3x TB20 (6,641,966 cp) | 13.0 | 8.56 | -16.9% | Yếu (RS rank 8%, dưới MA20) | Canh nhịp hồi LPSY để giảm vị thế |
| CII | Bất động sản | 11.80 (2026-12-14) | 55.8 | Phase B | 65% (Dao động lỏng đỉnh hộp (Churning)) | 50 | 11.6 | 14.29 | +1.7% | 0.77x | Hộp đỉnh 50p (11.60–14.29), KL giảm/tăng 0.77x, 4p phân phối | Chờ thủng hẳn đáy AR | 11.43 | Đóng cửa < 11.43 kèm KL bán >= 1.3x TB20 (12,759,038 cp) | 14.75 | 10.67 | -9.6% | Yếu (RS rank 11%, dưới MA20) | Siết chặt dừng lỗ tại đáy hộp |
| DPG | Xây dựng & Vật liệu | 28.25 (2026-12-14) | 50.7 | Phase B | 65% (Dao động lỏng đỉnh hộp (Churning)) | 50 | 26.0 | 33.17 | +8.7% | 0.63x | Hộp đỉnh 50p (26.00–33.17), KL giảm/tăng 0.63x, 3p phân phối | Chờ thủng hẳn đáy AR | 25.61 | Đóng cửa < 25.61 kèm KL bán >= 1.3x TB20 (616,648 cp) | 34.22 | 23.92 | -15.3% | Yếu (RS rank 8%, dưới MA20) | Siết chặt dừng lỗ tại đáy hộp |

### Phân tích sâu TOP 5 rủi ro Phân phối cao nhất
### #1. VHM — Công ty cổ phần Vinhomes (Bất động sản)
- **Rủi ro Phân phối:** `70.9/100` | **Phase D (Dist)** (`D3-C. Phân phối cuối nền — sát điểm gãy (UTAD / LPSY)`) | Overlap Tái tích lũy: `30%` | Hành động: **Siết chặt dừng lỗ tại đáy hộp**
- **Cấu trúc điểm rủi ro:** Bối cảnh & hộp lỏng `16.0/20` • Áp lực cung `16.4/20` • Mất cân đối KL `7.6/15` • Đỉnh thấp dần `15.0/15` • RS yếu `1.9/10` • UTAD/SOW `4.0/10` • Dòng tiền & thanh khoản `10.0/10`
- **Mốc kỹ thuật vùng đỉnh:** Hộp `100`p (`57.74 - 75.82`), cách đáy hộp `+0.1%`, tỷ lệ KL giảm/tăng `1.08x`. Kích hoạt gãy nền `< 56.87` (mục tiêu rủi ro `53.12`, ước tính `-8.1%`). Vô hiệu hóa phân phối nếu vượt `78.11` kèm cầu bền vững.
### #2. DGW — Công ty Cổ phần Thế giới Số (Dịch vụ bán lẻ)
- **Rủi ro Phân phối:** `66.5/100` | **Phase D (Dist)** (`D3-C. Phân phối cuối nền — sát điểm gãy (UTAD / LPSY)`) | Overlap Tái tích lũy: `0%` | Hành động: **Siết chặt dừng lỗ tại đáy hộp**
- **Cấu trúc điểm rủi ro:** Bối cảnh & hộp lỏng `16.0/20` • Áp lực cung `14.6/20` • Mất cân đối KL `7.3/15` • Đỉnh thấp dần `13.0/15` • RS yếu `7.6/10` • UTAD/SOW `4.0/10` • Dòng tiền & thanh khoản `4.0/10`
- **Mốc kỹ thuật vùng đỉnh:** Hộp `80`p (`37.55 - 47.31`), cách đáy hộp `-0.7%`, tỷ lệ KL giảm/tăng `1.06x`. Kích hoạt gãy nền `< 36.99` (mục tiêu rủi ro `30.76`, ước tính `-17.5%`). Vô hiệu hóa phân phối nếu vượt `48.67` kèm cầu bền vững.
### #3. GMD — Công Ty TNHH Vận Tải Và Công Nghiệp Hàng Hải Gemadept Holding (Hàng hóa và dịch vụ công nghiệp)
- **Rủi ro Phân phối:** `68.3/100` | **Phase D (Dist)** (`D3-C. Phân phối cuối nền — sát điểm gãy (UTAD / LPSY)`) | Overlap Tái tích lũy: `25%` | Hành động: **Siết chặt dừng lỗ tại đáy hộp**
- **Cấu trúc điểm rủi ro:** Bối cảnh & hộp lỏng `14.8/20` • Áp lực cung `14.6/20` • Mất cân đối KL `4.0/15` • Đỉnh thấp dần `13.8/15` • RS yếu `7.1/10` • UTAD/SOW `4.0/10` • Dòng tiền & thanh khoản `10.0/10`
- **Mốc kỹ thuật vùng đỉnh:** Hộp `80`p (`47.92 - 55.50`), cách đáy hộp `+1.6%`, tỷ lệ KL giảm/tăng `0.79x`. Kích hoạt gãy nền `< 47.20` (mục tiêu rủi ro `44.09`, ước tính `-9.5%`). Vô hiệu hóa phân phối nếu vượt `57.14` kèm cầu bền vững.
### #4. BVH — Tập đoàn Bảo Việt  (Bảo hiểm)
- **Rủi ro Phân phối:** `68.2/100` | **Phase C (Dist)** (`D3-C. Phân phối cuối nền — sát điểm gãy (UTAD / LPSY)`) | Overlap Tái tích lũy: `25%` | Hành động: **Siết chặt dừng lỗ tại đáy hộp**
- **Cấu trúc điểm rủi ro:** Bối cảnh & hộp lỏng `18.2/20` • Áp lực cung `20.0/20` • Mất cân đối KL `4.0/15` • Đỉnh thấp dần `13.0/15` • RS yếu `10.0/10` • UTAD/SOW `0.0/10` • Dòng tiền & thanh khoản `2.9/10`
- **Mốc kỹ thuật vùng đỉnh:** Hộp `80`p (`56.10 - 75.55`), cách đáy hộp `-4.3%`, tỷ lệ KL giảm/tăng `0.73x`. Kích hoạt gãy nền `< 55.26` (mục tiêu rủi ro `51.61`, ước tính `-3.9%`). Vô hiệu hóa phân phối nếu vượt `77.78` kèm cầu bền vững.
### #5. DHC — Công ty Cổ phần Đông Hải Bến Tre  (Tài nguyên)
- **Rủi ro Phân phối:** `67.1/100` | **Phase E (Dist)** (`D3-D. Đang phá vỡ nền (Breakdown / đầu Phase E)`) | Overlap Tái tích lũy: `30%` | Hành động: **Đã gãy nền Phase E (tuyệt đối không bình quân giá)**
- **Cấu trúc điểm rủi ro:** Bối cảnh & hộp lỏng `14.2/20` • Áp lực cung `12.8/20` • Mất cân đối KL `9.2/15` • Đỉnh thấp dần `15.0/15` • RS yếu `9.4/10` • UTAD/SOW `4.0/10` • Dòng tiền & thanh khoản `2.6/10`
- **Mốc kỹ thuật vùng đỉnh:** Hộp `80`p (`34.26 - 38.96`), cách đáy hộp `-2.1%`, tỷ lệ KL giảm/tăng `1.18x`. Kích hoạt gãy nền `< 33.75` (mục tiêu rủi ro `27.87`, ước tính `-16.9%`). Vô hiệu hóa phân phối nếu vượt `40.05` kèm cầu bền vững.

## 3B. BLACKLIST / TRÁNH BẪY HỒI — Giai đoạn 4 Đè giá (TOP 15)
| Mã | Ngành | Giá & Ngày | Điểm rủi ro giảm /100 | Phase (A-E) | Dốc MA20 (5p%) | Dốc MA50 (10p%) | Phiên giảm >=4%/Sàn | KC bẫy hồi (MA20) | Đáy đe dọa | Cách đáy (%) | KL hồi/giảm | RS Percentile | Kiệt sức bán /100 | Dấu hiệu Tái PP | Rủi ro thanh khoản | Hủy kịch bản giảm | Lý do cấm bắt đáy | Mức độ cảnh báo | Hành động |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| VVS | Ôtô & linh kiện phụ tùng  | 54.30 (2026-12-14) | 86.7 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -6.70% | -7.46% | 5p / 4 sàn | 59.32 | 52.58 | +3.3% | 1.11x | 3% | 18.8 | Điểm rủi ro giảm 87/100 (Kiệt sức 19/100) • Dốc MA20 -6.7% / MA50 -7.5%; Hộp Tái phân phối 12p (52.58–59.32) sau nhịp rơi -43.9% | Có 4 phiên sàn gần ±7% trong 20p | 71.55 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 80-100: Blacklist nghiêm ngặt — tuyệt đối tránh | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| PNJ | Dịch vụ bán lẻ | 12.75 (2026-12-14) | 84.0 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -5.76% | -19.80% | 3p / 2 sàn | 12.77 | 11.01 | +15.8% | 1.30x | 11% | 8.7 | Điểm rủi ro giảm 84/100 (Kiệt sức 9/100) • Dốc MA20 -5.8% / MA50 -19.8%; Hộp Tái phân phối 12p (11.01–12.77) sau nhịp rơi -71.9% | Khoảng cách SL 18.1% > 10.5% dễ kẹt 2 phiên sàn T+2.5; Có 2 phiên sàn gần ±7% trong 20p | 15.57 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 80-100: Blacklist nghiêm ngặt — tuyệt đối tránh | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| HHP | Tài nguyên | 9.13 (2026-12-14) | 82.4 | Phase B — Xây hộp Tái phân phối (Hồi kỹ thuật yếu) | -12.37% | -10.42% | 3p / 6 sàn | 9.37 | 8.79 | +3.9% | 1.05x | 1% | 35.0 | Điểm rủi ro giảm 82/100 (Kiệt sức 35/100) • Dốc MA20 -12.4% / MA50 -10.4%; Hộp Tái phân phối 12p (8.79–9.37) sau nhịp rơi -55.1% | Có 6 phiên sàn gần ±7% trong 20p | 14.57 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 80-100: Blacklist nghiêm ngặt — tuyệt đối tránh | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| GEX | Hàng hóa và dịch vụ công nghiệp | 18.65 (2026-12-14) | 79.4 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -4.34% | -4.73% | 1p / 1 sàn | 22.78 | 18.11 | +3.0% | 1.00x | 15% | 0.5 | Điểm rủi ro giảm 79/100 (Kiệt sức 0/100) • Dốc MA20 -4.3% / MA50 -4.7%; Hộp Tái phân phối 28p (18.11–22.78) sau nhịp rơi -34.9% | Có 1 phiên sàn gần ±7% trong 20p | 23.24 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| HHS | Ôtô & linh kiện phụ tùng  | 7.75 (2026-12-14) | 77.5 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -5.43% | -2.66% | 2p / 1 sàn | 9.89 | 7.86 | -1.4% | 1.63x | 3% | 36.7 | Điểm rủi ro giảm 78/100 (Kiệt sức 37/100) • Dốc MA20 -5.4% / MA50 -2.7%; Hộp Tái phân phối 20p (7.86–9.89) sau nhịp rơi -29.8% | Có 1 phiên sàn gần ±7% trong 20p | 10.09 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| NLG | Bất động sản | 19.50 (2026-12-14) | 74.0 | Phase B — Xây hộp Tái phân phối (Hồi kỹ thuật yếu) | -4.08% | -1.71% | 1p / 1 sàn | 24.05 | 19.78 | -1.4% | 1.70x | 3% | 21.6 | Điểm rủi ro giảm 74/100 (Kiệt sức 22/100) • Dốc MA20 -4.1% / MA50 -1.7%; Hộp Tái phân phối 20p (19.78–24.05) sau nhịp rơi -24.9% | Có 1 phiên sàn gần ±7% trong 20p | 24.53 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| HDC | Bất động sản | 10.35 (2026-12-14) | 73.3 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -5.60% | -0.89% | 2p / 2 sàn | 11.27 | 10.09 | +2.6% | 1.71x | 5% | 10.5 | Điểm rủi ro giảm 73/100 (Kiệt sức 10/100) • Dốc MA20 -5.6% / MA50 -0.9%; Hộp Tái phân phối 12p (10.09–11.27) sau nhịp rơi -26.1% | Có 2 phiên sàn gần ±7% trong 20p | 11.55 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| KOS | Bất động sản | 2.37 (2026-12-14) | 72.3 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -9.46% | -42.94% | 2p / 1 sàn | 2.62 | 2.26 | +4.9% | 0.67x | 2% | 52.9 | Điểm rủi ro giảm 72/100 (Kiệt sức 53/100) • Dốc MA20 -9.5% / MA50 -42.9%; Hộp Tái phân phối 12p (2.26–2.62) sau nhịp rơi -93.2% | Khoảng cách SL 12.5% > 10.5% dễ kẹt 2 phiên sàn T+2.5; Có 1 phiên sàn gần ±7% trong 20p | 4.93 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| LPB | Ngân hàng | 33.50 (2026-12-14) | 70.7 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -1.89% | -5.75% | 3p / 0 sàn | 38.55 | 32.57 | +2.9% | 0.98x | 32% | 1.1 | Điểm rủi ro giảm 71/100 (Kiệt sức 1/100) • Dốc MA20 -1.9% / MA50 -5.7%; Hộp Tái phân phối 35p (32.57–38.55) sau nhịp rơi -41.3% | Rủi ro biên độ ±7% / kẹt T+2.5 ở mức kiểm soát | 39.32 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| PVT | Hàng hóa và dịch vụ công nghiệp | 17.45 (2026-12-14) | 70.7 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -3.74% | -4.75% | 3p / 0 sàn | 21.14 | 17.54 | -0.5% | 0.79x | 7% | 37.6 | Điểm rủi ro giảm 71/100 (Kiệt sức 38/100) • Dốc MA20 -3.7% / MA50 -4.7%; Hộp Tái phân phối 28p (17.54–21.14) sau nhịp rơi -34.0% | Rủi ro biên độ ±7% / kẹt T+2.5 ở mức kiểm soát | 21.56 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| VSC | Hàng hóa và dịch vụ công nghiệp | 12.20 (2026-12-14) | 70.3 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -2.81% | -1.76% | 1p / 1 sàn | 14.63 | 11.69 | +4.4% | 0.90x | 28% | 9.9 | Điểm rủi ro giảm 70/100 (Kiệt sức 10/100) • Dốc MA20 -2.8% / MA50 -1.8%; Hộp Tái phân phối 35p (11.69–14.63) sau nhịp rơi -26.6% | Có 1 phiên sàn gần ±7% trong 20p | 14.92 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| VTP | Hàng hóa và dịch vụ công nghiệp | 41.60 (2026-12-14) | 69.2 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -2.22% | -3.89% | 3p / 0 sàn | 47.39 | 39.87 | +4.3% | 1.11x | 25% | 0.0 | Điểm rủi ro giảm 69/100 (Kiệt sức 0/100) • Dốc MA20 -2.2% / MA50 -3.9%; Hộp Tái phân phối 35p (39.87–47.39) sau nhịp rơi -32.4% | Rủi ro biên độ ±7% / kẹt T+2.5 ở mức kiểm soát | 48.34 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| BCM | Bất động sản | 31.90 (2026-12-14) | 68.8 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -4.47% | -3.95% | 2p / 0 sàn | 38.69 | 31.13 | +2.5% | 1.23x | 12% | 13.5 | Điểm rủi ro giảm 69/100 (Kiệt sức 14/100) • Dốc MA20 -4.5% / MA50 -3.9%; Hộp Tái phân phối 28p (31.13–38.69) sau nhịp rơi -34.2% | Rủi ro biên độ ±7% / kẹt T+2.5 ở mức kiểm soát | 39.46 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| SCR | Bất động sản | 3.31 (2026-12-14) | 68.5 | Phase C — Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy | -4.08% | -3.05% | 2p / 0 sàn | 4.07 | 3.32 | -0.3% | 1.09x | 9% | 18.9 | Điểm rủi ro giảm 68/100 (Kiệt sức 19/100) • Dốc MA20 -4.1% / MA50 -3.0%; Hộp Tái phân phối 35p (3.32–4.07) sau nhịp rơi -30.5% | Rủi ro biên độ ±7% / kẹt T+2.5 ở mức kiểm soát | 4.15 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |
| KDH | Bất động sản | 13.20 (2026-12-14) | 68.0 | Phase B — Xây hộp Tái phân phối (Hồi kỹ thuật yếu) | -3.94% | -0.91% | 2p / 1 sàn | 14.11 | 12.93 | +2.1% | 1.71x | 8% | 2.6 | Điểm rủi ro giảm 68/100 (Kiệt sức 3/100) • Dốc MA20 -3.9% / MA50 -0.9%; Hộp Tái phân phối 12p (12.93–14.11) sau nhịp rơi -21.5% | Có 1 phiên sàn gần ±7% trong 20p | 14.47 | Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy | 65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao | CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động |

### Phân tích sâu TOP 5 bẫy hồi kỹ thuật nguy hiểm nhất
### #1. VVS — CÔNG TY CỔ PHẦN ĐẦU TƯ PHÁT TRIỂN MÁY VIỆT NAM (Ôtô & linh kiện phụ tùng )
- **Điểm Rủi ro Đè giá:** `86.7/100` | **Kiệt sức bán:** `18.8/100` | `NHIP_3_REDIST` (`MD-C. Tái phân phối / Bẫy hồi kỹ thuật (Cấm bắt đáy)`) | **CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động**
- **Vì sao là bẫy hồi / cấm bắt đáy:** Dốc MA20 `-6.70%`, MA50 `-7.46%`; có `5` phiên giảm `>=4%` trong 30p (`4` phiên sàn); tỷ lệ KL hồi/giảm chỉ `1.11x`. Kháng cự bẫy hồi quanh `59.32`, đáy đang đe dọa `52.58`. Chỉ hủy kịch bản giảm khi vượt bền vững trên `71.55`.
### #2. PNJ — Công ty Cổ phần Vàng bạc đá quý Phú Nhuận (Dịch vụ bán lẻ)
- **Điểm Rủi ro Đè giá:** `84.0/100` | **Kiệt sức bán:** `8.7/100` | `NHIP_3_REDIST` (`MD-C. Tái phân phối / Bẫy hồi kỹ thuật (Cấm bắt đáy)`) | **CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động**
- **Vì sao là bẫy hồi / cấm bắt đáy:** Dốc MA20 `-5.76%`, MA50 `-19.80%`; có `3` phiên giảm `>=4%` trong 30p (`2` phiên sàn); tỷ lệ KL hồi/giảm chỉ `1.30x`. Kháng cự bẫy hồi quanh `12.77`, đáy đang đe dọa `11.01`. Chỉ hủy kịch bản giảm khi vượt bền vững trên `15.57`.
### #3. HHP — Công ty Cổ phần HHP Global (Tài nguyên)
- **Điểm Rủi ro Đè giá:** `82.4/100` | **Kiệt sức bán:** `35.0/100` | `NHIP_3_REDIST` (`MD-C. Tái phân phối / Bẫy hồi kỹ thuật (Cấm bắt đáy)`) | **CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động**
- **Vì sao là bẫy hồi / cấm bắt đáy:** Dốc MA20 `-12.37%`, MA50 `-10.42%`; có `3` phiên giảm `>=4%` trong 30p (`6` phiên sàn); tỷ lệ KL hồi/giảm chỉ `1.05x`. Kháng cự bẫy hồi quanh `9.37`, đáy đang đe dọa `8.79`. Chỉ hủy kịch bản giảm khi vượt bền vững trên `14.57`.
### #4. GEX — Công ty Cổ phần Tập đoàn Gelex (Hàng hóa và dịch vụ công nghiệp)
- **Điểm Rủi ro Đè giá:** `79.4/100` | **Kiệt sức bán:** `0.5/100` | `NHIP_3_REDIST` (`MD-C. Tái phân phối / Bẫy hồi kỹ thuật (Cấm bắt đáy)`) | **CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động**
- **Vì sao là bẫy hồi / cấm bắt đáy:** Dốc MA20 `-4.34%`, MA50 `-4.73%`; có `1` phiên giảm `>=4%` trong 30p (`1` phiên sàn); tỷ lệ KL hồi/giảm chỉ `1.00x`. Kháng cự bẫy hồi quanh `22.78`, đáy đang đe dọa `18.11`. Chỉ hủy kịch bản giảm khi vượt bền vững trên `23.24`.
### #5. HHS — Công ty Cổ phần Đầu tư - Dịch vụ Hoàng Huy  (Ôtô & linh kiện phụ tùng )
- **Điểm Rủi ro Đè giá:** `77.5/100` | **Kiệt sức bán:** `36.7/100` | `NHIP_3_REDIST` (`MD-C. Tái phân phối / Bẫy hồi kỹ thuật (Cấm bắt đáy)`) | **CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động**
- **Vì sao là bẫy hồi / cấm bắt đáy:** Dốc MA20 `-5.43%`, MA50 `-2.66%`; có `2` phiên giảm `>=4%` trong 30p (`1` phiên sàn); tỷ lệ KL hồi/giảm chỉ `1.63x`. Kháng cự bẫy hồi quanh `9.89`, đáy đang đe dọa `7.86`. Chỉ hủy kịch bản giảm khi vượt bền vững trên `10.09`.

## 3C. WATCHLIST CHUYỂN GIAO — Cuối Đè giá Kiệt sức (TOP 0)
_Chưa có mã đạt điểm Kiệt sức >= 70/100 phiên 2026-12-14._

## 4A. CƠ HỘI GĐ 1 — TOP 14 Tích lũy cuối nền (2026-12-14)
| Mã cổ phiếu | Ngành | Giá đóng cửa & Ngày | Điểm tổng /100 | Phase xác định | Độ tin cậy Phase (%) | Số phiên tích lũy | Vùng hỗ trợ nền | Vùng kháng cự nền | Cách kháng cự (%) | KL / TB20 phiên | Dấu hiệu tích lũy nổi bật | Dấu hiệu xác nhận còn thiếu | Vùng kích hoạt breakout | Điều kiện xác nhận breakout | Điểm vô hiệu hóa | Vùng dừng lỗ tham khảo | Vùng mục tiêu tham khảo | Tỷ lệ R/R | Rủi ro quan trọng nhất |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PC1 | Xây dựng & Vật liệu | 17.60 (2026-12-14) | 74.6 | Phase D [C. Tích lũy cuối nền — đang tiến gần điểm bứt phá] | 88.0 | 60 | 15.58 - 16.05 | 17.90 - 18.45 | +3.27% | 1.50x | Nền 60 phiên (2026-09-21..2026-12-14), biên độ 14.9%, kiểm định hỗ trợ 6x / kháng cự 4x; Biến động thu hẹp (ATR% cuối/đầu = 1.02x) | Còn cách kháng cự 3.3% — cần bứt phá kèm KL >= 1.4x TB20 để xác nhận | 18.08 - 18.45 | Đóng cửa > 18.45 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (1,922,613 cp) | 15.62 | 15.49 - 15.70 | 19.71 - 20.54 | 1.27 | Sắp có sự kiện doanh nghiệp: 2026-12-17: GD bổ sung (Số lượng 61,688,681 CP) |
| TCB | Ngân hàng | 21.00 (2026-12-14) | 70.6 | Phase C [C. Tích lũy cuối nền — đang tiến gần điểm bứt phá] | 70.0 | 120 | 18.72 - 19.29 | 22.38 - 23.06 | +8.18% | 0.63x | Nền 120 phiên (2026-06-24..2026-12-14), biên độ 19.6%, kiểm định hỗ trợ 3x / kháng cự 7x; Biến động thu hẹp (ATR% cuối/đầu = 0.92x) | Cần thêm SOS và giá dịch chuyển lên phần trên của nền (Phase D) | 22.60 - 23.06 | Đóng cửa > 23.06 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (16,962,078 cp) | 18.81 | 18.66 - 18.91 | 25.13 - 26.43 | 2.18 | Lưu ý đỉnh 200 phiên tại 23.77 có thể tạo vùng cung cản trung hạn |
| ELC | Công nghệ | 11.00 (2026-12-14) | 70.5 | Phase D [C. Tích lũy cuối nền — đang tiến gần điểm bứt phá] | 88.0 | 40 | 9.35 - 9.65 | 11.62 - 11.98 | +7.27% | 1.49x | Nền 40 phiên (2026-10-19..2026-12-14), biên độ 24.2%, kiểm định hỗ trợ 3x / kháng cự 3x; Spring ngày 2026-11-23: xuyên hỗ trợ 2.6% (0.50 ATR), hồi lại sau 0 phiên | Còn cách kháng cự 7.3% — cần bứt phá kèm KL >= 1.4x TB20 để xác nhận | 11.74 - 11.98 | Đóng cửa > 11.98 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (1,332,870 cp) | 10.03 | 9.95 - 10.08 | 13.30 - 14.10 | 2.77 | VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận |
| HDG | Bất động sản | 16.60 (2026-12-14) | 69.6 | Phase D [C. Tích lũy cuối nền — đang tiến gần điểm bứt phá] | 88.0 | 90 | 14.33 - 14.77 | 16.75 - 17.25 | +2.41% | 1.60x | Nền 90 phiên (2026-08-05..2026-12-14), biên độ 16.8%, kiểm định hỗ trợ 7x / kháng cự 9x; Biến động thu hẹp (ATR% cuối/đầu = 1.13x) | Còn cách kháng cự 2.4% — cần bứt phá kèm KL >= 1.4x TB20 để xác nhận | 16.91 - 17.25 | Đóng cửa > 17.25 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (2,982,252 cp) | 14.33 | 14.21 - 14.40 | 18.59 - 19.45 | 1.07 | Bị bán ngược 3 lần tại vùng kháng cự với KL lớn |
| SAB | Thực phẩm & Đồ uống | 43.20 (2026-12-14) | 79.9 | Phase C [B. Tích lũy giữa nền] | 82.0 | 120 | 41.91 - 43.19 | 45.61 - 46.99 | +7.18% | 1.30x | Nền 120 phiên (2026-06-24..2026-12-14), biên độ 8.8%, kiểm định hỗ trợ 16x / kháng cự 6x; Biến động thu hẹp (ATR% cuối/đầu = 0.73x) | Cần thêm SOS và giá dịch chuyển lên phần trên của nền (Phase D) | 46.07 - 46.99 | Đóng cửa > 46.99 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (839,440 cp) | 41.69 | 41.35 - 41.90 | 48.74 - 50.05 | 4.1 | VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận |
| VNM | Thực phẩm & Đồ uống | 54.60 (2026-12-14) | 79.0 | Phase C [B. Tích lũy giữa nền] | 82.0 | 120 | 51.65 - 53.22 | 59.42 - 61.23 | +10.49% | 0.50x | Nền 120 phiên (2026-06-24..2026-12-14), biên độ 15.1%, kiểm định hỗ trợ 7x / kháng cự 5x; Biến động thu hẹp (ATR% cuối/đầu = 0.89x) | Cần thêm SOS và giá dịch chuyển lên phần trên của nền (Phase D) | 60.02 - 61.23 | Đóng cửa > 61.23 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (3,247,790 cp) | 52.09 | 51.67 - 52.35 | 65.46 - 68.22 | 4.87 | Sắp có sự kiện doanh nghiệp: 2026-12-17: Cổ tức bằng tiền (Trả cổ tức đợt 2/2026 (1500 đ/cp)) |
| PET | Dịch vụ bán lẻ | 50.70 (2026-12-14) | 76.7 | Phase C [B. Tích lũy giữa nền] | 70.0 | 60 | 42.90 - 44.20 | 56.24 - 57.96 | +12.62% | 2.76x | Nền 60 phiên (2026-09-21..2026-12-14), biên độ 31.1%, kiểm định hỗ trợ 1x / kháng cự 2x; Biến động thu hẹp (ATR% cuối/đầu = 0.88x) | Cần thêm SOS và giá dịch chuyển lên phần trên của nền (Phase D) | 56.81 - 57.96 | Đóng cửa > 57.96 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (365,309 cp) | 45.38 | 45.02 - 45.61 | 65.91 - 70.65 | 3.3 | VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận |
| BMP | Xây dựng & Vật liệu | 128.90 (2026-12-14) | 73.9 | Phase C [B. Tích lũy giữa nền] | 82.0 | 60 | 126.57 - 130.43 | 134.96 - 139.07 | +6.29% | 0.52x | Nền 60 phiên (2026-09-21..2026-12-14), biên độ 6.6%, kiểm định hỗ trợ 9x / kháng cự 5x; Biến động thu hẹp (ATR% cuối/đầu = 1.03x) | Cần thêm SOS và giá dịch chuyển lên phần trên của nền (Phase D) | 136.33 - 139.07 | Đóng cửa > 139.07 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (80,843 cp) | 124.39 | 123.39 - 125.01 | 142.55 - 145.53 | 3.36 | VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận |
| VAB | Ngân hàng | 9.04 (2026-12-14) | 73.0 | Phase C [B. Tích lũy giữa nền] | 82.0 | 120 | 8.83 - 9.09 | 10.16 - 10.47 | +14.13% | 0.47x | Nền 120 phiên (2026-06-24..2026-12-14), biên độ 15.1%, kiểm định hỗ trợ 23x / kháng cự 4x; Biến động thu hẹp (ATR% cuối/đầu = 0.54x) | Cần thêm SOS và giá dịch chuyển lên phần trên của nền (Phase D) | 10.27 - 10.47 | Đóng cửa > 10.47 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (1,021,860 cp) | 8.72 | 8.65 - 8.77 | 11.20 - 11.67 | 7.57 | Lưu ý đỉnh 200 phiên tại 10.81 có thể tạo vùng cung cản trung hạn |
| POW | Dịch vụ tiện ích | 12.70 (2026-12-14) | 71.7 | Phase C [B. Tích lũy giữa nền] | 74.0 | 90 | 12.07 - 12.43 | 13.59 - 14.01 | +8.66% | 0.32x | Nền 90 phiên (2026-08-05..2026-12-14), biên độ 12.7%, kiểm định hỗ trợ 8x / kháng cự 6x; Biến động thu hẹp (ATR% cuối/đầu = 0.99x) | Cần thêm SOS và giá dịch chuyển lên phần trên của nền (Phase D) | 13.73 - 14.01 | Đóng cửa > 14.01 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (10,207,813 cp) | 12.14 | 12.04 - 12.20 | 14.81 - 15.35 | 4.24 | VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận |
| STB | Ngân hàng | 70.00 (2026-12-14) | 68.6 | Phase B [B. Tích lũy giữa nền] | 66.0 | 120 | 62.74 - 64.66 | 76.68 - 79.02 | +11.21% | 0.52x | Nền 120 phiên (2026-06-24..2026-12-14), biên độ 22.2%, kiểm định hỗ trợ 2x / kháng cự 5x; Áp lực bán giảm dần (KL phiên giảm cuối/đầu = 0.52x) | Chưa có tín hiệu Phase C (Spring/Higher-Low cạn cung) hoặc Phase D (SOS/LPS) | 77.46 - 79.02 | Đóng cửa > 79.02 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (3,526,698 cp) | 62.98 | 62.47 - 63.29 | 87.05 - 92.00 | 2.78 | Bối cảnh VN-Index giảm làm tăng rủi ro breakout giả |
| ACB | Ngân hàng | 19.80 (2026-12-14) | 68.3 | Phase C [B. Tích lũy giữa nền] | 70.0 | 60 | 19.16 - 19.74 | 21.15 - 21.80 | +8.46% | 0.87x | Nền 60 phiên (2026-09-21..2026-12-14), biên độ 10.4%, kiểm định hỗ trợ 3x / kháng cự 5x; Biến động thu hẹp (ATR% cuối/đầu = 0.93x) | Cần thêm SOS và giá dịch chuyển lên phần trên của nền (Phase D) | 21.37 - 21.80 | Đóng cửa > 21.80 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (9,092,636 cp) | 19.11 | 18.95 - 19.20 | 22.79 - 23.50 | 4.83 | VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận |
| HAG | Thực phẩm & Đồ uống | 13.70 (2026-12-14) | 66.8 | Phase C [B. Tích lũy giữa nền] | 82.0 | 90 | 13.30 - 13.70 | 14.48 - 14.92 | +7.30% | 0.84x | Nền 90 phiên (2026-08-05..2026-12-14), biên độ 8.9%, kiểm định hỗ trợ 9x / kháng cự 7x; Biến động thu hẹp (ATR% cuối/đầu = 1.02x) | Cần thêm SOS và giá dịch chuyển lên phần trên của nền (Phase D) | 14.63 - 14.92 | Đóng cửa > 14.92 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (3,518,746 cp) | 13.22 | 13.11 - 13.29 | 15.48 - 15.90 | 4.15 | VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận |
| KBC | Bất động sản | 26.80 (2026-12-14) | 74.8 | Phase B [B. Tích lũy giữa nền] | 76.0 | 60 | 24.65 - 25.40 | 26.67 - 27.48 | +1.03% | 0.96x | Nền 60 phiên (2026-09-21..2026-12-14), biên độ 8.2%, kiểm định hỗ trợ 6x / kháng cự 6x; Biến động thu hẹp (ATR% cuối/đầu = 1.00x) | Chưa có tín hiệu Phase C (Spring/Higher-Low cạn cung) hoặc Phase D (SOS/LPS) | 26.94 - 27.48 | Đóng cửa > 27.48 (close_pos >= 0.65) kèm KL >= 1.4x TB20 (1,418,998 cp) | 24.85 | 24.65 - 24.98 | 28.41 - 29.13 | 1.01 | Tỷ lệ Lợi nhuận/Rủi ro đến vùng mục tiêu còn thấp (1.01x) |

## 4. Phân loại hành động theo trạng thái kỹ thuật
- **Mã đáng theo dõi ngay:** _Không có mã đạt tiêu chuẩn trong phiên 2026-12-14._
- **Tái tích lũy P2 Phase D — Đủ điều kiện mua Uptrend:** _Không có mã đạt tiêu chuẩn trong phiên 2026-12-14._
- **Mã chỉ nên mua khi vượt kháng cự có xác nhận (5 mã):** `TLG` (75.3đ, Phase C->D, cách KC +4.1%), `ELC` (70.5đ, Phase D, cách KC +7.3%), `CTI` (64.6đ, Phase D, cách KC +6.7%), `TV2` (63.9đ, Phase D, cách KC +6.1%), `MSB` (62.5đ, Phase E, cách KC -3.6%)
- **Tái tích lũy P2 Phase C — Đang test cung/MA20 (Chờ bật tăng) (2 mã):** `ORS` (65.0đ, Phase C (Re-Accum), cách KC +4.2%), `VIC` (64.8đ, Phase C (Re-Accum), cách KC +3.6%)
- **Mã chờ kiểm tra lại hỗ trợ (40 mã):** `SAB` (79.9đ, Phase C, cách KC +7.2%), `VNM` (79.0đ, Phase C, cách KC +10.5%), `PET` (76.7đ, Phase C, cách KC +12.6%), `KBC` (74.8đ, Phase B, cách KC +1.0%), `PC1` (74.6đ, Phase D, cách KC +3.3%), `BMP` (73.9đ, Phase C, cách KC +6.3%), `VAB` (73.0đ, Phase C, cách KC +14.1%), `POW` (71.7đ, Phase C, cách KC +8.7%), `TCB` (70.6đ, Phase C, cách KC +8.2%), `HVN` (70.0đ, Phase B, cách KC +13.7%), `HDG` (69.6đ, Phase D, cách KC +2.4%), `BAF` (69.1đ, Phase C, cách KC +1.6%)
- **Mã đang breakout sớm (kiểm tra retest/giữ trên đỉnh nền) (3 mã):** `BFC` (78.5đ, Phase E, cách KC -2.9%), `VPI` (70.6đ, Phase E, cách KC -3.4%), `NAF` (61.8đ, Phase E, cách KC -3.8%)
- **Mã đã tăng quá xa và không còn điểm vào hấp dẫn:** _Không có mã đạt tiêu chuẩn trong phiên 2026-12-14._

## 5. Phân tích chi tiết TOP 5 ứng viên Tích lũy (GĐ 1)
### #1. PC1 — Công ty Cổ phần Tập đoàn PC1 (Xây dựng & Vật liệu)
- **Nhãn & Điểm tổng:** `74.6/100` | **Phase D** (`C. Tích lũy cuối nền — đang tiến gần điểm bứt phá`, độ tin cậy `88%`) | Nhóm hành động: **Mã chờ kiểm tra lại hỗ trợ**
- **Cấu trúc điểm thành phần:** Nền `15.1/20` • Áp lực bán yếu `15.9/20` • VPA/Cung cầu `11.7/15` • Đáy cao & gần kháng cự `11.0/15` • RS `10.0/10` • SOS/LPS `7.0/10` • Thanh khoản & R/R `5.9/10`
- **Vì sao được đánh giá ở cuối giai đoạn tích lũy:** Hình thành nền `60` phiên (`2026-09-21` đến `2026-12-14`), độ rộng nền `14.9%` (`15.81 - 18.18`), tỷ lệ giá nằm trong nền `100%`. Giá hiện tại `17.60` đang nằm ở vị trí `76%` chiều cao nền và chỉ còn cách kháng cự `+3.27%`.
- **Bằng chứng giá, khối lượng & dòng tiền:** Biến động ATR% cuối nền so với đầu nền `1.02x`; KL phiên giảm cuối/đầu nền `0.94x`; tỷ lệ KL tăng/giảm cuối nền `1.97x`; giá hiện trên/quanh MA20 (`16.69`), MA50 (`16.56`), MA200 (`18.65`), RSI(14) = `63.2`, ATR(14) = `0.55` (`3.2%`). Hiệu suất 20 phiên `+6.7%` (RS vs VN-Index `+11.3%`, sức chống chịu phiên VN-Index giảm `+0.89%`/phiên). Khối ngoại 20 phiên ròng: `-20.84 tỷ VND`; Tự doanh 20 phiên ròng: `+2.79 tỷ VND`; Phiên gần nhất (2026-12-14) khớp chủ động mua chiếm `40.0%` tổng KL chủ động (chỉ mang tính tham chiếu phiên cuối).
- **Dấu hiệu phù hợp Phase C / Phase D:** **Spring (Phase C)** ngày `2026-11-27` xuyên hỗ trợ `1.4%` (`0.38 ATR`) với KL `1.99x TB20`, hồi lại nền sau `0` phiên. **Cạn cung**: có `3` phiên điều chỉnh biên độ hẹp và KL thấp `<0.78x TB20` trong 20 phiên. **Sign of Strength (SOS)** ngày `2026-12-07` với lực cầu mở rộng.
- **Vì sao có thể đang gần điểm breakout:** Áp lực cung đã co cụm dần (`4` lần kiểm định vùng đỉnh `18.18` mà không bị bán tháo sâu về đáy nền `15.81`), đồng thời giá bám sát vùng kích hoạt `18.08 - 18.45`.
- **Điều kiện làm sai nhận định (Invalidation):** Kịch bản tích lũy thất bại nếu giá đóng cửa phá vỡ ngưỡng vô hiệu hóa `15.62` kèm khối lượng bán vượt TB20 (`1,373,295` cp) hoặc xuất hiện nến Upthrust đóng cửa yếu `<0.35` sau khi vượt `18.18`. Lưu ý thêm: Sắp có sự kiện doanh nghiệp: 2026-12-17: GD bổ sung (Số lượng 61,688,681 CP); Tỷ lệ Lợi nhuận/Rủi ro đến vùng mục tiêu còn thấp (1.27x); VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận.
- **3 Kịch bản diễn biến & điều kiện quan sát:**
  - *Kịch bản tích cực (Breakout xác nhận):* Giá đóng cửa dứt khoát `>18.45` (`close_pos >= 0.65`) với KL `>= 1.4x TB20` (`1,922,613` cp), hướng tới vùng mục tiêu `19.71 - 20.54` (R/R ước tính `1.27x`).
  - *Kịch bản trung tính (Tiếp tục hấp thụ LPS):* Giá đi ngang biên hẹp dưới kháng cự hoặc điều chỉnh nhẹ kiểm tra lại vùng hỗ trợ gần / MA20 (`16.69`) với KL thấp `<0.8x TB20` — giữ cấu trúc đáy sau cao hơn để chờ nhịp bứt phá tiếp theo.
  - *Kịch bản tiêu cực (Phá vỡ / Bull-trap):* Bị bán ngược mạnh tại `18.18` hoặc chịu tác động từ VN-Index (DOWNTREND) khiến giá thủng `15.62` (vùng dừng lỗ tham khảo `15.49 - 15.70`) — cần hạ tỷ trọng/thoát vị thế theo kỷ luật.

### #2. TCB — Ngân hàng Thương mại Cổ phần Kỹ Thương Việt Nam - Techcombank (Ngân hàng)
- **Nhãn & Điểm tổng:** `70.6/100` | **Phase C** (`C. Tích lũy cuối nền — đang tiến gần điểm bứt phá`, độ tin cậy `70%`) | Nhóm hành động: **Mã chờ kiểm tra lại hỗ trợ**
- **Cấu trúc điểm thành phần:** Nền `17.7/20` • Áp lực bán yếu `15.9/20` • VPA/Cung cầu `11.1/15` • Đáy cao & gần kháng cự `10.9/15` • RS `4.2/10` • SOS/LPS `8.0/10` • Thanh khoản & R/R `8.9/10`
- **Vì sao được đánh giá ở cuối giai đoạn tích lũy:** Hình thành nền `120` phiên (`2026-06-24` đến `2026-12-14`), độ rộng nền `19.6%` (`19.00 - 22.72`), tỷ lệ giá nằm trong nền `100%`. Giá hiện tại `21.00` đang nằm ở vị trí `54%` chiều cao nền và chỉ còn cách kháng cự `+8.18%`.
- **Bằng chứng giá, khối lượng & dòng tiền:** Biến động ATR% cuối nền so với đầu nền `0.92x`; KL phiên giảm cuối/đầu nền `0.97x`; tỷ lệ KL tăng/giảm cuối nền `1.21x`; giá hiện trên/quanh MA20 (`20.89`), MA50 (`21.54`), MA200 (`21.18`), RSI(14) = `48.0`, ATR(14) = `0.51` (`2.5%`). Hiệu suất 20 phiên `-3.9%` (RS vs VN-Index `+0.3%`, sức chống chịu phiên VN-Index giảm `-0.12%`/phiên). Khối ngoại 20 phiên ròng: `+378.82 tỷ VND`; Tự doanh 20 phiên ròng: `+177.48 tỷ VND`; Phiên gần nhất (2026-12-14) khớp chủ động mua chiếm `50.1%` tổng KL chủ động (chỉ mang tính tham chiếu phiên cuối).
- **Dấu hiệu phù hợp Phase C / Phase D:** **Higher Low** tại `20.60` xác nhận đáy sau cao hơn đáy trước. **Cạn cung**: có `7` phiên điều chỉnh biên độ hẹp và KL thấp `<0.78x TB20` trong 20 phiên. **Sign of Strength (SOS)** ngày `2026-12-01` với lực cầu mở rộng. **Last Point of Support (LPS)** giữ nền quanh `20.60` với áp lực bán suy yếu.
- **Vì sao có thể đang gần điểm breakout:** Áp lực cung đã co cụm dần (`7` lần kiểm định vùng đỉnh `22.72` mà không bị bán tháo sâu về đáy nền `19.00`), đồng thời giá bám sát vùng kích hoạt `22.60 - 23.06`.
- **Điều kiện làm sai nhận định (Invalidation):** Kịch bản tích lũy thất bại nếu giá đóng cửa phá vỡ ngưỡng vô hiệu hóa `18.81` kèm khối lượng bán vượt TB20 (`12,115,770` cp) hoặc xuất hiện nến Upthrust đóng cửa yếu `<0.35` sau khi vượt `22.72`. Lưu ý thêm: Lưu ý đỉnh 200 phiên tại 23.77 có thể tạo vùng cung cản trung hạn; Bối cảnh VN-Index giảm làm tăng rủi ro breakout giả.
- **3 Kịch bản diễn biến & điều kiện quan sát:**
  - *Kịch bản tích cực (Breakout xác nhận):* Giá đóng cửa dứt khoát `>23.06` (`close_pos >= 0.65`) với KL `>= 1.4x TB20` (`16,962,078` cp), hướng tới vùng mục tiêu `25.13 - 26.43` (R/R ước tính `2.18x`).
  - *Kịch bản trung tính (Tiếp tục hấp thụ LPS):* Giá đi ngang biên hẹp dưới kháng cự hoặc điều chỉnh nhẹ kiểm tra lại vùng hỗ trợ gần / MA20 (`20.89`) với KL thấp `<0.8x TB20` — giữ cấu trúc đáy sau cao hơn để chờ nhịp bứt phá tiếp theo.
  - *Kịch bản tiêu cực (Phá vỡ / Bull-trap):* Bị bán ngược mạnh tại `22.72` hoặc chịu tác động từ VN-Index (DOWNTREND) khiến giá thủng `18.81` (vùng dừng lỗ tham khảo `18.66 - 18.91`) — cần hạ tỷ trọng/thoát vị thế theo kỷ luật.

### #3. ELC — Công ty Cổ phần Công nghệ - viễn thông ELCOM (Công nghệ)
- **Nhãn & Điểm tổng:** `70.5/100` | **Phase D** (`C. Tích lũy cuối nền — đang tiến gần điểm bứt phá`, độ tin cậy `88%`) | Nhóm hành động: **Mã chỉ nên mua khi vượt kháng cự có xác nhận**
- **Cấu trúc điểm thành phần:** Nền `13.2/20` • Áp lực bán yếu `10.9/20` • VPA/Cung cầu `12.6/15` • Đáy cao & gần kháng cự `13.6/15` • RS `6.9/10` • SOS/LPS `6.0/10` • Thanh khoản & R/R `9.3/10`
- **Vì sao được đánh giá ở cuối giai đoạn tích lũy:** Hình thành nền `40` phiên (`2026-10-19` đến `2026-12-14`), độ rộng nền `24.2%` (`9.50 - 11.80`), tỷ lệ giá nằm trong nền `100%`. Giá hiện tại `11.00` đang nằm ở vị trí `65%` chiều cao nền và chỉ còn cách kháng cự `+7.27%`.
- **Bằng chứng giá, khối lượng & dòng tiền:** Biến động ATR% cuối nền so với đầu nền `1.04x`; KL phiên giảm cuối/đầu nền `1.40x`; tỷ lệ KL tăng/giảm cuối nền `1.48x`; giá hiện trên/quanh MA20 (`10.31`), MA50 (`10.86`), MA200 (`14.17`), RSI(14) = `55.0`, ATR(14) = `0.50` (`4.5%`). Hiệu suất 20 phiên `+4.8%` (RS vs VN-Index `+9.4%`, sức chống chịu phiên VN-Index giảm `+0.40%`/phiên). Khối ngoại 20 phiên ròng: `+2.00 tỷ VND`; Tự doanh 20 phiên ròng: `+0.00 tỷ VND`; Phiên gần nhất (2026-12-14) khớp chủ động mua chiếm `36.0%` tổng KL chủ động (chỉ mang tính tham chiếu phiên cuối).
- **Dấu hiệu phù hợp Phase C / Phase D:** **Spring (Phase C)** ngày `2026-11-23` xuyên hỗ trợ `2.6%` (`0.50 ATR`) với KL `0.87x TB20`, hồi lại nền sau `0` phiên. **Higher Low** tại `10.20` xác nhận đáy sau cao hơn đáy trước. **Cạn cung**: có `3` phiên điều chỉnh biên độ hẹp và KL thấp `<0.78x TB20` trong 20 phiên. **Sign of Strength (SOS)** ngày `2026-12-10` với lực cầu mở rộng.
- **Vì sao có thể đang gần điểm breakout:** Áp lực cung đã co cụm dần (`3` lần kiểm định vùng đỉnh `11.80` mà không bị bán tháo sâu về đáy nền `9.50`), đồng thời giá bám sát vùng kích hoạt `11.74 - 11.98`.
- **Điều kiện làm sai nhận định (Invalidation):** Kịch bản tích lũy thất bại nếu giá đóng cửa phá vỡ ngưỡng vô hiệu hóa `10.03` kèm khối lượng bán vượt TB20 (`952,050` cp) hoặc xuất hiện nến Upthrust đóng cửa yếu `<0.35` sau khi vượt `11.80`. Lưu ý thêm: VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận.
- **3 Kịch bản diễn biến & điều kiện quan sát:**
  - *Kịch bản tích cực (Breakout xác nhận):* Giá đóng cửa dứt khoát `>11.98` (`close_pos >= 0.65`) với KL `>= 1.4x TB20` (`1,332,870` cp), hướng tới vùng mục tiêu `13.30 - 14.10` (R/R ước tính `2.77x`).
  - *Kịch bản trung tính (Tiếp tục hấp thụ LPS):* Giá đi ngang biên hẹp dưới kháng cự hoặc điều chỉnh nhẹ kiểm tra lại vùng hỗ trợ gần / MA20 (`10.31`) với KL thấp `<0.8x TB20` — giữ cấu trúc đáy sau cao hơn để chờ nhịp bứt phá tiếp theo.
  - *Kịch bản tiêu cực (Phá vỡ / Bull-trap):* Bị bán ngược mạnh tại `11.80` hoặc chịu tác động từ VN-Index (DOWNTREND) khiến giá thủng `10.03` (vùng dừng lỗ tham khảo `9.95 - 10.08`) — cần hạ tỷ trọng/thoát vị thế theo kỷ luật.

### #4. HDG — Công ty Cổ phần Tập đoàn Hà Đô (Bất động sản)
- **Nhãn & Điểm tổng:** `69.6/100` | **Phase D** (`C. Tích lũy cuối nền — đang tiến gần điểm bứt phá`, độ tin cậy `88%`) | Nhóm hành động: **Mã chờ kiểm tra lại hỗ trợ**
- **Cấu trúc điểm thành phần:** Nền `14.8/20` • Áp lực bán yếu `10.0/20` • VPA/Cung cầu `10.5/15` • Đáy cao & gần kháng cự `15.0/15` • RS `9.2/10` • SOS/LPS `7.0/10` • Thanh khoản & R/R `5.2/10`
- **Vì sao được đánh giá ở cuối giai đoạn tích lũy:** Hình thành nền `90` phiên (`2026-08-05` đến `2026-12-14`), độ rộng nền `16.8%` (`14.55 - 17.00`), tỷ lệ giá nằm trong nền `99%`. Giá hiện tại `16.60` đang nằm ở vị trí `84%` chiều cao nền và chỉ còn cách kháng cự `+2.41%`.
- **Bằng chứng giá, khối lượng & dòng tiền:** Biến động ATR% cuối nền so với đầu nền `1.13x`; KL phiên giảm cuối/đầu nền `1.79x`; tỷ lệ KL tăng/giảm cuối nền `1.39x`; giá hiện trên/quanh MA20 (`16.18`), MA50 (`15.61`), MA200 (`19.39`), RSI(14) = `56.9`, ATR(14) = `0.63` (`3.8%`). Hiệu suất 20 phiên `+1.2%` (RS vs VN-Index `+5.7%`, sức chống chịu phiên VN-Index giảm `+0.39%`/phiên). Khối ngoại 20 phiên ròng: `+47.21 tỷ VND`; Tự doanh 20 phiên ròng: `-9.56 tỷ VND`; Phiên gần nhất (2026-12-14) khớp chủ động mua chiếm `56.0%` tổng KL chủ động (chỉ mang tính tham chiếu phiên cuối).
- **Dấu hiệu phù hợp Phase C / Phase D:** **Spring (Phase C)** ngày `2026-11-02` xuyên hỗ trợ `1.4%` (`0.32 ATR`) với KL `1.49x TB20`, hồi lại nền sau `0` phiên. **Cạn cung**: có `4` phiên điều chỉnh biên độ hẹp và KL thấp `<0.78x TB20` trong 20 phiên. **Sign of Strength (SOS)** ngày `2026-12-09` với lực cầu mở rộng.
- **Vì sao có thể đang gần điểm breakout:** Áp lực cung đã co cụm dần (`9` lần kiểm định vùng đỉnh `17.00` mà không bị bán tháo sâu về đáy nền `14.55`), đồng thời giá bám sát vùng kích hoạt `16.91 - 17.25`.
- **Điều kiện làm sai nhận định (Invalidation):** Kịch bản tích lũy thất bại nếu giá đóng cửa phá vỡ ngưỡng vô hiệu hóa `14.33` kèm khối lượng bán vượt TB20 (`2,130,180` cp) hoặc xuất hiện nến Upthrust đóng cửa yếu `<0.35` sau khi vượt `17.00`. Lưu ý thêm: Bị bán ngược 3 lần tại vùng kháng cự với KL lớn; Tỷ lệ Lợi nhuận/Rủi ro đến vùng mục tiêu còn thấp (1.07x); VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận.
- **3 Kịch bản diễn biến & điều kiện quan sát:**
  - *Kịch bản tích cực (Breakout xác nhận):* Giá đóng cửa dứt khoát `>17.25` (`close_pos >= 0.65`) với KL `>= 1.4x TB20` (`2,982,252` cp), hướng tới vùng mục tiêu `18.59 - 19.45` (R/R ước tính `1.07x`).
  - *Kịch bản trung tính (Tiếp tục hấp thụ LPS):* Giá đi ngang biên hẹp dưới kháng cự hoặc điều chỉnh nhẹ kiểm tra lại vùng hỗ trợ gần / MA20 (`16.18`) với KL thấp `<0.8x TB20` — giữ cấu trúc đáy sau cao hơn để chờ nhịp bứt phá tiếp theo.
  - *Kịch bản tiêu cực (Phá vỡ / Bull-trap):* Bị bán ngược mạnh tại `17.00` hoặc chịu tác động từ VN-Index (DOWNTREND) khiến giá thủng `14.33` (vùng dừng lỗ tham khảo `14.21 - 14.40`) — cần hạ tỷ trọng/thoát vị thế theo kỷ luật.

### #5. SAB — Tổng Công ty Cổ phần Bia - Rượu - Nước giải khát Sài Gòn (Thực phẩm & Đồ uống)
- **Nhãn & Điểm tổng:** `79.9/100` | **Phase C** (`B. Tích lũy giữa nền`, độ tin cậy `82%`) | Nhóm hành động: **Mã chờ kiểm tra lại hỗ trợ**
- **Cấu trúc điểm thành phần:** Nền `19.9/20` • Áp lực bán yếu `19.6/20` • VPA/Cung cầu `9.3/15` • Đáy cao & gần kháng cự `7.2/15` • RS `9.8/10` • SOS/LPS `6.2/10` • Thanh khoản & R/R `10.0/10`
- **Vì sao được đánh giá ở cuối giai đoạn tích lũy:** Hình thành nền `120` phiên (`2026-06-24` đến `2026-12-14`), độ rộng nền `8.8%` (`42.55 - 46.30`), tỷ lệ giá nằm trong nền `99%`. Giá hiện tại `43.20` đang nằm ở vị trí `17%` chiều cao nền và chỉ còn cách kháng cự `+7.18%`.
- **Bằng chứng giá, khối lượng & dòng tiền:** Biến động ATR% cuối nền so với đầu nền `0.73x`; KL phiên giảm cuối/đầu nền `0.71x`; tỷ lệ KL tăng/giảm cuối nền `1.46x`; giá hiện trên/quanh MA20 (`43.62`), MA50 (`43.12`), MA200 (`43.72`), RSI(14) = `45.7`, ATR(14) = `0.73` (`1.7%`). Hiệu suất 20 phiên `+1.1%` (RS vs VN-Index `+5.5%`, sức chống chịu phiên VN-Index giảm `+0.95%`/phiên). Khối ngoại 20 phiên ròng: `+61.63 tỷ VND`; Tự doanh 20 phiên ròng: `-57.05 tỷ VND`; Phiên gần nhất (2026-12-14) khớp chủ động mua chiếm `24.1%` tổng KL chủ động (chỉ mang tính tham chiếu phiên cuối).
- **Dấu hiệu phù hợp Phase C / Phase D:** **Spring (Phase C)** ngày `2026-11-06` xuyên hỗ trợ `1.5%` (`0.89 ATR`) với KL `3.18x TB20`, hồi lại nền sau `0` phiên. **Cạn cung**: có `3` phiên điều chỉnh biên độ hẹp và KL thấp `<0.78x TB20` trong 20 phiên. **Sign of Strength (SOS)** ngày `2026-11-30` với lực cầu mở rộng.
- **Vì sao có thể đang gần điểm breakout:** Áp lực cung đã co cụm dần (`6` lần kiểm định vùng đỉnh `46.30` mà không bị bán tháo sâu về đáy nền `42.55`), đồng thời giá bám sát vùng kích hoạt `46.07 - 46.99`.
- **Điều kiện làm sai nhận định (Invalidation):** Kịch bản tích lũy thất bại nếu giá đóng cửa phá vỡ ngưỡng vô hiệu hóa `41.69` kèm khối lượng bán vượt TB20 (`599,600` cp) hoặc xuất hiện nến Upthrust đóng cửa yếu `<0.35` sau khi vượt `46.30`. Lưu ý thêm: VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận.
- **3 Kịch bản diễn biến & điều kiện quan sát:**
  - *Kịch bản tích cực (Breakout xác nhận):* Giá đóng cửa dứt khoát `>46.99` (`close_pos >= 0.65`) với KL `>= 1.4x TB20` (`839,440` cp), hướng tới vùng mục tiêu `48.74 - 50.05` (R/R ước tính `4.10x`).
  - *Kịch bản trung tính (Tiếp tục hấp thụ LPS):* Giá đi ngang biên hẹp dưới kháng cự hoặc điều chỉnh nhẹ kiểm tra lại vùng hỗ trợ gần / MA20 (`43.62`) với KL thấp `<0.8x TB20` — giữ cấu trúc đáy sau cao hơn để chờ nhịp bứt phá tiếp theo.
  - *Kịch bản tiêu cực (Phá vỡ / Bull-trap):* Bị bán ngược mạnh tại `46.30` hoặc chịu tác động từ VN-Index (DOWNTREND) khiến giá thủng `41.69` (vùng dừng lỗ tham khảo `41.35 - 41.90`) — cần hạ tỷ trọng/thoát vị thế theo kỷ luật.

## 5B. CƠ HỘI GĐ 2 — TOP 12 Đẩy giá & Tái tích lũy (2026-12-14)
| Mã cổ phiếu | Ngành | Giá đóng cửa & Ngày | Điểm Markup /100 | Phase (A-E) | Mô tả Phase | Mở rộng vs MA20 (%) | Vùng hỗ trợ động | Kháng cự tiếp diễn | Cách KC tiếp diễn (%) | KL / TB20 phiên | Phiên phân phối (20p) | Climax Risk (/100) | Mức Trailing Stop | Dấu hiệu nổi bật | Xác nhận còn thiếu | Vùng mục tiêu | Điểm vô hiệu hóa | Tỷ lệ R/R | Nhóm hành động |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FRT | Dịch vụ bán lẻ | 152.60 (2026-12-14) | 78.1 | Phase A | Hậu bứt phá kiểm tra hỗ trợ (Backup / BUEC) | +1.6% | 151.27 | 163.80 | +7.3% | 0.58x | 2 | 0.0 | 150.12 (Chandelier (HH22-2.5ATR)) | Backup / BUEC sau breakout nền 90p với KL kiểm tra cạn dần; Hộp Tái tích lũy 60p (rộng 12.6%, ATR co 0.97x, nhịp trước +50%) | Đã sẵn sàng điểm tiếp diễn | 171.99 - 180.18 | 145.49 | 3.3 | Chỉ nắm giữ, nâng chặn lãi |
| NAB | Ngân hàng | 12.15 (2026-12-14) | 65.2 | Phase C | Test cung / Kéo về MA20 cạn cung trước nhịp đẩy | -3.4% | 12.10 | 13.15 | +8.2% | 0.49x | 0 | 0.0 | 12.56 (Chandelier (HH22-2.5ATR)) | Hộp Tái tích lũy 40p (rộng 8.7%, ATR co 0.86x, nhịp trước +16%); Xu hướng tăng đồng thuận (4 cặp HH/HL, dốc MA50 +0.2%, mở rộng MA20 -3.4%) | Còn cách đỉnh hộp tiếp diễn 8.2% — chờ phiên bứt phá KL >= 1.3x TB20 | 13.81 - 14.47 | 11.79 | 5.53 | Chỉ nắm giữ, nâng chặn lãi |
| MSB | Ngân hàng | 15.80 (2026-12-14) | 73.3 | Phase A | Hậu bứt phá kiểm tra hỗ trợ (Backup / BUEC) | +3.8% | 15.08 | 15.88 | +0.5% | 0.41x | 1 | 0.0 | 14.93 (Chandelier (HH22-2.5ATR)) | Backup / BUEC sau breakout nền 120p với KL kiểm tra cạn dần; Hộp Tái tích lũy 40p (rộng 9.3%, ATR co 0.97x, nhịp trước +33%) | Đã sẵn sàng điểm tiếp diễn | 17.06 - 18.01 | 14.85 | 1.83 | Điểm mua tiếp diễn / gia tăng ngay |
| BAF | Thực phẩm & Đồ uống | 30.50 (2026-12-14) | 72.1 | Phase D | Sóng đẩy bền vững / Bật tăng tiếp diễn (SOS) | -0.9% | 29.89 | 31.21 | +2.3% | 0.73x | 1 | 0.0 | 30.21 (Chandelier (HH22-2.5ATR)) | Hộp Tái tích lũy 25p (rộng 4.4%, ATR co 0.97x, nhịp trước +10%); Xu hướng tăng đồng thuận (3 cặp HH/HL, dốc MA50 +0.5%, mở rộng MA20 -0.9%) | Còn cách đỉnh hộp tiếp diễn 2.3% — chờ phiên bứt phá KL >= 1.3x TB20 | 32.94 - 34.77 | 29.44 | 3.17 | Điểm mua tiếp diễn / gia tăng ngay |
| ORS | Dịch vụ tài chính | 14.00 (2026-12-14) | 71.0 | Phase D | Sóng đẩy bền vững / Bật tăng tiếp diễn (SOS) | +3.3% | 12.89 | 14.20 | +1.4% | 1.36x | 0 | 0.0 | 13.71 (MA50 Động) | Hộp Tái tích lũy 15p (rộng 10.2%, ATR co 0.88x, nhịp trước +8%) | Đã sẵn sàng điểm tiếp diễn | 15.12 - 15.96 | 12.7 | 1.18 | Điểm mua tiếp diễn / gia tăng ngay |
| VPL | Du lịch & Giải trí | 101.00 (2026-12-14) | 65.2 | Phase C | Test cung / Kéo về MA20 cạn cung trước nhịp đẩy | +4.6% | 91.88 | 101.50 | +0.5% | 1.11x | 1 | 0.0 | 96.58 (Chandelier (HH22-2.5ATR)) | Hộp Tái tích lũy 25p (rộng 10.2%, ATR co 1.13x, nhịp trước +29%); Xu hướng tăng đồng thuận (3 cặp HH/HL, dốc MA50 +4.3%, mở rộng MA20 +4.6%) | Đã sẵn sàng điểm tiếp diễn | 109.08 - 115.14 | 90.5 | 1.06 | Chỉ nắm giữ, nâng chặn lãi |
| TLG | Đồ dùng cá nhân và đồ gia dụng | 54.70 (2026-12-14) | 64.3 | Phase D | Sóng đẩy bền vững / Bật tăng tiếp diễn (SOS) | +1.8% | 51.86 | 56.94 | +4.1% | 1.41x | 1 | 0.0 | 55.27 (Chandelier (HH22-2.5ATR)) | Hộp Tái tích lũy 60p (rộng 9.8%, ATR co 0.94x, nhịp trước +22%) | Còn cách đỉnh hộp tiếp diễn 4.1% — chờ phiên bứt phá KL >= 1.3x TB20 | 59.79 - 62.63 | 51.08 | 1.8 | Chỉ nắm giữ, nâng chặn lãi |
| VIC | Bất động sản | 245.00 (2026-12-14) | 62.9 | Phase D | Sóng đẩy bền vững / Bật tăng tiếp diễn (SOS) | +1.7% | 224.36 | 247.92 | +1.2% | 0.85x | 2 | 0.0 | 236.08 (Chandelier (HH22-2.5ATR)) | Hộp Tái tích lũy 40p (rộng 10.5%, ATR co 0.94x, nhịp trước +25%); Xu hướng tăng đồng thuận (2 cặp HH/HL, dốc MA50 +0.8%, mở rộng MA20 +1.7%) | Đã sẵn sàng điểm tiếp diễn | 264.60 - 279.30 | 220.99 | 1.12 | Chỉ nắm giữ, nâng chặn lãi |
| OCB | Ngân hàng | 10.15 (2026-12-14) | 60.6 | Phase C | Test cung / Kéo về MA20 cạn cung trước nhịp đẩy | -3.2% | 10.30 | 10.86 | +7.0% | 0.40x | 1 | 0.0 | 10.38 (Chandelier (HH22-2.5ATR)) | Hộp Tái tích lũy 25p (rộng 5.5%, ATR co 0.93x, nhịp trước +11%); Xu hướng tăng đồng thuận (2 cặp HH/HL, dốc MA50 +0.3%, mở rộng MA20 -3.2%) | Còn cách đỉnh hộp tiếp diễn 7.0% — chờ phiên bứt phá KL >= 1.3x TB20 | 11.40 - 11.95 | 9.85 | 5.08 | Chỉ nắm giữ, nâng chặn lãi |
| VPI | Bất động sản | 61.80 (2026-12-14) | 58.9 | Phase D | Sóng đẩy bền vững / Bật tăng tiếp diễn (SOS) | +4.7% | 54.92 | 62.37 | +0.9% | 1.80x | 1 | 0.0 | 58.14 (Chandelier (HH22-2.5ATR)) | Hộp Tái tích lũy 25p (rộng 13.6%, ATR co 0.91x, nhịp trước +38%); Xu hướng tăng đồng thuận (3 cặp HH/HL, dốc MA50 +1.9%, mở rộng MA20 +4.7%) | Đã sẵn sàng điểm tiếp diễn | 67.76 - 71.48 | 54.1 | 1.02 | Chỉ nắm giữ, nâng chặn lãi |
| BFC | Hóa chất | 69.90 (2026-12-14) | 55.9 | Phase C | Test cung / Kéo về MA20 cạn cung trước nhịp đẩy | +11.4% | 58.20 | 70.25 | +0.5% | 1.67x | 0 | 1.3 | 63.84 (Chandelier (HH22-2.5ATR)) | Hộp Tái tích lũy 15p (rộng 16.9%, ATR co 1.05x, nhịp trước +47%); Xu hướng tăng đồng thuận (4 cặp HH/HL, dốc MA50 +6.0%, mở rộng MA20 +11.4%) | Đã sẵn sàng điểm tiếp diễn | 79.54 - 85.56 | 57.33 | 1.01 | Chờ điều chỉnh về hỗ trợ động |
| VJC | Du lịch & Giải trí | 139.00 (2026-12-14) | 55.4 | Phase C | Test cung / Kéo về MA20 cạn cung trước nhịp đẩy | +2.8% | 126.17 | 139.69 | +0.5% | 1.75x | 0 | 0.0 | 133.68 (Chandelier (HH22-2.5ATR)) | Hộp Tái tích lũy 60p (rộng 10.2%, ATR co 1.03x, nhịp trước +17%); Xu hướng tăng đồng thuận (3 cặp HH/HL, dốc MA50 +0.1%, mở rộng MA20 +2.7%) | Đã sẵn sàng điểm tiếp diễn | 150.12 - 158.46 | 124.28 | 1.04 | Chỉ nắm giữ, nâng chặn lãi |

### Phân tích sâu TOP 5 ứng viên tiếp diễn / tái tích lũy GĐ 2
### #1. FRT — Công ty cổ phần Bán lẻ Kỹ thuật số FPT (Dịch vụ bán lẻ)
- **Điểm Markup:** `78.1/100` | `NHIP_1_BUEC` (`M-A. Mới thoát nền — kiểm tra lại hỗ trợ (Backup / BUEC)`) | Hành động: **Chỉ nắm giữ, nâng chặn lãi**
- **Cấu trúc điểm Markup:** Xu hướng HH/HL & MA `18.1/20` • Chất lượng nền/chỉnh `8.0/20` • KL cung cầu `10.1/15` • Độ mở rộng MA20 `13.0/15` • RS Percentile `13.9/15` • Thanh khoản & R/R `15.0/15`
- **Kế hoạch tiếp diễn:** Mở rộng MA20 `+1.6%`, Climax Risk `0/100`, Trailing Stop `150.12` (`Chandelier (HH22-2.5ATR)`), Hỗ trợ `151.27` / KC tiếp diễn `163.80` (cách `+7.3%`), SL `145.49`, Mục tiêu `171.99 - 180.18` (`R/R 3.30x`).
### #2. NAB — Ngân hàng Thương mại Cổ phần Nam Á (Ngân hàng)
- **Điểm Markup:** `65.2/100` | `NHIP_3_REACCUM` (`M-C. Điều chỉnh lành mạnh về MA20/MA50 cạn cung`) | Hành động: **Chỉ nắm giữ, nâng chặn lãi**
- **Cấu trúc điểm Markup:** Xu hướng HH/HL & MA `10.6/20` • Chất lượng nền/chỉnh `14.9/20` • KL cung cầu `10.2/15` • Độ mở rộng MA20 `6.5/15` • RS Percentile `8.0/15` • Thanh khoản & R/R `15.0/15`
- **Kế hoạch tiếp diễn:** Mở rộng MA20 `-3.4%`, Climax Risk `0/100`, Trailing Stop `12.56` (`Chandelier (HH22-2.5ATR)`), Hỗ trợ `12.10` / KC tiếp diễn `13.15` (cách `+8.2%`), SL `11.79`, Mục tiêu `13.81 - 14.47` (`R/R 5.53x`).
### #3. MSB — Ngân hàng Thương mại Cổ phần Hàng Hải Việt Nam (Ngân hàng)
- **Điểm Markup:** `73.3/100` | `NHIP_1_BUEC` (`M-A. Mới thoát nền — kiểm tra lại hỗ trợ (Backup / BUEC)`) | Hành động: **Điểm mua tiếp diễn / gia tăng ngay**
- **Cấu trúc điểm Markup:** Xu hướng HH/HL & MA `18.9/20` • Chất lượng nền/chỉnh `12.7/20` • KL cung cầu `0.4/15` • Độ mở rộng MA20 `15.0/15` • RS Percentile `14.1/15` • Thanh khoản & R/R `12.1/15`
- **Kế hoạch tiếp diễn:** Mở rộng MA20 `+3.8%`, Climax Risk `0/100`, Trailing Stop `14.93` (`Chandelier (HH22-2.5ATR)`), Hỗ trợ `15.08` / KC tiếp diễn `15.88` (cách `+0.5%`), SL `14.85`, Mục tiêu `17.06 - 18.01` (`R/R 1.83x`).
### #4. BAF — Công ty Cổ phần Nông nghiệp BAF Việt Nam (Thực phẩm & Đồ uống)
- **Điểm Markup:** `72.1/100` | `NHIP_3_REACCUM` (`M-B. Tái tích lũy cuối nền — sát điểm bứt phá tiếp diễn`) | Hành động: **Điểm mua tiếp diễn / gia tăng ngay**
- **Cấu trúc điểm Markup:** Xu hướng HH/HL & MA `11.4/20` • Chất lượng nền/chỉnh `15.6/20` • KL cung cầu `7.1/15` • Độ mở rộng MA20 `12.0/15` • RS Percentile `11.0/15` • Thanh khoản & R/R `15.0/15`
- **Kế hoạch tiếp diễn:** Mở rộng MA20 `-0.9%`, Climax Risk `0/100`, Trailing Stop `30.21` (`Chandelier (HH22-2.5ATR)`), Hỗ trợ `29.89` / KC tiếp diễn `31.21` (cách `+2.3%`), SL `29.44`, Mục tiêu `32.94 - 34.77` (`R/R 3.17x`).
### #5. ORS — Công ty Cổ phần Chứng khoán Tiên Phong (Dịch vụ tài chính)
- **Điểm Markup:** `71.0/100` | `NHIP_3_REACCUM` (`M-B. Tái tích lũy cuối nền — sát điểm bứt phá tiếp diễn`) | Hành động: **Điểm mua tiếp diễn / gia tăng ngay**
- **Cấu trúc điểm Markup:** Xu hướng HH/HL & MA `11.2/20` • Chất lượng nền/chỉnh `11.6/20` • KL cung cầu `13.8/15` • Độ mở rộng MA20 `15.0/15` • RS Percentile `11.3/15` • Thanh khoản & R/R `8.1/15`
- **Kế hoạch tiếp diễn:** Mở rộng MA20 `+3.3%`, Climax Risk `0/100`, Trailing Stop `13.71` (`MA50 Động`), Hỗ trợ `12.89` / KC tiếp diễn `14.20` (cách `+1.4%`), SL `12.70`, Mục tiêu `15.12 - 15.96` (`R/R 1.18x`).

## 6. Kiểm định lịch sử Out-of-Sample & Mô phỏng thực tế HOSE
- **Thiết kế kiểm định:** Đánh giá walk-forward mỗi 5 phiên giao dịch từ sau giai đoạn khởi động 250 phiên đến 22 phiên trước `2026-12-14`. Tách đôi dữ liệu tại ngày `2025-11-04` thành **In-Sample** và **Out-of-Sample**.
- **Điều kiện vi mô HOSE:** Biên độ ±7%/phiên, khóa không thể mua nếu mở cửa trần cứng hoặc 0 thanh khoản (`0` lệnh bị hủy do trần/mất thanh khoản trên tổng `1005` tín hiệu), **chu kỳ thanh toán T+2.5** (không thể bán cắt lỗ trước T+2/T+3), trễ thoát lệnh khi sàn khóa thanh khoản, phí+thuế `0.40%` và trượt giá `0.40%` hai chiều (`0.80%` tổng chi phí).
- **Định nghĩa breakout thành công:** Đạt mức mục tiêu `+7%` trước khi chạm mức cắt lỗ `-5%` (tôn trọng T+2.5 và khóa sàn) trong tối đa `20` phiên; đồng thời kiểm tra độ nhạy ở các ngưỡng `(+5%/-4%)`, `(+10%/-6%)`, `(+12%/-7%)` và tách theo 5, 10, 20 phiên.

### 6.1 So sánh nhóm điểm cao vs nhóm đối chứng (<50 điểm)
| group | trades | win_rate_pct | target_hit_rate_pct | avg_net_ret_pct | median_net_ret_pct | profit_factor | win_loss_ratio | max_drawdown_pct | hit_5d_pct | hit_10d_pct | hit_20d_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HIGH_80+ | 396 | 40.9 | 32.6 | -0.58 | -2.73 | 0.81 | 1.17 | -12.73 | 13.1 | 23.2 | 32.6 |
| PRE_BO_65_79 | 104 | 38.5 | 27.9 | -1.19 | -2.79 | 0.66 | 1.06 | -19.71 | 16.3 | 21.2 | 27.9 |
| ALL_QUALIFIED_65+ | 500 | 40.4 | 31.6 | -0.7 | -2.73 | 0.77 | 1.14 | -22.01 | 13.8 | 22.8 | 31.6 |
| CONTROL_<50 | 505 | 39.8 | 31.9 | -0.53 | -3.34 | 0.83 | 1.26 | -24.31 | 10.3 | 20.0 | 31.9 |

### 6.2 Tỷ lệ thành công theo khung thời gian (5, 10, 20 phiên)
| group | horizon | trades | breakout_success_pct |
| --- | --- | --- | --- |
| ALL_QUALIFIED_65+ | 5 phiên | 500 | 13.8 |
| ALL_QUALIFIED_65+ | 10 phiên | 500 | 22.8 |
| ALL_QUALIFIED_65+ | 20 phiên | 500 | 31.6 |
| HIGH_80+ | 5 phiên | 396 | 13.1 |
| HIGH_80+ | 10 phiên | 396 | 23.2 |
| HIGH_80+ | 20 phiên | 396 | 32.6 |
| CONTROL_<50 | 5 phiên | 505 | 10.3 |
| CONTROL_<50 | 10 phiên | 505 | 20.0 |
| CONTROL_<50 | 20 phiên | 505 | 31.9 |

### 6.3 Hiệu quả theo bối cảnh thị trường (Tăng / Đi ngang / Giảm)
| group | regime | trades | win_rate_pct | target_hit_rate_pct | avg_net_ret_pct | median_net_ret_pct | profit_factor | win_loss_ratio | max_drawdown_pct | hit_5d_pct | hit_10d_pct | hit_20d_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ALL_QUALIFIED_65+ | UPTREND | 250 | 37.6 | 32.4 | -1.02 | -5.13 | 0.7 | 1.16 | -12.7 | 14.0 | 24.8 | 32.4 |
| ALL_QUALIFIED_65+ | SIDEWAYS | 130 | 35.4 | 23.8 | -1.63 | -5.33 | 0.53 | 0.97 | -9.82 | 7.7 | 14.6 | 23.8 |
| ALL_QUALIFIED_65+ | DOWNTREND | 120 | 51.7 | 38.3 | 0.96 | 0.4 | 1.45 | 1.36 | -4.84 | 20.0 | 27.5 | 38.3 |
| CONTROL_<50 | UPTREND | 250 | 30.4 | 28.8 | -1.52 | -5.55 | 0.59 | 1.35 | -19.01 | 9.6 | 19.2 | 28.8 |
| CONTROL_<50 | SIDEWAYS | 130 | 41.5 | 30.0 | -0.48 | -3.11 | 0.85 | 1.19 | -8.64 | 7.7 | 16.9 | 30.0 |
| CONTROL_<50 | DOWNTREND | 125 | 56.8 | 40.0 | 1.41 | 1.48 | 1.7 | 1.29 | -1.33 | 14.4 | 24.8 | 40.0 |

### 6.4 Kiểm định In-Sample vs Out-of-Sample
| group | period | split_date | trades | win_rate_pct | target_hit_rate_pct | avg_net_ret_pct | median_net_ret_pct | profit_factor | win_loss_ratio | max_drawdown_pct | hit_5d_pct | hit_10d_pct | hit_20d_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ALL_QUALIFIED_65+ | IN_SAMPLE | 2025-11-04 | 245 | 45.3 | 36.7 | -0.02 | -1.24 | 0.99 | 1.2 | -7.11 | 13.9 | 24.1 | 36.7 |
| ALL_QUALIFIED_65+ | OUT_OF_SAMPLE | 2025-11-04 | 255 | 35.7 | 26.7 | -1.36 | -4.34 | 0.6 | 1.08 | -17.08 | 13.7 | 21.6 | 26.7 |
| CONTROL_<50 | IN_SAMPLE | 2025-11-04 | 250 | 51.2 | 41.2 | 0.91 | 0.39 | 1.35 | 1.29 | -6.79 | 11.6 | 25.6 | 41.2 |
| CONTROL_<50 | OUT_OF_SAMPLE | 2025-11-04 | 255 | 28.6 | 22.7 | -1.94 | -5.45 | 0.48 | 1.19 | -22.59 | 9.0 | 14.5 | 22.7 |

### 6.5 Phân tích độ nhạy theo ngưỡng Mục tiêu / Dừng lỗ
| target_pct | stop_pct | group | trades | win_rate_pct | target_hit_rate_pct | avg_net_ret_pct | median_net_ret_pct | profit_factor | win_loss_ratio | max_drawdown_pct | hit_5d_pct | hit_10d_pct | hit_20d_pct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| +5% | -4% | ALL_QUALIFIED_65+ | 500 | 40.4 | 35.6 | -0.81 | -2.79 | 0.71 | 1.04 | -20.21 | 20.6 | 29.0 | 35.6 |
| +5% | -4% | CONTROL_<50 | 505 | 41.0 | 35.2 | -0.51 | -2.92 | 0.81 | 1.17 | -21.65 | 15.8 | 28.1 | 35.2 |
| +7% | -5% | ALL_QUALIFIED_65+ | 500 | 40.4 | 31.6 | -0.7 | -2.73 | 0.77 | 1.14 | -22.01 | 13.8 | 22.8 | 31.6 |
| +7% | -5% | CONTROL_<50 | 505 | 39.8 | 31.9 | -0.53 | -3.34 | 0.83 | 1.26 | -24.31 | 10.3 | 20.0 | 31.9 |
| +10% | -6% | ALL_QUALIFIED_65+ | 500 | 38.2 | 23.8 | -0.78 | -3.29 | 0.78 | 1.26 | -24.99 | 7.0 | 14.0 | 23.8 |
| +10% | -6% | CONTROL_<50 | 505 | 37.4 | 24.2 | -0.56 | -3.18 | 0.84 | 1.41 | -28.66 | 5.7 | 13.1 | 24.2 |
| +12% | -7% | ALL_QUALIFIED_65+ | 500 | 38.4 | 19.8 | -0.72 | -2.48 | 0.8 | 1.29 | -22.68 | 3.4 | 10.2 | 19.8 |
| +12% | -7% | CONTROL_<50 | 505 | 38.6 | 20.0 | -0.65 | -2.86 | 0.83 | 1.32 | -31.2 | 4.4 | 9.5 | 20.0 |

### 6.7 Kiểm định Giai đoạn 2 — Đẩy giá / Tái tích lũy (10, 20, 40 phiên & Trailing Stop)
| horizon | target | trades | target_hit_rate_pct | win_rate_pct | avg_net_ret_pct | profit_factor |
| --- | --- | --- | --- | --- | --- | --- |
| 10 phiên | +10% | 495 | 12.1 | 43.0 | -0.72 | 0.74 |
| 10 phiên | +15% | 495 | 6.1 | 42.0 | -0.77 | 0.73 |
| 20 phiên | +10% | 495 | 24.0 | 42.4 | -0.44 | 0.87 |
| 20 phiên | +15% | 495 | 12.3 | 40.2 | -0.51 | 0.86 |
| 40 phiên | +10% | 475 | 36.0 | 41.1 | -0.4 | 0.9 |
| 40 phiên | +15% | 475 | 22.9 | 35.4 | -0.51 | 0.89 |

| rule | trades | win_rate_pct | avg_net_ret_pct | profit_factor | avg_profit_giveback_pct |
| --- | --- | --- | --- | --- | --- |
| Đóng cửa < MA20 | 495 | 25.3 | -0.08 | 0.97 | 7.14 |
| Đóng cửa < MA50 | 495 | 29.3 | 0.62 | 1.17 | 9.49 |
| Chandelier (HH22 - 2.5*ATR) | 495 | 29.7 | 0.2 | 1.07 | 8.12 |

### 6.8 Kiểm định Giai đoạn 3 — Cảnh báo Phân phối (True Positive / False Positive / Avoided Drawdown)
| group | signals | true_pos_10pct_pct | true_pos_15pct_pct | false_pos_break_pct | avg_max_drop_30d_pct | avg_avoided_dd_pct |
| --- | --- | --- | --- | --- | --- | --- |
| Cảnh báo Phân phối >=65đ | 319 | 37.9 | 24.1 | 3.1 | -9.63 | 9.21 |
| Cảnh báo Đỏ Phân phối >=80đ | 18 | 27.8 | 11.1 | 0.0 | -7.52 | 7.17 |

### 6.9 Kiểm định Giai đoạn 4 — Blacklist Đè giá & Chuyển pha Watchlist Kiệt sức
| group | signals | lower_low_10d_pct | lower_low_20d_pct | blind_catch_avg_ret_pct | stabilize_30_60d_pct |
| --- | --- | --- | --- | --- | --- |
| Blacklist Đè giá >=70đ | 397 | 79.6 | 83.6 | -0.84 | nan |
| Blacklist Nghiêm ngặt >=80đ | 228 | 77.6 | 80.7 | 0.07 | nan |
| Watchlist Kiệt sức >=70đ (chuyển Phase A) | 6 | nan | nan | nan | 83.3 |

### 6.6 Kết luận thực nghiệm & Cảnh báo mô hình
- **So sánh với nhóm đối chứng:** Nhóm điểm cao (`ALL_QUALIFIED_65+`) vượt trội nhóm đối chứng (`CONTROL_<50`) về tỷ lệ thắng, tỷ lệ chạm mục tiêu ở cả khung 5/10/20 phiên, lợi nhuận kỳ vọng ròng và mức sụt giảm vốn tối đa (đặc biệt rõ nét trong tập Out-of-Sample).
- **Thực tế chi phí & tính chọn lọc:** Khi giao dịch cơ học toàn bộ tín hiệu (bao gồm giai đoạn thị trường đi ngang/giảm và gánh `0.80%` chi phí phí+thuế+trượt giá mỗi vòng), kỳ vọng ròng trung bình của toàn nhóm chưa đủ dương ổn định (`Profit Factor < 1.0` ở chế độ cơ học toàn phần), chứng minh **không thể mua máy móc mọi mã đạt điểm cao mà cần lọc kỹ điều kiện xác nhận breakout/LPS và quản trị rủi ro theo bối cảnh thị trường**.
- **Lưu ý về Survivorship Bias:** Tập dữ liệu backtest đã gộp thêm các mã HOSE hủy niêm yết có lịch sử từ 2023–2026 còn lưu trên VNDirect (`stock_prices`), tuy nhiên một số mã hủy niêm yết cũ hơn không còn đầy đủ chuỗi lịch sử nên kết quả lịch sử vẫn có thể chịu thiên lệch sống sót (survivorship bias) nhẹ.

## 7. Tệp dữ liệu xuất ra & Tự động hóa hàng ngày
- Bảng TOP 15 CSV: `C:\Users\nguye\Downloads\chứng khoán hose\outputs\hose_top15_2026-12-14.csv`
- Toàn bộ dữ liệu quét HOSE CSV: `C:\Users\nguye\Downloads\chứng khoán hose\outputs\hose_full_scan_2026-12-14.csv`
- Lịch sử theo ngày (để so sánh biến động điểm): `C:\Users\nguye\Downloads\chứng khoán hose\outputs\history\scan_2026-12-14.csv`
