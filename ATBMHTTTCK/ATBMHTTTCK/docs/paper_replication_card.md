# Phiếu tái lập bài báo

**Bài báo:** R. S. John, D. von Winterfeldt, L. Blancas, I. Maya (2026). *Benefit–cost–risk analysis of cybersecurity R&D.* Journal of Cybersecurity 12(1), tyag009. DOI 10.1093/cybsec/tyag009. Open access, CC BY 4.0.
**Trạng thái phiếu:** soạn từ bản HTML toàn văn; **bạn phải đối chiếu lại với PDF** trước khi nộp (đặc biệt các công thức bị mất định dạng khi trích: công thức (3) của C_S).

## 1. Bài toán
Ước lượng lợi ích – chi phí – rủi ro (BCRA) của 2 dự án R&D an ninh mạng của DHS: FREYJA (tự động hóa phát hiện/phân tích mã độc) và SIGYN (phát hiện lỗ hổng). Câu hỏi: ROI/BCR là bao nhiêu khi lợi ích là *rủi ro tránh được* rất bất định và dự án còn ở TRL thấp.

## 2. Giả định chính
1. Dự án chuyển giao & sử dụng thành công (chỉ sau đó mới chiết khấu theo xác suất thành công / tính xác suất hòa vốn).
2. Tham số do chuyên gia (SME, Sandia) đưa ra, phân phối tam giác, **độc lập** với nhau.
3. Lạm phát tương lai ≈ tỷ lệ chiết khấu => không chiết khấu chi phí/lợi ích tương lai.
4. Chi phí 1 vụ khai thác lấy theo dữ liệu tống tiền lịch sử (≈ 1M USD most likely).
5. Công cụ vẫn hiệu quả trong 5 năm.

## 3. Pipeline (7 bước của CREATE)
nền tảng dự án -> baseline -> chi phí (có rủi ro chi phí) -> lợi ích -> bất định (khoảng, phân phối, độ nhạy, Monte Carlo) -> net benefit / BCR / ROI -> chiết khấu theo xác suất chuyển giao (hoặc break-even).

## 4. Dữ liệu
Không có dataset công khai: ước lượng SME (Sandia), ngân sách DHS FY22, hệ số lạm phát BLS, hệ số phụ cấp OMB A-76. Tham chiếu "[24] Sandia 2023" là ghi chú nội bộ -> **không tái lập được số liệu gốc**.

## 5. Metric
Net benefit, benefit–cost ratio, ROI, sai số chuẩn Monte Carlo, phân vị 5/25/50/75/95, xác suất hòa vốn.

## 6. Kết quả mục tiêu (từ paper)
| Mục | FREYJA | SIGYN |
|---|---|---|
| Net benefit trung bình (MC, 10.000 trial) | 43,89M | 69,74M |
| SD | 1,98M | 36,45M |
| P5 – P95 | 40,55M – 47,23M | 19,22M – 149,46M |
| BCR | 10,6 | 17,85 (base case) |
| ROI | 954% | 1685% |
| Break-even xác suất chuyển giao | ≈ 9,5% | ≈ 10% |

## 7. Hạn chế / điểm cần tái lập (≥ 5)
1. Giả định chuyển giao thành công 100%; chỉ có break-even, không có phân phối xác suất thành công.
2. Tham số SME không chính thức; chưa elicitation chặt chẽ (paper tự nhận).
3. FREYJA chỉ tính tiết kiệm nhân sự; bỏ lợi ích phát hiện tốt hơn (paper ước lượng bỏ sót ≥ 2 lần).
4. Lạm phát = chiết khấu nên bỏ chiết khấu; chưa dùng hệ số OMB A-94 hiện hành.
5. Phân phối đầu vào độc lập, trong khi các tham số mối đe dọa thực tế tương quan -> **biến thể V1/V2 của khung này**.
6. Chi phí 1 vụ tấn công có đuôi nặng; paper dùng ≈ 1M USD và thừa nhận có thể thấp hơn nhiều -> **mô hình dùng Lognormal + CVaR**.
7. Giả định công cụ không bị kẻ tấn công thích nghi làm mất hiệu lực trong 5 năm.
8. Dùng SimVOI (Excel add-in, đóng nguồn) với seed ngẫu nhiên -> khó tái lập chính xác từng con số.
9. Mỗi dự án đánh giá riêng; chưa tối ưu danh mục dưới ràng buộc ngân sách -> **đóng góp của khung này**.

## 8. Điểm BẤT NHẤT phát hiện khi dựng lại bằng code (cần bạn kiểm tra trên PDF)
Chạy `python scripts/replicate_sigyn.py` -> `results/replication/replication_vs_paper.csv`.
- **SIGYN tất định khớp** paper trong ≈ 0,2% (C_A = 40,32M; B_S ≈ 13,9M/năm; BCR ≈ 17,9).
- **SIGYN Monte Carlo**: trung bình sát (lệch ≈ 3%) nhưng SD và các phân vị lệch tới ~18–50% -> paper thiếu chi tiết phụ thuộc giữa các biến (dùng chung V5/E0 giữa baseline và có-SIGYN?). Bản dựng này phải SUY RA các chi tiết đó.
- **Bảng 6 vs Bảng 7 (SIGYN)**: E0 min = 0,20 ở Bảng 6 nhưng 0,10 ở Bảng 7; công thức (2) dùng E0 = 0,28 (khớp min = 0,10). Có vẻ Bảng 6 in nhầm.
- **FREYJA Monte Carlo không tái lập được từ Bảng 3**: với 4 biến tam giác của Bảng 3 và chi phí 4,59M, bản dựng cho net benefit 5 năm ≈ 23M (SD ≈ 6M), **không phải 43,9M (SD ≈ 2M)**. Nếu dùng 10 năm (Bảng 3 ghi 1/5/2025–30/4/2035) thì ≈ 50M nhưng SD vẫn ≈ 12M. Vì vậy con số 43,9M / SD 1,98M / BCR 10,6 của paper **không nhất quán với chính các đầu vào được in**. Cần kiểm tra PDF/supplement; nếu vẫn lệch, ghi vào báo cáo như một điểm không tái lập được (đừng tự "sửa" cho khớp).
