"""run_experiments.py - chạy toàn bộ ma trận thí nghiệm có kiểm soát.

    python -m src.run_experiments --config config/default.yaml --out results

Quy trình mỗi seed s:
  1. Sinh tập HUẤN LUYỆN (n_train) ở hai "thế giới": độc lập (paper) và tương quan (biến thể).
  2. Mỗi phương pháp CHỌN danh mục cho từng ngân sách (chỉ nhìn tập huấn luyện).
  3. ĐÁNH GIÁ danh mục đã chọn trên tập kịch bản MỚI, độc lập (n_eval) ở cả hai thế giới
     -> không chọn-và-đo trên cùng một mẫu (tránh lạc quan do chọn lọc, tức "leakage" của bài này).
  4. So sánh cặp (paired) với baseline A bằng khoảng tin cậy 95% trên từng kịch bản.
Không có bước chọn kết quả tốt nhất: mọi (seed, ngân sách, phương pháp) đều được ghi lại.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import platform
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from . import plots
from .model import Model, load_config, parse_code, portfolio_code
from .montecarlo import evaluate_all
from .optimize import (
    baseline_deterministic,
    baseline_equal_split,
    baseline_greedy,
    budget_grid,
    select_best,
)
from .sensitivity import spearman_table, tornado_table

log = logging.getLogger("bcra")

# role id cho SeedSequence: cùng seed nhưng khác vai trò -> dòng ngẫu nhiên độc lập, tái lập được
ROLE = {"train_indep": 1, "train_corr": 2, "eval_indep": 3, "eval_corr": 4, "convergence": 5, "sens": 6}

# (tên, thế giới huấn luyện, hàm chọn)
METHODS = ["A_equal_split", "B_deterministic", "C_greedy", "P_paper_EL", "V1_copula_EL", "V2_copula_CVaR"]


def rng_for(seed: int, role: str) -> np.random.Generator:
    return np.random.default_rng(np.random.SeedSequence([seed, ROLE[role]]))


def code_of(x) -> str:
    return portfolio_code(x)


def pick(method: str, model: Model, portfolios, budget, tables):
    """Trả về danh mục (mảng mức) mà phương pháp chọn ở ngân sách này."""
    if method == "A_equal_split":
        return baseline_equal_split(model, budget)
    if method == "B_deterministic":
        return baseline_deterministic(model, portfolios, budget)
    if method == "C_greedy":
        return baseline_greedy(model, tables["train_indep"], budget)
    if method == "P_paper_EL":
        row = select_best(tables["train_indep"], budget, "EL_mean")
    elif method == "V1_copula_EL":
        row = select_best(tables["train_corr"], budget, "EL_mean")
    elif method == "V2_copula_CVaR":
        row = select_best(tables["train_corr"], budget, "CVaR")
    else:
        raise ValueError(method)
    return parse_code(row["code"])


def paired_diff(sc, x, x_ref):
    """Hiệu tổn thất theo từng kịch bản (x - x_ref) -> trung bình và CI 95% (xấp xỉ chuẩn)."""
    d = sc.loss_samples(x) - sc.loss_samples(x_ref)
    m = float(d.mean())
    se = float(d.std(ddof=1) / np.sqrt(d.size))
    return m, m - 1.96 * se, m + 1.96 * se


def peak_mem_mb() -> float:
    """RAM đỉnh (MB). Module `resource` chỉ có trên Linux/macOS; trên Windows trả về NaN."""
    try:
        import resource
    except ImportError:
        return float("nan")
    kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return kb / (1024.0 if sys.platform != "darwin" else 1024.0 * 1024.0)  # Linux: KB; macOS: byte


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="config/default.yaml")
    ap.add_argument("--out", default="results")
    ap.add_argument("--quick", action="store_true", help="chạy nhanh để kiểm tra (ít mẫu, 1 seed)")
    args = ap.parse_args(argv)

    out = Path(args.out)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    (out / "figures").mkdir(parents=True, exist_ok=True)
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler("logs/run.log", mode="w", encoding="utf-8"), logging.StreamHandler()],
    )

    cfg_path = Path(args.config)
    cfg = load_config(cfg_path)
    ex = cfg["experiment"]
    if args.quick:
        ex.update(seeds=ex["seeds"][:1], n_train=500, n_eval=1000, convergence_n=[200, 500],
                  budget_fractions=[0.25, 0.5, 1.0])
    model = Model(cfg)
    portfolios = model.all_portfolios()
    alpha = ex["cvar_alpha"]
    budgets = budget_grid(model, ex["budget_fractions"])
    t_start = time.perf_counter()
    timings: dict[str, float] = {}
    log.info("Cấu hình: %s | %d danh mục | ngân sách=%s", cfg_path, len(portfolios), [round(b) for b in budgets])

    run_rows, paired_rows, tables_saved = [], [], {}
    for seed in ex["seeds"]:
        t0 = time.perf_counter()
        tables, scen = {}, {}
        for role, rho in (("train_indep", 0.0), ("train_corr", ex["copula_rho"]),
                          ("eval_indep", 0.0), ("eval_corr", ex["copula_rho"])):
            n = ex["n_train"] if role.startswith("train") else ex["n_eval"]
            scen[role] = model.draw_scenarios(n, rng_for(seed, role), ex["sampler"], rho)
            tables[role] = evaluate_all(scen[role], portfolios, alpha)
        timings[f"seed{seed}_simulate_s"] = time.perf_counter() - t0
        if seed == ex["seeds"][0]:
            tables_saved = tables
        for role, df in tables.items():
            df.assign(seed=seed, role=role).to_csv(out / "raw" / f"portfolio_table_seed{seed}_{role}.csv", index=False)

        for bf, budget in zip(ex["budget_fractions"], budgets):
            chosen = {m: pick(m, model, portfolios, budget, tables) for m in METHODS}
            for m, x in chosen.items():
                for world in ("indep", "corr"):
                    ev = tables[f"eval_{world}"]
                    row = ev[ev["code"] == code_of(x)].iloc[0].to_dict()
                    train_role = "train_corr" if m.startswith("V") else "train_indep"
                    tr = tables[train_role]
                    train_row = tr[tr["code"] == code_of(x)].iloc[0]
                    row.update(
                        seed=seed, budget_fraction=bf, budget=budget, method=m, eval_world=world,
                        train_EL_mean=float(train_row["EL_mean"]),
                        optimism_gap=float(row["EL_mean"] - train_row["EL_mean"]),  # >0: mẫu huấn luyện quá lạc quan
                    )
                    if m != "A_equal_split":
                        d, lo, hi = paired_diff(scen[f"eval_{world}"], x, chosen["A_equal_split"])
                        row.update(diff_EL_vs_A=d, diff_EL_vs_A_lo=lo, diff_EL_vs_A_hi=hi)
                    run_rows.append(row)
        log.info("seed %d xong (%.1fs)", seed, time.perf_counter() - t0)

    runs = pd.DataFrame(run_rows)
    runs.to_csv(out / "raw" / "runs.csv", index=False)

    # ---- tổng hợp qua các seed ---- #
    keys = ["method", "budget_fraction", "eval_world"]
    metrics = ["EL_mean", "CVaR", "cost_mean", "risk_reduction", "net_benefit_mean", "bcr", "p_net_negative", "optimism_gap"]
    agg = runs.groupby(keys)[metrics].agg(["mean", "std"])
    agg.columns = [f"{a}_{b}" for a, b in agg.columns]
    stab = (
        runs.groupby(keys)["code"]
        .agg(modal_portfolio=lambda s: s.value_counts().index[0],
             stability=lambda s: s.value_counts().iloc[0] / len(s))
    )
    summary = agg.join(stab).reset_index()
    summary.to_csv(out / "summary.csv", index=False)

    sig = runs[runs["method"] != "A_equal_split"].copy()
    sig["improves_sig"] = sig["diff_EL_vs_A_hi"] < 0
    sig["worse_sig"] = sig["diff_EL_vs_A_lo"] > 0
    paired = sig.groupby(keys).agg(
        mean_diff_EL_vs_A=("diff_EL_vs_A", "mean"),
        seeds_sig_better=("improves_sig", "sum"),
        seeds_sig_worse=("worse_sig", "sum"),
        n_seeds=("seed", "nunique"),
    ).reset_index()
    paired.to_csv(out / "paired_vs_baselineA.csv", index=False)

    # ---- độ nhạy (trên danh mục P ở ngân sách trung bình, seed đầu) ---- #
    t0 = time.perf_counter()
    mid_budget = budgets[len(budgets) // 2]
    x_sens = pick("P_paper_EL", model, portfolios, mid_budget, {"train_indep": tables_saved["train_indep"]})
    tor = tornado_table(model, x_sens)
    tor.to_csv(out / "raw" / "sensitivity_tornado.csv", index=False)
    sp = spearman_table(model.draw_scenarios(ex["n_eval"], rng_for(ex["seeds"][0], "sens"), ex["sampler"], 0.0), x_sens)
    sp.to_csv(out / "raw" / "sensitivity_spearman.csv", index=False)
    timings["sensitivity_s"] = time.perf_counter() - t0
    log.info("Độ nhạy cho danh mục %s (ngân sách %.0f): top tham số = %s",
             model.portfolio_label(x_sens), mid_budget, tor["param"].head(3).tolist())

    # ---- hội tụ + chi phí tính toán theo số mẫu ---- #
    conv_rows = []
    cb = ex["convergence_budget_fraction"] * model.max_budget
    for n in ex["convergence_n"]:
        for seed in ex["seeds"]:
            t0 = time.perf_counter()
            sc = model.draw_scenarios(n, rng_for(seed, "convergence"), ex["sampler"], 0.0)
            tb = evaluate_all(sc, portfolios, alpha)
            best = select_best(tb, cb, "EL_mean")
            conv_rows.append(dict(n=n, seed=seed, best=best["code"], EL_mean=best["EL_mean"],
                                  EL_se=best["EL_se"], seconds=time.perf_counter() - t0))
    conv = pd.DataFrame(conv_rows)
    conv.to_csv(out / "raw" / "convergence.csv", index=False)

    # ---- hình ---- #
    plots.frontier(model, tables_saved["eval_indep"], runs, out / "figures" / "frontier.png")
    plots.method_comparison(runs, out / "figures" / "method_comparison.png")
    plots.tornado(tor, ex["tornado_top_k"], model.portfolio_label(x_sens), out / "figures" / "tornado.png")
    plots.convergence(conv, out / "figures" / "convergence.png")

    # ---- metadata tái lập ---- #
    import scipy, yaml  # noqa: E401
    meta = {
        "config_file": str(cfg_path),
        "config_sha256": hashlib.sha256(cfg_path.read_bytes()).hexdigest(),
        "seeds": ex["seeds"],
        "quick_mode": args.quick,
        "python": sys.version,
        "platform": platform.platform(),
        "cpu_count": __import__("os").cpu_count(),
        "numpy": np.__version__, "pandas": pd.__version__, "scipy": scipy.__version__, "pyyaml": yaml.__version__,
        "wall_seconds_total": time.perf_counter() - t_start,
        "peak_rss_mb": peak_mem_mb(),
        "timings": timings,
        "n_portfolios": int(len(portfolios)),
        "n_runs_rows": int(len(runs)),
    }
    (out / "run_metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("Xong trong %.1fs, RAM đỉnh %.0f MB (NaN = không đo được trên Windows). Kết quả ở %s/", meta["wall_seconds_total"], meta["peak_rss_mb"], out)


if __name__ == "__main__":
    main()
