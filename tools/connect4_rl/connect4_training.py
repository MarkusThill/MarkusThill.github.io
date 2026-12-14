"""
TD(lambda) self-play training of the n-tuple network on a CPU, for the numbers and widget checks of part 8.

`train` is the training loop of the notebook lab2/1_train_ntuple_net.ipynb (techdays26), step by step, with the same
ring buffer, targets, optimizer and target network. The only difference lies in the network. `CompactNTupleNetwork`
computes the same function as `NTupleNetwork`, but it stores only the realisable table entries and evaluates them with
ntuple_kernel.c, which makes it fast enough for a CPU. `check_connect4_training.py` verifies the equivalence.

Needs a C compiler with OpenMP (gcc); the kernel is compiled on first use.
"""

from __future__ import annotations

import ctypes
import subprocess
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import torch
import torch.nn.functional as F

from realisable_states import Ranking
from techdays26.ntuple_network import NTupleNetwork
from techdays26.ntuples import NTUPLE_BITIDX_LIST_200
from techdays26.torch_board import BoardBatch

HERE = Path(__file__).resolve().parent
K = 4**8  # entries of a full table


# ---------------------------------------------------------------------------------------------------------------------
# The network
# ---------------------------------------------------------------------------------------------------------------------
def load_kernel() -> ctypes.CDLL:
    source, library = HERE / "ntuple_kernel.c", HERE / "__pycache__" / "ntuple_kernel.so"
    if not library.exists() or library.stat().st_mtime < source.stat().st_mtime:
        library.parent.mkdir(exist_ok=True)
        subprocess.run(["gcc", "-O3", "-march=native", "-ffast-math", "-fno-finite-math-only", "-fopenmp", "-shared",
                        "-fPIC", str(source), "-o", str(library), "-lm"], check=True)
    return ctypes.CDLL(str(library))


KERNEL = load_kernel()


def ptr(t: torch.Tensor) -> ctypes.c_void_p:
    assert t.is_contiguous() and t.device.type == "cpu"
    return ctypes.c_void_p(t.data_ptr())


