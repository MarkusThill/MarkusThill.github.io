"""
Checks that connect4_training.py trains the same network as the notebook lab2/1_train_ntuple_net.ipynb of techdays26.

1. The compact network returns the values of the original one, for positions and for all their afterstates.
2. The function `train_one_repeat` is taken from the notebook and executed unchanged on a small batch. Its moves are
   recorded and replayed in `connect4_training.train`, and the weights of both networks are compared at the end.

    tools/connect4_rl/.venv/bin/python tools/connect4_rl/check_connect4_training.py    # about 10 minutes
"""

from __future__ import annotations

import argparse
import copy
import json

import torch
import torch.nn.functional as F

import connect4_environment as ce
import connect4_training as ct
from techdays26.ntuple_network import NTupleNetwork
from techdays26.ntuples import NTUPLE_BITIDX_LIST_200
from techdays26.torch_board import BoardBatch
from techdays26.training import best_afterstate_values

NOTEBOOK = ct.HERE / ".techdays26/lab2/1_train_ntuple_net.ipynb"


def random_positions(n: int, steps: int = 60) -> BoardBatch:
    generator, board = torch.Generator().manual_seed(0), BoardBatch.empty(n, "cpu")
    for _ in range(steps):
        board.reset(board.done())
        board.play_masks(ce.random_moves(board, board.generate_legal_moves(), generator))
    return ce.select(board, ~board.done())


def check_values(checkpoint: str) -> dict:
    full = NTupleNetwork.load(checkpoint).requires_grad_(False)
    net = ct.CompactNTupleNetwork().load_full(full)
    board = random_positions(5_000)
    worst = (net(board) - full(board)).abs().max().item()
    value, over = net.afterstate_values(board)
    for c in range(7):
        after = ce.copy_of(board)
        legal = after.play_columns(torch.full_like(board.moves_left, c))
        r = after.reward()
        assert torch.equal(legal, ~value[:, c].isnan())
        assert torch.equal(over[legal, c], ~r[legal].isnan())
        worst = max(worst, (torch.where(r.isnan(), full(after), r) - value[:, c])[legal].abs().max().item())
    return {"positions": len(board.all_tokens), "largest_difference": worst}


class NoLogger:
    """Takes the place of the notebook's logger, which evaluates the agent and writes files."""

    def __init__(self, *args, **kwargs):
        self.losses = []
        NoLogger.last = self

    def snapshot_weights(self, net, step):
        pass

    def __call__(self, step, net, opt, loss, *args):
        self.losses.append(loss.item())


def check_training(B: int, n_steps: int) -> dict:
    cells = json.loads(NOTEBOOK.read_text())["cells"]
    source = next("".join(c["source"]) for c in cells if "def train_one_repeat" in "".join(c["source"]))
    moves = []

    def recording_policy(board, net, *, randomize, **kwargs):
        mv, value = best_afterstate_values(board, net, randomize=randomize, **kwargs)
        moves.append((randomize.clone(), mv.clone()))
        return mv, value

    s = ct.Settings(n_steps=n_steps, B=B)
    scope = {
        "torch": torch, "F": F, "copy": copy, "NTupleNetwork": NTupleNetwork, "BoardBatch": BoardBatch,
        "NTUPLE_BITIDX_LIST_200": NTUPLE_BITIDX_LIST_200, "best_afterstate_values": recording_policy,
        "TrainingLogger": NoLogger, "device": "cpu", "pre_trained_model": None, "use_torch_compile": False,
        "use_target_net": True, "use_online_net_for_action": True, "use_non_losing": False, "batch_afterstates": None,
        "use_gradient_clipping": True, "gradient_clip_max_norm": s.max_norm, "n_steps": n_steps, "B": B,
        "epsilon": s.epsilon, "lam": s.lam, "n_truncate": s.n_truncate, "tau": s.tau, "lr_initial": s.lr_initial,
        "lr_final": s.lr_final, "gamma": s.lr_decay, "n_evaluate": 10**9, "n_repeats": 1, "n_eval_workers": 1,
        "save_weights": False, "save_snapshot_steps": [], "save_detailed_arena_results": False,
    }
    torch.manual_seed(0)
    exec(source, scope)  # noqa: S102 - the training loop of the notebook, unchanged
    original = scope["train_one_repeat"](None, 0)

    recorded = iter(moves)

    def replay(board, net, randomize):
        r, mv = next(recorded)
        randomize.copy_(r)
        return mv

    losses = []
    net = ct.train(s, ct.CompactNTupleNetwork(), lambda step, x: losses.append(x["loss"].item()), policy=replay)
    mine, theirs = net.to_full().W.detach(), original.W.detach()
    return {
        "B": B, "n_steps": n_steps, "nonzero_weights": int((theirs != 0).sum()),
        "nonzero_weights_outside_the_compact_tables": int(((theirs != 0) & (mine == 0)).sum()),
        "largest_weight": theirs.abs().max().item(), "largest_difference": (mine - theirs).abs().max().item(),
        "relative_difference": ((mine - theirs).norm() / theirs.norm()).item(),
        "largest_difference_of_the_loss": max(abs(a - b) for a, b in zip(losses, NoLogger.last.losses, strict=True)),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--checkpoint", default=str(ct.HERE / "checkpoints/L_repeat_1_step_25000.pt"))
    parser.add_argument("--boards", type=int, default=250)
    parser.add_argument("--steps", type=int, default=400)
    args = parser.parse_args()
    result = {"values": check_values(args.checkpoint), "training": check_training(args.boards, args.steps)}
    print(json.dumps(result, indent=2))
    (ct.HERE / "data/post08/check.json").write_text(json.dumps(result, indent=2) + "\n")
