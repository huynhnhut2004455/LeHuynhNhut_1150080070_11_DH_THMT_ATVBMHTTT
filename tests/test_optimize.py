"""Test cho montecarlo.py và optimize.py."""
import numpy as np
import pytest

from src.model import Model, load_config, portfolio_code
from src.montecarlo import cvar, evaluate_all
from src.optimize import (
    baseline_deterministic, baseline_equal_split, baseline_greedy, budget_grid, feasible_mask, select_best,
)


@pytest.fixture(scope="module")
def setup():
    cfg = load_config("config/default.yaml")
    m = Model(cfg)
    P = m.all_portfolios()
    sc = m.draw_scenarios(1500, np.random.default_rng(1))
    return m, P, evaluate_all(sc, P, 0.95)


def test_cvar_on_known_array():
    x = np.arange(1, 101, dtype=float)  # 1..100
    assert cvar(x, 0.95) == pytest.approx(np.mean([95.05, 96, 97, 98, 99, 100]), rel=0.02)
    assert cvar(x, 0.95) >= np.quantile(x, 0.95) >= x.mean()


def test_table_metrics_are_consistent(setup):
    m, P, t = setup
    assert len(t) == 256 and t["code"].is_unique
    assert (t["CVaR"] >= t["VaR"] - 1e-6).all() and (t["VaR"] >= t["EL_p50"] - 1e-6).all()
    zero = t[t["code"] == "0-0-0-0"].iloc[0]
    assert zero["risk_reduction"] == pytest.approx(0, abs=1e-6) and zero["cost_mean"] == 0
    assert ((t["p_net_negative"] >= 0) & (t["p_net_negative"] <= 1)).all()


def test_selection_never_exceeds_budget(setup):
    m, P, t = setup
    for b in budget_grid(m, [0.0, 0.1, 0.25, 0.5, 0.75, 1.0]):
        for obj in ("EL_mean", "CVaR"):
            assert select_best(t, b, obj)["cost_nominal"] <= b + 1e-9


def test_zero_budget_selects_nothing_and_negative_budget_fails(setup):
    m, P, t = setup
    assert select_best(t, 0.0)["code"] == "0-0-0-0"
    with pytest.raises(ValueError):
        select_best(t, -1.0)
    with pytest.raises(ValueError):
        feasible_mask(m, P, -5)


def test_optimum_non_increasing_in_budget(setup):
    m, P, t = setup
    els = [select_best(t, b)["EL_mean"] for b in budget_grid(m, np.linspace(0, 1, 11))]
    assert all(b <= a + 1e-9 for a, b in zip(els, els[1:]))


def test_optimum_not_worse_than_any_baseline_in_sample(setup):
    """Trên CHÍNH tập huấn luyện, nghiệm liệt kê toàn bộ phải tốt nhất (kiểm tra tính đúng của tối ưu)."""
    m, P, t = setup
    for b in budget_grid(m, [0.1, 0.25, 0.5, 0.75, 1.0]):
        best = select_best(t, b)["EL_mean"]
        for x in (baseline_equal_split(m, b), baseline_deterministic(m, P, b), baseline_greedy(m, t, b)):
            assert m.nominal_cost(x)[0] <= b + 1e-9
            assert best <= t[t["code"] == portfolio_code(x)]["EL_mean"].iloc[0] + 1e-6


def test_equal_split_respects_share(setup):
    """Mỗi kiểm soát nhận đúng B/C; mức chọn là mức cao nhất không vượt phần đó."""
    m, P, t = setup
    assert baseline_equal_split(m, 0.0).sum() == 0
    for b in budget_grid(m, [0.1, 0.5, 1.0]):
        x = baseline_equal_split(m, b)
        share = b / len(m.controls)
        for i, lvl in enumerate(x):
            assert m.cost_table[i][lvl] <= share + 1e-9
            if lvl + 1 < m.n_levels:
                assert m.cost_table[i][lvl + 1] > share + 1e-9
