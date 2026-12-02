"""Draw the results chart from the benchmark result files.

    python bench/chart.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "bench" / "results"
OUT = ROOT / "docs" / "images" / "results.png"
COLORS = {"append": "#d64545", "recent": "#e2a400", "scd": "#22a06b"}


def series(res: dict, policy: str, kind: str):
    rows = res["policies"][policy]["accuracy_by_session"].get(kind, [])
    rows = [r for r in rows if r["n"] >= 10]
    return [r["session"] for r in rows], [100 * r["accuracy"] for r in rows]


def main() -> None:
    natural = json.loads((RESULTS / "natural.json").read_text())
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), gridspec_kw={"width_ratios": [1.3, 1]})
    ax = axes[0]
    for pol in ("append", "recent", "scd"):
        x, y = series(natural, pol, "revised")
        ax.plot(x, y, color=COLORS[pol], lw=2.2, label=f"{pol}, facts after they changed")
    x, y = series(natural, "append", "never revised")
    ax.plot(x, y, color="#7b8794", lw=1.8, ls="--", label="append, facts that never changed")
    ax.set_title("Right answers by session, no seeded faults, 5 tapes of 60 sessions", fontsize=11, loc="left")
    ax.set_xlabel("session")
    ax.set_ylabel("answers with the current value (%)")
    ax.set_ylim(0, 100)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=9, frameon=False, loc="lower left")

    ax = axes[1]
    model = json.loads((RESULTS / "model-dev.json").read_text())
    x, y = series(model, "append", "sounded sure")
    ax.plot(x, y, color="#1f6feb", lw=2.2, label="answers that sounded sure")
    x, y = series(model, "append", "all")
    ax.plot(x, y, color="#d64545", lw=2.2, label="answers with the current value")
    ax.set_title("Qwen2.5 1.5B as the reader, append policy, seeded faults", fontsize=11, loc="left")
    ax.set_xlabel("session")
    ax.set_ylabel("%")
    ax.set_ylim(0, 100)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=9, frameon=False, loc="lower left")
    for a in axes:
        for side in ("top", "right"):
            a.spines[side].set_visible(False)
    fig.tight_layout()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=150)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
