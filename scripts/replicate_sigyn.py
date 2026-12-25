"""replicate_sigyn.py - TÁI LẬP CÓ CHỌN LỌC các ví dụ trong paper (bước 1 của đề bài).

Paper: John, von Winterfeldt, Blancas, Maya (2026), J. Cybersecurity 12(1), tyag009,
       DOI 10.1093/cybsec/tyag009 (CC BY 4.0).

Script này dựng lại bằng Python:
  (1) SIGYN  - kiểm tra tất định (công thức 1-3) và Monte Carlo theo Bảng 6-7;
  (2) FREYJA - kiểm tra tất định (Bảng 3-4) và Monte Carlo theo phân phối tam giác.
rồi in bảng so sánh "paper vs bản dựng lại" và lưu results/replication/*.csv.

Bảng ánh xạ này là đầu vào cho docs/mapping_paper_vs_ours.md. KHÔNG ép kết quả khớp:
mọi chênh lệch phải được ghi lại và giải thích trong báo cáo.

    python scripts/replicate_sigyn.py --n 100000 --seed 42
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.model import triangular_mean, triangular_ppf, triangular_sd  # noqa: E402

# ----- Bảng 6 của paper (tam giác: min, mode, max) ----- #
TAB6 = {
    "VM": (2, 6, 10),
    "M0": (0.25, 0.50, 0.75),
    "E0": (0.10, 0.25, 0.50),  # Bảng 7 và công thức (2) (E0=0.28) dùng min=0.10; Bảng 6 in 0.20 -> bất nhất trong paper
    "CE": (50_000, 1_000_000, 5_000_000),
    "DS": (0.50, 0.75, 1.00),
    "CM": (5_000, 10_000, 50_000),
}
SIGYN_COST_PAST_2023USD = 3_900_000 - 1_932_000  # SUY RA: tổng ≈ 3.9M (paper) trừ phần tương lai 1.932M; kiểm tra lại với PDF
SIGYN_COST_FUTURE = 1_932_000  # gia hạn 24 tháng; bất định tam giác 0.9x-1.2x (theo paper)


def sigyn_deterministic(e0_mean=None, ce_mean=None, rounded=True) -> dict:
    """Công thức (1)-(3). rounded=True dùng E0=0.28, CE=2.0M như paper in; False dùng trung bình tam giác chính xác."""
    VM = 6.0
    M0 = 0.5
    D0 = 0.0
    DS = 0.75
    E0 = 0.28 if rounded else triangular_mean(*TAB6["E0"])
    CE = 2_000_000 if rounded else triangular_mean(*TAB6["CE"])
    CM = 21_700 if rounded else triangular_mean(*TAB6["CM"])
    c_a = 12 * VM * (1 - D0 * M0) * E0 * CE
    c_s = 12 * VM * (1 - DS * M0) * E0 * CE + 12 * VM * DS * CM  # chi phí giảm thiểu CM tính trên các lỗ hổng phát hiện
    b_s = c_a - c_s
    cost = 3_900_000
    return {
        "C_A": c_a, "C_S": c_s, "B_S_annual": b_s, "B_5y": 5 * b_s,
        "net_5y": 5 * b_s - cost, "BCR": 5 * b_s / cost,
    }


def sigyn_mc(n: int, rng: np.random.Generator, e0_range=None) -> np.ndarray:
    """Monte Carlo theo cấu trúc Bảng 7 (Poisson/Binomial với p bất định, chi phí Normal).

    Một số chi tiết paper không nêu đủ nên được SUY RA ở đây (ghi trong báo cáo):
      - baseline dùng cùng V5 và cùng E0 với kịch bản có SIGYN;
      - D5 = Binomial(V5, DS), M5 = Binomial(D5, M0), E5 = Binomial(V5 - M5, E0);
      - baseline E5_0 = Binomial(V5, E0) (D0 = 0 nên không có giảm thiểu).
    """
    tab = dict(TAB6)
    if e0_range:
        tab["E0"] = e0_range
    u = lambda k: triangular_ppf(rng.random(n), *tab[k])  # noqa: E731
    v5 = rng.poisson(60 * u("VM"))
    ds, m0, e0 = u("DS"), u("M0"), u("E0")
    d5 = rng.binomial(v5, ds)
    m5 = rng.binomial(d5, m0)
    e5 = rng.binomial(v5 - m5, e0)
    e5_base = rng.binomial(v5, e0)
    # Chi phí trung bình: Normal(mean tam giác, SD tam giác / sqrt(số kỳ vọng))
    ce_mean, cm_mean = triangular_mean(*tab["CE"]), triangular_mean(*tab["CM"])
    ce_sd = triangular_sd(*tab["CE"]) / np.sqrt(90)   # 90 vụ khai thác kỳ vọng (paper)
    cm_sd = triangular_sd(*tab["CM"]) / np.sqrt(270)  # 270 lần giảm thiểu kỳ vọng (paper)
    c5e = rng.normal(ce_mean, ce_sd, n)
    c5m = rng.normal(cm_mean, cm_sd, n)
    cost_with = e5 * c5e + d5 * c5m
    cost_base = e5_base * c5e
    rd = SIGYN_COST_PAST_2023USD + SIGYN_COST_FUTURE * triangular_ppf(rng.random(n), 0.9, 1.0, 1.2)
    return cost_base - cost_with - rd


def freyja_deterministic() -> dict:
    out = {}
    for tag, idx in (("min", 0), ("mode", 1), ("max", 2)):
        fte = (150.3, 167, 183.7)[idx]
        sal = (94_150, 107_600, 134_500)[idx]
        pct = (0.20, 0.30, 0.50)[idx]
        red = (0.75, 0.90, 1.00)[idx]
        ann = fte * sal * pct * red
        out[tag] = {"annual": ann, "5y": 5 * ann}
    return out


def freyja_mc(n: int, rng: np.random.Generator, years: int) -> np.ndarray:
    fte = triangular_ppf(rng.random(n), 150.3, 167, 183.7)
    sal = triangular_ppf(rng.random(n), 94_150, 107_600, 134_500)
    pct = triangular_ppf(rng.random(n), 0.20, 0.30, 0.50)
    red = triangular_ppf(rng.random(n), 0.75, 0.90, 1.00)
    cost = 3_060_394 + triangular_ppf(rng.random(n), 1_377_208, 1_530_231, 1_836_277)
    return years * fte * sal * pct * red - cost


def stats(x: np.ndarray) -> dict:
    return {"mean": x.mean(), "sd": x.std(ddof=1), "p5": np.quantile(x, .05),
            "q1": np.quantile(x, .25), "median": np.median(x), "q3": np.quantile(x, .75), "p95": np.quantile(x, .95)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=100_000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="results/replication")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(a.seed)
    rows = []

    def add(item, paper, ours, note=""):
        rows.append({"hạng mục": item, "paper": paper, "bản dựng lại": ours,
                     "lệch tương đối": (ours - paper) / paper if paper else np.nan, "ghi chú": note})

    # ---------- SIGYN tất định ---------- #
    d = sigyn_deterministic(rounded=True)
    add("SIGYN C_A (USD/năm)", 40.32e6, d["C_A"], "công thức (2), E0=0.28, CE=2.0M")
    add("SIGYN C_S (USD/năm)", 26.4e6, d["C_S"], "paper in 26.4M; công thức (3) bị mất trong bản trích -> dựng lại")
    add("SIGYN B_S (USD/năm)", 13.93e6, d["B_S_annual"])
    add("SIGYN lợi ích 5 năm", 69.66e6, d["B_5y"])
    add("SIGYN net benefit 5 năm", 65.76e6, d["net_5y"], "chi phí R&D 3.9M")
    add("SIGYN BCR", 17.85, d["BCR"])
    # ---------- SIGYN Monte Carlo ---------- #
    for label, e0r in (("E0 min=0.10 (Bảng 7)", None), ("E0 min=0.20 (Bảng 6)", (0.20, 0.25, 0.50))):
        s = stats(sigyn_mc(a.n, rng, e0r))
        note = f"{a.n:,} mẫu, {label}"
        paper = {"mean": 69_737_269, "sd": 36_447_828, "p5": 19_216_778, "q1": 44_856_627,
                 "median": 65_573_922, "q3": 85_998_913, "p95": 149_463_155}
        for k, v in paper.items():
            add(f"SIGYN MC {k}", v, s[k], note)
    # ---------- FREYJA ---------- #
    f = freyja_deterministic()
    add("FREYJA lợi ích hằng năm, mode", 4_851_684, f["mode"]["annual"], "Bảng 4")
    add("FREYJA lợi ích 5 năm, mode", 24_258_420, f["mode"]["5y"], "Bảng 4")
    add("FREYJA lợi ích hằng năm, max", 12_353_825, f["max"]["annual"], "Bảng 4")
    for yrs in (5, 10):
        s = stats(freyja_mc(a.n, rng, yrs))
        note = f"{a.n:,} mẫu, {yrs} năm sử dụng (Bảng 3 ghi 1/5/2025-30/4/2035 = 10 năm; văn bản nói 5 năm)"
        for k, v in {"mean": 43_894_812, "sd": 1_977_658, "p5": 40_548_843, "p95": 47_228_679}.items():
            add(f"FREYJA MC {k} ({yrs} năm)", v, s[k], note)

    df = pd.DataFrame(rows)
    df.to_csv(out / "replication_vs_paper.csv", index=False)
    pd.set_option("display.width", 200, "display.max_colwidth", 60, "display.float_format", "{:,.3f}".format)
    print(df.drop(columns=["ghi chú"]).to_string(index=False))
    print(f"\nĐã lưu {out / 'replication_vs_paper.csv'}")
    print("Lưu ý: so sánh với bản PDF gốc trước khi kết luận; các chênh lệch lớn cần được giải thích trong báo cáo.")


if __name__ == "__main__":
    main()
