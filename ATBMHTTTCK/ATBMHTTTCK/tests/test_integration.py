"""Integration test: pipeline đầy đủ ở chế độ --quick, kiểm tra tạo artifact và tái lập."""
import json
import os
from pathlib import Path

import pandas as pd

from src.run_experiments import METHODS, main

ROOT = Path(__file__).resolve().parents[1]


def _run(tmp_path, name, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out = tmp_path / name
    main(["--config", str(ROOT / "config" / "default.yaml"), "--out", str(out), "--quick"])
    return out


def test_pipeline_outputs_and_reproducibility(tmp_path, monkeypatch):
    o1 = _run(tmp_path, "r1", monkeypatch)
    o2 = _run(tmp_path, "r2", monkeypatch)
    for f in ("raw/runs.csv", "summary.csv", "paired_vs_baselineA.csv", "run_metadata.json",
              "raw/sensitivity_tornado.csv", "raw/convergence.csv",
              "figures/frontier.png", "figures/method_comparison.png", "figures/tornado.png", "figures/convergence.png"):
        assert (o1 / f).exists(), f
    runs = pd.read_csv(o1 / "raw" / "runs.csv")
    assert len(runs) == 1 * 3 * len(METHODS) * 2          # seed x ngân sách x phương pháp x thế giới
    assert (runs["cost_nominal"] <= runs["budget"] + 1e-6).all()
    # cùng seed + cùng cấu hình => kết quả giống hệt
    pd.testing.assert_frame_equal(runs, pd.read_csv(o2 / "raw" / "runs.csv"))
    meta = json.loads((o1 / "run_metadata.json").read_text())
    assert len(meta["config_sha256"]) == 64 and meta["seeds"]


def test_ablation_quick_runs_and_is_reproducible(tmp_path, monkeypatch):
    from src.run_ablation import main as ablation_main

    monkeypatch.chdir(tmp_path)
    cfg = str(ROOT / "config" / "default.yaml")
    ablation_main(["--config", cfg, "--out", str(tmp_path / "a1"), "--quick"])
    ablation_main(["--config", cfg, "--out", str(tmp_path / "a2"), "--quick"])
    for f in ("ablation_rho_sweep.csv", "ablation_sampler.csv", "ablation_drop_one.csv"):
        assert (tmp_path / "a1" / f).exists()
        pd.testing.assert_frame_equal(pd.read_csv(tmp_path / "a1" / f), pd.read_csv(tmp_path / "a2" / f))
    drop = pd.read_csv(tmp_path / "a1" / "ablation_drop_one.csv")
    assert (drop["cost_saved"] > 0).all()
