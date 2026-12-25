"""prepare_data.py - làm sạch + khử trùng lặp dữ liệu thô, xuất thống kê chất lượng.

    python scripts/prepare_data.py

Đầu vào : data/raw/vcdb.json.zip  (và, nếu có, known_exploited_vulnerabilities.csv, epss_scores-*.csv.gz)
Đầu ra  : data/processed/vcdb_incidents.csv, vcdb_yearly_counts.csv,
          data/processed/kev.csv (nếu có), data/processed/data_quality.json

Khử trùng lặp: VCDB theo incident_id; KEV theo cveID; EPSS theo cve.
Chống leakage: bảng theo NĂM để bạn chia hiệu chỉnh (đến năm N-1) / kiểm tra (năm N) theo thời gian.
CẢNH BÁO diễn giải: VCDB là sự cố được công bố công khai nên đếm sự cố KHÔNG phải tần suất theo tổ chức;
cần một giả định về "độ phủ/exposure" khi quy đổi thành lambda trong config/default.yaml.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW, PROC = ROOT / "data" / "raw", ROOT / "data" / "processed"


def _variety(rec: dict, action: str) -> list[str]:
    return list((rec.get("action", {}).get(action, {}) or {}).get("variety", []) or [])


def prepare_vcdb(quality: dict) -> None:
    zpath = RAW / "vcdb.json.zip"
    with zipfile.ZipFile(zpath) as z:
        recs = json.load(z.open(z.namelist()[0]))
    rows = []
    for r in recs:
        inc = (r.get("timeline", {}) or {}).get("incident", {}) or {}
        actions = list((r.get("action") or {}).keys())
        hack, mal = _variety(r, "hacking"), _variety(r, "malware")
        rows.append({
            "incident_id": r.get("incident_id"),
            "year": inc.get("year"),
            "security_incident": r.get("security_incident"),
            "act_hacking": "hacking" in actions, "act_malware": "malware" in actions,
            "act_social": "social" in actions, "act_misuse": "misuse" in actions,
            "act_error": "error" in actions, "act_physical": "physical" in actions,
            "var_stolen_creds": "Use of stolen creds" in hack,
            "var_exploit_vuln": "Exploit vuln" in hack,
            "var_ransomware": "Ransomware" in mal,
            "var_exfil": "Export data" in mal or "Capture stored data" in mal,
        })
    df = pd.DataFrame(rows)
    n0 = len(df)
    df = df.drop_duplicates(subset="incident_id", keep="first")
    quality["vcdb"] = {
        "rows_raw": n0, "rows_after_dedup": len(df), "duplicates_removed": n0 - len(df),
        "missing_incident_id": int(df["incident_id"].isna().sum()),
        "missing_year": int(df["year"].isna().sum()),
        "year_min": None if df["year"].dropna().empty else int(df["year"].min()),
        "year_max": None if df["year"].dropna().empty else int(df["year"].max()),
        "confirmed_incidents": int((df["security_incident"] == "Confirmed").sum()),
    }
    PROC.mkdir(parents=True, exist_ok=True)
    df.to_csv(PROC / "vcdb_incidents.csv", index=False)
    flags = [c for c in df.columns if c.startswith(("act_", "var_"))]
    conf = df[df["security_incident"] == "Confirmed"].dropna(subset=["year"]).astype({"year": int})
    yearly = conf.groupby("year")[flags].sum()
    yearly.insert(0, "incidents", conf.groupby("year").size())
    yearly.to_csv(PROC / "vcdb_yearly_counts.csv")


def prepare_kev(quality: dict) -> None:
    p = RAW / "known_exploited_vulnerabilities.csv"
    if not p.exists():
        quality["kev"] = "không có file thô - chạy scripts/fetch_data.py trên máy có mạng"
        return
    df = pd.read_csv(p)
    n0 = len(df)
    df = df.drop_duplicates(subset="cveID")
    quality["kev"] = {"rows_raw": n0, "rows_after_dedup": len(df), "columns": list(df.columns)}
    df.to_csv(PROC / "kev.csv", index=False)


def main() -> None:
    quality: dict = {}
    if (RAW / "vcdb.json.zip").exists():
        prepare_vcdb(quality)
    else:
        quality["vcdb"] = "không có file thô - chạy scripts/fetch_data.py"
    prepare_kev(quality)
    # EPSS: chỉ ghi nhận sự hiện diện; xử lý chi tiết khi bạn hiệu chỉnh p0 cho vuln_exploit
    quality["epss_files"] = sorted(p.name for p in RAW.glob("epss_scores-*.csv.gz"))
    PROC.mkdir(parents=True, exist_ok=True)
    (PROC / "data_quality.json").write_text(json.dumps(quality, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(quality, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
