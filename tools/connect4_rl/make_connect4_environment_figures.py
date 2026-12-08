"""
Numbers, figures and the video of part 7, "Connect-4 as a Reinforcement Learning Problem".

Run from the repository root with the harness environment (see README.md; needs PyTorch and BitBully):

    tools/connect4_rl/.venv/bin/python tools/connect4_rl/make_connect4_environment_figures.py

The results are cached in data/post07/numbers.json; delete the file to recompute them (about 6 minutes on an Intel
Core i7-3520M). The boards are drawn with `techdays26.gui_common.draw_board`, the renderer of the Lab 2 widgets.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import torch
from matplotlib.colors import LinearSegmentedColormap

import connect4_environment as ce
from techdays26.gui_common import C_BOARD_BG, draw_board
from techdays26.ntuple_network import NTupleNetwork
from techdays26.ntuples import NTUPLE_BITIDX_LIST_200
from techdays26.torch_board import BoardBatch

ROOT = Path(__file__).resolve().parents[2]
SLUG = "2026-07-30-connect4-as-a-reinforcement-learning-problem"
CHECKPOINT = ROOT / "tools/connect4_rl/checkpoints/L_repeat_1_step_25000.pt"  # the released agent of part 9
NUMBERS = ROOT / "tools/connect4_rl/data/post07/numbers.json"

TEXT, MUTED, GRID, AXIS = "#333333", "#666666", "#e1e0d9", "#c3c2b7"
REACH, MOVE = "#7FBF7B", "#2ecc71"
OUTCOME = {1: ("#D99A00", "Yellow wins"), 0: ("#8a8984", "draw"), -1: ("#C8384C", "Red wins")}
LETTERS = "abcdefg"

# The game of the released agent (Yellow, greedy) against full-strength BitBully runs through this position.
EXAMPLE = [3, 3, 3, 3, 3, 3, 2, 1]
EXAMPLE_RED = [0, 3, 3, 3, 3, 3, 5]
TUPLE = 0  # a1, b1, b2, c1, c2, c3, d2, d4; also the example of the side post on realisable states

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": AXIS, "axes.labelcolor": TEXT,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False,
    "figure.facecolor": "white", "savefig.facecolor": "white", "savefig.dpi": 160, "legend.frameon": False,
})


def name(bit: int) -> str:
    return f"{LETTERS[bit // 9]}{bit % 9 + 1}"


def board_panel(ax, board: BoardBatch, i: int = 0, title: str = "", labels: bool = True, radius: float = 0.4) -> None:
    """One board in the style of the Lab 2 widgets, with the column letters of the series."""
    draw_board(ax, *ce.raw(board, i), cell_radius=radius, show_col_labels=False)
    ax.set_ylim(-0.95 if labels else -0.55, 5.55)
    ax.set_xlim(-0.55, 6.55)
    if labels:
        for c in range(7):
            ax.text(c, -0.72, LETTERS[c], ha="center", va="center", fontsize=9, color="white")
    ax.set_title(title, fontsize=10, color=TEXT)


def save(fig, out: Path, filename: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / filename, bbox_inches="tight", pad_inches=0.1)
    plt.close(fig)
    print("wrote", out / filename)


# ---------------------------------------------------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------------------------------------------------
def compute_numbers(net: NTupleNetwork, solver) -> dict:
    generator = torch.Generator().manual_seed(0)
    numbers = {"torch": torch.__version__, "threads": torch.get_num_threads()}
    numbers["random_play"] = ce.summary(*ce.play_random_games(1_000_000, generator))
    numbers["win_taking_play"] = ce.summary(*ce.play_win_taking_games(1_000_000, generator))
    print("random play done")

    torch.manual_seed(0)  # best_afterstate_values draws from the global generator
    untrained = NTupleNetwork(NTUPLE_BITIDX_LIST_200)
    parts = [ce.self_play(untrained, 500)[:2] for _ in range(8)]
    numbers["untrained_network"] = ce.summary(torch.cat([p[0] for p in parts]), torch.cat([p[1] for p in parts]))
    print("untrained network done")

    numbers["throughput"] = ce.throughput([1, 10, 100, 1_000, 10_000, 50_000], generator)
    numbers["policy_throughput"] = ce.policy_throughput(net, 1_000)
    numbers["afterstates"] = ce.count_afterstates(11)
    print("enumeration done")

    torch.manual_seed(0)
    rewards, lengths, history = ce.self_play(net, 500, epsilon=0.1)
    numbers["self_play"] = ce.summary(rewards, lengths)
    numbers["shared_weights"] = ce.shared_weights_by_distance(history, net, [1, 2, 4, 6, 8, 10, 12])
    print("shared weights done")

    after = ce.position([*EXAMPLE, 5])
    look = ce.lookups(after, net)
    numbers["lookup"] = {
        "cells": [name(b) for b in NTUPLE_BITIDX_LIST_200[TUPLE]],
        "player_table": look["player"],
        "index": look["index"][:, TUPLE].tolist(),
        "weight": look["weight"][:, TUPLE].tolist(),
        "sum_patterns": look["weight"][0].sum().item(),
        "sum_mirrored": look["weight"][1].sum().item(),
        "largest_weight": look["weight"].abs().max().item(),
        "mean_absolute_weight": look["weight"].abs().mean().item(),
        "value": net(after).item(),
        "value_of_mirror_image": net(after.mirror()).item(),
    }
    for key, seq in (("empty", []), ("example", EXAMPLE), ("example_red", EXAMPLE_RED)):
        board = ce.position(seq)
        numbers[f"values_{key}"] = {
            "moves": "".join(LETTERS[c] for c in seq),
            "values": {LETTERS[c]: v for c, v in ce.afterstate_values(board, net).items()},
            "solver": {LETTERS[c]: o for c, o in ce.solver_outcomes(solver, ce.raw(board)).items()},
        }
    numbers["solver_comparison"] = ce.compare_with_solver(net, solver, ply=8, n=10_000)
    print("solver comparison done")
    return numbers


# ---------------------------------------------------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------------------------------------------------
def fig_parallel_games(out: Path, n_boards: int = 8, steps: int = 42, seed: int = 1) -> None:
    generator = torch.Generator().manual_seed(seed)
    board = BoardBatch.empty(n_boards, "cpu")
    for _ in range(steps):
        board.reset(board.done())
        board.play_masks(ce.random_moves(board, board.generate_legal_moves(), generator))
    reward, done = board.reward(), board.done()
    fig, axes = plt.subplots(2, 4, figsize=(11.2, 5.4))
    for i, ax in enumerate(axes.flat):
        moves = ce.N_CELLS - int(board.moves_left[i])
        title = f"board {i}: {moves} moves"
        if bool(done[i]):
            title = f"board {i}: {OUTCOME[int(reward[i])][1]}, reset next"
        board_panel(ax, board, i, title, labels=False, radius=0.38)
        if bool(done[i]):
            ax.title.set_fontweight("bold")
            for spine in ax.spines.values():
                spine.set(visible=True, color=MOVE, linewidth=4)
    fig.tight_layout()
    save(fig, out, "parallel-games.png")
    print("  finished boards:", done.nonzero().squeeze(1).tolist())


def fig_afterstate_equivalence(out: Path) -> None:
    """The second scenario of techdays26.gui_afterstate_equiv."""
    path_a, path_b = [3, 0, 4, 6, 5], [5, 0, 4, 6, 3]
    after = ce.position(path_a)
    assert ce.raw(after) == ce.raw(ce.position(path_b))
    fig, axes = plt.subplots(1, 3, figsize=(11.2, 3.5))
    for ax, path, label in zip(axes, (path_a, path_b), ("A", "B")):
        board_panel(ax, ce.position(path[:-1]), title=f"state {label}, Yellow plays {LETTERS[path[-1]]}")
        ax.add_patch(mpatches.Circle((path[-1], 0), 0.4, fc="none", ec=MOVE, lw=3.5, ls=(0, (2.2, 1.2))))
    board_panel(axes[2], after, title="afterstate of both moves, Red to move")
    fig.tight_layout(w_pad=2.5)
    save(fig, out, "afterstate-equivalence.png")


def lookup_panel(ax, board: BoardBatch, net: NTupleNetwork, k: int, title: str) -> None:
    """The example pattern (k = 0) or its mirror image (k = 1) on the board, with the digits of its table index."""
    reachable = int(board.legal_moves_mask()[0])
    index = int(ce.lookups(board, net)["index"][k, TUPLE])
    board_panel(ax, board, title=f"{title}: T = {index:,}" if title else "")
    ax.title.set_fontsize(12)
    for i, bit in enumerate(net.n_tuple_tensor_2M[TUPLE + k * net.M].tolist()):
        c, r = divmod(bit, 9)
        digit = index >> (2 * i) & 3
        if digit == 3:
            assert reachable >> bit & 1
            ax.add_patch(mpatches.Circle((c, r), 0.4, fc=REACH, ec="none"))
        ax.add_patch(mpatches.Rectangle((c - 0.47, r - 0.47), 0.94, 0.94, fc="none", ec="white", lw=2.2))
        ax.text(c, r, str(digit), ha="center", va="center", fontsize=14, fontweight="bold",
                color="white" if digit == 2 else TEXT)


def fig_ntuple_lookup(out: Path, net: NTupleNetwork) -> None:
    board = ce.position([*EXAMPLE, 5])
    fig, axes = plt.subplots(1, 2, figsize=(10.4, 4.75))
    lookup_panel(axes[0], board, net, 0, "the pattern")
    lookup_panel(axes[1], board, net, 1, "its mirror image")
    fig.text(0.5, 0.015, "0 = empty, not reachable      1 = Yellow      2 = Red      3 = empty and reachable",
             ha="center", va="bottom", fontsize=10.5, color=TEXT)
    fig.tight_layout(rect=(0, 0.05, 1, 1), w_pad=3)
    save(fig, out, "ntuple-lookup.png")
    fig, ax = plt.subplots(figsize=(4.8, 4.5))
    lookup_panel(ax, board, net, 0, "")
    save(fig, out, "thumbnail.png")


def fig_ntuple_patterns(out: Path, net: NTupleNetwork, shown=(0, 2, 22, 70, 110, 170)) -> None:
    fig = plt.figure(figsize=(11.2, 4.5))
    grid = fig.add_gridspec(2, 5, width_ratios=[1, 1, 1, 0.08, 2.15], wspace=0.14, hspace=0.24)
    for k, m in enumerate(shown):
        ax = fig.add_subplot(grid[k // 3, k % 3])
        cells = {divmod(b, 9) for b in net.n_tuple_tensor[m].tolist()}
        for c in range(7):
            for r in range(6):
                ax.add_patch(mpatches.Rectangle((c - 0.46, r - 0.46), 0.92, 0.92, ec="none",
                                                fc=C_BOARD_BG if (c, r) in cells else "#E9E9E9"))
        ax.set(xlim=(-0.6, 6.6), ylim=(-0.6, 5.6), aspect="equal")
        ax.axis("off")
        ax.set_title(f"pattern {m}", fontsize=10, color=TEXT)
    count = Counter(net.n_tuple_tensor_2M.flatten().tolist())
    heat = np.array([[count[9 * c + r] for c in range(7)] for r in range(6)])
    ax = fig.add_subplot(grid[:, 4])
    cmap = LinearSegmentedColormap.from_list("board", ["#EAF0F9", C_BOARD_BG])
    for r in range(6):
        for c in range(7):
            t = (heat[r, c] - heat.min()) / (heat.max() - heat.min())
            ax.add_patch(mpatches.Rectangle((c - 0.47, r - 0.47), 0.94, 0.94, fc=cmap(t), ec="none"))
            ax.text(c, r, heat[r, c], ha="center", va="center", fontsize=11, color="white" if t > 0.5 else TEXT)
    ax.set(xlim=(-0.6, 6.6), ylim=(-0.6, 5.6), aspect="equal", xticks=range(7), yticks=range(6))
    ax.set_xticklabels(LETTERS)
    ax.set_yticklabels(range(1, 7))
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_title("number of the 400 patterns and mirror images per cell", fontsize=10, color=TEXT)
    save(fig, out, "ntuple-patterns.png")


def value_bars(ax, values: dict[int, float], yellow: bool, outcomes: dict[int, int] | None) -> None:
    """Afterstate values per column; the greedy move is marked, colours and labels give the solver's verdict."""
    best = (max if yellow else min)(values, key=values.get)
    for c in range(7):
        if c not in values:
            ax.text(c, 0.04, "full", ha="center", va="bottom", fontsize=9, color=MUTED)
            continue
        v = values[c]
        ax.bar(c, v, width=0.62, color=OUTCOME[outcomes[c]][0] if outcomes else (MOVE if c == best else "#9db4d3"))
        ax.text(c, v + (0.035 if v >= 0 else -0.035), f"{v:+.2f}".replace("-", "\N{MINUS SIGN}"), ha="center",
                va="bottom" if v >= 0 else "top", fontsize=10, color=TEXT, fontweight="bold" if c == best else None)
        if outcomes:
            ax.text(c, -1.2, OUTCOME[outcomes[c]][1].replace(" ", "\n"), ha="center", va="top", fontsize=9, color=MUTED)
    ax.axhline(0, color=AXIS, lw=1)
    ax.set(xlim=(-0.6, 6.6), ylim=(-1.16, 1.16), xticks=range(7), yticks=[-1, -0.5, 0, 0.5, 1], ylabel="afterstate value V")
    ax.set_xticklabels(LETTERS)
    ax.xaxis.tick_top()
    ax.tick_params(length=0)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.spines[["left", "bottom"]].set_visible(False)


