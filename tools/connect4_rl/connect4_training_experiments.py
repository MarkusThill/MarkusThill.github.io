"""
The training experiments of part 8: the recipe of part 9 on a small batch, and variants which change one part of it.

    tools/connect4_rl/.venv/bin/python tools/connect4_rl/connect4_training_experiments.py positions
    tools/connect4_rl/.venv/bin/python tools/connect4_rl/connect4_training_experiments.py run recipe 0 1 2 3 4
    tools/connect4_rl/.venv/bin/python tools/connect4_rl/connect4_training_experiments.py run td0 0 1 2 3 4
    ...

Every run writes data/post08/runs/<variant>_<seed>.json and the final weights to checkpoints/post08/. Existing runs are
skipped. `positions` labels the test positions with BitBully once, `play` lets the final agents play against perfect
play, and `export` writes the results as CSV files to assets/data/.
"""

from __future__ import annotations

import argparse
import json
import random
import time

import numpy as np
import torch

import connect4_environment as ce
import connect4_training as ct
from techdays26.ntuple_network import NTupleNetwork
from techdays26.torch_board import BoardBatch

DATA = ct.HERE / "data/post08"
POSITIONS = DATA / "test_positions.npz"
CHECKPOINTS = ct.HERE / "checkpoints/post08"
PUBLISHED = ct.HERE.parents[1] / "assets/data/2026-08-13-self-play-td-lambda-training-loop"
RELEASED = ct.HERE / "checkpoints/L_repeat_1_step_25000.pt"  # the released agent of part 9
WINNER_STEPS = (10, 20, 50, 100, 200, 500, 1_000, 2_000, 5_000, 10_000, 25_000)
N_SAMPLE = 10_000
ILLEGAL = 9

SMALL = {"B": 2_000, "n_steps": 5_000}
VARIANTS = {
    "recipe": {},
    "td0": {"lam": 0.0},  # targets look only one move ahead
    "no_target_net": {"tau": 1.0},  # bootstrap from the trained network itself
    "no_exploration": {"epsilon": 0.0},
    "learn_from_random": {"exploration": "learn"},  # also update the positions before random moves
    "cut_at_random": {"exploration": "cut"},  # targets end before the next random move
}


# ---------------------------------------------------------------------------------------------------------------------
# Test positions: how often does the greedy move keep the game-theoretic value?
# ---------------------------------------------------------------------------------------------------------------------
def make_positions() -> None:
    """Random unfinished positions with 8 stones (Yellow to move; the sample of part 7) and 9 stones (Red to move)."""
    from bitbully import BitBully

    solver, arrays = BitBully(opening_book="12-ply-dist", tie_break="center"), {}
    for ply in (8, 9):
        pool = ce.positions_with(ply)
        sample = torch.randperm(len(pool.all_tokens), generator=torch.Generator().manual_seed(0))[:N_SAMPLE]
        states, outcomes = [], []
        for i in sample.tolist():
            outcome = ce.solver_outcomes(solver, ce.raw(pool, i))
            if len(set(outcome.values())) > 1:  # otherwise every move is right
                states.append(ce.raw(pool, i))
                outcomes.append([outcome.get(c, ILLEGAL) for c in range(7)])
        arrays[f"state_{ply}"], arrays[f"outcome_{ply}"] = np.array(states), np.array(outcomes, dtype=np.int8)
        print(ply, "stones:", len(pool.all_tokens), "positions,", len(states), "of", N_SAMPLE, "with a choice")
    np.savez_compressed(POSITIONS, **arrays)


class TestPositions:
    def __init__(self) -> None:
        data = np.load(POSITIONS)
        self.sets = {}
        for ply in (8, 9):
            state = torch.tensor(data[f"state_{ply}"])
            board = BoardBatch(*(state[:, i].clone() for i in range(3)))
            sign = 1 if ply % 2 == 0 else -1  # from the point of view of the player to move
            outcome = torch.tensor(data[f"outcome_{ply}"]).long()
            legal = outcome != ILLEGAL
            self.sets[ply] = (board, sign, torch.where(legal, sign * outcome, -ILLEGAL), legal)

    def share_correct(self, net: ct.CompactNTupleNetwork) -> dict[str, float]:
        """Share of the positions in which the greedy move preserves the best possible outcome."""
        result = {}
        for ply, (board, sign, outcome, legal) in self.sets.items():
            value, _ = net.afterstate_values(board)
            move = torch.where(legal, sign * value, -torch.inf).argmax(dim=1, keepdim=True)
            result[f"correct_{ply}"] = (outcome.gather(1, move)[:, 0] == outcome.amax(dim=1)).double().mean().item()
        return result


