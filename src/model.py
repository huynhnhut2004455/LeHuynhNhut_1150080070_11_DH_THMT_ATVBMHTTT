"""model.py - mô hình tổn thất theo danh mục kiểm soát (BCRA).

Ý tưởng bám paper John et al. (2026), DOI 10.1093/cybsec/tyag009:
  - mỗi tham số có khoảng [min, mode, max] -> phân phối tam giác;
  - lợi ích = tổn thất kỳ vọng khi KHÔNG có kiểm soát - tổn thất khi có kiểm soát;
  - chi phí kiểm soát cũng bất định (hệ số 0.9x - 1.2x như paper).

Mở rộng so với paper: nhiều vector đe dọa k, nhiều kiểm soát i (patching, MFA,
backup, monitoring), tối ưu danh mục dưới ràng buộc ngân sách.

Quy ước:
    annual_loss = sum_k  sum_{sự cố j thuộc k} 1[u_j < p_k(x)] * L_j * s_k(x)
    p_k(x)  = p0_k * prod_{i: target=prob}     (1 - r_{ik} * f[x_i])
    s_k(x)  =        prod_{i: target=severity} (1 - r_{ik} * f[x_i])
Số sự cố ~ Poisson(lambda_k); L_j ~ Lognormal(median_k, sigma_k).
Dùng "common random numbers": cùng một u_j và L_j cho MỌI danh mục, nên so sánh
giữa các danh mục ít nhiễu và p_k(x) giảm thì tổn thất không bao giờ tăng.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml
from scipy.stats import norm, qmc

# --------------------------------------------------------------------------- #
# Phân phối tam giác (cài đặt riêng để xử lý min == max, như D0 = 0 trong paper)
# --------------------------------------------------------------------------- #


def triangular_ppf(u: np.ndarray, low: float, mode: float, high: float) -> np.ndarray:
    """Hàm phân vị (inverse CDF) của phân phối tam giác."""
    u = np.asarray(u, dtype=float)
    if high == low:
        return np.full(u.shape, float(low))
    fc = (mode - low) / (high - low)
    left = low + np.sqrt(u * (high - low) * (mode - low))
    right = high - np.sqrt((1.0 - u) * (high - low) * (high - mode))
    return np.where(u < fc, left, right)


def triangular_mean(low: float, mode: float, high: float) -> float:
    return (low + mode + high) / 3.0


def triangular_sd(low: float, mode: float, high: float) -> float:
    """Công thức (4) trong paper."""
    return math.sqrt(
        (low**2 + mode**2 + high**2 - low * mode - low * high - mode * high) / 18.0
    )


def portfolio_code(x) -> str:
    """Mã danh mục dạng '0-1-1-0' (có dấu gạch để pandas/Excel không làm mất số 0 đầu)."""
    return "-".join(str(int(v)) for v in x)


def parse_code(code: str) -> np.ndarray:
    return np.array([int(c) for c in code.split("-")], dtype=int)


# --------------------------------------------------------------------------- #
# Cấu hình
# --------------------------------------------------------------------------- #


def _check_triple(name: str, t, lo: float | None = None, hi: float | None = None) -> None:
    if not (isinstance(t, (list, tuple)) and len(t) == 3):
        raise ValueError(f"{name}: cần đúng 3 giá trị [min, mode, max], nhận {t!r}")
    a, m, b = (float(v) for v in t)
    if not (a <= m <= b):
        raise ValueError(f"{name}: phải thỏa min <= mode <= max, nhận {t!r}")
    if lo is not None and a < lo:
        raise ValueError(f"{name}: min={a} < {lo}")
    if hi is not None and b > hi:
        raise ValueError(f"{name}: max={b} > {hi}")


def validate_config(cfg: dict) -> None:
    """Kiểm tra cấu hình; ném ValueError nếu sai (dùng cho negative test)."""
    n_levels = len(cfg["levels"])
    frac = cfg["level_effect_fraction"]
    if len(frac) != n_levels or frac[0] != 0 or any(b < a for a, b in zip(frac, frac[1:])):
        raise ValueError("level_effect_fraction phải bắt đầu từ 0, không giảm, đúng số mức")
    if any(not 0 <= f <= 1 for f in frac):
        raise ValueError("level_effect_fraction phải nằm trong [0, 1]")
    for cname, c in cfg["controls"].items():
        cost = c["cost_per_level"]
        if len(cost) != n_levels or cost[0] != 0:
            raise ValueError(f"{cname}: cost_per_level cần {n_levels} giá trị, mức 0 = 0")
        if any(b < a for a, b in zip(cost, cost[1:])):
            raise ValueError(f"{cname}: chi phí phải không giảm theo mức đầu tư")
        _check_triple(f"{cname}.cost_multiplier", c["cost_multiplier"], lo=0.0)
    for tname, t in cfg["threats"].items():
        _check_triple(f"{tname}.lambda", t["lambda"], lo=0.0)
        _check_triple(f"{tname}.p0", t["p0"], lo=0.0, hi=1.0)
        _check_triple(f"{tname}.loss_median", t["loss_median"], lo=0.0)
        if t["loss_sigma"] < 0:
            raise ValueError(f"{tname}.loss_sigma phải >= 0")
    for e in cfg["effects"]:
        if e["control"] not in cfg["controls"]:
            raise ValueError(f"effect tham chiếu control không tồn tại: {e['control']}")
        if e["threat"] not in cfg["threats"]:
            raise ValueError(f"effect tham chiếu threat không tồn tại: {e['threat']}")
        if e["target"] not in ("prob", "severity"):
            raise ValueError("effect.target phải là 'prob' hoặc 'severity'")
        _check_triple(f"effect {e['control']}->{e['threat']}", e["max_reduction"], lo=0.0, hi=1.0)
    ex = cfg["experiment"]
    if ex["sampler"] not in ("lhs", "random"):
        raise ValueError("experiment.sampler phải là 'lhs' hoặc 'random'")
    if not 0 <= ex["copula_rho"] < 1:
        raise ValueError("experiment.copula_rho phải trong [0, 1)")
    if not 0 < ex["cvar_alpha"] < 1:
        raise ValueError("experiment.cvar_alpha phải trong (0, 1)")


def load_config(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    validate_config(cfg)
    return cfg


# --------------------------------------------------------------------------- #
# Mô hình
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ParamSpec:
    name: str
    kind: str  # lambda | p0 | loss | effect | cost
    low: float
    mode: float
    high: float


class Model:
    """Giữ cấu hình đã kiểm tra + danh sách tham số bất định."""

    def __init__(self, cfg: dict):
        validate_config(cfg)
        self.cfg = cfg
        self.controls: list[str] = list(cfg["controls"])
        self.threats: list[str] = list(cfg["threats"])
        self.n_levels = len(cfg["levels"])
        self.frac = np.asarray(cfg["level_effect_fraction"], dtype=float)
        self.cost_table = np.asarray(
            [cfg["controls"][c]["cost_per_level"] for c in self.controls], dtype=float
        )  # (C, L)
        self.sigma = np.asarray([cfg["threats"][t]["loss_sigma"] for t in self.threats])
        self.effects = cfg["effects"]
        self.specs: list[ParamSpec] = self._build_specs()
        self.spec_index = {s.name: i for i, s in enumerate(self.specs)}

    # ---- danh sách tham số bất định (thứ tự cố định => tái lập được) ---- #
    def _build_specs(self) -> list[ParamSpec]:
        out: list[ParamSpec] = []
        for t in self.threats:
            th = self.cfg["threats"][t]
            out.append(ParamSpec(f"lambda[{t}]", "lambda", *th["lambda"]))
            out.append(ParamSpec(f"p0[{t}]", "p0", *th["p0"]))
            out.append(ParamSpec(f"loss_median[{t}]", "loss", *th["loss_median"]))
        for e in self.effects:
            out.append(ParamSpec(f"effect[{e['control']}->{e['threat']}]", "effect", *e["max_reduction"]))
        for c in self.controls:
            out.append(ParamSpec(f"costmult[{c}]", "cost", *self.cfg["controls"][c]["cost_multiplier"]))
        return out

    # ---- danh mục ---- #
    def all_portfolios(self) -> np.ndarray:
        """Mọi tổ hợp mức đầu tư, shape (L**C, C). Với 4 kiểm soát x 4 mức = 256."""
        return np.array(list(itertools.product(range(self.n_levels), repeat=len(self.controls))), dtype=int)

    def nominal_cost(self, portfolios: np.ndarray) -> np.ndarray:
        """Chi phí danh nghĩa (không bất định) của từng danh mục, shape (P,)."""
        p = np.atleast_2d(portfolios)
        return self.cost_table[np.arange(len(self.controls)), p].sum(axis=1)

    @property
    def max_budget(self) -> float:
        return float(self.cost_table[:, -1].sum())

    def portfolio_label(self, x) -> str:
        return "/".join(f"{c[:3]}{int(v)}" for c, v in zip(self.controls, x))

    # ---- lấy mẫu tham số ---- #
    def sample_params(
        self, n: int, rng: np.random.Generator, sampler: str = "lhs", rho: float = 0.0
    ) -> dict[str, np.ndarray]:
        """Lấy n mẫu tham số.

        sampler: 'lhs' (Latin Hypercube, như paper) hoặc 'random'.
        rho > 0: BIẾN THỂ - copula Gaussian một nhân tố chung ("môi trường đe dọa")
                 làm lambda và loss_median của mọi vector đồng biến (tương quan cặp = rho).
                 rho = 0: các tham số độc lập, đúng giả định của paper.
        """
        d = len(self.specs)
        if sampler == "lhs":
            u = qmc.LatinHypercube(d=d, seed=rng).random(n)
        elif sampler == "random":
            u = rng.random((n, d))
        else:
            raise ValueError(f"sampler không hợp lệ: {sampler}")
        u = np.clip(u, 1e-12, 1 - 1e-12)
        if rho > 0:
            shared = [i for i, s in enumerate(self.specs) if s.kind in ("lambda", "loss")]
            f = rng.standard_normal(n)
            z0 = norm.ppf(u[:, shared])
            z = math.sqrt(1.0 - rho) * z0 + math.sqrt(rho) * f[:, None]
            u[:, shared] = norm.cdf(z)
        return {s.name: triangular_ppf(u[:, i], s.low, s.mode, s.high) for i, s in enumerate(self.specs)}

    def mode_params(self) -> dict[str, np.ndarray]:
        return {s.name: np.array([s.mode]) for s in self.specs}

    def draw_scenarios(
        self, n: int, rng: np.random.Generator, sampler: str = "lhs", rho: float = 0.0
    ) -> "Scenarios":
        sc = Scenarios(self, self.sample_params(n, rng, sampler, rho))
        sc.simulate_incidents(rng)
        return sc

    def scenarios_from_params(self, params: dict[str, np.ndarray]) -> "Scenarios":
        """Kịch bản tất định (không mô phỏng sự cố) - chỉ dùng được hàm giải tích."""
        return Scenarios(self, params)


class Scenarios:
    """Một tập n kịch bản (tham số + sự cố ngẫu nhiên) dùng chung cho mọi danh mục."""

    def __init__(self, model: Model, params: dict[str, np.ndarray]):
        self.model = model
        self.params = params
        self.n = len(next(iter(params.values())))
        m = model
        self.lam = np.stack([params[f"lambda[{t}]"] for t in m.threats])  # (K, n)
        self.p0 = np.stack([params[f"p0[{t}]"] for t in m.threats])
        self.med = np.stack([params[f"loss_median[{t}]"] for t in m.threats])
        self.eff = np.stack(
            [params[f"effect[{e['control']}->{e['threat']}]"] for e in m.effects]
        ) if m.effects else np.zeros((0, self.n))
        self.costmult = np.stack([params[f"costmult[{c}]"] for c in m.controls])  # (C, n)
        self._eff_ctrl = np.array([m.controls.index(e["control"]) for e in m.effects], dtype=int)
        self._eff_thr = np.array([m.threats.index(e["threat"]) for e in m.effects], dtype=int)
        self._eff_is_prob = np.array([e["target"] == "prob" for e in m.effects], dtype=bool)
        self.incidents: list[tuple[np.ndarray, np.ndarray, np.ndarray]] | None = None

    # ---- mô phỏng sự cố (common random numbers) ---- #
    def simulate_incidents(self, rng: np.random.Generator) -> None:
        inc = []
        for k in range(len(self.model.threats)):
            counts = rng.poisson(self.lam[k])
            idx = np.repeat(np.arange(self.n), counts)
            u = rng.random(idx.size)
            loss = self.med[k][idx] * np.exp(self.model.sigma[k] * rng.standard_normal(idx.size))
            inc.append((idx, u, loss))
        self.incidents = inc

    # ---- hiệu ứng của danh mục lên p_k và s_k ---- #
    def prob_and_severity(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        x = np.asarray(x, dtype=int)
        if x.shape != (len(self.model.controls),):
            raise ValueError("danh mục x phải có đúng một mức cho mỗi kiểm soát")
        if x.min() < 0 or x.max() >= self.model.n_levels:
            raise ValueError("mức đầu tư ngoài phạm vi cho phép")
        K = len(self.model.threats)
        pf = np.ones((K, self.n))
        sf = np.ones((K, self.n))
        for e in range(len(self.model.effects)):
            r = self.eff[e] * self.model.frac[x[self._eff_ctrl[e]]]
            k = self._eff_thr[e]
            if self._eff_is_prob[e]:
                pf[k] *= 1.0 - r
            else:
                sf[k] *= 1.0 - r
        return self.p0 * pf, sf

    # ---- tổn thất ---- #
    def loss_samples(self, x: np.ndarray) -> np.ndarray:
        """Tổn thất cả năm cho từng kịch bản, shape (n,)."""
        if self.incidents is None:
            raise RuntimeError("Chưa mô phỏng sự cố; dùng expected_loss_given_params")
        p, s = self.prob_and_severity(x)
        total = np.zeros(self.n)
        for k, (idx, u, loss) in enumerate(self.incidents):
            if idx.size == 0:
                continue
            hit = u < p[k][idx]
            total += np.bincount(idx, weights=loss * s[k][idx] * hit, minlength=self.n)
        return total

    def expected_loss_given_params(self, x: np.ndarray) -> np.ndarray:
        """Kỳ vọng giải tích theo tham số (bỏ nhiễu sự cố): sum_k lam*p*s*E[L]."""
        p, s = self.prob_and_severity(x)
        mean_mult = np.exp(0.5 * self.model.sigma**2)[:, None]
        return (self.lam * p * s * self.med * mean_mult).sum(axis=0)

    def cost_samples(self, x: np.ndarray) -> np.ndarray:
        """Chi phí thực (đã nhân hệ số bất định) cho từng kịch bản, shape (n,)."""
        x = np.asarray(x, dtype=int)
        base = self.model.cost_table[np.arange(len(x)), x]  # (C,)
        return (base[:, None] * self.costmult).sum(axis=0)
