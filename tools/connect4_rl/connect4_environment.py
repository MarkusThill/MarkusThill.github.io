"""
Connect-4 as a reinforcement-learning problem: the computations of part 7.

Everything here runs on top of `BoardBatch`, `NTupleNetwork` and `best_afterstate_values` of techdays26. The functions
`random_moves` and `play_random_games` are quoted in the post verbatim. `make_connect4_environment_figures.py` calls the
rest and stores the results.
"""

from __future__ import annotations

import time

import torch

from techdays26.ntuple_network import NTupleNetwork
from techdays26.torch_board import BoardBatch
from techdays26.training import best_afterstate_values

N_CELLS = 42


def copy_of(board: BoardBatch) -> BoardBatch:
    return BoardBatch(board.all_tokens.clone(), board.active_tokens.clone(), board.moves_left.clone())


def select(board: BoardBatch, mask: torch.Tensor) -> BoardBatch:
    return BoardBatch(board.all_tokens[mask], board.active_tokens[mask], board.moves_left[mask])


def position(columns: list[int]) -> BoardBatch:
    """The single position reached from the empty board by the given column sequence."""
    board = BoardBatch.empty(1, "cpu")
    for c in columns:
        if not bool(board.play_columns(torch.tensor([c]))[0]):
            raise ValueError(f"illegal move {c} in {columns}")
    return board


# ---------------------------------------------------------------------------------------------------------------------
# Random play
# ---------------------------------------------------------------------------------------------------------------------
def random_moves(board: BoardBatch, moves: torch.Tensor, generator: torch.Generator) -> torch.Tensor:
    """Pick one of the given moves uniformly at random on each board."""
    chosen = torch.zeros_like(moves)
    seen = torch.zeros_like(moves)
    for mv in board.iter_move_masks(moves):
        seen += mv != 0  # moves seen so far on each board
        keep = (mv != 0) & (torch.rand(seen.shape, generator=generator) * seen < 1)
        chosen = torch.where(keep, mv, chosen)
    return chosen


def play_random_games(n: int, generator: torch.Generator) -> tuple[torch.Tensor, torch.Tensor]:
    """Play n random games to the end; return their rewards and their lengths in moves."""
    board = BoardBatch.empty(n, "cpu")
    for _ in range(N_CELLS):
        mv = random_moves(board, board.generate_legal_moves(), generator)
        board.play_masks(torch.where(board.done(), 0, mv))  # finished games stand still
    return board.reward(), N_CELLS - board.moves_left


def play_win_taking_games(n: int, generator: torch.Generator) -> tuple[torch.Tensor, torch.Tensor]:
    """Like `play_random_games`, but a player who can complete a four does so (the policy of an untrained network)."""
    board = BoardBatch.empty(n, "cpu")
    for _ in range(N_CELLS):
        legal = board.generate_legal_moves()
        wins = board.winning_positions(board.active_tokens, verticals=True) & legal
        mv = random_moves(board, torch.where(wins != 0, wins, legal), generator)
        board.play_masks(torch.where(board.done(), 0, mv))
    return board.reward(), N_CELLS - board.moves_left


def summary(rewards: torch.Tensor, lengths: torch.Tensor) -> dict[str, float]:
    r = rewards.double()
    return {
        "games": len(r),
        "yellow": (r == 1).double().mean().item(),
        "red": (r == -1).double().mean().item(),
        "draw": (r == 0).double().mean().item(),
        "mean_reward": r.mean().item(),
        "standard_error": (r.std() / len(r) ** 0.5).item(),
        "mean_length": lengths.double().mean().item(),
    }


def throughput(batch_sizes: list[int], generator: torch.Generator, seconds: float = 3.0) -> list[dict[str, float]]:
    """Moves per second of the batched simulation with random moves, finished games being reset (best of three)."""
    rows = []
    for b in batch_sizes:
        board = BoardBatch.empty(b, "cpu")
        best = 0.0
        for _ in range(3):
            steps, t0 = 0, time.perf_counter()
            while (elapsed := time.perf_counter() - t0) < seconds:
                board.play_masks(random_moves(board, board.generate_legal_moves(), generator))
                board.reset(board.done())
                steps += 1
            best = max(best, steps * b / elapsed)
        rows.append({"batch": b, "moves_per_second": best})
    return rows