# ---------------------------------------------------------------------------------------------------------------------
# Test games: how long before the end does the value function know the winner?
# ---------------------------------------------------------------------------------------------------------------------
class TestGames:
    """Games of the released agent against itself after eight random moves, the same for all variants."""

    def __init__(self, n: int = 4_000, max_distance: int = 24, opening: int = 8) -> None:
        net = ct.CompactNTupleNetwork().load_full(NTupleNetwork.load(str(RELEASED)))
        torch.manual_seed(0)
        board, history = BoardBatch.empty(n, "cpu"), []
        while not bool((done := board.done()).all()):
            history.append(ce.copy_of(board))
            mv = ct.epsilon_greedy_moves(board, net, torch.full((n,), len(history) <= opening))
            board.play_masks(torch.where(done, 0, mv))
        result, length = board.reward(), ce.N_CELLS - board.moves_left
        self.sets = []
        for d in range(1, max_distance + 1):  # the position d moves before the end
            for winner in (1, -1):
                games = ((result == winner) & (length - d >= opening)).nonzero().squeeze(1)
                fields = [torch.stack([getattr(h, f) for h in history])[length[games] - d, games]
                          for f in ("all_tokens", "active_tokens", "moves_left")]
                self.sets.append((d, winner, BoardBatch(*(x.contiguous() for x in fields))))

    def winner_known(self, net: ct.CompactNTupleNetwork) -> list[float]:
        """Share of the games in which the sign of V names the winner, d = 1, 2, ... moves before the end.

        Mean over the games won by Yellow and those won by Red, so that a constant prediction scores 0.5; V = 0 counts 0.5.
        """
        share: dict[int, float] = {}
        for d, winner, board in self.sets:
            v = net.evaluate(board, net.W) * winner
            share[d] = share.get(d, 0.0) + 0.5 * ((v > 0).double() + 0.5 * (v == 0).double()).mean().item()
        return list(share.values())


# ---------------------------------------------------------------------------------------------------------------------
# Games against the perfect player
# ---------------------------------------------------------------------------------------------------------------------
def agent_columns(board: BoardBatch, net: ct.CompactNTupleNetwork) -> torch.Tensor:
    """The moves of `TDConnect4AgentTorch` (the agent which part 9 evaluates), for a batch of positions."""
    value, over = net.afterstate_values(board)
    sign = (1.0 - 2.0 * (board.moves_left & 1)).unsqueeze(1)
    score = torch.trunc(torch.nan_to_num(value * sign).double() * 100)
    for c in range(7):
        after = ce.copy_of(board)
        after.play_columns(torch.full_like(board.moves_left, c))
        score[:, c] = torch.where(after.has_win(), 100.0, torch.where(after.can_win(), -100.0, score[:, c]))
    score = torch.where(value.isnan(), -torch.inf, score)
    centre = torch.tensor([3, 2, 1, 0, 1, 2, 3]) * 10 + torch.arange(7)  # ties: closest to the centre, then left
    return (score * 1000 - centre).argmax(dim=1)


class PerfectPlayer:
    """BitBully at full strength with random choice among equally good moves; remembers its scores."""

    def __init__(self) -> None:
        from bitbully import BitBully

        self.solver, self.memory = BitBully(opening_book="12-ply-dist"), {}

    def columns(self, state: tuple[int, int, int]) -> list[int]:
        from bitbully import Board

        if state not in self.memory:
            scores = self.solver.score_all_moves(Board(ce.to_columns(*state)))
            best = max(scores.values())
            self.memory[state] = [c for c, s in scores.items() if s == best]
        return self.memory[state]


def games_as_first_player(net: ct.CompactNTupleNetwork, opponent: PerfectPlayer, n: int, seed: int,
                          first: int | None = None) -> dict[str, int]:
    """Results of n games against perfect play; `first` replaces the agent's own first move."""
    rng, board = random.Random(seed), BoardBatch.empty(n, "cpu")
    if first is not None:
        board.play_columns(torch.full((n,), first))
    while not bool((done := board.done()).all()):
        if int(board.moves_left.min()) % 2 == 0 and not bool((board.moves_left[~done] & 1).any()):
            column = agent_columns(board, net)
        else:
            column = torch.tensor([0 if done[i] else rng.choice(opponent.columns(ce.raw(board, i))) for i in range(n)])
        board.play_columns(torch.where(done, -1, column))
    r = board.reward()
    return {"wins": int((r == 1).sum()), "draws": int((r == 0).sum()), "losses": int((r == -1).sum())}


