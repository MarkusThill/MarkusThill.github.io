"""
Data and reference values for the interactive widgets of part 8 (assets/js/connect4-td.js).

    tools/connect4_rl/.venv/bin/python tools/connect4_rl/export_td_widget_data.py
    node tools/connect4_rl/check_td_widgets.mjs

1. Self-play games of the released agent with epsilon = 0.1: moves, random moves and the values of all positions
   (Yellow's point of view). They go to assets/data/<slug>/selfplay-games.json, which the target widget loads.
2. Reference values for check_td_widgets.mjs (data/post08/widget_reference.json): the weights of the lambda-return,
   the replayed game of the credit-assignment widget, and the targets of the stored games as `connect4_training.train`
   computes them, i.e. with the ring buffer of the training loop.
"""

from __future__ import annotations

import json

import torch

import connect4_environment as ce
import connect4_training as ct
from make_connect4_environment_figures import LETTERS
from make_connect4_training_figures import EXAMPLE, GAME, ROOT, SLUG
from connect4_training_experiments import RELEASED
from techdays26.ntuple_network import NTupleNetwork
from techdays26.torch_board import BoardBatch

OUT = ROOT / "assets/data" / SLUG / "selfplay-games.json"
REFERENCE = ct.HERE / "data/post08/widget_reference.json"
SETTINGS = [(0.7, 5, "skip"), (0.0, 5, "skip"), (0.5, 3, "skip"), (0.9, 8, "skip"), (1.0, 5, "skip"), (0.7, 5, "cut"),
            (0.3, 0, "skip")]


def values_of(net: ct.CompactNTupleNetwork, columns: list[int]) -> tuple[list[float], float]:
    boards = [ce.position(columns[:k]) for k in range(len(columns) + 1)]
    return [net(b).item() for b in boards[:-1]], float(boards[-1].reward()[0])


def greedy_column(net: ct.CompactNTupleNetwork, columns: list[int]) -> int:
    """The move of the training policy without exploration (ties are practically impossible)."""
    value, _ = net.afterstate_values(ce.position(columns))
    sign = 1.0 if len(columns) % 2 == 0 else -1.0
    return int(torch.where(value.isnan(), -torch.inf, sign * value).argmax(dim=1)[0])


def self_play(net: ct.CompactNTupleNetwork, B: int = 64, seed: int = 3) -> list[dict]:
    torch.manual_seed(seed)
    board, history = BoardBatch.empty(B, "cpu"), []
    while not bool((done := board.done()).all()):
        randomize = torch.rand(B) < 0.1
        mv = ct.epsilon_greedy_moves(board, net, randomize)
        column = ((mv.unsqueeze(1) & ct.landing_cells(board)) != 0).int().argmax(dim=1)
        history.append((torch.where(done, -1, column), randomize & ~done))
        board.play_masks(torch.where(done, 0, mv))
    return [{"columns": [int(c[b]) for c, _ in history if c[b] >= 0],
             "random": [bool(r[b]) for c, r in history if c[b] >= 0], "result": float(board.reward()[b])}
            for b in range(B)]


def choose(games: list[dict]) -> list[dict]:
    """Some games with random moves: different lengths, wins of both sides and a draw if there is one."""
    chosen, wanted = [], {1.0: 3, -1.0: 3, 0.0: 1}
    for g in sorted(games, key=lambda g: -sum(g["random"])):
        if wanted[g["result"]] and 1 <= sum(g["random"]) <= 4 and 15 <= len(g["columns"]):
            chosen.append(g)
            wanted[g["result"]] -= 1
    return sorted(chosen, key=lambda g: len(g["columns"]))


