"""Shared look and small helpers for the three notebooks (matplotlib)."""

import json
import statistics

import matplotlib.pyplot as plt
import pandas as pd

BLUE, ORANGE, AQUA, YELLOW, INK, MUTED = "#257de0", "#f47230", "#00b894", "#f2a600", "#191919", "#666666"
SERIES = [BLUE, ORANGE, AQUA, YELLOW]

plt.rcParams.update({
    "figure.dpi": 110, "font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
    "grid.color": "#e6e6e6", "grid.linewidth": 0.8, "legend.frameon": False, "figure.constrained_layout.use": True,
})
pd.set_option("display.width", 200, "display.max_columns", 40)


def load_json(path) -> dict:
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def num(x: float, digits: int = 0) -> str:
    """1234567.8 -> '1.234.567,8' (Vietnamese separators)."""
    return f"{x:,.{digits}f}".translate(str.maketrans(",.", ".,"))


def strip(ax, groups: dict[str, list[float]], unit: str, digits: int = 1, color: str = BLUE, size: float = 28) -> None:
    """One row per group: a dot for every measurement, a black tick and a label for the median."""
    for i, (name, values) in enumerate(groups.items()):
        jitter = [((j * 0.618) % 1 - 0.5) * 0.5 for j in range(len(values))]
        ax.scatter(values, [i + d for d in jitter], s=size, color=color, alpha=0.45, linewidths=0)
        med = statistics.median(values)
        ax.plot([med, med], [i - 0.36, i + 0.36], color=INK, lw=1.8)
        ax.annotate(f"{num(med, digits)} {unit}", (1.01, i), xycoords=("axes fraction", "data"), va="center", fontsize=9)
    ax.set_yticks(range(len(groups)), list(groups))
    ax.set_ylim(len(groups) - 0.5, -0.5)
    ax.grid(axis="y", visible=False)
