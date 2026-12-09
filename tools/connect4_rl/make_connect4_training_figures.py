"""
Numbers and figures of part 8, "Self-Play That Learns: The TD(lambda) Connect-4 Training Loop".

Run from the repository root with the harness environment (see README.md), after the training experiments
(connect4_training_experiments.py):

    tools/connect4_rl/.venv/bin/python tools/connect4_rl/make_connect4_training_figures.py

All numbers of the post are written to data/post08/numbers.json. Boards are drawn with
`techdays26.gui_common.draw_board`, the renderer of the Lab 2 widgets; the logged training metrics come from the ten
runs of part 9 in assets/data/.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import torch
from matplotlib.colors import LinearSegmentedColormap

import connect4_environment as ce
import connect4_results as cr
import connect4_training as ct
import connect4_training_experiments as experiments
import make_connect4_environment_figures as part7
from make_connect4_environment_figures import AXIS, GRID, LETTERS, MOVE, MUTED, TEXT, board_panel, save
from check_connect4_training import random_positions
from techdays26.ntuple_network import NTupleNetwork
from techdays26.torch_board import BoardBatch
from techdays26.training import best_afterstate_values

ROOT = Path(__file__).resolve().parents[2]
SLUG = "2026-08-13-self-play-td-lambda-training-loop"
RUNS = ROOT / "assets/data/2026-08-27-near-perfect-connect4-in-five-minutes"  # the ten runs of part 9
NUMBERS = ct.HERE / "data/post08/numbers.json"

BLUE, ORANGE, AQUA, GREY = "#2a78d6", "#eb6834", "#1baf7a", "#8a8984"
GAME = "daefddedcbeecbf"  # self-play of the released agent; move 11 was a random one, Yellow wins with move 15
EXAMPLE = 11  # the position after 11 moves is updated
MINUS = "\N{MINUS SIGN}"


def signed(x: float, digits: int = 2) -> str:
    return f"{x:+.{digits}f}".replace("-", MINUS)


# ---------------------------------------------------------------------------------------------------------------------
# One update by hand
# ---------------------------------------------------------------------------------------------------------------------
def worked_example(full: NTupleNetwork, s: ct.Settings) -> dict:
    """Target, TD error and gradient step for one position of a self-play game."""
    from bitbully import BitBully

    net = ct.CompactNTupleNetwork().load_full(full)
    columns = [LETTERS.index(c) for c in GAME]
    boards = [ce.position(columns[:k]) for k in range(len(columns) + 1)]
    values = [net(b).item() for b in boards[:-1]]
    reward, end = float(boards[-1].reward()[0]), len(columns) - EXAMPLE
    weights = ct.horizon_weights(s.lam, s.n_truncate, end)
    G = sum(w * v for w, v in zip(weights, [*values[EXAMPLE + 1:], reward], strict=True))

    look = ce.lookups(boards[EXAMPLE], full)
    entries = {(m, int(look["index"][k, m])) for k in range(2) for m in range(full.M)}
    opt = torch.optim.Adam(net.parameters(), lr=s.lr_initial)
    (net(boards[EXAMPLE]) - G).pow(2).mean().backward()
    touched = int((net.W.grad != 0).sum())
    opt.step()
    after, steps = [net(b).item() for b in boards[:-1]], 1
    mirrored = net(boards[EXAMPLE].mirror()).item()
    while net(boards[EXAMPLE]).item() < 0.9:
        opt.zero_grad()
        (net(boards[EXAMPLE]) - G).pow(2).mean().backward()
        opt.step()
        steps += 1
    solver = BitBully(opening_book="12-ply-dist", tie_break="center")
    return {
        "game": GAME, "position": EXAMPLE, "values": values, "reward": reward, "weights": weights, "target": G,
        "td_error_lambda": G - values[EXAMPLE], "td_error_one_step": values[EXAMPLE + 1] - values[EXAMPLE],
        "sum_of_weights": look["weight"].sum().item(), "different_weights": len(entries), "touched_weights": touched,
        "values_after_update": after, "value_of_mirror_image_after_update": mirrored, "steps_to_0.9": steps,
        "values_before_random_move": {LETTERS[c]: v for c, v in ce.afterstate_values(boards[EXAMPLE - 1], full).items()},
        "solver_before_random_move": {LETTERS[c]: o for c, o in
                                      ce.solver_outcomes(solver, ce.raw(boards[EXAMPLE - 1])).items()},
        "solver_at_example": {LETTERS[c]: o for c, o in ce.solver_outcomes(solver, ce.raw(boards[EXAMPLE])).items()},
    }


def fig_worked_example(out: Path, x: dict) -> None:
    columns = [LETTERS.index(c) for c in GAME]
    shown = range(EXAMPLE - 1, len(GAME) + 1)
    fig, axes = plt.subplots(1, len(shown), figsize=(15.5, 3.9))
    for ax, k in zip(axes, shown):
        board_panel(ax, ce.position(columns[:k]), radius=0.41)
        c = columns[k - 1]
        ax.add_patch(mpatches.Circle((c, columns[:k].count(c) - 1), 0.15, fc="white", ec=TEXT, lw=0.8))
        mover = "Yellow" if k % 2 else "Red"
        if k == EXAMPLE:
            title = f"move {k}: {mover} plays {GAME[k - 1]}\n(random)"
        else:
            title = f"move {k}: {mover} plays {GAME[k - 1]}\n" + ("(Yellow wins)" if k == len(GAME) else "")
        ax.set_title(title, fontsize=11, color=TEXT)
        value = f"V = {signed(x['values'][k])}" if k < len(GAME) else f"r = {signed(x['reward'], 0)}"
        ax.text(3, -1.45, value, ha="center", va="top", fontsize=14, color=TEXT,
                fontweight="bold" if k == EXAMPLE else None, clip_on=False)
        if k > EXAMPLE:
            note = f"weight {x['weights'][k - EXAMPLE - 1]:.3f}"
        else:
            note = "value to be updated" if k == EXAMPLE else "no update"
        ax.text(3, -2.45, note, ha="center", va="top", fontsize=11.5, color=MUTED if k != EXAMPLE else BLUE)
        if k == EXAMPLE:
            for spine in ax.spines.values():
                spine.set(visible=True, color=BLUE, linewidth=4)
    fig.tight_layout(w_pad=1.2)
    save(fig, out, "worked-example.png")


def fig_thumbnail(out: Path, x: dict) -> None:
    columns, shown = [LETTERS.index(c) for c in GAME], (EXAMPLE, EXAMPLE + 2, len(GAME))
    fig, axes = plt.subplots(1, 3, figsize=(9.6, 4.6))
    fig.subplots_adjust(left=0.02, right=0.98, bottom=0.12, top=0.74, wspace=0.08)
    for ax, k in zip(axes, shown):
        board_panel(ax, ce.position(columns[:k]), labels=False, radius=0.41)
        label = f"V = {signed(x['values'][k])}" if k < len(GAME) else "Yellow wins"
        ax.text(3, -0.95, label, ha="center", va="top", fontsize=19, color=TEXT, clip_on=False)
    fig.add_artist(mpatches.FancyArrowPatch((0.83, 0.78), (0.17, 0.78), transform=fig.transFigure, color=BLUE, lw=3.5,
                                            arrowstyle="-|>", mutation_scale=30, connectionstyle="arc3,rad=0.13"))
    fig.text(0.5, 0.93, f"G = {signed(x['target'])}", ha="center", va="center", fontsize=21, color=BLUE, fontweight="bold")
    save(fig, out, "thumbnail.png")


# ---------------------------------------------------------------------------------------------------------------------
# Credit assignment
# ---------------------------------------------------------------------------------------------------------------------
def fig_credit_assignment(out: Path, length: int = 30, replays: int = 60, alpha: float = 0.5) -> dict:
    cmap = LinearSegmentedColormap.from_list("value", ["#f4f6fa", "#9dc0ec", BLUE, "#123a6d"])
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.3), sharey=True)
    result = {"length": length, "alpha": alpha}
    for ax, lam, title in ((axes[0], 0.0, "one-step target (λ = 0)"), (axes[1], 0.7, "truncated λ-return (λ = 0.7, n = 5)")):
        V = np.array(ct.replay_one_game(length, 1.0, lam, 5, alpha, 10 * replays))
        half = [int(np.argmax(V[:, t] >= 0.5)) for t in range(length)]
        result[f"replays_until_0.5_lambda_{lam}"] = half
        im = ax.imshow(V[: replays + 1], aspect="auto", origin="lower", cmap=cmap, vmin=0, vmax=1, interpolation="nearest")
        ax.plot(range(length), half, color=ORANGE, lw=2)
        ax.set(xlabel="moves played when the position occurs", title=title, ylim=(-0.5, replays + 0.5))
        ax.title.set(fontsize=11, color=TEXT)
        ax.tick_params(length=0)
        for spine in ax.spines.values():
            spine.set_visible(False)
    axes[0].set_ylabel("times the game was replayed")
    axes[0].text(8.2, 27, "V = 0.5", color=ORANGE, fontsize=11, fontweight="bold", ha="right")
    bar = fig.colorbar(im, ax=axes, fraction=0.025, pad=0.02)
    bar.set_label("value of the position", color=TEXT)
    bar.outline.set_visible(False)
    save(fig, out, "credit-assignment.png")
    return result


# ---------------------------------------------------------------------------------------------------------------------
# The loop
# ---------------------------------------------------------------------------------------------------------------------
def fig_training_loop(out: Path) -> None:
    fig, ax = plt.subplots(figsize=(11.2, 4.9))
    ax.set(xlim=(0, 112), ylim=(0, 49))
    ax.axis("off")

    def box(x, y, title, text, color, w=30, h=14.5):
        ax.add_patch(mpatches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.6", fc=color + "14",
                                             ec=color, lw=1.8))
        ax.text(x + w / 2, y + h - 2, title, ha="center", va="top", fontsize=12, fontweight="bold", color=TEXT)
        ax.text(x + w / 2, y + h - 6, text, ha="center", va="top", fontsize=10.5, color="#444444", linespacing=1.4)

    def arrow(points, label, at, ha="center"):
        ax.plot(*zip(*points), color="#555555", lw=1.8, solid_joinstyle="round", solid_capstyle="butt")
        ax.annotate("", xy=points[-1], xytext=points[-2], arrowprops={
            "arrowstyle": "-|>", "mutation_scale": 17, "lw": 1.8, "color": "#555555", "shrinkA": 0, "shrinkB": 0})
        ax.text(*at, label, ha=ha, va="center", fontsize=10, color=MUTED, linespacing=1.35)

    box(1, 33, "50,000 boards", "one move on each board,\nfinished games start again", "#D99A00")
    box(41, 33, "Ring buffer", "the last six positions of each\nboard and what followed", GREY)
    box(81, 33, "Targets", "truncated λ-return G for the\noldest position in the buffer", AQUA)
    box(1, 8, "Trained network", "26.2 million weights θ", BLUE)
    box(41, 8, "Target network", "moving average of θ", BLUE)
    box(81, 8, "Gradient step", "reduce (V − G)² for the\noldest positions", ORANGE)
    arrow([(31, 40), (41, 40)], "store", (36, 42))
    arrow([(71, 40), (81, 40)], "read", (76, 42))
    arrow([(96, 33), (96, 22.5)], "G", (97.5, 27.8), ha="left")
    arrow([(16, 22.5), (16, 33)], "values of all moves,\nchoose one (ε-greedy)", (17.5, 27.8), ha="left")
    arrow([(56, 22.5), (56, 33)], "values of the\nstored positions", (57.5, 27.8), ha="left")
    arrow([(31, 15), (41, 15)], "15%\nper step", (36, 18.6))
    arrow([(96, 8), (96, 3), (16, 3), (16, 8)], "new weights θ", (56, 4.9))
    save(fig, out, "training-loop.png")


# ---------------------------------------------------------------------------------------------------------------------
# The ten training runs of part 9, seen from the inside
# ---------------------------------------------------------------------------------------------------------------------
def logged(repeats: list[cr.Repeat], key: str) -> tuple[np.ndarray, np.ndarray]:
    """Steps [T] and the metric [runs, T], logged every 100 steps."""
    return np.array([m["step"] for m in repeats[0].metrics]), np.array([[m[key] for m in r.metrics] for r in repeats])


def log_numbers(repeats: list[cr.Repeat], B: int) -> dict:
    steps, loss = logged(repeats, "loss")
    nnz, mean, std = (logged(repeats, k)[1] for k in ("grad_nnz", "grad_mean", "grad_std"))
    clipped = np.sqrt(nnz * (std**2 + mean**2)) > 0.0999  # the logged gradient is the one after clipping to 0.1
    done, abs_v = logged(repeats, "done_frac")[1], logged(repeats, "V_old_abs_mean")[1]
    relative, update = logged(repeats, "rel_weight_update")[1], logged(repeats, "update_frac")[1]
    phases = {}
    for lo, hi in ((0, 1_000), (1_000, 5_000), (5_000, 15_000), (15_000, 25_000)):
        p = (steps > lo) & (steps <= hi)
        phases[f"{lo}-{hi}"] = {
            "loss": loss[:, p].mean(), "clipped": clipped[:, p].mean(), "moves_per_game": 1 / done[:, p].mean(),
            "mean_abs_V": abs_v[:, p].mean(), "weights_with_gradient": nnz[:, p].mean(),
            "relative_update": relative[:, p].mean(), "update_frac": update[:, p].mean(),
        }
    at = {int(t): {"loss": loss[:, steps == t].mean(), "mean_abs_V": abs_v[:, steps == t].mean()}
          for t in (100, 500, 1_000, 5_000, 25_000)}
    seconds = [b["training_elapsed_s"] - a["training_elapsed_s"] for r in repeats for a, b in zip(r.metrics, r.metrics[1:])
               if a["step"] % 1_000 != 0]  # intervals without an evaluation
    evaluations, wdl = cr.outcome_curve(repeats, cr.FULL_STRENGTH, first=True)
    win = cr.rates(wdl)["win"].mean(axis=0)
    return {
        "phases": phases, "at_step": at, "seconds_per_step": float(np.median(seconds)) / 100,
        "moves_per_second": B * 100 / float(np.median(seconds)),
        "win_rate": {int(t): float(win[list(evaluations).index(t)]) for t in (1_000, 2_000, 4_000, 25_000)},
        "loss_of_run_1_after_step_20000": loss[1, steps > 20_000].mean(),
    }


def fig_training_log(out: Path, repeats: list[cr.Repeat]) -> None:
    evaluations, wdl = cr.outcome_curve(repeats, cr.FULL_STRENGTH, first=True)
    panels = (
        ("loss (mean squared TD error)", *logged(repeats, "loss"), ORANGE, (0, 0.105)),
        ("mean |V| of the updated positions", *logged(repeats, "V_old_abs_mean"), BLUE, (0, 0.7)),
        ("win rate against perfect play", evaluations, cr.rates(wdl)["win"], AQUA, (0, 1.04)),
    )
    fig, axes = plt.subplots(1, 3, figsize=(12.4, 3.7))
    for ax, (title, steps, y, color, limits) in zip(axes, panels):
        for run in y:
            ax.plot(steps, run, color=color, alpha=0.2, lw=0.8)
        ax.plot(steps, y.mean(axis=0), color=color, lw=2.2)
        ax.set(xscale="log", xlim=(95, 27_000), ylim=limits, xlabel="training step", xticks=[100, 1_000, 10_000])
        ax.set_xticklabels(["100", "1,000", "10,000"])
        ax.minorticks_off()
        ax.set_title(title, fontsize=11, color=TEXT)
        ax.grid(color=GRID, lw=0.7)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=5)
    axes[2].yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    fig.tight_layout(w_pad=2)
    save(fig, out, "training-log.png")


# ---------------------------------------------------------------------------------------------------------------------
# The experiments on the laptop
# ---------------------------------------------------------------------------------------------------------------------
LABELS = {
    "recipe": "recipe of part 9",
    "td0": "one-step targets (λ = 0)",
    "no_target_net": "no target network (τ = 1)",
    "learn_from_random": "update after random moves",
    "cut_at_random": "targets end at random moves",
    "no_exploration": "no random moves (ε = 0)",
}


def load_experiments() -> dict[str, list[dict]]:
    runs: dict[str, list[dict]] = {v: [] for v in LABELS}
    games = json.loads((ct.HERE / "data/post08/games.json").read_text()) if (ct.HERE / "data/post08/games.json").exists() else {}
    for variant in LABELS:
        for path in sorted((ct.HERE / "data/post08/runs").glob(f"{variant}_[0-9].json")):
            runs[variant].append(json.loads(path.read_text()) | {"games": games.get(path.stem)})
    return runs


def correct(run: dict, first: int, last: int) -> float:
    """Share of correct moves (mean of the positions with 8 and 9 stones), averaged over the steps first...last."""
    return float(np.mean([(c["correct_8"] + c["correct_9"]) / 2 for c in run["curve"] if first <= c["step"] <= last]))


def pairs(winner_known: list[float]) -> np.ndarray:
    """Mean of two consecutive distances, 1-2, 3-4, ...: knowing only whose turn it is scores 0.5."""
    return np.array(winner_known).reshape(-1, 2).mean(axis=1)


MEASURES = {  # title, value of a run
    "correct moves after 1,000 steps": lambda run: correct(run, 600, 1_000),
    "correct moves after 5,000 steps": lambda run: correct(run, 4_600, 5_000),
    "wins against perfect play": lambda run: run["games"]["wins"] / sum(run["games"][k] for k in ("wins", "draws", "losses")),
}


def experiment_numbers(runs: dict[str, list[dict]]) -> dict:
    return {v: {
        **{m: [f(x) for x in rs] for m, f in MEASURES.items()},
        "games": [x["games"] for x in rs],
        **{k: [float(np.mean([c[k] for c in x["curve"][-10:]])) for x in rs] for k in ("loss", "mean_abs_V", "clipped")},
        "minutes": [x["curve"][-1]["elapsed_s"] / 60 for x in rs],
        "winner_known": {t: np.mean([pairs(x["winner_known"][t]) for x in rs[:5]], axis=0).tolist() for t in rs[0]["winner_known"]},
    } for v, rs in runs.items() if rs}


def differences(runs: dict[str, list[dict]]) -> dict:
    """Differences between the means of two variants with 95% bootstrap confidence intervals over the runs."""
    rng, result = np.random.default_rng(0), {}
    compared = [(v, "recipe") for v in runs if v != "recipe"] + [("cut_at_random", "learn_from_random")]
    for a, b in compared:
        for title, f in MEASURES.items():
            x, y = (np.array([f(run) for run in runs[v]]) for v in (a, b))
            samples = rng.choice(x, (20_000, len(x))).mean(axis=1) - rng.choice(y, (20_000, len(y))).mean(axis=1)
            result[f"{a} - {b}, {title}"] = [x.mean() - y.mean(), *np.percentile(samples, [2.5, 97.5])]
    return result


def steps_until(runs: list[dict], levels: tuple[float, ...] = (0.65, 0.7, 0.75)) -> dict:
    """First test at which the mean share of correct moves over the runs reaches a level."""
    mean = np.mean([[(c["correct_8"] + c["correct_9"]) / 2 for c in run["curve"]] for run in runs], axis=0)
    return {x: runs[0]["curve"][int(np.argmax(mean >= x))]["step"] for x in levels}


def fig_variants(out: Path, runs: dict[str, list[dict]]) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(12.4, 3.7), sharey=True)
    for ax, (title, f), limits in zip(axes, MEASURES.items(), ((0.4, 0.9), (0.4, 0.9), (-0.03, 1.03))):
        for y, (variant, rs) in enumerate(runs.items()):
            x, color = np.array([f(run) for run in rs]), BLUE if variant == "recipe" else ORANGE
            ax.plot(x, np.full(len(x), y), "o", ms=8, color=color, alpha=0.45, mec="white", mew=0.8)
            ax.plot([x.mean()] * 2, [y - 0.27, y + 0.27], color=color, lw=3, solid_capstyle="round")
            if variant == "recipe":
                ax.axvline(x.mean(), color=BLUE, lw=1, alpha=0.5, zorder=0)
        ax.set(xlim=limits, ylim=(len(runs) - 0.5, -0.5), yticks=range(len(runs)))
        ax.set_title(title, fontsize=11, color=TEXT)
        ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
        ax.grid(axis="x", color=GRID, lw=0.7)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=5)
        for spine in ("left", "right", "top"):
            ax.spines[spine].set_visible(False)
    axes[0].set_yticklabels(LABELS.values(), fontsize=11, color=TEXT)
    fig.tight_layout(w_pad=2)
    save(fig, out, "variants.png")


def fig_winner_known(out: Path, runs: dict[str, list[dict]], reference: np.ndarray) -> None:
    shown = {"100": "#a9c8ef", "500": "#6da3e4", "1000": BLUE, "5000": "#123a6d"}
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.1), sharey=True)
    d = 2 * np.arange(len(reference)) + 1.5
    for ax, variant, title in ((axes[0], "td0", "one-step target (λ = 0)"),
                               (axes[1], "recipe", "truncated λ-return (λ = 0.7, n = 5)")):
        ax.plot(d, reference, color=MUTED, lw=1.6, ls=(0, (5, 3)))
        ax.text(23.6, 0.875, "trained agent of part 9", fontsize=10, color=MUTED, va="bottom")
        for step, color in shown.items():
            y = np.mean([pairs(x["winner_known"][step]) for x in runs[variant][:5]], axis=0)
            ax.plot(d, y, color=color, lw=2.2, marker="o", ms=4.5, label=f"{int(step):,} steps")
        ax.set(xlim=(24, 0.5), ylim=(0.44, 1.02), xlabel="moves before the end of the game", xticks=[24, 20, 16, 12, 8, 4, 1])
        ax.set_title(title, fontsize=11, color=TEXT)
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
        ax.grid(color=GRID, lw=0.7)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=5)
    axes[0].set_ylabel("winner recognized")
    axes[1].legend(*[x[::-1] for x in axes[1].get_legend_handles_labels()], frameon=False, fontsize=10, loc="upper left",
                   bbox_to_anchor=(1.0, 1.0), title="after")
    fig.tight_layout(w_pad=2)
    save(fig, out, "winner-known.png")


def self_play_variety(net: ct.CompactNTupleNetwork, epsilon: float, B: int = 2_000) -> dict:
    """How different are B complete games of self-play?"""
    torch.manual_seed(0)
    board, history = BoardBatch.empty(B, "cpu"), []
    while not bool((done := board.done()).all()):
        mv = ct.epsilon_greedy_moves(board, net, torch.rand(B) < epsilon)
        board.play_masks(torch.where(done, 0, mv))
        history.append(torch.where(done, 0, mv))
    reward = board.reward()
    return {"different_games": len(torch.stack(history, dim=1).unique(dim=0)), "yellow_wins": int((reward == 1).sum()),
            "draws": int((reward == 0).sum()), "red_wins": int((reward == -1).sum())}


# ---------------------------------------------------------------------------------------------------------------------
# Where the time goes on a CPU
# ---------------------------------------------------------------------------------------------------------------------
def timings(full: NTupleNetwork, B: int = 1_000) -> dict:
    """Milliseconds for the parts of a training step with B boards, original code and compact network."""
    board = random_positions(2 * B)
    board = BoardBatch(*(getattr(board, f)[:B].clone() for f in ("all_tokens", "active_tokens", "moves_left")))
    G, randomize, result = torch.zeros(B), torch.rand(B) < 0.1, {"B": B, "threads": torch.get_num_threads()}
    policies = {
        "original": lambda net: best_afterstate_values(board, net, randomize=randomize, use_non_losing=False),
        "compact": lambda net: ct.epsilon_greedy_moves(board, net, randomize),
    }
    for name, net in (("original", full), ("compact", ct.CompactNTupleNetwork().load_full(full))):
        net.requires_grad_(True)
        target = [p.detach().clone() for p in net.parameters()]
        opt = torch.optim.Adam(net.parameters(), lr=1e-12, fused=name == "compact" or None)

        def gradient() -> None:
            opt.zero_grad(set_to_none=True)
            (net(board) - G).pow(2).mean().backward()

        def follow() -> None:
            for t, p in zip(target, net.parameters()):
                t.mul_(0.85).add_(p.data, alpha=0.15)

        with torch.no_grad():
            part = {"moves": ct.timed(lambda: policies[name](net)), "value": ct.timed(lambda: net(board))}
        part["gradient"] = ct.timed(gradient)
        part["clipping"] = ct.timed(lambda: torch.nn.utils.clip_grad_norm_(net.parameters(), 0.1))
        part["adam"], part["target_network"] = ct.timed(opt.step), ct.timed(follow)
        part["step"] = sum(part.values()) + part["value"]  # the target network evaluates two positions per board
        result[name] = {k: 1_000 * v for k, v in part.items()}
        net.requires_grad_(False)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--checkpoint", type=Path, default=part7.CHECKPOINT)
    parser.add_argument("--img-dir", type=Path, default=ROOT / "assets/img" / SLUG)
    args = parser.parse_args()

    full = NTupleNetwork.load(str(args.checkpoint)).requires_grad_(False)
    recipe, numbers = ct.Settings(), json.loads(NUMBERS.read_text()) if NUMBERS.exists() else {}
    numbers["worked_example"] = worked_example(full, recipe)
    fig_worked_example(args.img_dir, numbers["worked_example"])
    fig_thumbnail(args.img_dir, numbers["worked_example"])
    numbers["credit_assignment"] = fig_credit_assignment(args.img_dir)
    fig_training_loop(args.img_dir)
    params, repeats = cr.load_run(RUNS)
    numbers["log"] = log_numbers(repeats, params["batch_size"])
    fig_training_log(args.img_dir, repeats)
    if "squared_errors" not in numbers:
        numbers["squared_errors"] = ct.squared_errors(ct.CompactNTupleNetwork().load_full(full), 0.1, B=5_000, warmup=100)
    runs = load_experiments()
    compact = ct.CompactNTupleNetwork().load_full(full)
    reference = pairs(experiments.TestGames().winner_known(compact))
    numbers["experiments"] = experiment_numbers(runs)
    numbers["differences"] = differences(runs)
    numbers["steps_until"] = {v: steps_until(runs[v]) for v in ("recipe", "td0")}
    numbers["released_agent"] = {"winner_known": reference.tolist(), **experiments.TestPositions().share_correct(compact)}
    for variant, epsilon in (("recipe", 0.1), ("no_exploration", 0.0)):
        numbers["experiments"][variant]["self_play_of_2000_games"] = variety = []
        for path in sorted(experiments.CHECKPOINTS.glob(f"{variant}_[0-9].pt")):
            compact.W.data.copy_(torch.load(path))
            variety.append(self_play_variety(compact, epsilon))
    fig_variants(args.img_dir, runs)
    fig_winner_known(args.img_dir, runs, reference)
    if "timings" not in numbers:
        numbers["timings"] = timings(full)
    NUMBERS.write_text(json.dumps(numbers, indent=1) + "\n")


if __name__ == "__main__":
    main()
