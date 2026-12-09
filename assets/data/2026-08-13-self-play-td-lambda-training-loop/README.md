# Training results: the TD(λ) Connect-4 training loop on a laptop

Results of the laptop experiments of the post
[Self-Play That Learns: The TD(λ) Connect-4 Training Loop](https://markusthill.github.io/blog/2026/self-play-td-lambda-training-loop/).
The scripts `connect4_training.py` and `connect4_training_experiments.py` in `tools/connect4_rl/` of this blog's repository
created them. Each run trains the n-tuple network of [techdays26](https://github.com/MarkusThill/techdays26) from zero
with 2,000 boards and 5,000 steps.

| File               | Content                                                                                    |
| ------------------ | ------------------------------------------------------------------------------------------ |
| `settings.json`    | PyTorch version and all settings of the six variants                                       |
| `curves.csv`       | Training metrics and share of correct moves, one row per run and every 100 training steps  |
| `winner-known.csv` | How often the value of a position names the later winner, for nine steps of each run       |
| `games.csv`        | Results of the final agents as the first player against perfect play, one row per run      |
| `selfplay-games.json` | Eight self-play games with the values of all positions, loaded by the interactive target widget of the post |

All files share the columns `variant` and `seed`:

| Variant             | Differs from the recipe in                                                                                              |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| `recipe`            | nothing; apart from the numbers of boards and steps, the settings are those of part 9 of the series                     |
| `td0`               | `lam = 0`: the targets look one move ahead                                                                              |
| `no_target_net`     | `tau = 1`: the values in the targets come from the trained network                                                      |
| `learn_from_random` | `exploration = "learn"`: positions in which a random move was made are updated as well                                  |
| `cut_at_random`     | `exploration = "cut"`: the targets end at the next position in which a random move was made                             |
| `no_exploration`    | `epsilon = 0`: no random moves                                                                                          |

In `settings.json`, `lr_decay` is the variable `gamma` of the training notebook, and `exploration = "skip"` is its
treatment of random moves.

## `curves.csv`

| Column                   | Meaning                                                                                                        |
| ------------------------ | -------------------------------------------------------------------------------------------------------------- |
| `step`                   | Training step                                                                                                  |
| `loss`                   | Mean squared TD error, averaged over the steps since the previous row                                          |
| `clipped`                | Fraction of these steps in which the norm of the gradient exceeded 0.1 and was clipped                         |
| `mean_abs_V`             | Mean magnitude of the values of the 2,000 oldest positions in the buffer, at this step                         |
| `done`                   | Fraction of the boards whose game ended in this step                                                           |
| `correct_8`, `correct_9` | Fraction of the test positions with 8 stones (Yellow to move) and 9 stones (Red to move) in which the greedy move preserves the best possible result |
| `elapsed_s`              | Seconds since the start of the training, including the tests                                                   |

There are 6,292 test positions with 8 stones and 6,009 with 9 stones, labelled by the solver
[BitBully](https://github.com/MarkusThill/BitBully). They are stored in `tools/connect4_rl/data/post08/test_positions.npz`.

## `winner-known.csv`

| Column             | Meaning                                                                                               |
| ------------------ | ----------------------------------------------------------------------------------------------------- |
| `step`             | Training step                                                                                         |
| `moves_before_end` | Distance of the tested positions from the end of their game                                           |
| `winner_known`     | Fraction of the games in which the sign of the value names the winner, averaged over the games won by Yellow and those won by Red; a value of zero counts as one half |

The test games are 4,000 games of the released agent of part 9 against itself, which begin with eight random moves.
With an odd distance, the later winner is to move, and with an even one, the later loser. The figure in the post averages
over two consecutive distances.

## `games.csv`

| Column                                              | Meaning                                                                       |
| --------------------------------------------------- | ----------------------------------------------------------------------------- |
| `first_move`                                        | First move of the agent on the empty board (column `a` to `g`)                |
| `wins`, `draws`, `losses`                           | Results of 200 games                                                          |
| `wins_after_d`, `draws_after_d`, `losses_after_d`   | The same for 200 games in which the first move is given as `d`, the winning one |

## `selfplay-games.json`

The first game is the example of the post (moves `daefddedcbeecbf`). The other seven are games of the released agent of
part 9 against itself with ε = 0.1 (three won by Yellow, three by Red, one draw; between 29 and 42 moves, each with four
random moves). The values come from the same agent.

| Field    | Meaning                                                                                                   |
| -------- | --------------------------------------------------------------------------------------------------------- |
| `moves`  | The columns played, `a` to `g`                                                                            |
| `random` | One character per move: `1` if the move was random; in the first game, a move which differs from the greedy one |
| `values` | Value of the position after k moves from Yellow's point of view, k = 0 to the number of moves − 1, rounded to four decimals |
| `result` | Outcome of the game: +1 Yellow wins, −1 Red wins, 0 draw                                                  |