def targets_of_the_loop(games: list[dict], lam: float, n: int, exploration: str) -> list[list[float | None]]:
    """Targets which `connect4_training.train` computes when its boards replay the games (None: no update).

    Each board plays its game over and over. The weights stay fixed (tau = 1, step size 1e-30), so that the targets
    depend on the stored games and the values only.
    """
    B, lengths = len(games), [len(g["columns"]) for g in games]
    net = ct.CompactNTupleNetwork().load_full(NTupleNetwork.load(str(RELEASED)))
    result: list[list[float | None]] = [[None] * n_ for n_ in lengths]
    seen = [[False] * n_ for n_ in lengths]

    def replay(board, _net, randomize):
        k = [int(42 - board.moves_left[b]) for b in range(B)]  # the boards start the game again when it is over
        columns = torch.tensor([games[b]["columns"][k[b]] for b in range(B)])
        randomize.copy_(torch.tensor([games[b]["random"][k[b]] for b in range(B)]))
        return ct.landing_cells(board).gather(1, columns.unsqueeze(1)).squeeze(1)

    def callback(step, x):
        t = step - n  # the position in the oldest slot of the buffer was reached in this step
        for b in range(B):
            if t < lengths[b]:
                seen[b][t] = True
                result[b][t] = float(x["G"][b]) if bool(x["mask"][b]) else None

    s = ct.Settings(n_steps=max(lengths) + n + 1, B=B, lam=lam, n_truncate=n, exploration=exploration, tau=1.0,
                    optimizer="sgd", lr_initial=1e-30, lr_final=1e-30, max_norm=None)
    ct.train(s, net, callback, policy=replay)
    assert all(all(x) for x in seen)
    return result


def main() -> None:
    full = NTupleNetwork.load(str(RELEASED)).requires_grad_(False)
    net = ct.CompactNTupleNetwork().load_full(full)
    example = [LETTERS.index(c) for c in GAME]
    games = [{"columns": example, "result": 1.0,
              "random": [greedy_column(net, example[:k]) != c for k, c in enumerate(example)]}]
    assert games[0]["random"][EXAMPLE - 1] and not any(games[0]["random"][EXAMPLE:])  # the moves shown in the post
    games += choose(self_play(net))
    for g in games:
        values, result = values_of(net, g["columns"])
        assert result == g["result"]
        g["values"] = values
    published = {
        "description": "Self-play games of the released agent of part 9 with epsilon = 0.1. values[k] is the value of the "
                       "position after k moves from Yellow's point of view, result the outcome (+1 Yellow wins, -1 Red "
                       "wins, 0 draw), random[k] whether move k + 1 was a random one. The first game is the example of "
                       "the post; its random moves were recognised as the moves which differ from the greedy ones.",
        "games": [{"moves": "".join(LETTERS[c] for c in g["columns"]), "random": "".join("1" if r else "0" for r in g["random"]),
                   "result": int(g["result"]), "values": [round(v, 4) for v in g["values"]]} for g in games],
    }
    OUT.write_text(json.dumps(published, separators=(",", ":")) + "\n")
    rounded = [g | {"values": [round(v, 4) for v in g["values"]]} for g in games]
    reference = {
        "weights": {f"{lam}_{n}": ct.horizon_weights(lam, n) for lam, n, _ in SETTINGS},
        "weights_end": {f"0.7_5_{m}": ct.horizon_weights(0.7, 5, m) for m in range(1, 7)},
        "replay": {f"{lam}_{n}_{alpha}_{length}": ct.replay_one_game(length, 1.0, lam, n, alpha, 25)
                   for lam, n, alpha, length in ((0.0, 5, 0.5, 30), (0.7, 5, 0.5, 30), (0.9, 3, 0.2, 12))},
        "targets": {f"{lam}_{n}_{e}": targets_of_the_loop(games, lam, n, e) for lam, n, e in SETTINGS},
        "values": [g["values"] for g in games],
        "rounded_values": [g["values"] for g in rounded],
    }
    REFERENCE.write_text(json.dumps(reference) + "\n")
    print(f"{len(games)} games:", [(len(g["columns"]), g["result"], sum(g["random"])) for g in games])


if __name__ == "__main__":
    main()
