"""plots.py - hình cho báo cáo (matplotlib, màu phân loại theo thứ tự cố định, nền sáng).

Quy ước: một thang trục duy nhất mỗi hình; không dùng trục kép; nhãn trực tiếp khi có thể;
màu gắn với phương pháp (không đổi khi lọc), lưới mờ.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

SURFACE, INK, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
# thứ tự hue cố định (xanh, cam, aqua, vàng, hồng, xanh lá)
METHOD_COLOR = {
    "A_equal_split": "#2a78d6",
    "B_deterministic": "#eb6834",
    "C_greedy": "#1baf7a",
    "P_paper_EL": "#eda100",
    "V1_copula_EL": "#e87ba4",
    "V2_copula_CVaR": "#6250d6",
}
METHOD_LABEL = {
    "A_equal_split": "A chia đều",
    "B_deterministic": "B tất định",
    "C_greedy": "C greedy",
    "P_paper_EL": "P paper (EL)",
    "V1_copula_EL": "V1 copula (EL)",
    "V2_copula_CVaR": "V2 copula (CVaR)",
}


def _style(ax):
    ax.set_facecolor(SURFACE)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(MUTED)
    ax.tick_params(colors=MUTED)
    ax.xaxis.label.set_color(INK)
    ax.yaxis.label.set_color(INK)
    ax.title.set_color(INK)


def _fig(w=8.5, h=5.0):
    fig, ax = plt.subplots(figsize=(w, h), facecolor=SURFACE)
    _style(ax)
    return fig, ax


def frontier(model, table: pd.DataFrame, runs: pd.DataFrame, path):
    """Mọi 256 danh mục: chi phí danh nghĩa vs tổn thất kỳ vọng (tập đánh giá seed đầu, thế giới độc lập)."""
    fig, ax = _fig()
    ax.scatter(table["cost_nominal"] / 1e3, table["EL_mean"] / 1e3, s=14, color="#9a998f", alpha=0.6, label="256 danh mục", linewidths=0)
    t = table.sort_values("cost_nominal")
    best_so_far = t["EL_mean"].cummin()
    ax.step(t["cost_nominal"] / 1e3, best_so_far / 1e3, where="post", color="#2a78d6", linewidth=2, label="biên hiệu quả")
    ax.set_xlabel("Chi phí kiểm soát hằng năm (nghìn USD)")
    ax.set_ylabel("Tổn thất kỳ vọng hằng năm (nghìn USD)")
    ax.set_title("Biên chi phí - tổn thất của các danh mục (tập đánh giá)", loc="left")
    ax.legend(frameon=False, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(path, dpi=160, facecolor=SURFACE)
    plt.close(fig)


def method_comparison(runs: pd.DataFrame, path):
    """Tổn thất kỳ vọng trên tập đánh giá (thế giới tương quan) theo ngân sách; thanh sai số = SD qua seed."""
    fig, ax = _fig(9.5, 5.2)
    sub = runs[runs["eval_world"] == "corr"]
    fracs = sorted(sub["budget_fraction"].unique())
    methods = list(METHOD_COLOR)
    w = 0.8 / len(methods)
    for j, m in enumerate(methods):
        g = sub[sub["method"] == m].groupby("budget_fraction")["EL_mean"].agg(["mean", "std"]).reindex(fracs)
        xs = np.arange(len(fracs)) + (j - (len(methods) - 1) / 2) * w
        ax.bar(xs, g["mean"] / 1e3, width=w * 0.9, color=METHOD_COLOR[m], label=METHOD_LABEL[m])
        ax.errorbar(xs, g["mean"] / 1e3, yerr=g["std"].fillna(0) / 1e3, fmt="none", ecolor=INK, elinewidth=0.8, capsize=1.5)
    ax.set_xticks(np.arange(len(fracs)))
    ax.set_xticklabels([f"{int(f * 100)}%" for f in fracs])
    ax.set_xlabel("Ngân sách (so với chi phí mức cao nhất của cả 4 kiểm soát)")
    ax.set_ylabel("Tổn thất kỳ vọng (nghìn USD/năm)")
    ax.set_title("So sánh phương pháp - thế giới có tương quan (trung bình ± SD qua các seed)", loc="left")
    ax.legend(frameon=False, ncol=3, labelcolor=INK, fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=160, facecolor=SURFACE)
    plt.close(fig)


def tornado(tor: pd.DataFrame, top_k: int, label: str, path):
    d = tor.head(top_k).iloc[::-1]
    fig, ax = _fig(9, 0.45 * len(d) + 1.8)
    base = d["base"].iloc[0] / 1e3
    for i, (_, r) in enumerate(d.iterrows()):
        lo, hi = sorted([r["net_benefit_at_low"] / 1e3, r["net_benefit_at_high"] / 1e3])
        ax.barh(i, hi - lo, left=lo, color="#2a78d6", height=0.6)
    ax.axvline(base, color=INK, linewidth=1)
    ax.set_yticks(range(len(d)))
    ax.set_yticklabels(d["param"], fontsize=8)
    ax.set_xlabel("Lợi ích ròng tất định (nghìn USD/năm)")
    ax.set_title(f"Tornado - danh mục {label} (đường đen = giá trị mode)", loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=160, facecolor=SURFACE)
    plt.close(fig)


def convergence(conv: pd.DataFrame, path):
    """Một thang trục: sai số chuẩn MC của EL theo n (log-log), kèm thời gian chạy ghi trong bảng."""
    fig, ax = _fig(7.5, 4.6)
    g = conv.groupby("n")["EL_se"].agg(["mean", "min", "max"])
    ax.plot(g.index, g["mean"] / 1e3, marker="o", color="#2a78d6", linewidth=2)
    ax.fill_between(g.index, g["min"] / 1e3, g["max"] / 1e3, color="#2a78d6", alpha=0.15, linewidth=0)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Số kịch bản Monte Carlo n")
    ax.set_ylabel("Sai số chuẩn của EL (nghìn USD)")
    ax.set_title("Hội tụ Monte Carlo (dải = min-max qua các seed)", loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=160, facecolor=SURFACE)
    plt.close(fig)
