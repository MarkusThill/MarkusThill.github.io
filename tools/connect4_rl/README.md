# Figure & data harness — Connect-4 reinforcement-learning series

The experiments, figures and videos of the reinforcement-learning series come from scripts in
this directory, in the same way as `tools/connect4/` serves the tree-search series. Code quoted
in a post is taken verbatim from a module here, so every snippet can be run as shown.

## Setup

The Frozen Lake environment lives in [techdays26](https://github.com/MarkusThill/techdays26),
which requires Python ≥ 3.11 (the `tools/.venv` of the search series uses 3.10). At the pinned
commit, `src/techdays26/frozen_lake/` has no `__init__.py`, so a regular `pip install` from GitHub
leaves the environment out; the harness therefore installs a pinned clone in editable mode.

```bash
python3.12 -m venv tools/connect4_rl/.venv
tools/connect4_rl/.venv/bin/pip install numpy==2.4.2 matplotlib==3.10.8 gymnasium==1.2.3 \
    pygame==2.6.1 imageio==2.37.0 imageio-ffmpeg==0.6.0
git clone https://github.com/MarkusThill/techdays26.git tools/connect4_rl/.techdays26
git -C tools/connect4_rl/.techdays26 checkout c18a0b5f3f2a3fdc48fec5c8872c698ac647dc49
tools/connect4_rl/.venv/bin/pip install --no-deps -e tools/connect4_rl/.techdays26
```

The Connect-4 experiments of parts 7 and 8 additionally need PyTorch and the BitBully solver; the CPU build is
sufficient. Part 8 also needs `gcc` with OpenMP, since `connect4_training.py` compiles `ntuple_kernel.c` on first use:

```bash
tools/connect4_rl/.venv/bin/pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
tools/connect4_rl/.venv/bin/pip install bitbully==0.0.79
```

`.venv/` and `.techdays26/` are not committed.

## Conventions

- Run scripts from the repository root. `SDL_VIDEODRIVER=dummy` lets pygame render without a
  display.
- Figures are written to `assets/img/<post-slug>/`, videos to `assets/video/<post-slug>-*.mp4`.
- Experiment results are cached as JSON/NPZ in `data/`, so plots can be restyled without
  re-running the experiments. Delete a file to recompute it.
- `--quick` runs a cheap smoke version and writes nothing to `assets/`; with `--img-dir DIR` its
  figures go to `DIR` for a look.
- All randomness is seeded; the seeds are documented next to each experiment in the script.
- The learners only use sampled transitions. The transition table `env.P` is used exclusively for
  reference values (exact policy evaluation, value iteration, outcome probabilities).

## Scripts

| Script | Feeds | Produces |
| --- | --- | --- |
| `frozen_lake_rl.py` | part 3 | module: environment factory, the two fixed policies, first-visit Monte Carlo, TD(0), Q-learning, greedy evaluation, and the model-based reference computations |
| `make_frozen_lake_figures.py` | part 3 | all figures and both videos of the Frozen Lake post; caches `data/prediction_*.json`, `data/q_learning.json` and `data/q_learning_tables.npz`. Board figures come from `FrozenLakeEnv`'s own renderer (sprites plus `set_v`/`set_q` overlays, as in the Lab 1 notebook), re-rendered at 2× resolution by `render_board()` |
| `make_td_lambda_figures.py` | part 5 | the figures of the post: `three-ways.png`, an English redraw of the workshop slide "Three ways to the goal" (Monte Carlo, TD(λ), TD), and with `--thesis-dir <Thesis.d>` `trace-variants.png`, the schematic of the trace variants from the Master's thesis (`traces4.pdf`), converted with Ghostscript (`gs` on `PATH`). `--img-dir <dir>` writes the figures elsewhere for a look. The three widgets of the post are those of part 8 (`assets/js/connect4-td.js`, checked by `check_td_widgets.mjs`; the game widget reads part 8's `selfplay-games.json`) |
| `connect4_environment.py` | part 7 | module: random games on a batch of boards, throughput, counting of state-action pairs and afterstates, table lookups of the n-tuple network, shared weights between positions of a game, comparison of the greedy move with BitBully |
| `make_connect4_environment_figures.py` | part 7 | all figures, the thumbnail and the video of the post; caches every number of the post in `data/post07/numbers.json` (about 6 minutes on an Intel Core i7-3520M). Boards are drawn with `techdays26.gui_common.draw_board`. Needs the released agent, `checkpoints/L_repeat_1_step_25000.pt` (or `--checkpoint`) |
| `ntuple_kernel.c` | part 8 | values, afterstate values and gradients of the n-tuple network on a CPU; stores only the realisable weights and adds up every table index from one precomputed number per column |
| `connect4_training.py` | part 8 | module: `CompactNTupleNetwork` (the network on top of the kernel, convertible from and to `NTupleNetwork`), `train` (the loop of `lab2/1_train_ntuple_net.ipynb` with the variants of the post), the weights of the λ-return, the replayed game of the credit-assignment figure, squared errors with and without random moves |
| `check_connect4_training.py` | part 8 | runs the training cell of the notebook unchanged on a small batch, replays its moves in `train` and compares the weights (→ `data/post08/check.json`, about 10 minutes) |
| `connect4_training_experiments.py` | part 8 | the training runs of the post: `positions` labels the test positions with BitBully, `run <variant> <seeds>` trains (→ `data/post08/runs/`), `play` lets the final agents play against perfect play (→ `data/post08/games.json`), `export` writes the published results to `assets/data/` |
| `make_connect4_training_figures.py` | part 8 | all figures and the thumbnail of the post; numbers in `data/post08/numbers.json`. Needs the released agent and the training runs |
| `export_td_widget_data.py` | part 8 | the eight self-play games of the target widget (→ `assets/data/2026-08-13-self-play-td-lambda-training-loop/selfplay-games.json`) and reference values for its check: weights of the λ-return, the replayed game of the credit-assignment widget, and the targets which `train` computes for the stored games (→ `data/post08/widget_reference.json`). Needs the released agent |
| `check_td_widgets.mjs` | part 8 | loads the shipped `assets/js/connect4-td.js` and compares its weights, replays and targets with the reference (largest difference 2.2e-16 for weights and replays, 5.0e-5 for targets, since the stored values are rounded to four decimals) |
| `check_quotes.py` | all | `check_quotes.py <post> <sources>`: are the Python listings of a post taken verbatim from the sources (modules or notebooks)? |
| `connect4_results.py` | part 9 | module: loads a training run (the notebook's folder with `0_params.json` and per-repeat `0_metrics.json` / `0_arena_metrics.json`, or its extract in `assets/data/`), orients arena results to the learned agent, timing without evaluation pauses (`evaluation_pauses`, `training_time`, `check_timing`), bootstrap CI, estimated game count — the code quoted in the post |
| `make_connect4_results_figures.py` | part 9 | learning curve over training minutes, final win/draw/loss per opponent and side, win rate vs. opponent ε, training/evaluation time split; `--run <folder or extract> --out <dir> [--numbers <json>]`; the published figures come from `assets/data/2026-08-27-near-perfect-connect4-in-five-minutes/` (identical to the raw run folder). Test renders of the older L run go to a scratch directory, never to `assets/` |
| `make_connect4_comparison_figures.py` | part 9 | comparison of the recipe with the variants (τ = 0.05; decaying ε with λ = 0.75, n = 8): learning curves with CI bands and late-phase win rates (last five evaluations pooled), early head start with a bootstrap CI of the difference; `--run label=folder` (repeatable), `--out`, `--numbers` (→ `data/post09/comparison_numbers.json`) |
| `export_run_results.py` | part 9 | lossless extract of a training run for `assets/data/` (`params.json`, `ntuples.json`, `metrics.csv.gz`, `arena.csv.gz`, 450 KB instead of 5.4 MB; drops only the text logs and derivable columns) and a check that it loads to the same data |
| `realisable_states.py` | part 9, side post S1 | counting (thesis recursion), enumeration and mixed-radix ranking of the realisable states of an n-tuple; `Ranking.rank`/`unrank` are verified to be inverse for all 200 tuples |
| `export_ntuple_weights.py` | part 9 | writes the realisable weights of a checkpoint in rank order (`C4NT` format, gzip), int8/float16/float32; refuses checkpoints with non-zero weights outside the realisable set |
| `ntuple_reference.py` | part 9 | reference positions with scores, values and moves of `TDConnect4AgentTorch` (self-play games with random moves) |
| `check_ntuple_widget.mjs` | part 9 | loads the shipped `assets/js/connect4-core.js` + `connect4-ntuple.js` and an exported weights file and compares values, scores and moves with the reference (released agent, run 1, float32: 0 of 7,447 scores and moves differ) |
| `select_strongest.py` | part 9 | selection tournament of the ten final checkpoints (self-contained, for Colab) and fresh-games evaluation of the winner; its output (run 1 selected) is `assets/data/2026-08-27-near-perfect-connect4-in-five-minutes/selection.json` |
| `make_frozen_lake_figures_matplotlib.py` | part 3 (not used) | flat matplotlib versions of the five board figures, kept as alternatives in `figures_matplotlib/`; needs the cached data above |

```bash
SDL_VIDEODRIVER=dummy tools/connect4_rl/.venv/bin/python tools/connect4_rl/make_frozen_lake_figures.py
```

Part 5 (the thesis figures need the unpacked LaTeX sources of the Master's thesis):

```bash
tools/connect4_rl/.venv/bin/python tools/connect4_rl/make_td_lambda_figures.py --thesis-dir <path to Thesis.d>
```

Part 7:

```bash
tools/connect4_rl/.venv/bin/python tools/connect4_rl/make_connect4_environment_figures.py
```

Part 8 (about 6 hours for the 50 runs on an Intel Core i7-3520M; existing runs are skipped):

```bash
export OMP_NUM_THREADS=2 GOMP_SPINCOUNT=0
py="tools/connect4_rl/.venv/bin/python tools/connect4_rl"
$py/check_connect4_training.py
$py/connect4_training_experiments.py positions
for v in recipe td0 no_target_net no_exploration learn_from_random cut_at_random; do
    $py/connect4_training_experiments.py run $v 0 1 2 3 4
done
for v in recipe no_target_net learn_from_random cut_at_random; do
    $py/connect4_training_experiments.py run $v 5 6 7 8 9
done
$py/connect4_training_experiments.py play
$py/connect4_training_experiments.py export
$py/make_connect4_training_figures.py
$py/export_td_widget_data.py
node tools/connect4_rl/check_td_widgets.mjs
```

The widget check of part 9:

```bash
# Python environment with PyTorch and techdays26; the shipped agent is repeat 1 of the L run (selection tournament)
python tools/connect4_rl/export_ntuple_weights.py <checkpoint.pt> assets/data/connect4-ntuple-agent.bin.gz --dtype float32
python tools/connect4_rl/ntuple_reference.py <checkpoint.pt> /tmp/ref.json
node tools/connect4_rl/check_ntuple_widget.mjs assets/data/connect4-ntuple-agent.bin.gz /tmp/ref.json
```

Checkpoints (≈105 MB each) live in `checkpoints/`, which is not committed.

A full run of the Frozen Lake script from an empty `data/` takes roughly 45 minutes on an Intel Core i7-3520M (most of it
in the 2 × 5 prediction runs of 20,000 episodes and in the evaluation episodes of the five
Q-learning runs); with the caches in place, only the figures and videos are regenerated.

This directory is excluded from the Jekyll build via `exclude: tools/` in `_config.yml`.