# ---------------------------------------------------------------------------------------------------------------------
# Enumeration of positions
# ---------------------------------------------------------------------------------------------------------------------
def expand(board: BoardBatch) -> tuple[int, BoardBatch]:
    """Play every legal move on every board; return the number of (state, move) pairs and the distinct afterstates."""
    successors = []
    for mv in board.iter_move_masks(board.generate_legal_moves()):
        after = copy_of(board)
        legal = after.play_masks(mv)
        successors.append(select(after, legal))
    merged = BoardBatch(*(torch.cat([getattr(s, f) for s in successors])
                          for f in ("all_tokens", "active_tokens", "moves_left")))
    # all_tokens + active_tokens identifies a position (search series, part 3)
    key, order = torch.sort(merged.all_tokens + merged.active_tokens)
    first = torch.ones_like(key, dtype=torch.bool)
    first[1:] = key[1:] != key[:-1]
    return len(key), select(merged, order[first])


def count_afterstates(max_ply: int) -> list[dict[str, int]]:
    """Pairs of state and move versus distinct afterstates, for every number of stones up to `max_ply`."""
    board, rows = BoardBatch.empty(1, "cpu"), []
    for ply in range(1, max_ply + 1):
        n_pairs, after = expand(board)
        done = after.done()
        rows.append({"ply": ply, "pairs": n_pairs, "afterstates": len(done), "finished": int(done.sum())})
        board = select(after, ~done)
    return rows


def positions_with(ply: int) -> BoardBatch:
    """All distinct unfinished positions with `ply` stones."""
    board = BoardBatch.empty(1, "cpu")
    for _ in range(ply):
        _, after = expand(board)
        board = select(after, ~after.done())
    return board


# ---------------------------------------------------------------------------------------------------------------------
# The n-tuple network and its greedy policy
# ---------------------------------------------------------------------------------------------------------------------
@torch.no_grad()
def afterstate_values(board: BoardBatch, net: NTupleNetwork) -> dict[int, float]:
    """Value of every afterstate of a single position; finished games count their reward."""
    values = {}
    for c in range(7):
        after = copy_of(board)
        if bool(after.play_columns(torch.tensor([c]))[0]):
            r = float(after.reward()[0])
            values[c] = float(net(after)[0]) if r != r else r
    return values


@torch.no_grad()
def lookups(board: BoardBatch, net: NTupleNetwork) -> dict[str, torch.Tensor]:
    """Table indices and weights which a single position addresses, for the patterns and their mirror images."""
    index = board.table_positions(net.n_tuple_tensor_2M)[0].view(2, net.M)
    player = int(board.moves_left[0]) & 1
    return {"player": player, "index": index, "weight": net.W[player, torch.arange(net.M), index]}


@torch.no_grad()
def self_play(net: NTupleNetwork, n: int, epsilon: float = 0.0) -> tuple[torch.Tensor, torch.Tensor, list[BoardBatch]]:
    """n games of the epsilon-greedy afterstate policy against itself: rewards, lengths, and the boards at every ply."""
    board = BoardBatch.empty(n, "cpu")
    history = [copy_of(board)]
    while not bool((done := board.done()).all()):
        mv, _ = best_afterstate_values(board, net, randomize=torch.rand(n) < epsilon, use_non_losing=False)
        board.play_masks(torch.where(done, 0, mv))
        history.append(copy_of(board))
    return board.reward(), N_CELLS - board.moves_left, history


@torch.no_grad()
def policy_throughput(net: NTupleNetwork, batch: int, steps: int = 60) -> dict[str, float]:
    """Moves per second when every move is chosen by the network (greedy, finished games being reset)."""
    board = BoardBatch.empty(batch, "cpu")
    t0 = time.perf_counter()
    for _ in range(steps):
        mv, _ = best_afterstate_values(board, net, use_non_losing=False)
        board.play_masks(mv)
        board.reset(board.done())
    return {"batch": batch, "moves_per_second": steps * batch / (time.perf_counter() - t0)}


