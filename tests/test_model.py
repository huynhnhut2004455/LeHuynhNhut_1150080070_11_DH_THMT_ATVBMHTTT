"""Unit test cho model.py (gồm negative test cho cấu hình/đầu vào sai)."""
import copy

import numpy as np
import pytest
from scipy.stats import spearmanr

from src.model import Model, load_config, triangular_mean, triangular_ppf, triangular_sd, validate_config

CFG_PATH = "config/default.yaml"


@pytest.fixture(scope="module")
def cfg():
    return load_config(CFG_PATH)


@pytest.fixture(scope="module")
def model(cfg):
    return Model(cfg)


# ---------- phân phối tam giác ---------- #
def test_triangular_bounds_and_mean():
    u = np.linspace(1e-9, 1 - 1e-9, 200_001)
    x = triangular_ppf(u, 2, 6, 10)
    assert x.min() >= 2 and x.max() <= 10
    assert abs(x.mean() - triangular_mean(2, 6, 10)) < 1e-3


def test_triangular_degenerate_returns_constant():
    assert np.all(triangular_ppf(np.array([0.1, 0.9]), 0, 0, 0) == 0)


def test_triangular_sd_matches_paper_equation_4():
    # SIGYN: SD_T của CE rồi chia sqrt(90) phải ≈ 113K như paper (Bảng 7)
    assert triangular_sd(50_000, 1_000_000, 5_000_000) / np.sqrt(90) == pytest.approx(113_000, rel=0.02)


# ---------- negative test: cấu hình sai ---------- #
@pytest.mark.parametrize(
    "mutate",
    [
        lambda c: c["threats"]["ransomware"].__setitem__("lambda", [3, 2, 1]),          # min > max
        lambda c: c["threats"]["ransomware"].__setitem__("p0", [0.1, 0.5, 1.5]),        # xác suất > 1
        lambda c: c["threats"]["ransomware"].__setitem__("loss_sigma", -1),
        lambda c: c["controls"]["mfa"].__setitem__("cost_per_level", [0, 50, 40, 100]),  # chi phí giảm
        lambda c: c["controls"]["mfa"].__setitem__("cost_per_level", [0, 1, 2]),         # sai số mức
        lambda c: c["effects"][0].__setitem__("control", "khong_ton_tai"),
        lambda c: c["effects"][0].__setitem__("target", "khac"),
        lambda c: c["effects"][0].__setitem__("max_reduction", [0.2, 0.5, 1.5]),
        lambda c: c.__setitem__("level_effect_fraction", [0.1, 0.5, 0.8, 1.0]),
        lambda c: c["experiment"].__setitem__("sampler", "sobol"),
        lambda c: c["experiment"].__setitem__("copula_rho", 1.0),
    ],
)
def test_invalid_config_rejected(cfg, mutate):
    bad = copy.deepcopy(cfg)
    mutate(bad)
    with pytest.raises(ValueError):
        validate_config(bad)


# ---------- danh mục & chi phí ---------- #
def test_portfolio_count_and_cost(model):
    p = model.all_portfolios()
    assert p.shape == (256, 4)
    assert len({tuple(r) for r in p}) == 256
    cost = model.nominal_cost(p)
    assert cost[0] == 0 and cost.max() == model.max_budget
    # chi phí đơn điệu khi tăng một mức
    assert model.nominal_cost(np.array([[1, 0, 0, 0]]))[0] < model.nominal_cost(np.array([[2, 0, 0, 0]]))[0]


def test_invalid_portfolio_rejected(model):
    sc = model.draw_scenarios(50, np.random.default_rng(0))
    with pytest.raises(ValueError):
        sc.loss_samples(np.array([0, 0, 0]))        # thiếu kiểm soát
    with pytest.raises(ValueError):
        sc.loss_samples(np.array([0, 0, 0, 9]))     # mức ngoài phạm vi
    with pytest.raises(ValueError):
        sc.loss_samples(np.array([-1, 0, 0, 0]))


# ---------- lấy mẫu & tái lập ---------- #
def test_same_seed_gives_identical_results(model):
    a = model.draw_scenarios(500, np.random.default_rng(7))
    b = model.draw_scenarios(500, np.random.default_rng(7))
    x = np.array([2, 1, 2, 1])
    assert np.array_equal(a.loss_samples(x), b.loss_samples(x))


def test_different_seed_differs(model):
    a = model.draw_scenarios(500, np.random.default_rng(7))
    b = model.draw_scenarios(500, np.random.default_rng(8))
    x = np.array([2, 1, 2, 1])
    assert not np.array_equal(a.loss_samples(x), b.loss_samples(x))


@pytest.mark.parametrize("sampler", ["lhs", "random"])
def test_sampled_params_within_ranges(model, sampler):
    params = model.sample_params(2000, np.random.default_rng(1), sampler)
    for s in model.specs:
        v = params[s.name]
        assert v.min() >= s.low - 1e-9 and v.max() <= s.high + 1e-9, s.name


def test_copula_induces_positive_correlation(model):
    ind = model.sample_params(4000, np.random.default_rng(3), "random", rho=0.0)
    cor = model.sample_params(4000, np.random.default_rng(3), "random", rho=0.7)
    a, b = "lambda[ransomware]", "loss_median[vuln_exploit]"
    assert abs(spearmanr(ind[a], ind[b]).statistic) < 0.06
    assert spearmanr(cor[a], cor[b]).statistic > 0.4


# ---------- tính đúng của mô hình ---------- #
def test_more_control_never_increases_loss_per_scenario(model):
    """Với common random numbers: nâng mức mọi kiểm soát => tổn thất từng kịch bản không tăng."""
    sc = model.draw_scenarios(800, np.random.default_rng(5))
    rng = np.random.default_rng(0)
    for _ in range(20):
        x = rng.integers(0, model.n_levels - 1, size=4)
        y = np.minimum(x + rng.integers(0, 2, size=4), model.n_levels - 1)
        assert np.all(sc.loss_samples(y) <= sc.loss_samples(x) + 1e-6)


def test_full_controls_reduce_expected_loss(model):
    sc = model.draw_scenarios(3000, np.random.default_rng(2))
    assert sc.loss_samples(np.array([3, 3, 3, 3])).mean() < 0.5 * sc.loss_samples(np.zeros(4, dtype=int)).mean()


def test_monte_carlo_mean_matches_analytic(model):
    """Kỳ vọng mô phỏng sự cố phải khớp công thức giải tích sum_k lam*p*s*E[L] (trong 4 sai số chuẩn)."""
    sc = model.draw_scenarios(30_000, np.random.default_rng(11), "random")
    for x in (np.zeros(4, dtype=int), np.array([2, 1, 2, 1]), np.array([3, 3, 3, 3])):
        d = sc.loss_samples(x) - sc.expected_loss_given_params(x)
        se = d.std(ddof=1) / np.sqrt(d.size)
        assert abs(d.mean()) < 4 * se, (x, d.mean(), se)


def test_cost_samples_scale_with_multiplier_range(model):
    sc = model.draw_scenarios(2000, np.random.default_rng(4))
    x = np.array([3, 3, 3, 3])
    c = sc.cost_samples(x)
    assert c.min() >= 0.9 * model.max_budget - 1e-6 and c.max() <= 1.2 * model.max_budget + 1e-6
