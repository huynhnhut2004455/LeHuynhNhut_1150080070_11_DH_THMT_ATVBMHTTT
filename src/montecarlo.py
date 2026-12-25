"""montecarlo.py - mô phỏng Monte Carlo và các chỉ số đánh giá danh mục.

Chỉ số (không chỉ một con số):
  EL_mean / EL_sd / EL_se     tổn thất kỳ vọng và sai số chuẩn Monte Carlo
  EL_p5 / EL_p95, VaR, CVaR   phân vị và rủi ro đuôi
  cost_mean                   chi phí kỳ vọng (có bất định hệ số chi phí)
  risk_reduction              EL(không kiểm soát) - EL(x)
  net_benefit_mean, bcr       lợi ích ròng và tỷ số lợi ích/chi phí (như paper)
  p_net_negative              P(lợi ích ròng < 0) - rủi ro "đầu tư không đáng"

CLI chạy nhanh một danh mục:
    python -m src.montecarlo --config config/default.yaml --portfolio 2 1 2 1 --n 10000 --seed 42
(thứ tự mức: patching mfa backup monitoring)
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from .model import Model, Scenarios, load_config, portfolio_code


def cvar(loss: np.ndarray, alpha: float) -> float:
    """Tổn thất trung bình của phần đuôi xấu nhất (1-alpha)."""
    var = np.quantile(loss, alpha)
    tail = loss[loss >= var]
    return float(tail.mean())


def summarize(loss: np.ndarray, alpha: float) -> dict[str, float]:
    return {
        "EL_mean": float(loss.mean()),
        "EL_sd": float(loss.std(ddof=1)),
        "EL_se": float(loss.std(ddof=1) / np.sqrt(loss.size)),
        "EL_p5": float(np.quantile(loss, 0.05)),
        "EL_p50": float(np.quantile(loss, 0.50)),
        "EL_p95": float(np.quantile(loss, 0.95)),
        "VaR": float(np.quantile(loss, alpha)),
        "CVaR": cvar(loss, alpha),
    }


def evaluate_portfolio(sc: Scenarios, x: np.ndarray, alpha: float, loss0: np.ndarray | None = None) -> dict[str, float]:
    """Mọi chỉ số của một danh mục trên một tập kịch bản."""
    loss = sc.loss_samples(x)
    cost = sc.cost_samples(x)
    if loss0 is None:
        loss0 = sc.loss_samples(np.zeros(len(x), dtype=int))
    out = summarize(loss, alpha)
    benefit = loss0 - loss
    net = benefit - cost
    out.update(
        cost_nominal=float(sc.model.nominal_cost(x)[0]),
        cost_mean=float(cost.mean()),
        risk_reduction=float(benefit.mean()),
        net_benefit_mean=float(net.mean()),
        net_benefit_se=float(net.std(ddof=1) / np.sqrt(net.size)),
        bcr=float(benefit.mean() / cost.mean()) if cost.mean() > 0 else float("nan"),
        p_net_negative=float((net < 0).mean()),
    )
    return out


def evaluate_all(sc: Scenarios, portfolios: np.ndarray, alpha: float) -> pd.DataFrame:
    """Đánh giá toàn bộ danh mục trên CÙNG tập kịch bản (common random numbers)."""
    loss0 = sc.loss_samples(np.zeros(portfolios.shape[1], dtype=int))
    rows = []
    for x in portfolios:
        r = evaluate_portfolio(sc, x, alpha, loss0)
        r["code"] = portfolio_code(x)
        for name, v in zip(sc.model.controls, x):
            r[f"lvl_{name}"] = int(v)
        rows.append(r)
    df = pd.DataFrame(rows)
    cols = ["code"] + [f"lvl_{c}" for c in sc.model.controls]
    return df[cols + [c for c in df.columns if c not in cols]]


def _main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="config/default.yaml")
    ap.add_argument("--portfolio", type=int, nargs="+", required=True, help="mức cho từng kiểm soát")
    ap.add_argument("--n", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--rho", type=float, default=0.0, help=">0: biến thể copula")
    args = ap.parse_args()

    cfg = load_config(args.config)
    model = Model(cfg)
    if len(args.portfolio) != len(model.controls):
        raise SystemExit(f"Cần {len(model.controls)} mức cho {model.controls}")
    rng = np.random.default_rng(args.seed)
    sc = model.draw_scenarios(args.n, rng, cfg["experiment"]["sampler"], args.rho)
    res = evaluate_portfolio(sc, np.array(args.portfolio), cfg["experiment"]["cvar_alpha"])
    print(f"Danh mục {dict(zip(model.controls, args.portfolio))}  n={args.n} seed={args.seed} rho={args.rho}")
    for k, v in res.items():
        print(f"  {k:>18s}: {v:,.4f}" if abs(v) < 10 else f"  {k:>18s}: {v:,.0f}")


if __name__ == "__main__":
    _main()