def shared_weights(a: BoardBatch, b: BoardBatch, net: NTupleNetwork) -> torch.Tensor:
    """Share of the 2M weights looked up for b[i] which are also looked up for a[i]."""
    ta, tb = (x.table_positions(net.n_tuple_tensor_2M).view(-1, 2, net.M) for x in (a, b))
    shared = (tb.unsqueeze(2) == ta.unsqueeze(1)).any(dim=2)  # [B, 2, M]; both orientations use the same table
    same_player = ((a.moves_left ^ b.moves_left) & 1) == 0  # the players have separate tables
    return shared.float().mean(dim=(1, 2)) * same_player


def shared_weights_by_distance(history: list[BoardBatch], net: NTupleNetwork, distances: list[int]) -> list[dict]:
    """Mean share of common weights between two unfinished positions of the same game, d moves apart."""
    rows = []
    for d in distances:
        total, count = 0.0, 0
        for ply in range(len(history) - d):
            a, b = history[ply], history[ply + d]
            both = (b.moves_left == N_CELLS - ply - d) & ~b.done()  # the game had not ended before
            if bool(both.any()):
                total += shared_weights(select(a, both), select(b, both), net).sum().item()
                count += int(both.sum())
        rows.append({"distance": d, "shared": total / count, "pairs": count})
    return rows


# ---------------------------------------------------------------------------------------------------------------------
# Comparison with the solver
# ---------------------------------------------------------------------------------------------------------------------
def raw(board: BoardBatch, i: int = 0) -> tuple[int, int, int]:
    return int(board.all_tokens[i]), int(board.active_tokens[i]), int(board.moves_left[i])


def to_columns(all_tokens: int, active_tokens: int, moves_left: int) -> list[list[int]]:
    """The position as seven columns of six cells (0 empty, 1 Yellow, 2 Red), as `bitbully.Board` accepts it."""
    yellow = active_tokens if moves_left % 2 == 0 else all_tokens ^ active_tokens
    return [[(1 if yellow >> b & 1 else 2) if all_tokens >> b & 1 else 0 for b in range(9 * c, 9 * c + 6)]
            for c in range(7)]


def solver_outcomes(solver, state: tuple[int, int, int]) -> dict[int, int]:
    """Game-theoretic outcome of every legal move from Yellow's point of view: +1, 0 or -1."""
    from bitbully import Board

    sign = 1 if state[2] % 2 == 0 else -1  # BitBully scores from the point of view of the player to move
    scores = solver.score_all_moves(Board(to_columns(*state)))
    return {c: sign * ((s > 0) - (s < 0)) for c, s in sorted(scores.items())}


def compare_with_solver(net: NTupleNetwork, solver, ply: int, n: int, seed: int = 0) -> dict[str, float]:
    """How often the greedy afterstate move keeps the game-theoretic value, on n random positions with `ply` stones.

    Positions in which all legal moves have the same outcome are left out, since any move is right there.
    """
    pool = positions_with(ply)
    sample = torch.randperm(len(pool.all_tokens), generator=torch.Generator().manual_seed(seed))[:n]
    decisive, greedy_ok, random_ok = 0, 0, 0.0
    for i in sample.tolist():
        state = raw(pool, i)
        best_of = max if state[2] % 2 == 0 else min  # Yellow maximises, Red minimises
        outcome = solver_outcomes(solver, state)
        if len(set(outcome.values())) == 1:
            continue
        best = best_of(outcome.values())
        values = afterstate_values(BoardBatch(*(torch.tensor([x]) for x in state)), net)
        decisive += 1
        greedy_ok += outcome[best_of(values, key=values.get)] == best
        random_ok += sum(o == best for o in outcome.values()) / len(outcome)
    return {"ply": ply, "positions": len(pool.all_tokens), "sampled": n, "decisive": decisive,
            "greedy": greedy_ok / decisive, "random": random_ok / decisive}
