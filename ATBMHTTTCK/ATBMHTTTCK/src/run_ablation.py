"""run_ablation.py - ablation / phân tích độ ổn định cho báo cáo (bước 7 của đề).

    python -m src.run_ablation --config config/default.yaml --out results/ablation [--budget-fraction 0.5] [--quick]

Ba thí nghiệm, mỗi cái trả lời một câu hỏi:
  A. rho_sweep      Mức tương quan ρ thay đổi thì danh mục tối ưu-theo-kỳ-vọng và tối ưu-theo-CVaR khác nhau thế nào?
  B. sampler        Latin Hypercube có giảm nhiễu so với lấy mẫu ngẫu nhiên thường không? (độ lệch chuẩn của ước lượng EL)
  C. drop_one       Bỏ từng kiểm soát khỏi danh mục tối ưu thì tổn thất tăng bao nhiêu và có đáng chi phí không?
Mọi seed lấy từ config (experiment.seeds). Chọn danh mục trên tập huấn luyện, đo trên tập kịch bản mới.
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from .model import Model, load_config, parse_code
from .montecarlo import evaluate_all
from .optimize import select_best

log = logging.getLogger("bcra.ablation")


def rng(seed: int, *tag: int) -> np.random.Generator:
    """Dòng ngẫu nhiên độc lập, tái lập được theo (seed, tag...). Tag khác nhau => dòng khác nhau."""
    return np.random.default_rng(np.random.SeedSequence([seed, 900, *tag]))


def ablation_rho(model, cfg, budget, P, rhos, seeds) -> pd.DataFrame:
    ex, alpha = cfg["experiment"], cfg["experiment"]["cvar_alpha"]
    rows = []
    for ri, rho in enumerate(rhos):
        for seed in seeds:
            tr = evaluate_all(model.draw_scenarios(ex["n_train"], rng(seed, 1, ri), ex["sampler"], rho), P, alpha)
            ev = evaluate_all(model.draw_scenarios(ex["n_eval"], rng(seed, 2, ri), ex["sampler"], rho), P, alpha)
            by_code = ev.set_index("code")
            c_el = select_best(tr, budget, "EL_mean")["code"]
            c_cv = select_best(tr, budget, "CVaR")["code"]
            rows.append({
                "rho": rho, "seed": seed, "best_by_EL": c_el, "best_by_CVaR": c_cv, "same": c_el == c_cv,
                "EL_of_ELbest": by_code.loc[c_el, "EL_mean"], "CVaR_of_ELbest": by_code.loc[c_el, "CVaR"],
                "EL_of_CVaRbest": by_code.loc[c_cv, "EL_mean"], "CVaR_of_CVaRbest": by_code.loc[c_cv, "CVaR"],
            })
    df = pd.DataFrame(rows)
    df["CVaR_reduction_by_CVaR_choice"] = df["CVaR_of_ELbest"] - df["CVaR_of_CVaRbest"]
    df["EL_price_of_CVaR_choice"] = df["EL_of_CVaRbest"] - df["EL_of_ELbest"]
    return df


def ablation_sampler(model, cfg, x, replicates: int, n: int, seeds) -> pd.DataFrame:
    rows = []
    for sampler in ("lhs", "random"):
        means = []
        for r in range(replicates):
            seed = seeds[0] * 1000 + r
            sc = model.draw_scenarios(n, rng(seed, 3), sampler, 0.0)
            means.append(sc.loss_samples(x).mean())
        means = np.array(means)
        rows.append({"sampler": sampler, "n": n, "replicates": replicates, "portfolio": "-".join(map(str, x)),
                     "mean_of_EL": means.mean(), "sd_of_EL_estimate": means.std(ddof=1)})
    df = pd.DataFrame(rows)
    df["sd_ratio_vs_random"] = df["sd_of_EL_estimate"] / df.loc[df["sampler"] == "random", "sd_of_EL_estimate"].iloc[0]
    return df


def ablation_drop_one(model, cfg, budget, P, seeds) -> pd.DataFrame:
    ex, alpha = cfg["experiment"], cfg["experiment"]["cvar_alpha"]
    rows = []
    for seed in seeds:
        tr = evaluate_all(model.draw_scenarios(ex["n_train"], rng(seed, 4), ex["sampler"], 0.0), P, alpha)
        x = parse_code(select_best(tr, budget, "EL_mean")["code"])
        sc = model.draw_scenarios(ex["n_eval"], rng(seed, 5), ex["sampler"], 0.0)
        base_loss = sc.loss_samples(x)
        for i, c in enumerate(model.controls):
            if x[i] == 0:
                continue
            y = x.copy()
            y[i] = 0
            d = sc.loss_samples(y) - base_loss          # >0: bỏ kiểm soát này làm tổn thất tăng
            se = d.std(ddof=1) / np.sqrt(d.size)
            saved = model.nominal_cost(x)[0] - model.nominal_cost(y)[0]
            rows.append({
                "seed": seed, "portfolio": "-".join(map(str, x)), "dropped": c, "level_dropped": int(x[i]),
                "EL_increase": d.mean(), "EL_increase_lo95": d.mean() - 1.96 * se, "EL_increase_hi95": d.mean() + 1.96 * se,
                "cost_saved": saved, "net_value_of_control": d.mean() - saved,   # >0: kiểm soát đáng đồng tiền
            })
    return pd.DataFrame(rows)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="config/default.yaml")
    ap.add_argument("--out", default="results/ablation")
    ap.add_argument("--budget-fraction", type=float, default=0.5)
    ap.add_argument("--rhos", type=float, nargs="+", default=[0.0, 0.3, 0.5, 0.7])
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    cfg = load_config(a.config)
    ex = cfg["experiment"]
    if a.quick:
        ex.update(seeds=ex["seeds"][:2], n_train=500, n_eval=1000)
    model = Model(cfg)
    P = model.all_portfolios()
    budget = a.budget_fraction * model.max_budget
    seeds = ex["seeds"]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pd.set_option("display.width", 200, "display.float_format", "{:,.2f}".format)

    A = ablation_rho(model, cfg, budget, P, a.rhos, seeds)
    A.to_csv(out / "ablation_rho_sweep.csv", index=False)
    sA = A.groupby("rho").agg(seeds_same_choice=("same", "mean"), CVaR_reduction=("CVaR_reduction_by_CVaR_choice", "mean"),
                              EL_price=("EL_price_of_CVaR_choice", "mean"))
    print(f"\n[A] Ngân sách {budget:,.0f} USD. 'seeds_same_choice' = tỷ lệ seed mà tối ưu-EL và tối ưu-CVaR trùng nhau")
    print(sA)

    x_ref = parse_code(select_best(evaluate_all(model.draw_scenarios(ex["n_train"], rng(seeds[0], 6), ex["sampler"], 0.0), P, 0.95),
                                   budget, "EL_mean")["code"])
    B = ablation_sampler(model, cfg, x_ref, replicates=10 if a.quick else 30, n=500 if a.quick else 1000, seeds=seeds)
    B.to_csv(out / "ablation_sampler.csv", index=False)
    print("\n[B] LHS vs ngẫu nhiên thường (sd_ratio < 1 = LHS ít nhiễu hơn):")
    print(B[["sampler", "n", "replicates", "mean_of_EL", "sd_of_EL_estimate", "sd_ratio_vs_random"]])

    C = ablation_drop_one(model, cfg, budget, P, seeds)
    C.to_csv(out / "ablation_drop_one.csv", index=False)
    sC = C.groupby("dropped").agg(level=("level_dropped", "mean"), EL_increase=("EL_increase", "mean"),
                                  cost_saved=("cost_saved", "mean"), net_value=("net_value_of_control", "mean"))
    print("\n[C] Bỏ từng kiểm soát khỏi danh mục tối ưu (net_value > 0: kiểm soát đó đáng đồng tiền):")
    print(sC)
    log.info("Đã lưu 3 bảng vào %s", out)


if __name__ == "__main__":
    main()
