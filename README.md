# HOSE Wyckoff Accumulation & Pre-Breakout Quantitative Scanner

Hệ thống quét định lượng toàn bộ cổ phiếu niêm yết trên sàn **HOSE** theo phương pháp **Wyckoff Accumulation (Phase A–E)**, **Volume Price Analysis (VPA)**, **Relative Strength (VN-Index & Ngành ICB)**, giao diện web tương tác kèm biểu đồ chia Phase và mô phỏng kiểm định **Out-of-Sample** tôn trọng quy tắc vi mô thị trường Việt Nam (`±7%/phiên`, `T+2.5`, khóa trần/sàn, thanh khoản và chi phí giao dịch).

## Cấu trúc mô-đun
- `config.py` — Cấu hình ngưỡng thanh khoản, cửa sổ nền (`40, 60, 90, 120` phiên), trọng số 100 điểm và tham số thị trường HOSE.
- `data_provider.py` — Thu thập và cache dữ liệu gia tăng (incremental Parquet cache) từ **VNDirect FinInfo v4** và **SSI iBoard**.
- `data_cleaning.py` — Chuẩn hóa OHLC điều chỉnh chia tách/cổ tức (`adOpen/adHigh/adLow/adClose`) và giá thực tế, gộp dòng tiền ngoại/tự doanh và loại mã chưa đủ 250 phiên.
- `indicator_engine.py` — Tính chỉ báo nhân quả (`MA20/50/100/200`, `ATR(14)`, `RSI(14)`, `OBV`, `ADL`, `RS vs VN-Index`, xếp hạng ngành ICB Level 2 và bối cảnh `VN-Index/VN30`).
- `accumulation_detector.py` — Thử nghiệm đa cửa sổ `40/60/90/120` phiên, xác định vùng hỗ trợ/kháng cự nền, độ thu hẹp biến động & khối lượng.
- `phase_classifier.py` — Đánh giá bằng chứng từng Phase A, B, C (Spring / Higher-Low cạn cung), D (SOS / LPS), E (Breakout sớm / mở rộng / thất bại) và gắn nhãn `A..F` cùng cờ `PRE-BREAKOUT`.
- `risk_engine.py` — Phát hiện rủi ro phân phối, gãy nền, thanh khoản thấp, sự kiện doanh nghiệp cận ngày và thiết lập mức kích hoạt/vô hiệu hóa/dừng lỗ/mục tiêu/R:R.
- `scoring_engine.py` — Hệ thống chấm điểm định lượng 100 điểm (`20 + 20 + 15 + 15 + 10 + 10 + 10`) và phân nhóm 4 trạng thái hành động.
- `backtesting.py` — Kiểm định walk-forward In-Sample vs Out-of-Sample, so sánh với nhóm đối chứng `<50` điểm, phân rã theo khung `5/10/20` phiên, bối cảnh thị trường và lưới độ nhạy.
- `report_generator.py` & `run_scanner.py` — Xuất CSV TOP 15 (20 cột), CSV toàn sàn, snapshot lịch sử theo ngày và báo cáo Markdown.
- `chart_engine.py` & `web_app.py` — Máy chủ web FastAPI và bộ trích xuất biểu đồ chia Phase A–E.
- `export_static.py` & `.github/workflows/daily_scan_deploy.yml` — Đóng gói web tĩnh vào `./site` và tự động quét + deploy lên **GitHub Pages** lúc `15:30` mỗi ngày giao dịch (Thứ 2–Thứ 6).

## Chạy cục bộ (Đầy đủ tính năng động)
```bash
pip install -r requirements.txt

# 1. Chạy giao diện web (http://127.0.0.1:8000)
python -m uvicorn web_app:app --host 127.0.0.1 --port 8000

# 2. Chạy quét CLI + backtest
python run_scanner.py

# 3. Xuất gói web tĩnh (tự thử bằng http.server)
python export_static.py
python -m http.server 8099 --directory site

# 4. Chạy kiểm thử tự động
python -m pytest -v
```

## Đưa lên mạng miễn phí qua GitHub Pages + GitHub Actions (0 đồng, 24/7)
1. Tạo 1 repository mới trên tài khoản GitHub của bạn (có thể để **Public** để không giới hạn phút chạy GitHub Actions).
2. Tải toàn bộ mã nguồn dự án (không cần tải `data/cache`, `outputs`, `site` vì đã có `.gitignore` và workflow sẽ tự tạo trên GitHub) lên nhánh `main`.
3. Vào **Settings → Pages → Build and deployment → Source**, chọn **`GitHub Actions`**.
4. Vào tab **Actions**, chọn workflow **Daily HOSE Wyckoff Scan & GitHub Pages Deploy** (tự động chạy mỗi khi push lên `main` và tự quét lại lúc `15:30` giờ Việt Nam Thứ 2–Thứ 6). Sau ~3 phút sẽ có link công khai dạng `https://<tên-github>.github.io/<tên-repo>/`.
