"""optimize.py - chọn danh mục tối ưu dưới ràng buộc ngân sách + các baseline.

Không gian tìm kiếm chỉ có (số mức)^(số kiểm soát) = 4^4 = 256 danh mục, nên
LIỆT KÊ TOÀN BỘ cho nghiệm TỐI ƯU CHÍNH XÁC (trên tập kịch bản đã cho). Hàm mục tiêu
không tuyến tính (tích các hệ số giảm), nên không ép về MILP. Nếu mở rộng lên nhiều
kiểm soát/mức, hãy thay `select_best` bằng heuristic (greedy, tìm kiếm cục bộ).

Phương pháp:
  A  equal_split     chia đều ngân sách cho các kiểm soát (baseline ngây thơ)
  B  deterministic   tối ưu chỉ tại giá trị 'mode' (như Bảng 4 trong paper, không MC)
  C  greedy          tăng mức theo tỷ lệ giảm tổn thất / chi phí biên (heuristic)
  P  paper-style     MC độc lập, tối ưu tổn thất KỲ VỌNG (tái lập tinh thần paper)
  V1 copula + EL     biến thể: tham số tương quan, tối ưu kỳ vọng
  V2 copula + CVaR   biến thể: tham số tương quan, tối ưu rủi ro đuôi CVaR
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .model import Model, portfolio_code


def feasible_mask(model: Model, portfolios: np.ndarray, budget: float) -> np.ndarray:
    if budget < 0:
        raise ValueError("ngân sách phải >= 0")
    return model.nominal_cost(portfolios) <= budget + 1e-9


def select_best(table: pd.DataFrame, budget: float, objective: str = "EL_mean") -> pd.Series:
    """Chọn danh mục có `objective` nhỏ nhất trong số danh mục khả thi.

    Hòa -> chọn chi phí danh nghĩa thấp hơn, rồi mã danh mục nhỏ hơn (xác định, tái lập được).
    Luôn có nghiệm khả thi vì danh mục 0000 có chi phí 0.
    """
    feas = table[table["cost_nominal"] <= budget + 1e-9]
    if feas.empty:
        raise ValueError("Không có danh mục khả thi (ngân sách âm?)")
    feas = feas.sort_values([objective, "cost_nominal", "code"], kind="mergesort")
    return feas.iloc[0]


def baseline_equal_split(model: Model, budget: float) -> np.ndarray:
    """Mỗi kiểm soát được B/C; chọn mức cao nhất không vượt phần của nó."""
    share = budget / len(model.controls)
    x = np.zeros(len(model.controls), dtype=int)
    for i in range(len(model.controls)):
        ok = np.where(model.cost_table[i] <= share + 1e-9)[0]
        x[i] = int(ok.max())
    return x


def baseline_deterministic(model: Model, portfolios: np.ndarray, budget: float) -> np.ndarray:
    """Tối ưu trên kịch bản 'mode' duy nhất bằng kỳ vọng giải tích (không Monte Carlo)."""
    sc = model.scenarios_from_params(model.mode_params())
    el = np.array([sc.expected_loss_given_params(x)[0] for x in portfolios])
    mask = feasible_mask(model, portfolios, budget)
    cost = model.nominal_cost(portfolios)
    order = np.lexsort((np.arange(len(portfolios)), cost, el))  # el chính, rồi cost, rồi chỉ số
    for j in order:
        if mask[j]:
            return portfolios[j]
    raise ValueError("Không có danh mục khả thi")


def baseline_greedy(model: Model, table: pd.DataFrame, budget: float) -> np.ndarray:
    """Greedy: lặp lại nâng 1 mức cho kiểm soát có (ΔEL / Δchi phí) tốt nhất trong ngân sách.

    Dùng bảng EL đã tính trên tập huấn luyện để tra cứu.
    """
    el_by_code = dict(zip(table["code"], table["EL_mean"]))
    x = np.zeros(len(model.controls), dtype=int)
    while True:
        cur_code = portfolio_code(x)
        best, best_ratio = None, 0.0
        for i in range(len(x)):
            if x[i] + 1 >= model.n_levels:
                continue
            y = x.copy()
            y[i] += 1
            dcost = model.nominal_cost(y)[0] - model.nominal_cost(x)[0]
            if model.nominal_cost(y)[0] > budget + 1e-9 or dcost <= 0:
                continue
            gain = el_by_code[cur_code] - el_by_code[portfolio_code(y)]
            if gain > 0 and gain / dcost > best_ratio:
                best, best_ratio = y, gain / dcost
        if best is None:
            return x
        x = best


def budget_grid(model: Model, fractions: list[float]) -> list[float]:
    return [float(f) * model.max_budget for f in fractions]
