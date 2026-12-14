# Self-play games of the target widget

Data of the interactive target widget of the post
[Self-Play That Learns: The TD(λ) Connect-4 Training Loop](https://markusthill.github.io/blog/2026/self-play-td-lambda-training-loop/),
which the post on eligibility traces uses as well. The script `export_td_widget_data.py` in `tools/connect4_rl/` of this
blog's repository created it, and `check_td_widgets.mjs` compares the targets of the widget with those of the training
loop.

## `selfplay-games.json`

The first game is the example of the post (moves `daefddedcbeecbf`). The other seven are games of the released agent of
part 9 against itself with ε = 0.1 (three won by Yellow, three by Red, one draw; between 29 and 42 moves, each with four
random moves). The values come from the same agent.

| Field    | Meaning                                                                                                                     |
| -------- | --------------------------------------------------------------------------------------------------------------------------- |
| `moves`  | The columns played, `a` to `g`                                                                                              |
| `random` | One character per move: `1` if the move was random; in the first game, a move which differs from the greedy one             |
| `values` | Value of the position after k moves from Yellow's point of view, k = 0 to the number of moves − 1, rounded to four decimals |
| `result` | Outcome of the game: +1 Yellow wins, −1 Red wins, 0 draw                                                                    |
