"""sensitivity.py - phân tích độ nhạy.

1) tornado_table: một-biến-một-lần. Mỗi tham số được đặt ở min và max, các tham số khác
   ở mode; đo thay đổi của LỢI ÍCH RÒNG tất định = [EL(0) - EL(x)] - chi phí(x).
   (Tương ứng khuyến nghị break-even / độ nhạy trong paper.)
2) spearman_table: độ nhạy TOÀN CỤC bằng tương quan hạng Spearman giữa từng tham số
   và tổn thất cả năm trên các mẫu Monte Carlo (bắt được tương tác & phi tuyến đơn điệu).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from .model import Model, Scenarios


def _net_benefit_det(model: Model, params: dict[str, np.ndarray], x: np.ndarray) -> float:
    sc = model.scenarios_from_params(params)
    zero = np.zeros(len(model.controls), dtype=int)
    benefit = sc.expected_loss_given_params(zero)[0] - sc.expected_loss_given_params(x)[0]
    return float(benefit - sc.cost_samples(x)[0])


def tornado_table(model: Model, x: np.ndarray) -> pd.DataFrame:
    base_params = model.mode_params()
    base = _net_benefit_det(model, base_params, x)
    rows = []
    for s in model.specs:
        vals = {}
        for tag, v in (("low", s.low), ("high", s.high)):
            p = {k: a.copy() for k, a in base_params.items()}
            p[s.name] = np.array([v])
            vals[tag] = _net_benefit_det(model, p, x)
        rows.append(
            {
                "param": s.name,
                "kind": s.kind,
                "low_value": s.low,
                "high_value": s.high,
                "net_benefit_at_low": vals["low"],
                "net_benefit_at_high": vals["high"],
                "swing": abs(vals["high"] - vals["low"]),
                "base": base,
            }
        )
    return pd.DataFrame(rows).sort_values("swing", ascending=False).reset_index(drop=True)


def spearman_table(sc: Scenarios, x: np.ndarray) -> pd.DataFrame:
    loss = sc.loss_samples(x)
    rows = []
    for name, arr in sc.params.items():
        if np.ptp(arr) == 0:
            rho = 0.0
        else:
            rho = float(spearmanr(arr, loss).statistic)
        rows.append({"param": name, "spearman_with_loss": rho, "abs_rho": abs(rho)})
    return pd.DataFrame(rows).sort_values("abs_rho", ascending=False).reset_index(drop=True)
