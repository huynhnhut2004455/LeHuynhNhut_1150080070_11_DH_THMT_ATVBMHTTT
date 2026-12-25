"""fetch_data.py - tải dữ liệu công khai và ghi MANIFEST (URL, thời điểm tải UTC, SHA-256, kích thước).

    python scripts/fetch_data.py                    # tải tất cả
    python scripts/fetch_data.py --only vcdb        # chỉ một nguồn
    python scripts/fetch_data.py --epss-date 2025-12-31   # EPSS của một ngày cụ thể (chống leakage thời gian)

Kết quả: data/raw/<file> và data/DATA_MANIFEST.json + data/DATA_MANIFEST.md
Trường `terms_checked` luôn là "CHƯA KIỂM TRA" cho tới khi BẠN tự đọc điều khoản của nguồn
và sửa tay trong manifest - script không tự khẳng định giấy phép.

Nguồn (đều công khai, ghi cho báo cáo):
  vcdb : VERIS Community Database (Verizon)   https://github.com/vz-risk/VCDB
  kev  : CISA Known Exploited Vulnerabilities https://www.cisa.gov/known-exploited-vulnerabilities-catalog
  epss : FIRST EPSS                           https://www.first.org/epss/  (dữ liệu: epss.cyentia.com)
Lưu ý: URL của KEV (đường dẫn CSV) cần bạn xác nhận lại trên trang CISA nếu tải lỗi 404.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"

SOURCES = {
    "vcdb": {
        "url": "https://raw.githubusercontent.com/vz-risk/VCDB/master/data/joined/vcdb.json.zip",
        "file": "vcdb.json.zip",
        "homepage": "https://github.com/vz-risk/VCDB",
        "version_hint_url": "https://api.github.com/repos/vz-risk/VCDB/commits/master",
        "notes": "Sự cố được công bố công khai (có thiên lệch chọn mẫu); không phải tần suất theo từng tổ chức.",
    },
    "kev": {
        "url": "https://www.cisa.gov/sites/default/files/csv/known_exploited_vulnerabilities.csv",
        "file": "known_exploited_vulnerabilities.csv",
        "homepage": "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
        "notes": "Danh mục CVE đã bị khai thác trong thực tế; có cột dateAdded (dùng để chia train/test theo thời gian).",
    },
    "epss": {
        "url": "https://epss.cyentia.com/epss_scores-current.csv.gz",
        "file": "epss_scores-current.csv.gz",
        "homepage": "https://www.first.org/epss/",
        "notes": "Xác suất bị khai thác trong 30 ngày tới theo CVE. Dùng file THEO NGÀY (--epss-date) để tránh leakage.",
    },
}


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def http_get(url: str, dest: Path, timeout: int = 120) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "bcra-controls-student-project/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)


def commit_sha(url: str) -> str | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "bcra-controls-student-project/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r).get("sha")
    except Exception:  # noqa: BLE001 - tùy chọn, không làm hỏng việc tải
        return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", choices=list(SOURCES), action="append")
    ap.add_argument("--epss-date", help="YYYY-MM-DD: tải file EPSS của ngày đó")
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)

    manifest_path = ROOT / "data" / "DATA_MANIFEST.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    for name in a.only or list(SOURCES):
        src = dict(SOURCES[name])
        if name == "epss" and a.epss_date:
            src["url"] = f"https://epss.empiricalsecurity.com/epss_scores-{a.epss_date}.csv.gz"
            src["file"] = f"epss_scores-{a.epss_date}.csv.gz"
        dest = RAW / src["file"]
        entry = {"name": name, "url": src["url"], "homepage": src["homepage"], "notes": src["notes"],
                 "downloaded_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                 "terms_checked": "CHƯA KIỂM TRA (đọc điều khoản trên homepage rồi sửa tay)"}
        try:
            http_get(src["url"], dest)
            entry.update(status="OK", file=str(dest.relative_to(ROOT)), bytes=dest.stat().st_size, sha256=sha256_of(dest))
            if "version_hint_url" in src:
                entry["version_commit_sha"] = commit_sha(src["version_hint_url"])
            print(f"[OK]    {name}: {dest.name} {entry['bytes']:,} B  sha256={entry['sha256'][:16]}…")
        except (urllib.error.URLError, OSError) as e:
            entry.update(status=f"FAILED: {e}")
            print(f"[FAIL]  {name}: {e}  (kiểm tra mạng/URL; xem homepage: {src['homepage']})")
        manifest[name] = entry

    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = ["# DATA_MANIFEST", "", "| nguồn | trạng thái | tải lúc (UTC) | file | byte | SHA-256 | phiên bản/commit | điều khoản |", "|---|---|---|---|---|---|---|---|"]
    for n, e in manifest.items():
        lines.append(f"| {n} | {e.get('status')} | {e.get('downloaded_utc')} | {e.get('file', '-')} | {e.get('bytes', '-')} | "
                     f"`{e.get('sha256', '-')}` | {e.get('version_commit_sha') or e.get('url')} | {e.get('terms_checked')} |")
    (ROOT / "data" / "DATA_MANIFEST.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Manifest: {manifest_path}")


if __name__ == "__main__":
    main()