def fig_afterstate_values(out: Path, numbers: dict) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(10.6, 8.2), gridspec_kw={"width_ratios": [1, 1.45]})
    for row, (key, seq, yellow) in enumerate((("example", EXAMPLE, True), ("example_red", EXAMPLE_RED, False))):
        entry = numbers[f"values_{key}"]
        values = {LETTERS.index(c): v for c, v in entry["values"].items()}
        outcomes = {LETTERS.index(c): o for c, o in entry["solver"].items()}
        best = (max if yellow else min)(values, key=values.get)
        board = ce.position(seq)
        board_panel(axes[row, 0], board, title=f"{'Yellow' if yellow else 'Red'} to move")
        height = bin(ce.raw(board)[0] >> (9 * best) & 0x3F).count("1")
        axes[row, 0].add_patch(mpatches.Circle((best, height), 0.4, fc="none", ec=MOVE, lw=3.5, ls=(0, (2.2, 1.2))))
        value_bars(axes[row, 1], values, yellow, outcomes)
        rule = "largest" if yellow else "smallest"
        axes[row, 1].set_title(f"{'Yellow' if yellow else 'Red'} takes the {rule} value: {LETTERS[best]}", fontsize=10,
                               color=TEXT, pad=8)
    fig.tight_layout(h_pad=3, w_pad=2)
    save(fig, out, "afterstate-values.png")


