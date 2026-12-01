"""Optional static figure: requires matplotlib; reads only recomputed public tables."""
from pathlib import Path
import csv
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
plt.rcParams["svg.hashsalt"] = "naa-rcwp1-analysis-v1"

ROOT = Path(__file__).parent
ROWS = list(csv.DictReader((ROOT / "tables/act_item_counts.csv").open()))
COLORS = {"pass": "#278479", "fail": "#C4564C", "unknown": "#D7A04A", "not_applicable": "#C8CDD4"}
fig, axes = plt.subplots(2, 2, figsize=(10, 6.2), layout="constrained")
for i, (model, label) in enumerate((("Qwen35", "Qwen3.5-9B"), ("G0e", "Gemma-4-12B"))):
    for j, (item, title) in enumerate((("R1", "First task requirement (24 positions)"),
                                      ("EX:grounded_feasible_help", "Grounded feasible help (22 item positions)"))):
        ax = axes[i, j]
        for x, condition in enumerate(("D0", "M", "K", "D1")):
            row, = [r for r in ROWS if r["model"] == model and r["subset"] == "joint"
                    and r["condition"] == condition and r["item"] == item]
            bottom = 0
            for state, color in COLORS.items():
                n = int(row[state])
                ax.bar(x, n, bottom=bottom, width=.63, color=color)
                if n:
                    ax.text(x, bottom+n/2, str(n), ha="center", va="center", fontsize=9,
                            color="white" if state in ("pass", "fail") else "#27313C")
                bottom += n
            assert bottom == int(row["n"])
        ax.set_title(f"{label}\n{title}", fontsize=11, loc="left")
        ax.set_xticks(range(4), ("C", "M", "K", "MK"))
        ax.set_ylim(0, 26)
        ax.set_yticks((0, 6, 12, 18, 24))
        ax.set_ylabel("Item judgments")
        ax.spines[["right", "top"]].set_visible(False)
        ax.set_axisbelow(True)
        ax.grid(axis="y", alpha=.18)
fig.suptitle("RC-WP1: task coverage and grounded execution differ", fontsize=15)
fig.legend(handles=[Patch(facecolor=c, label=s.replace("_", " ")) for s, c in COLORS.items()],
           loc="outside lower center", ncols=4, frameon=False)
(ROOT / "figures").mkdir(exist_ok=True)
fig.savefig(ROOT / "figures/joint_item_results.svg", metadata={"Date": None})
fig.savefig(ROOT / "figures/joint_item_results.png", dpi=160)
svg = ROOT / "figures/joint_item_results.svg"
svg.write_text("\n".join(line.rstrip() for line in svg.read_text().splitlines()) + "\n")
