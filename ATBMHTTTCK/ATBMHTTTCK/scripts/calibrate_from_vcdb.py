"""calibrate_from_vcdb.py - gợi ý TỶ LỆ TƯƠNG ĐỐI giữa các vector đe dọa (lambda) từ VCDB.

    python scripts/prepare_data.py                      # tạo data/processed/vcdb_incidents.csv trước
    python scripts/calibrate_from_vcdb.py --years 2014 2021 --anchor-threat credential_abuse --anchor-lambda 4

VCDB chỉ cho biết CƠ CẤU: trong các sự cố được công bố, bao nhiêu % thuộc mỗi vector.
Nó KHÔNG cho biết một tổ chức gặp bao nhiêu sự cố/năm. Vì vậy script nhận một "mỏ neo" do BẠN giả định
(--anchor-lambda cho --anchor-threat) rồi nhân theo cơ cấu để ra lambda của các vector còn lại.
Mỏ neo là giả định phải ghi rõ trong báo cáo (và chạy độ nhạy quanh nó).
Khoảng [min, max] lấy từ biến động cơ cấu THEO NĂM (năm có >= 100 sự cố) - phản ánh xu hướng thay đổi theo thời gian,
rộng hơn khoảng Wilson (chỉ là sai số lấy mẫu, vẫn in ra để tham khảo); KHÔNG gồm bất định của mỏ neo.

Chọn cửa sổ năm: các năm 2022-2026 trong VCDB có rất ít bản ghi (độ trễ cập nhật) và 2023 bị một chiến dịch duy nhất
làm phồng (~748 sự cố cùng lúc), nên mặc định bỏ chúng; xem `vcdb_yearly_counts.csv` rồi tự quyết và ghi lý do.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MAP = {  # vector của mô hình -> cờ trong vcdb_incidents.csv (xem prepare_data.py)
    "vuln_exploit": "var_exploit_vuln",
    "credential_abuse": "var_stolen_creds",
    "ransomware": "var_ransomware",
    "data_exfiltration": "var_exfil",
}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--years", type=int, nargs=2, default=[2014, 2021], metavar=("TU", "DEN"))
    ap.add_argument("--anchor-threat", choices=list(MAP), default="credential_abuse")
    ap.add_argument("--anchor-lambda", type=float, required=True, help="giả định: số sự cố/năm của vector mỏ neo")
    ap.add_argument("--out", default="results/calibration")
    a = ap.parse_args()

    src = ROOT / "data" / "processed" / "vcdb_incidents.csv"
    if not src.exists():
        raise SystemExit("Thiếu data/processed/vcdb_incidents.csv - chạy scripts/fetch_data.py và prepare_data.py trước.")
    df = pd.read_csv(src)
    df = df[(df["security_incident"] == "Confirmed") & df["year"].between(*a.years)]
    n = len(df)
    if n < 100:
        raise SystemExit(f"Chỉ có {n} sự cố trong cửa sổ {a.years}; chọn cửa sổ rộng hơn.")

    per_year_n = df.groupby("year").size()
    ok_years = per_year_n[per_year_n >= 100].index
    if len(ok_years) < 2:
        raise SystemExit("Cần ít nhất 2 năm có >= 100 sự cố trong cửa sổ để ước lượng biến động theo năm.")
    rows = []
    for threat, flag in MAP.items():
        k = int(df[flag].sum())
        lo, hi = wilson(k, n)
        ys = (df[df["year"].isin(ok_years)].groupby("year")[flag].sum() / per_year_n[ok_years])
        rows.append({"threat": threat, "vcdb_flag": flag, "count": k, "incidents_in_window": n,
                     "share": k / n, "share_lo95": lo, "share_hi95": hi,
                     "share_year_min": float(ys.min()), "share_year_max": float(ys.max())})
    t = pd.DataFrame(rows)
    anc = t[t["threat"] == a.anchor_threat].iloc[0]
    if anc["count"] == 0:
        raise SystemExit("Vector mỏ neo có 0 sự cố trong cửa sổ này; chọn mỏ neo khác.")
    t["lambda_mode"] = a.anchor_lambda * t["share"] / anc["share"]
    t["lambda_min"] = a.anchor_lambda * t["share_year_min"] / anc["share"]
    t["lambda_max"] = a.anchor_lambda * t["share_year_max"] / anc["share"]
    # mỏ neo: khoảng 0.5x-2x là giả định minh họa của script, bạn nên tự chọn lại và ghi lý do
    t.loc[t["threat"] == a.anchor_threat, ["lambda_min", "lambda_max"]] = [a.anchor_lambda * 0.5, a.anchor_lambda * 2.0]

    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    t.to_csv(out / "vcdb_vector_shares.csv", index=False)

    pd.set_option("display.width", 200, "display.float_format", "{:,.3f}".format)
    print(f"VCDB: {n} sự cố 'Confirmed' trong {a.years[0]}-{a.years[1]}; mỏ neo giả định: {a.anchor_threat} = {a.anchor_lambda}/năm\n")
    print(t[["threat", "count", "share", "share_year_min", "share_year_max", "lambda_min", "lambda_mode", "lambda_max"]].to_string(index=False))
    print("\nDán vào config/default.yaml (mục threats.<vector>.lambda) - CHỈ sau khi bạn đã chấp nhận mỏ neo:")
    for _, r in t.iterrows():
        print(f"  {r['threat']}: lambda: [{r['lambda_min']:.2f}, {r['lambda_mode']:.2f}, {r['lambda_max']:.2f}]")
    wide = t[(t["lambda_max"] > 3 * t["lambda_mode"]) | (t["lambda_min"] < t["lambda_mode"] / 3)]
    for _, r in wide.iterrows():
        print(f"\n[CẢNH BÁO] {r['threat']}: khoảng lambda quá rộng (cơ cấu thay đổi mạnh theo năm). "
              "Thu hẹp cửa sổ (--years) vào giai đoạn bạn cho là đại diện cho hiện tại, hoặc tự đặt min/max và ghi lý do.")
    print("\nGhi vào cột source: 'cơ cấu từ VCDB (cửa sổ năm đã nêu, khoảng = biến động theo năm), mỏ neo giả định của nhóm'.")
    print("Lưu ý: các vector có thể chồng lấn (một sự cố có nhiều nhãn) nên tổng share có thể > 1.")


if __name__ == "__main__":
    main()