# ---------------------------------------------------------------------------------------------------------------------
# Video: the greedy policy against the solver
# ---------------------------------------------------------------------------------------------------------------------
def make_video(path: Path, net: NTupleNetwork, solver) -> dict:
    import imageio.v2 as imageio
    from bitbully import Board

    frames, seq, history = [], [], []

    def frame(values, title, repeat):
        fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.2), dpi=100, gridspec_kw={"width_ratios": [1, 1.35]})
        board_panel(axes[0], ce.position(seq), title=title)
        if seq:
            c = seq[-1]
            axes[0].add_patch(mpatches.Circle((c, seq.count(c) - 1), 0.14, fc="white", ec=TEXT, lw=0.8))
        value_bars(axes[1], values, True, None)
        axes[1].set_title("the agent's values of its last choice", fontsize=10, color=TEXT, pad=8)
        fig.tight_layout(w_pad=2)
        fig.canvas.draw()
        frames.extend([np.asarray(fig.canvas.buffer_rgba())[..., :3].copy()] * repeat)
        plt.close(fig)

    values = {}
    while not bool((board := ce.position(seq)).done()[0]):
        if len(seq) % 2 == 0:
            values = ce.afterstate_values(board, net)
            move, player = max(values, key=values.get), "Yellow (agent)"
            outcome = ce.solver_outcomes(solver, ce.raw(board))
            history.append({"move": LETTERS[move], "value": values[move], "solver": outcome[move]})
        else:
            move, player = solver.best_move(Board(seq)), "Red (BitBully)"
        seq.append(move)
        frame(values, f"move {len(seq)}: {player} plays {LETTERS[move]}", 2 if len(seq) % 2 else 1)
    result = OUTCOME[int(board.reward()[0])][1]
    frame(values, f"{result} after {len(seq)} moves", 6)
    path.parent.mkdir(parents=True, exist_ok=True)
    imageio.mimwrite(path, frames, fps=2, codec="libx264", quality=8, pixelformat="yuv420p", macro_block_size=2)
    print("wrote", path)
    return {"moves": "".join(LETTERS[c] for c in seq), "result": result, "agent": history}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--checkpoint", type=Path, default=CHECKPOINT)
    parser.add_argument("--img-dir", type=Path, default=ROOT / "assets/img" / SLUG)
    parser.add_argument("--video", type=Path, default=ROOT / "assets/video" / f"{SLUG}-agent-vs-bitbully.mp4")
    args = parser.parse_args()

    from bitbully import BitBully

    net = NTupleNetwork.load(str(args.checkpoint)).requires_grad_(False)
    assert net.n_tuple_tensor.tolist() == NTUPLE_BITIDX_LIST_200
    solver = BitBully(opening_book="12-ply-dist", tie_break="center")  # deterministic

    if NUMBERS.exists():
        numbers = json.loads(NUMBERS.read_text())
    else:
        numbers = compute_numbers(net, solver)
    fig_parallel_games(args.img_dir)
    fig_afterstate_equivalence(args.img_dir)
    fig_ntuple_lookup(args.img_dir, net)
    fig_ntuple_patterns(args.img_dir, net)
    fig_afterstate_values(args.img_dir, numbers)
    numbers["game"] = make_video(args.video, net, solver)
    NUMBERS.parent.mkdir(parents=True, exist_ok=True)
    NUMBERS.write_text(json.dumps(numbers, indent=2) + "\n")
    print("wrote", NUMBERS)


if __name__ == "__main__":
    main()
