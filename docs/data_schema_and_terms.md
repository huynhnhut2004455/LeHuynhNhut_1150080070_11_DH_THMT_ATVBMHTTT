# Dữ liệu: schema, chất lượng, điều khoản sử dụng (bước 2 của đề)

> **Phần "điều khoản" bạn phải tự đọc và điền.** Mình không khẳng định giấy phép của nguồn nào; chỉ chỉ ra nơi cần đọc.
> Số liệu chất lượng lấy từ `data/processed/data_quality.json` (sinh bởi `prepare_data.py`); ngày tải và SHA-256 lấy từ `data/DATA_MANIFEST.md` (sinh bởi `fetch_data.py`).

## 1. Bảng tổng quan nguồn
| Nguồn | Dùng làm gì trong mô hình | Link chính thức |
|---|---|---|
| VCDB (Verizon) | cơ cấu sự cố theo vector → tỷ lệ tương đối của lambda | https://github.com/vz-risk/VCDB |
| CISA KEV | tập CVE đã bị khai thác; ngày thêm vào (chia train/test theo thời gian) | https://www.cisa.gov/known-exploited-vulnerabilities-catalog |
| FIRST EPSS | xác suất khai thác 30 ngày theo CVE (hiệu chỉnh p0 của vuln_exploit) | https://www.first.org/epss/ ; dữ liệu https://epss.cyentia.com/ |
| Báo cáo chi phí sự cố (IBM Cost of a Data Breach, Verizon DBIR) | khoảng `loss_median` | trang của IBM / Verizon (là báo cáo, trích số công bố, ghi năm + trang) |

## 2. Phiếu từng nguồn (điền)
Sao chép khối dưới cho mỗi nguồn:

```
Nguồn:
URL tải:                                   (lấy từ DATA_MANIFEST)
Ngày tải (UTC):                            (từ DATA_MANIFEST)
Phiên bản / commit / ngày dữ liệu:         (VCDB: version_commit_sha; EPSS: ngày của file; KEV: ngày tải)
SHA-256:                                   (từ DATA_MANIFEST)
Điều khoản/giấy phép - ĐÃ ĐỌC ngày:        ........  tại trang: ........
Điều khoản tóm tắt bằng lời của bạn:       ........  (được dùng cho mục đích học tập? cần ghi nguồn? cấm gì?)
Cách trích dẫn:                            ........
Hạn chế đã biết:                           ........
```

## 3. Schema các trường được dùng
**VCDB** (`vcdb.json`, danh sách bản ghi JSON; phiên bản schema ghi trong từng bản ghi, đã thấy `schema_version` = 1.4.0):
| Trường gốc | Ý nghĩa | Cột dẫn xuất trong `vcdb_incidents.csv` |
|---|---|---|
| `incident_id` | mã sự cố (khóa khử trùng lặp) | `incident_id` |
| `timeline.incident.year` | năm xảy ra | `year` |
| `security_incident` | Confirmed / Suspected... | `security_incident` |
| `action.<loại>` | loại hành động: hacking, malware, social, misuse, error, physical | `act_*` |
| `action.hacking.variety` chứa "Exploit vuln" / "Use of stolen creds" | | `var_exploit_vuln`, `var_stolen_creds` |
| `action.malware.variety` chứa "Ransomware" / "Export data" / "Capture stored data" | | `var_ransomware`, `var_exfil` |
Các trường tên nạn nhân và mô tả **không** được giữ lại.

**CISA KEV** (CSV): cột thường gặp là `cveID`, `vendorProject`, `product`, `dateAdded`, `knownRansomwareCampaignUse`... **Hãy xác nhận lại danh sách cột sau khi bạn tải được file** (mình chưa tải được KEV trong môi trường của mình).
**EPSS** (CSV.gz): `cve`, `epss` (xác suất 0–1 bị khai thác trong 30 ngày tới), `percentile`.

## 4. Thống kê chất lượng đã đo (VCDB, trên bản tải của mình - bạn thay bằng số từ lần chạy của bạn)
| Chỉ số | Giá trị |
|---|---|
| Số bản ghi thô | 10.047 |
| Sau khử trùng `incident_id` | 10.003 (loại 44) |
| Thiếu `incident_id` / thiếu năm | 0 / 0 |
| Khoảng năm | 1971 – 2026 |
| Sự cố "Confirmed" | 9.922 |

Vấn đề chất lượng cần nêu trong báo cáo (thấy được từ `vcdb_yearly_counts.csv`):
1. Các năm 2022 và 2024–2026 có rất ít bản ghi (độ trễ cập nhật), không đại diện.
2. Năm 2023 có ~749 sự cố, trong đó ~748 gắn cả "Exploit vuln" và "Ransomware": một chiến dịch duy nhất làm phồng số đếm. Nên loại hoặc xử lý riêng.
3. VCDB là sự cố **được công bố công khai**, thiên lệch về sự cố gây chú ý/bắt buộc công bố; không phải tần suất theo một tổ chức.
4. Các nhãn có thể chồng lấn (một sự cố nhiều nhãn).

## 5. Quy tắc chia thời gian (chống leakage)
Hiệu chỉnh tham số bằng dữ liệu đến năm N−1, kiểm chứng ở năm N. Ghi cửa sổ năm bạn chọn và lý do vào báo cáo (xem `scripts/calibrate_from_vcdb.py --years`).
