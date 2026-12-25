# BCRA cho danh mục kiểm soát: patching, MFA, backup, monitoring

Khung thực nghiệm Python cho đề tài *An Toàn Bảo Mật Thông Tin – "Phân tích lợi ích–chi phí–rủi ro của danh mục kiểm soát"*.
Phương pháp lấy từ John et al. (2026), *Benefit–cost–risk analysis of cybersecurity R&D*, J. Cybersecurity 12(1), tyag009, DOI [10.1093/cybsec/tyag009](https://doi.org/10.1093/cybsec/tyag009): khoảng ước lượng → phân phối tam giác → Monte Carlo → net benefit/BCR → độ nhạy. Phần **áp vào bài toán tối ưu ngân sách 4 kiểm soát** là đóng góp riêng của nhóm.

> ## ⚠️ Đọc trước khi dùng số liệu
> **Mọi tham số trong `config/default.yaml` là số MINH HỌA**, chưa hiệu chỉnh từ dữ liệu thật. Kết quả hiện tại chỉ chứng minh khung chạy đúng, **chưa phải kết luận nghiên cứu**. Bạn phải hiệu chỉnh tham số (mục 7), điền nguồn cho từng tham số, rồi mới chạy lại và viết báo cáo.

## 1. Chạy từ đầu

**Linux / macOS (bash):**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-lock.txt          # đúng phiên bản đã kiểm thử (lỗi cài đặt -> dùng requirements.txt)
bash run_all.sh                               # tải dữ liệu -> test -> tái lập paper -> thí nghiệm (~30 giây)
```

**Windows (CMD hoặc PowerShell) - không có `source`, không có `bash`:**
```bat
python -m venv .venv
.venv\Scripts\activate            :: PowerShell: .venv\Scripts\Activate.ps1  (nếu bị chặn: Set-ExecutionPolicy -Scope Process Bypass)
set PYTHONUTF8=1                   :: PowerShell: $env:PYTHONUTF8="1"   (để in tiếng Việt không lỗi)
pip install -r requirements.txt    :: hoặc requirements-lock.txt
python scripts\fetch_data.py
python scripts\prepare_data.py
python -m pytest -q
python scripts\replicate_sigyn.py
python -m src.run_experiments --config config/default.yaml --out results
```
(Nếu `python` không chạy, thử `py`.) Chạy nhanh để thử: thêm `--quick` vào lệnh cuối. Trên Windows, `run_all.sh` chỉ chạy được trong Git Bash/WSL; cột RAM đỉnh trong `run_metadata.json` sẽ là NaN.

Một danh mục riêng lẻ: `python -m src.montecarlo --portfolio 2 1 2 1 --n 10000 --seed 42` (mức theo thứ tự patching, mfa, backup, monitoring).

Đã kiểm thử trên Python 3.13 (Linux). Mã dùng cú pháp tương thích Python ≥ 3.9 nhưng chưa thử trên các bản cũ.

## 2. Cấu trúc

```
config/default.yaml        mọi tham số, seed, ngân sách (không hard-code trong mã)
src/model.py               mô hình tổn thất, phân phối tam giác, lấy mẫu LHS/copula, kiểm tra cấu hình
src/montecarlo.py          Monte Carlo + chỉ số: EL, CVaR, risk reduction, net benefit, BCR, P(net<0)
src/optimize.py            tối ưu danh mục dưới ràng buộc ngân sách + baseline A/B/C
src/sensitivity.py         tornado (một-biến-một-lần) + Spearman (toàn cục)
src/run_experiments.py     ma trận thí nghiệm, hội tụ, thống kê, hình, metadata tái lập
src/plots.py               hình cho báo cáo
scripts/fetch_data.py      tải VCDB / CISA KEV / EPSS + manifest (URL, ngày tải, SHA-256)
scripts/prepare_data.py    làm sạch, khử trùng lặp, thống kê chất lượng dữ liệu
scripts/replicate_sigyn.py dựng lại ví dụ SIGYN & FREYJA, so với số trong paper
tests/                     34 test: đơn vị, âm tính (cấu hình/đầu vào sai), tích hợp, tái lập
docs/paper_replication_card.md   phiếu tái lập paper (bước 1 của đề)
scripts/calibrate_from_vcdb.py  gợi ý lambda tương đối giữa các vector từ cơ cấu VCDB (cần mỏ neo do bạn giả định)
src/run_ablation.py        ablation: quét ρ, LHS vs ngẫu nhiên, bỏ từng kiểm soát
docs/threat_model.md       threat model, trust boundary, privacy, leakage, tiêu chí thành công (mẫu để sửa)
docs/data_schema_and_terms.md   schema, thống kê chất lượng, phiếu điều khoản từng nguồn (mẫu để điền)
docs/limitations_and_error_analysis.md   hướng dẫn viết phân tích lỗi/ổn định/giới hạn, chỉ rõ lấy số ở đâu
```
Đầu ra của `run_experiments` (thư mục `results/`): `raw/runs.csv` (mọi lần chạy, không lọc), `summary.csv`, `paired_vs_baselineA.csv`, `raw/portfolio_table_*.csv` (cả 256 danh mục), `raw/sensitivity_*.csv`, `raw/convergence.csv`, `figures/*.png`, `run_metadata.json` (hash cấu hình, phiên bản thư viện, thời gian, RAM), và `logs/run.log`.
Mở bằng pandas hoặc Excel đều được; mã danh mục viết dạng `2-1-2-1` để không bị mất số 0 đầu.

## 3. Mô hình

Bốn kiểm soát *i* ở mức 0–3 (256 danh mục). Bốn vector đe dọa *k* (khai thác lỗ hổng, lạm dụng thông tin xác thực, ransomware, rò rỉ dữ liệu). Mỗi năm:

```
N_k ~ Poisson(λ_k);  mỗi sự cố thành công nếu u < p_k(x);  thiệt hại L ~ Lognormal(median_k, σ_k)
p_k(x) = p0_k · Π_{i: giảm xác suất} (1 − r_ik · f[x_i])      s_k(x) = Π_{i: giảm mức thiệt hại} (1 − r_ik · f[x_i])
tổn thất năm = Σ_k Σ_sự cố 1[thành công] · L · s_k(x)
```
Patching/MFA giảm *xác suất thành công*; backup/monitoring giảm *mức thiệt hại*. `f` = hiệu quả theo mức (0, 0.5, 0.8, 1.0 – lợi ích biên giảm dần). Mọi λ, p0, median, r_ik và hệ số chi phí (0.9×–1.2× như paper) là tam giác [min, mode, max]. Cùng một bộ số ngẫu nhiên dùng cho mọi danh mục (common random numbers) nên so sánh danh mục ít nhiễu.

Ánh xạ với paper (công thức SIGYN: `C_A = 12·V_M·(1−D0·M0)·E0·C_E`): V_M ↔ λ_k; E0 ↔ p0_k; C_E ↔ L_k; D0·M0 (phát hiện × giảm thiểu) ↔ r_ik.

## 4. Phương pháp so sánh

| Mã | Phương pháp | Vai trò |
|---|---|---|
| A | chia đều ngân sách cho 4 kiểm soát | baseline ngây thơ (mốc để so sánh cặp) |
| B | tối ưu tại giá trị mode, giải tích, không Monte Carlo | baseline kiểu Bảng 4 của paper |
| C | greedy theo ΔEL/Δchi phí | baseline heuristic |
| P | Monte Carlo độc lập + tối ưu tổn thất kỳ vọng | **tái lập tinh thần paper** (LHS, tam giác, độc lập) |
| V1 | copula (ρ = 0.5) + tối ưu kỳ vọng | **biến thể 1**: bỏ giả định độc lập (hạn chế #5 của paper) |
| V2 | copula + tối ưu CVaR₉₅ | **biến thể 2**: tối ưu rủi ro đuôi (hạn chế #6) |

Tối ưu = liệt kê toàn bộ 256 danh mục khả thi (nghiệm chính xác trên tập kịch bản). **Chọn trên tập huấn luyện (5.000 kịch bản), đánh giá trên tập kịch bản mới (10.000)** ở hai "thế giới" (độc lập / tương quan) → tránh lạc quan do chọn-và-đo trên cùng một mẫu; cột `optimism_gap` đo mức lạc quan đó. 3 seed (42, 43, 44), mỗi (seed, ngân sách, phương pháp) đều được lưu; không chọn kết quả tốt nhất. So sánh cặp với A bằng CI 95% trên từng kịch bản.

## 5. Ánh xạ yêu cầu của đề → nơi thực hiện

| Yêu cầu | Nơi |
|---|---|
| estimate ranges | `config/default.yaml` (bộ ba min/mode/max + cột `source`) |
| Monte Carlo (LHS, seed cố định) | `src/model.py`, `src/montecarlo.py` |
| optimize portfolios | `src/optimize.py` |
| sensitivity | `src/sensitivity.py` → `results/raw/sensitivity_*.csv`, `figures/tornado.png` |
| baseline + biến thể | mục 4 |
| ≥ 3 lần chạy, lưu cấu hình/log/artifact | `experiment.seeds`, `run_metadata.json`, `logs/run.log` |
| expected loss, cost, risk reduction, robustness | `summary.csv` (EL, CVaR, cost, risk_reduction, bcr, p_net_negative, `stability`) |
| phân tích lỗi / ổn định / chi phí tính toán | `optimism_gap`, `stability`, `convergence.csv`, `run_metadata.json` |
| unit/integration/negative test | `tests/` |
| bảng ánh xạ với paper | `scripts/replicate_sigyn.py` → `results/replication/replication_vs_paper.csv` |
| dữ liệu: nguồn, phiên bản, checksum, khử trùng lặp | `scripts/fetch_data.py`, `scripts/prepare_data.py` |

## 6. Cách đọc kết quả
- `summary.csv`: mỗi dòng = (phương pháp, ngân sách, thế giới đánh giá); các cột `*_mean` / `*_std` là trung bình / SD qua các seed. `stability` = tỷ lệ seed chọn cùng danh mục (`modal_portfolio`).
- `paired_vs_baselineA.csv`: `seeds_sig_better` = số seed mà CI 95% của (EL phương pháp − EL baseline A) nằm hoàn toàn dưới 0. Với 3 seed, đây là bằng chứng yếu về độ ổn định; tăng `seeds` lên 10 trước khi kết luận.
- `figures/frontier.png`: biên chi phí–tổn thất; `method_comparison.png`; `tornado.png`; `convergence.png`.
- Chi phí tính toán: `run_metadata.json` (`wall_seconds_total`, `peak_rss_mb`) và `convergence.csv` (giây theo n).

## 7. Dữ liệu và việc hiệu chỉnh (bạn phải làm)

Đề không bắt buộc dataset. Nguồn công khai gợi ý để hiệu chỉnh tham số (`python scripts/fetch_data.py`):

| Nguồn | Dùng để | Link |
|---|---|---|
| VERIS Community Database (VCDB) | tỷ trọng sự cố theo vector: stolen creds, ransomware, exploit vuln, exfiltration | https://github.com/vz-risk/VCDB |
| CISA KEV | CVE đã bị khai thác (ngày thêm vào để chia train/test theo thời gian) | https://www.cisa.gov/known-exploited-vulnerabilities-catalog |
| FIRST EPSS | xác suất khai thác theo CVE (cho p0 của vuln_exploit) | https://www.first.org/epss/ · dữ liệu https://epss.cyentia.com/ |
| Báo cáo chi phí sự cố (IBM *Cost of a Data Breach*, Verizon *DBIR*) | khoảng `loss_median`; đây là báo cáo, không phải dataset tải về | trang của IBM / Verizon |

Trạng thái đã kiểm tra: `fetch_data.py` + `prepare_data.py` đã chạy thành công với **VCDB** (10.047 bản ghi, loại 44 trùng `incident_id` → 10.003). **KEV và EPSS chưa tải được trong môi trường mình dùng (bị chặn mạng)**, nên phần đó của script chưa được kiểm thử; URL CSV của KEV cần bạn xác nhận trên trang CISA nếu gặp 404. Giấy phép/điều khoản: manifest ghi "CHƯA KIỂM TRA" – bạn tự đọc rồi sửa tay, đừng viết "đã kiểm tra" khi chưa kiểm tra.

Lưu ý khi dùng VCDB: đó là sự cố *được công bố công khai* (thiên lệch chọn mẫu, có năm bị một chiến dịch lớn làm phồng số đếm, ví dụ 2023) nên **không phải tần suất theo một tổ chức**; quy đổi sang λ cần giả định độ phủ và phải ghi rõ trong báo cáo. Chống leakage: hiệu chỉnh bằng dữ liệu đến năm N−1, kiểm chứng ở năm N; với EPSS dùng file theo ngày (`--epss-date`).

Checklist trước khi nộp: (1) thay số minh họa bằng số hiệu chỉnh + điền `source` từng tham số; (2) tăng `seeds` lên ≥ 10; (3) đối chiếu `docs/paper_replication_card.md` với PDF; (4) điền DATA_MANIFEST và điều khoản; (5) chạy lại `bash run_all.sh` trên máy sạch; (6) viết báo cáo/slide từ `results/`.

### Hiệu chỉnh lambda từ VCDB và chạy ablation
```
python scripts/fetch_data.py --only vcdb
python scripts/prepare_data.py
python scripts/calibrate_from_vcdb.py --years 2016 2021 --anchor-threat credential_abuse --anchor-lambda 4
python -m src.run_ablation --config config/default.yaml --out results/ablation
```
`--anchor-lambda` là giả định của bạn (số sự cố/năm của vector mỏ neo); script chỉ suy ra tỷ lệ giữa các vector từ VCDB. Dán kết quả vào `config/default.yaml` chỉ sau khi chấp nhận mỏ neo, rồi chạy lại `run_experiments`.

## 8. Phát hiện khi tái lập paper (chi tiết ở `docs/paper_replication_card.md`)
- SIGYN tất định khớp paper ≈ 0,2%; Monte Carlo khớp trung bình (lệch ≈ 3%) nhưng SD/phân vị lệch nhiều hơn vì paper thiếu chi tiết phụ thuộc giữa các biến.
- Paper in E0 min = 0,20 (Bảng 6) nhưng 0,10 (Bảng 7, công thức 2) – có vẻ in nhầm.
- **FREYJA: các đầu vào ở Bảng 3 không cho ra 43,9M / SD 1,98M** như paper báo (bản dựng ≈ 23M, SD ≈ 6M với 5 năm). Hãy kiểm tra PDF và ghi vào báo cáo như một điểm không tái lập được; đừng chỉnh để cho khớp.

## 9. Giới hạn của khung này
- Tham số minh họa; cấu trúc hiệu ứng (kiểm soát nào tác động vector nào, hiệu quả theo mức) là giả định mô hình hóa.
- Không mô hình hóa kẻ tấn công thích nghi, tương tác động giữa các năm, hay chiết khấu đa năm (một năm đại diện, ổn định).
- Chỉ một yếu tố tương quan chung (copula một nhân tố); ρ = 0.5 là giả định, nên chạy thêm ρ ∈ {0, 0.3, 0.7}.
- Ràng buộc ngân sách dùng chi phí danh nghĩa; chi phí thực bất định (0.9×–1.2×) được ghi nhận ở cột `cost_mean`.
- Với 3 seed, khẳng định thống kê chưa mạnh.

## 10. An toàn và đạo đức
Chỉ dùng dữ liệu công khai và mô phỏng thuần tính toán; không quét hay tấn công hệ thống thật. Không đưa dữ liệu nội bộ của nơi thực tập vào repo nếu chưa có văn bản cho phép và ẩn danh hóa. Xóa secret/thông tin cá nhân trước khi nộp.
