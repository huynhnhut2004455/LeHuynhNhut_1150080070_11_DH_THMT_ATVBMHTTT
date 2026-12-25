# Phân tích lỗi, độ ổn định, giới hạn, chi phí tính toán (bước 7 của đề)

> Hướng dẫn viết chương "Phân tích lỗi và giới hạn". Mỗi mục: **lấy số ở đâu** → **viết gì**. Các nhận xét mẫu dựa trên lần chạy với tham số MINH HỌA; bạn phải thay bằng kết quả của bạn sau khi hiệu chỉnh.

## 1. Độ ổn định (robustness)
| Câu hỏi | Lấy số ở | Cách viết |
|---|---|---|
| Danh mục tối ưu có đổi giữa các seed không? | `results/summary.csv`: cột `stability`, `modal_portfolio` | "Ở ngân sách X, Y% số seed chọn cùng danh mục Z." Nếu < 0,8, nêu các danh mục cạnh tranh và chênh lệch EL giữa chúng (xem `portfolio_table_seed*.csv`). |
| Kết quả có đổi khi tham số đổi? | `results/raw/sensitivity_tornado.csv`, `sensitivity_spearman.csv`, `figures/tornado.png` | Nêu 3 tham số nhạy nhất và nói khoảng ước lượng của chúng cần được thu hẹp trước. |
| Có đổi khi tương quan ρ đổi? | `results/ablation/ablation_rho_sweep.csv` | Tỷ lệ seed mà tối ưu-EL = tối ưu-CVaR; CVaR giảm được bao nhiêu với giá EL tăng bao nhiêu. |
| Mỗi kiểm soát có đáng tiền không? | `results/ablation/ablation_drop_one.csv` | `net_value_of_control` > 0 nghĩa là bỏ kiểm soát đó làm tổn thất tăng nhiều hơn chi phí tiết kiệm được. |
| LHS có tốt hơn lấy mẫu thường? | `results/ablation/ablation_sampler.csv` | Báo cáo `sd_ratio_vs_random` (trong lần chạy mẫu: LHS ≈ 0,68, tức giảm khoảng 1/3 độ lệch chuẩn của ước lượng ở n = 1.000). |

## 2. Phân tích lỗi (khi nào mô hình sai hoặc gây hiểu lầm)
1. **Lạc quan do chọn lọc:** `optimism_gap` trong `runs.csv` = EL đo trên tập mới − EL trên tập huấn luyện. Giá trị dương nghĩa là việc chọn danh mục đã "ăn may" trên mẫu huấn luyện.
2. **Baseline chia đều bỏ phí ngân sách:** vì chi phí kiểm soát không đều nhau (monitoring đắt nhất), chia 1/4 ngân sách cho mỗi kiểm soát thường chọn mức thấp hơn khả năng chi trả (ví dụ ở ngân sách 100% không chọn được monitoring mức 3). Nêu rõ đây là điểm yếu của baseline, không phải lỗi mã.
3. **Đuôi nặng làm CVaR nhiễu:** thiệt hại Lognormal khiến P95/CVaR dao động nhiều hơn trung bình; xem độ lệch chuẩn qua seed của `CVaR_mean/std` trong `summary.csv` và nói rõ khi so sánh các danh mục có CVaR gần nhau.
4. **Tham số nhìn trái với dữ liệu:** với cơ cấu VCDB (cửa sổ 2016–2021), ransomware chiếm tỷ trọng cao hơn nhiều so với lạm dụng thông tin xác thực, trái với số minh họa ban đầu (λ ransomware < λ credential). Nếu bạn đổi lambda theo VCDB, nêu rõ kết quả thay đổi ra sao (đây là một phân tích lỗi tốt).
5. **Chồng lấn nhãn VCDB:** một sự cố nhiều nhãn nên không cộng tỷ trọng thành 100%.
6. **Bất nhất trong paper** (xem `docs/paper_replication_card.md`, mục 8): FREYJA không tái lập được; E0 min in khác nhau giữa Bảng 6 và 7.

## 3. Giới hạn (viết thẳng, không giấu)
- Tham số chưa kiểm chứng bằng dữ liệu theo tổ chức; VCDB chỉ cho cơ cấu, "mỏ neo" λ là giả định.
- Hiệu quả kiểm soát theo mức (0 / 0,5 / 0,8 / 1,0) và ma trận hiệu ứng là giả định mô hình hóa, chưa có nguồn thực nghiệm. Nếu có tài liệu (báo cáo ngành, nghiên cứu về MFA/patching) hãy trích để thay.
- Mô hình một năm đại diện, không có động học nhiều năm/chiết khấu, không có kẻ tấn công thích nghi.
- Copula một nhân tố, ρ = 0,5 là giả định; chỉ phản ánh tương quan dương chung.
- Chỉ 3 seed mặc định: tăng lên 10 trước khi dùng cụm từ "ổn định". Không tuyên bố "vượt paper" vì hai bên khác bài toán và không có phép so sánh trực tiếp phù hợp.

## 4. Chi phí tính toán và triển khai
Lấy từ `results/run_metadata.json` (`wall_seconds_total`, `peak_rss_mb`, `cpu_count`, phiên bản thư viện) và `results/raw/convergence.csv` (cột `seconds`, `EL_se` theo `n`).
Trong lần chạy mẫu: toàn bộ ma trận (3 seed × 5 ngân sách × 6 phương pháp × 2 thế giới) mất vài chục giây trên CPU 2 nhân, RAM đỉnh khoảng 230 MB; không cần GPU. Ghi cấu hình máy **của bạn** (CPU, RAM, hệ điều hành) vào báo cáo.
Chi phí triển khai: không cần hạ tầng; chạy trên laptop. Điểm mở rộng: số danh mục tăng theo (số mức)^(số kiểm soát), với nhiều kiểm soát cần thay liệt kê bằng heuristic.
