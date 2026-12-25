#!/usr/bin/env bash
# Chạy toàn bộ từ đầu: dữ liệu -> test -> tái lập paper -> thí nghiệm. Dùng: bash run_all.sh
set -euo pipefail
cd "$(dirname "$0")"

python scripts/fetch_data.py || echo "[CẢNH BÁO] Không tải được một số nguồn dữ liệu (xem data/DATA_MANIFEST.md); mô hình vẫn chạy vì tham số lấy từ config."
python scripts/prepare_data.py
python -m pytest -q
python scripts/replicate_sigyn.py --n 100000 --seed 42
python -m src.run_experiments --config config/default.yaml --out results
echo "Xong. Xem results/summary.csv, results/figures/, results/run_metadata.json, logs/run.log"
