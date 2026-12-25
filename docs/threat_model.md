# Threat model và tiêu chí thành công (bước 4 của đề)

> Tài liệu mẫu đã điền sẵn phần khung; **bạn đọc, sửa cho đúng bối cảnh bạn chọn** rồi chép vào chương 4 của báo cáo.
> Đây là threat model ở mức *mô hình hóa rủi ro để ra quyết định ngân sách*, không phải kế hoạch tấn công hay kiểm thử xâm nhập.

## 1. Đối tượng được bảo vệ (giả định, bạn chọn và ghi rõ)
Một tổ chức giả định cỡ vừa (ví dụ ~500 nhân sự, có hệ thống thông tin quản lý và dữ liệu nghiệp vụ nhạy cảm). Đây là **tổ chức mô phỏng, không phải đơn vị thực tập thật**; không đưa số liệu nội bộ thật vào báo cáo nếu chưa được phép bằng văn bản.

Tài sản: (a) dữ liệu nghiệp vụ nhạy cảm, (b) hệ thống lõi cần hoạt động liên tục, (c) tài khoản người dùng/đặc quyền.

## 2. Tác nhân đe dọa và vector (khớp `config/default.yaml`)
| Vector trong mô hình | Mô tả ngắn | Kiểm soát tác động | Cách tác động |
|---|---|---|---|
| vuln_exploit | khai thác lỗ hổng chưa vá | patching; monitoring | patching giảm xác suất thành công; monitoring giảm thiệt hại (phát hiện sớm) |
| credential_abuse | dùng thông tin đăng nhập bị lộ/đánh cắp | MFA; monitoring | MFA giảm xác suất; monitoring giảm thiệt hại |
| ransomware | mã hóa dữ liệu đòi tiền | backup; MFA; patching; monitoring | backup giảm mạnh thiệt hại; còn lại giảm xác suất/thiệt hại |
| data_exfiltration | lấy cắp dữ liệu | monitoring; MFA | monitoring giảm thiệt hại; MFA giảm xác suất |

Ngoài phạm vi (nêu rõ để không bị hỏi vặn): tấn công nội bộ, tấn công chuỗi cung ứng, kẻ tấn công thích nghi theo từng quyết định của bạn (paper cũng giả định công cụ giữ hiệu lực 5 năm), tấn công vật lý.

## 3. Ranh giới tin cậy (trust boundary)
1. **Nguồn dữ liệu công khai → pipeline.** File tải về là dữ liệu không tin cậy: kiểm tra SHA-256 (manifest), không thực thi nội dung, chỉ đọc bằng parser chuẩn (JSON/CSV).
2. **Giả định của chuyên gia/nhóm → mô hình.** Mọi tham số có cột `source`; tham số "giả định của nhóm" phải được đánh dấu và chạy độ nhạy.
3. **Mô hình → quyết định ngân sách.** Kết quả là khuyến nghị tham khảo dưới giả định nêu rõ, không phải cam kết rủi ro thật.
4. Không có ranh giới tới hệ thống thật: mô hình chỉ chạy trên máy cá nhân/container, **không quét hay kết nối** tới mục tiêu nào.

## 4. Privacy
- Chỉ dùng dữ liệu tổng hợp công khai. `prepare_data.py` chỉ giữ `incident_id`, năm, nhãn loại hành động; **không giữ tên nạn nhân hay mô tả vụ việc** (kiểm tra lại cột trong `data/processed/vcdb_incidents.csv`).
- Không đưa dữ liệu cá nhân, secret, hay số liệu nội bộ của đơn vị thực tập vào repo/nộp bài.

## 5. Leakage (bài này không huấn luyện bộ phân loại, nên định nghĩa lại cho đúng)
| Nguy cơ | Cách phòng |
|---|---|
| Chọn danh mục và đo trên cùng một mẫu (lạc quan do chọn lọc) | chọn trên tập huấn luyện, đo trên tập kịch bản mới; cột `optimism_gap` |
| Dùng dữ liệu tương lai để hiệu chỉnh quá khứ | hiệu chỉnh bằng sự cố đến năm N−1, kiểm chứng năm N; EPSS dùng file theo ngày |
| Bản ghi trùng làm sai tỷ trọng | khử trùng `incident_id` (VCDB đã loại 44 bản trùng), `cveID` (KEV), `cve` (EPSS) |

## 6. "Class imbalance" của bài này
Không áp dụng theo nghĩa phân loại. Tương đương: **sự cố hiếm nhưng thiệt hại cực lớn (đuôi nặng)**. Cách xử lý: thiệt hại ~ Lognormal, báo cáo thêm P95/CVaR₉₅ chứ không chỉ trung bình, và có biến thể V2 tối ưu theo CVaR.

## 7. Tiêu chí thành công (ĐỀ XUẤT - bạn chốt trước khi chạy kết quả cuối, rồi không đổi sau khi thấy số)
- **S1 (H1):** danh mục tối ưu có EL thấp hơn baseline A ở mọi mức ngân sách; CI 95% của hiệu cặp nằm dưới 0 ở ≥ 90% số seed (cột `seeds_sig_better`).
- **S2 (ổn định):** `stability` ≥ 0,8 (≥ 80% seed chọn cùng danh mục) ở các ngân sách chính.
- **S3 (hội tụ):** sai số chuẩn Monte Carlo của EL < 2% giá trị EL ở n đã chọn (`convergence.csv`).
- **S4 (H2):** ở ngân sách trung bình, danh mục tối ưu-CVaR giảm CVaR₉₅ so với tối ưu-EL với "giá" EL tăng nhỏ (`ablation_rho_sweep.csv`).
- **S5 (H3):** các tham số nhạy nhất trong tornado/Spearman thuộc nhóm xác suất/thiệt hại sự cố, không phải chi phí kiểm soát.
Nếu một tiêu chí **không đạt**, nêu thẳng trong báo cáo; đó vẫn là kết quả hợp lệ.