# ---------------------------------------------------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------------------------------------------------
def run(variant: str, seed: int, overrides: dict, every: int = 100, name: str | None = None) -> None:
    name = name or variant
    path = DATA / "runs" / f"{name}_{seed}.json"
    if path.exists():
        return
    settings = ct.Settings(**{**SMALL, **VARIANTS[variant], **overrides, "seed": seed})
    net, positions, games = ct.CompactNTupleNetwork(), TestPositions(), TestGames()
    curve, winner, sums = [], {}, {"loss": 0.0, "n": 0, "clipped": 0}
    start = time.perf_counter()

    def callback(step: int, x: dict) -> None:
        sums["loss"] += x["loss"].item()
        sums["clipped"] += bool(settings.max_norm and x["grad_norm"] > settings.max_norm)
        sums["n"] += 1
        if step in WINNER_STEPS:
            winner[step] = games.winner_known(net)
        if step % every == 0:
            curve.append({
                "step": step, "loss": sums["loss"] / sums["n"], "clipped": sums["clipped"] / sums["n"],
                "mean_abs_V": x["V"].abs().mean().item(), "done": x["done"].double().mean().item(),
                **positions.share_correct(net), "elapsed_s": time.perf_counter() - start,
            })
            sums.update(loss=0.0, n=0, clipped=0)
            if step % (10 * every) == 0:
                print(f"{name} {seed}", {k: round(v, 4) for k, v in curve[-1].items()}, flush=True)

    ct.train(settings, net, callback)
    CHECKPOINTS.mkdir(parents=True, exist_ok=True)
    torch.save(net.W.detach().clone(), CHECKPOINTS / f"{name}_{seed}.pt")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"variant": name, "settings": ct.describe(settings), "torch": torch.__version__,
                                "curve": curve, "winner_known": winner}) + "\n")


def play(names: list[str], n_games: int) -> None:
    """Games of every final agent as the first player against perfect play, with its own first move and with d."""
    opponent, out = PerfectPlayer(), DATA / "games.json"
    results = json.loads(out.read_text()) if out.exists() else {}
    for path in sorted(CHECKPOINTS.glob("*.pt")):
        variant, seed = path.stem.rsplit("_", 1)
        if path.stem in results or (names and variant not in names):
            continue
        net = ct.CompactNTupleNetwork()
        net.W.data.copy_(torch.load(path))
        t0 = time.perf_counter()
        results[path.stem] = {
            "first_move": "abcdefg"[int(agent_columns(BoardBatch.empty(1, "cpu"), net)[0])],
            **games_as_first_player(net, opponent, n_games, int(seed)),
            **{f"{k}_after_d": x for k, x in games_as_first_player(net, opponent, n_games, int(seed), first=3).items()},
        }
        print(path.stem, results[path.stem], f"{time.perf_counter() - t0:.0f} s, {len(opponent.memory)} positions", flush=True)
        out.write_text(json.dumps(results, indent=1) + "\n")


def export() -> None:
    """The results as CSV files for assets/data/, next to a README with the meaning of the columns."""
    runs = [json.loads(p.read_text()) for p in sorted((DATA / "runs").glob("*.json")) if p.stem.rsplit("_", 1)[0] in VARIANTS]
    runs.sort(key=lambda r: (list(VARIANTS).index(r["variant"]), r["settings"]["seed"]))
    games = json.loads((DATA / "games.json").read_text())
    keys = [(r["variant"], r["settings"]["seed"]) for r in runs]
    tables = {
        "curves": [{"variant": v, "seed": s, **row} for (v, s), r in zip(keys, runs) for row in r["curve"]],
        "winner-known": [{"variant": v, "seed": s, "step": int(step), "moves_before_end": d, "winner_known": x}
                         for (v, s), r in zip(keys, runs) for step, row in r["winner_known"].items()
                         for d, x in enumerate(row, start=1)],
        "games": [{"variant": v, "seed": s, **games[f"{v}_{s}"]} for v, s in keys],
    }
    PUBLISHED.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        lines = [",".join(rows[0])] + [",".join(f"{x:.6g}" if isinstance(x, float) else str(x) for x in row.values())
                                       for row in rows]
        (PUBLISHED / f"{name}.csv").write_text("\n".join(lines) + "\n")
    settings = {"torch": runs[0]["torch"], "variants": {v: next(
        {k: x for k, x in r["settings"].items() if k != "seed"} for r in runs if r["variant"] == v) for v in VARIANTS}}
    (PUBLISHED / "settings.json").write_text(json.dumps(settings, indent=1) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["positions", "run", "play", "export"])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--boards", type=int)
    parser.add_argument("--steps", type=int)
    parser.add_argument("--name")
    parser.add_argument("--games", type=int, default=200)
    a = parser.parse_args()
    if a.command == "positions":
        make_positions()
    elif a.command == "run":
        changes = {k: v for k, v in (("B", a.boards), ("n_steps", a.steps)) if v}
        for seed_ in a.args[1:]:
            run(a.args[0], int(seed_), changes, name=a.name)
    elif a.command == "play":
        play(a.args, a.games)
    else:
        export()
