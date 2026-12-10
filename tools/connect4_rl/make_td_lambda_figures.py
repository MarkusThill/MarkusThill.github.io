"""
Figures of part 5 (eligibility traces and TD(lambda)).

    tools/connect4_rl/.venv/bin/python tools/connect4_rl/make_td_lambda_figures.py [--thesis-dir DIR] [--img-dir DIR]

1. three-ways.png       slide 15 of the techdays26 workshop deck ("How do we learn the parameters? Three ways to
                        the goal"), redrawn in English: Monte Carlo, TD(lambda) and one-step TD with their targets,
                        the weights of the lambda-return, and the bias-variance dial. Unlike the slide, the weights
                        start with 1 - lambda at S_{t+1} and end with lambda^(T-t-1) at S_T.
2. A figure of the Master's thesis (Thill 2015), rasterised from its PDF figures with Ghostscript; only with
   --thesis-dir, the unpacked thesis sources (the directory which contains Figures.d/):
     trace-variants.png   Figures.d/ch2/traces4.pdf                 accumulating, resetting and replacing traces
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, to_rgb
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Rectangle

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SLUG = "2026-07-02-eligibility-traces-td-lambda"
IMG = ROOT / "assets" / "img" / SLUG

# colours of the three panels of slide 15
NAVY, TEAL, GREEN = "#000a64", "#00785f", "#00b04f"
INK, INK2 = "#0b0b0b", "#52514e"

THESIS_FIGURES = {
    "trace-variants.png": "Figures.d/ch2/traces4.pdf",
}

plt.rcParams.update({"font.family": "DejaVu Sans", "mathtext.fontset": "dejavusans"})


def blend(colour: str, weight: float) -> tuple:
    """The panel colour faded towards white; weight 1 is the full colour."""
    c = to_rgb(colour)
    return tuple(1 - weight * (1 - x) for x in c)


def panel(ax, x0: float, width: float, colour: str, title: str, weights: list[float], labels: list[str],
          formula: str, target: str, pro: str, con: str) -> None:
    top, bottom = 9.6, 1.55
    ax.add_patch(FancyBboxPatch((x0, bottom), width, top - bottom, boxstyle="round,pad=0,rounding_size=0.12",
                                facecolor="white", edgecolor=colour, linewidth=2.2))
    ax.add_patch(FancyBboxPatch((x0, top - 1.0), width, 1.0, boxstyle="round,pad=0,rounding_size=0.12",
                                facecolor=colour, edgecolor=colour, linewidth=2.2))
    ax.add_patch(Rectangle((x0, top - 1.0), width, 0.5, facecolor=colour, edgecolor="none"))
    ax.text(x0 + 0.25, top - 0.5, title, color="white", fontsize=13.5, va="center", ha="left")

    names = [r"$S_t$", r"$S_{t+1}$", r"$S_{t+2}$", r"$\cdots$", r"$S_T$"]
    xs = [x0 + 0.55 + i * (width - 1.1) / 4 for i in range(5)]
    y = 6.75
    for i, x in enumerate(xs):
        w = 0.0 if i == 0 else weights[i - 1]
        face = "white" if i == 0 else blend(colour, 0.12 + 0.88 * w)
        edge = colour if (i == 0 or w > 0) else blend(colour, 0.3)
        ax.add_patch(Circle((x, y), 0.36, facecolor=face, edgecolor=edge, linewidth=2.0, zorder=3))
        ax.text(x, y + 0.72, names[i], ha="center", va="center", fontsize=12.5,
                color=INK if (i == 0 or w > 0) else blend(INK, 0.35))
        if i < 4:
            ax.add_patch(FancyArrowPatch((x + 0.38, y), (xs[i + 1] - 0.38, y), arrowstyle="-|>", mutation_scale=11,
                                         color=colour if weights[i] > 0 or i == 0 else blend(colour, 0.35), lw=1.6))
        if i > 0 and labels[i - 1]:
            # the label of the last state ends at the edge of its circle, so that it stays inside the panel
            lx, ha = (x + 0.36, "right") if i == 4 else (x, "center")
            ax.text(lx, y - 0.8, labels[i - 1], ha=ha, va="center", fontsize=10.5, color=colour)
    ax.text(x0 + width / 2, 4.75, formula, ha="center", va="center", fontsize=12.5, color=INK)
    ax.add_patch(FancyBboxPatch((x0 + 0.12, 3.35), width - 0.24, 0.75, boxstyle="round,pad=0,rounding_size=0.25",
                                facecolor="white", edgecolor=colour, linewidth=1.8))
    ax.text(x0 + 0.3, 3.72, "Target: ", ha="left", va="center", fontsize=11, color=INK, fontweight="bold")
    ax.text(x0 + 1.95, 3.72, target, ha="left", va="center", fontsize=11, color=INK)
    ax.text(x0 + 0.3, 2.65, "✓", ha="left", va="center", fontsize=13, color="#1f9d3a", fontweight="bold")
    ax.text(x0 + 0.75, 2.65, pro, ha="left", va="center", fontsize=10.8, color=INK)
    ax.text(x0 + 0.3, 2.0, "✗", ha="left", va="center", fontsize=13, color="#d63a3a", fontweight="bold")
    ax.text(x0 + 0.75, 2.0, con, ha="left", va="center", fontsize=10.8, color=INK)


def fig_three_ways(out: Path, lam: float = 0.6) -> None:
    fig, ax = plt.subplots(figsize=(13.5, 5.6))
    ax.set_xlim(0, 27.6)
    ax.set_ylim(0, 9.8)
    ax.axis("off")
    width, gap = 8.9, 0.45
    tail = lam ** 3  # an episode with T - t = 4: three n-step returns before the end
    lam_w = [1 - lam, (1 - lam) * lam, (1 - lam) * lam ** 2, tail]
    panel(ax, 0.0, width, NAVY, "Monte Carlo", [1, 1, 1, 1], ["", "", "", r"$G_t$"],
          r"$G_t = R_{t+1} + \gamma R_{t+2} + \gamma^2 R_{t+3} + \cdots$",
          "the complete return", "no bias: the actual outcome",
          "high variance, learns only at the end")
    panel(ax, width + gap, width, TEAL, "Eligibility traces TD(λ)", [w / max(lam_w) for w in lam_w],
          [r"$1-\lambda$", r"$(1-\lambda)\lambda$", r"$\cdots$", r"$\lambda^{T-t-1}$"],
          r"$G_t^\lambda = (1-\lambda)\sum_{n\geq 1} \lambda^{n-1} G_{t:t+n}$",
          "λ-weighted n-step returns", "combines the best of both worlds",
          "additional parameter λ")
    panel(ax, 2 * (width + gap), width, GREEN, "TD learning (bootstrapping)", [1, 0, 0, 0], [r"$1$", "", "", ""],
          r"$R_{t+1} + \gamma\, V_\theta(S_{t+1})$",
          "one-step bootstrapping", "learns immediately after every step",
          r"biased while $V_\theta$ is wrong")

    # the dial: Monte Carlo (lambda = 1) on the left, one-step TD (lambda = 0) on the right
    cmap = LinearSegmentedColormap.from_list("dial", [NAVY, TEAL, GREEN])
    x_left, x_right, y = 0.0, 3 * width + 2 * gap, 0.62
    n = 300
    for i in range(n):
        ax.add_patch(Rectangle((x_left + i * (x_right - x_left) / n, y - 0.1), (x_right - x_left) / n + 0.01, 0.2,
                               facecolor=cmap(i / (n - 1)), edgecolor="none"))
    knob = x_left + (1 - lam) * (x_right - x_left)
    ax.add_patch(Circle((knob, y), 0.33, facecolor=cmap(1 - lam), edgecolor=NAVY, linewidth=2.2, zorder=4))
    ax.text(knob, y - 0.6, "TD(λ)", ha="center", va="center", fontsize=11, fontweight="bold", color=INK)
    ax.text(x_left, y + 0.52, "Monte Carlo (λ = 1): high variance, no bias", ha="left", va="center", fontsize=10.5,
            color=INK2)
    ax.text(x_right, y + 0.52, "one-step TD (λ = 0): low variance, high bias", ha="right", va="center",
            fontsize=10.5, color=INK2)
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / "three-ways.png", dpi=150, bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)


def thesis_figures(thesis_dir: Path, out: Path) -> None:
    gs = shutil.which("gs")
    if gs is None:
        raise SystemExit("Ghostscript (gs) is needed to rasterise the thesis figures")
    for name, pdf in THESIS_FIGURES.items():
        subprocess.run([gs, "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=png16m", "-r150", "-dTextAlphaBits=4",
                        "-dGraphicsAlphaBits=4", "-dUseCropBox", f"-sOutputFile={out / name}", str(thesis_dir / pdf)],
                       check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--thesis-dir", type=Path, help="unpacked thesis sources (contains Figures.d/)")
    parser.add_argument("--img-dir", type=Path, default=IMG, help="output directory (default: the post's images)")
    args = parser.parse_args()
    fig_three_ways(args.img_dir)
    if args.thesis_dir:
        thesis_figures(args.thesis_dir, args.img_dir)


if __name__ == "__main__":
    main()