def column_tables(n_tuple_list: list[list[int]]) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Summands of the compact table index per column, state of the column and pattern.

    Returns the summands [7 * 127, 2M], the offset of each pattern's table [2M], and the position of every compact
    entry in the full table [R]. The second half of the 2M patterns are the mirror images, which share the tables.
    """
    m_patterns = len(n_tuple_list)
    summand = torch.zeros(7, 127, 2 * m_patterns, dtype=torch.int32)
    offset, full_index, total = [], [], 0
    for m, bits in enumerate(n_tuple_list):
        ranking = Ranking(bits)
        offset.append(total)
        total += ranking.count
        full_index += [m * K + i for i in ranking.indices()]
        for k, column in enumerate(ranking.columns):
            for height in range(7):
                for yellow in range(1 << height):
                    partial = 0
                    for p in column.positions:
                        row = bits[p] % 9
                        digit = 3 if row == height else 0 if row > height else 1 if yellow >> row & 1 else 2
                        partial += digit * 4**p
                    value = ranking._digit[k][partial] * ranking.strides[k]
                    state = (1 << height) - 1 + yellow
                    summand[column.column, state, m] = value
                    summand[6 - column.column, state, m_patterns + m] = value
    return (summand.view(7 * 127, -1).contiguous(), torch.tensor(offset * 2, dtype=torch.int32),
            torch.tensor(full_index))


class _Values(torch.autograd.Function):
    """V(board) = tanh(sum of the addressed weights), with the gradient with respect to the weights."""

    @staticmethod
    def forward(ctx, W, net, board):
        ctx.net, ctx.board, ctx.v = net, board, net.evaluate(board, W)
        return ctx.v

    @staticmethod
    def backward(ctx, grad_v):
        net, board = ctx.net, ctx.board
        grad = torch.zeros(2 * net.R)
        g = (grad_v * (1 - ctx.v**2)).contiguous()  # derivative of tanh
        KERNEL.c4_accumulate_gradient(ctypes.c_int64(len(g)), *net.board_args(board), ptr(g), *net.table_args, ptr(grad))
        return grad, None, None


class CompactNTupleNetwork(torch.nn.Module):
    """The n-tuple network of techdays26, restricted to the table entries which can occur on a board."""

    def __init__(self, n_tuple_list: list[list[int]] = NTUPLE_BITIDX_LIST_200):
        super().__init__()
        self.n_tuple_list = n_tuple_list
        self.summand, self.offset, self.full_index = column_tables(n_tuple_list)
        self.R = len(self.full_index)
        self.W = torch.nn.Parameter(torch.zeros(2 * self.R))

    def copy(self) -> CompactNTupleNetwork:
        other = object.__new__(CompactNTupleNetwork)
        torch.nn.Module.__init__(other)
        other.n_tuple_list, other.summand, other.offset = self.n_tuple_list, self.summand, self.offset
        other.full_index, other.R = self.full_index, self.R
        other.W = torch.nn.Parameter(self.W.detach().clone(), requires_grad=False)
        return other

    @property
    def table_args(self):
        return (ptr(self.summand), ptr(self.offset), ctypes.c_int(self.summand.shape[1]), ctypes.c_int64(self.R))

    @staticmethod
    def board_args(board: BoardBatch):
        return ptr(board.all_tokens), ptr(board.active_tokens), ptr(board.moves_left)

    def evaluate(self, board: BoardBatch, W: torch.Tensor) -> torch.Tensor:
        out = torch.empty(len(board.all_tokens))
        KERNEL.c4_values(ctypes.c_int64(len(out)), *self.board_args(board), ptr(W), *self.table_args, ptr(out))
        return out

    def forward(self, board: BoardBatch) -> torch.Tensor:
        return _Values.apply(self.W, self, board)

    @torch.no_grad()
    def afterstate_values(self, board: BoardBatch) -> tuple[torch.Tensor, torch.Tensor]:
        """[B, 7] values of the afterstates (NaN: column is full), and whether the move ends the game."""
        n = len(board.all_tokens)
        out, over = torch.empty(n, 7), torch.empty(n, 7, dtype=torch.uint8)
        KERNEL.c4_afterstate_values(ctypes.c_int64(n), *self.board_args(board), ptr(self.W), *self.table_args, ptr(out),
                                    ptr(over))
        return out, over.bool()

    @torch.no_grad()
    def load_full(self, net: NTupleNetwork) -> CompactNTupleNetwork:
        self.W.copy_(net.W.view(2, -1)[:, self.full_index].reshape(-1))
        return self

    @torch.no_grad()
    def to_full(self) -> NTupleNetwork:
        net = NTupleNetwork(self.n_tuple_list)
        net.W.view(2, -1)[:, self.full_index] = self.W.view(2, -1)
        return net


# ---------------------------------------------------------------------------------------------------------------------
# The policy
# ---------------------------------------------------------------------------------------------------------------------
def landing_cells(board: BoardBatch) -> torch.Tensor:
    """[B, 7] move masks, zero for full columns."""
    return board.legal_moves_mask().unsqueeze(1) & BoardBatch._col_masks(torch.device("cpu"))


def epsilon_greedy_moves(board: BoardBatch, net: CompactNTupleNetwork, randomize: torch.Tensor) -> torch.Tensor:
    """The moves of `techdays26.training.best_afterstate_values` (all legal moves, batched variant)."""
    value, over = net.afterstate_values(board)
    legal = ~value.isnan()
    value = torch.where(over, value, value + 1e-4 * torch.randn_like(value))  # random choice among equal values
    sign = 1.0 - 2.0 * (board.moves_left & 1)  # Yellow maximises, Red minimises
    greedy = torch.where(legal, value * sign.unsqueeze(1), -torch.inf).argmax(dim=1)
    random = torch.where(legal, torch.rand_like(value), -1.0).argmax(dim=1)
    column = torch.where(randomize, random, greedy)
    return landing_cells(board).gather(1, column.unsqueeze(1)).squeeze(1)


# ---------------------------------------------------------------------------------------------------------------------
# The training loop
# ---------------------------------------------------------------------------------------------------------------------
@dataclass
class Settings:
    """Settings of the recipe of part 9, under the names of the notebook, and the variants of part 8."""

    n_steps: int = 25_000
    B: int = 50_000
    epsilon: float = 0.1
    lam: float = 0.7
    n_truncate: int = 5
    tau: float = 0.15  # 1.0: no target network
    lr_initial: float = 3e-4
    lr_final: float = 1e-6
    lr_decay: float = 0.99999  # `gamma` in the notebook
    max_norm: float | None = 0.1
    exploration: str = "skip"  # "skip" (notebook), "learn": also update after random moves, "cut": cut the targets there
    optimizer: str = "adam"  # or "sgd", with lr_initial as its step size
    seed: int = 0


def train(
    s: Settings,
    net: CompactNTupleNetwork,
    callback: Callable[[int, dict], None] | None = None,
    policy: Callable[[BoardBatch, CompactNTupleNetwork, torch.Tensor], torch.Tensor] = epsilon_greedy_moves,
) -> CompactNTupleNetwork:
    torch.manual_seed(s.seed)
    target_net = net.copy()
    board = BoardBatch.empty(s.B, "cpu")
    opt = (torch.optim.Adam(net.parameters(), lr=s.lr_initial, fused=True) if s.optimizer == "adam"
           else torch.optim.SGD(net.parameters(), lr=s.lr_initial))
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        opt, lr_lambda=lambda step: s.lr_final / s.lr_initial + (1 - s.lr_final / s.lr_initial) * s.lr_decay**step)

    size, n = s.n_truncate + 1, s.n_truncate
    buf_all, buf_active, buf_moves = (torch.zeros(size, s.B, dtype=torch.int64) for _ in range(3))
    buf_V, buf_reward = torch.zeros(size, s.B), torch.zeros(size, s.B)
    buf_done, buf_random = (torch.zeros(size, s.B, dtype=torch.bool) for _ in range(2))

    for step in range(s.n_steps + 1):
        idx = step % size

        # 1. store the current position and its value
        buf_all[idx], buf_active[idx], buf_moves[idx] = board.all_tokens, board.active_tokens, board.moves_left
        buf_V[idx] = target_net(board)

        # 2. choose a move on every board
        randomize = torch.rand(s.B) < s.epsilon
        mv = policy(board, net, randomize)
        buf_random[idx] = randomize

        # 3. play it
        board.play_masks(mv)
        done = board.done()
        reward = torch.where(done, board.reward(), 0.0)
        buf_done[idx], buf_reward[idx] = done, reward

        if step >= n:
            # 4. targets for the positions of n steps ago
            oldest = (step - n) % size
            G = torch.where(done, reward, target_net(board))
            for k in range(n - 1, -1, -1):
                bk, bk1 = (oldest + k) % size, (oldest + k + 1) % size
                if s.exploration == "cut":  # the rest of the game says nothing about a position left by a random move
                    G = torch.where(buf_random[bk1] & ~buf_done[bk1], buf_V[bk1], G)
                G = torch.where(buf_done[bk], buf_reward[bk], (1 - s.lam) * buf_V[bk1] + s.lam * G)

            # 5. gradient step
            V = net(BoardBatch(buf_all[oldest], buf_active[oldest], buf_moves[oldest]))
            mask = buf_done[oldest] | ~buf_random[oldest]
            if s.exploration == "learn":
                mask = torch.ones_like(mask)
            loss = F.mse_loss(V[mask], G[mask])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            norm = torch.nn.utils.clip_grad_norm_(net.parameters(), s.max_norm if s.max_norm else float("inf"))
            opt.step()
            scheduler.step()

            # 6. move the target network
            target_net.W.lerp_(net.W.data, s.tau)
            if callback:
                callback(step, {"net": net, "target_net": target_net, "loss": loss, "grad_norm": norm, "V": V, "G": G,
                                "mask": mask, "done": done, "randomize": randomize, "board": board, "opt": opt,
                                "window": [(oldest + k) % size for k in range(size)], "buf_done": buf_done,
                                "buf_random": buf_random})

        # 7. restart the finished games
        board.reset(done)
    return net


def describe(s: Settings) -> dict:
    return asdict(s)


# ---------------------------------------------------------------------------------------------------------------------
# The target on its own
# ---------------------------------------------------------------------------------------------------------------------
def horizon_weights(lam: float, n: int, end: int | None = None) -> list[float]:
    """Weights of the values 1, 2, ... moves ahead in the truncated lambda-return; `end`: the game ends there."""
    last = min(n + 1, end) if end else n + 1
    return [(1 - lam) * lam ** (j - 1) for j in range(1, last)] + [lam ** (last - 1)]


def replay_one_game(length: int, reward: float, lam: float, n: int, alpha: float, replays: int) -> list[list[float]]:
    """A table with one value per position, starting at zero, which learns from the same game again and again.

    V[k][t] is the value of the position after t moves when the game has been replayed k times.
    """
    V = [[0.0] * length]
    for _ in range(replays):
        old, new = V[-1], []
        for t in range(length):
            ahead = [old[t + j] if t + j < length else reward for j in range(1, min(n + 1, length - t) + 1)]
            G = sum(w * v for w, v in zip(horizon_weights(lam, n, length - t), ahead, strict=True))
            new.append(old[t] + alpha * (G - old[t]))
        V.append(new)
    return V


def squared_errors(net: CompactNTupleNetwork, epsilon: float, B: int = 2_000, steps: int = 400, warmup: int = 60) -> dict:
    """Mean squared TD error of a fixed network in self-play, with and without random moves inside the window."""
    s = Settings(n_steps=steps, B=B, epsilon=epsilon, optimizer="sgd", lr_initial=1e-30, lr_final=1e-30, tau=1.0)
    total = {"all": [0.0, 0], "random": [0.0, 0], "greedy": [0.0, 0]}

    def callback(step: int, x: dict) -> None:
        if step < warmup:  # all games start at the same time, and the batch needs a while to mix
            return
        running, disturbed = torch.ones(B, dtype=torch.bool), torch.zeros(B, dtype=torch.bool)
        for k, i in enumerate(x["window"]):
            if k > 0:
                disturbed |= running & x["buf_random"][i]
            running &= ~x["buf_done"][i]
        error = ((x["V"].detach() - x["G"]) ** 2).double()
        for key, select in (("all", x["mask"]), ("random", x["mask"] & disturbed), ("greedy", x["mask"] & ~disturbed)):
            total[key][0] += error[select].sum().item()
            total[key][1] += int(select.sum())

    train(s, net, callback)
    return {"epsilon": epsilon, "transitions": total["all"][1], "share_random": total["random"][1] / total["all"][1],
            **{k: e / n if n else None for k, (e, n) in total.items()}}


def timed(f: Callable, repeats: int = 5) -> float:
    best = float("inf")
    for _ in range(repeats):
        t0 = time.perf_counter()
        f()
        best = min(best, time.perf_counter() - t0)
    return best
