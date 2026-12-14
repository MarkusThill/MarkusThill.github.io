---
layout: post
title: "Self-Play That Learns&#58; The TD(λ) Connect-4 Training Loop"
modified: 2026-12-10T09:00:51+01:00
categories: [ML, programming]
description: "How an n-tuple network learns Connect-4 from its own games: the truncated λ-return, the treatment of random moves, one gradient step worked out by hand, the target network and the complete training loop, with a look at the logs of the real training runs."
tags: [reinforcement learning, temporal difference learning, self-play, n-tuple networks, Connect-4, AI, python]
thumbnail: assets/img/2026-08-13-self-play-td-lambda-training-loop/thumbnail.png
giscus_comments: true
toc:
  beginning: true
share: true
date: 2026-08-13T09:00:51+01:00
pretty_table: false
related_posts: true
tabs: true
series: connect4-rl
series_part: 8
---

{% include series_connect4_rl.liquid %}

The notebook for this post is
[`lab2/1_train_ntuple_net.ipynb`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/lab2/1_train_ntuple_net.ipynb)
in my repository [techdays26](https://github.com/MarkusThill/techdays26). It contains the complete training loop and
trains an agent from scratch in Google Colab with a GPU runtime. The widgets of this post recreate parts of
[`lab2/0_problem_illustration.ipynb`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/lab2/0_problem_illustration.ipynb)
from the same repository in the browser.

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/lab2/1_train_ntuple_net.ipynb)

At the end of {% include series_link.liquid series="connect4-rl" part=7 text="part 7" %}, we had an agent which can
play Connect-4 but knows nothing about it. It looks at all positions it can reach with its next move, asks an n-tuple
network for their values, and takes the best one. As long as the 26 million weights of the network are zero, the only
thing it recognizes is a move which wins on the spot. This post adds the part which changes the weights. The agent plays
against itself on 50,000 boards at the same time, and after each move it compares what it had expected with what
happened afterwards.

The complete training loop has about sixty lines of code, and each of them has a reason. I go through it in the order
in which the information flows: how the result of a game finds its way back to the opening, what happens if one of the
moves was a random one, how far a single gradient step moves the value of a position, and why there are two copies of
the network. After that, we look at the logs of the ten training runs from
{% include series_link.liquid series="connect4-rl" part=9 text="part 9" %}, which contain a surprise about the loss.

<!--more-->

## Notation

The notation is that of part 7. Yellow makes the first move, and all values are given from Yellow's point of view,
regardless of whose turn it is. A step is a single move by one of the players.

| Symbol                        | Type        | Description                                                                                                     |
| ----------------------------- | ----------- | --------------------------------------------------------------------------------------------------------------- |
| $$S_t$$                       | state       | Position on one of the boards at step $$t$$; with the next move, it becomes $$S_{t+1}$$                          |
| $$T$$                         | integer     | Step at which the game on this board is over                                                                    |
| $$r(S_T)$$                    | scalar      | Result of the game: $$+1$$ if Yellow has won, $$-1$$ if Red has won, $$0$$ for a draw                            |
| $$\theta,\ \theta^-$$         | vectors     | Weights of the trained network and of the target network                                                        |
| $$V_\theta(s)$$               | function    | Value of position $$s$$ according to the network with the weights $$\theta$$, between $$-1$$ and $$+1$$          |
| $$v_{t+j}$$                   | scalar      | What is known $$j$$ moves after step $$t$$: the value of the position, or the result if the game is over         |
| $$\lambda$$                   | scalar      | Decay of the weights in the $$\lambda$$-return, $$\lambda=0.7$$                                                  |
| $$n$$                         | integer     | Truncation parameter of the $$\lambda$$-return (`n_truncate` in the code), $$n=5$$                               |
| $$w_j$$                       | scalar      | Weight of $$v_{t+j}$$ in the $$\lambda$$-return                                                                  |
| $$G_t^\lambda$$               | scalar      | Truncated $$\lambda$$-return, the target for the value of $$S_t$$ (`G` in the code)                              |
| $$\delta_t$$                  | scalar      | TD error, the difference between the target and the current value of $$S_t$$                                    |
| $$\varepsilon$$               | probability | Probability of a random move, $$\varepsilon=0.1$$                                                                |
| $$B$$                         | integer     | Number of boards which are played in parallel, $$B=50{,}000$$ in the training runs of part 9                      |
| $$\mathcal{B}$$               | set         | Positions which take part in a gradient step, about 90% of the $$B$$ boards                                      |
| $$\alpha$$                    | scalar      | Learning rate, $$3\cdot10^{-4}$$ at the beginning                                                                |
| $$\tau$$                      | scalar      | Speed of the target network, $$\tau=0.15$$                                                                       |

<br>

## The Training Step at a Glance

The following figure shows the components and what they exchange. In each step, the trained network chooses one move on
every board. The positions pass through a small buffer, in which each of them waits until the next moves of its game are
known. These moves determine the target, i.e. the value which the position should have had, and the gradient step
changes the weights of the trained network in this direction. A second network, the target network, follows the trained
one with some delay and provides the values from which the targets are computed.

{% include figure.liquid
   path="assets/img/2026-08-13-self-play-td-lambda-training-loop/training-loop.png"
   alt="Diagram of the training loop: boards, ring buffer, targets, gradient step, trained network and target network, connected by arrows."
   class="img-fluid rounded z-depth-1 imgcenter" zoomable=true width="100%"
   caption="One training step. The upper row turns moves into targets, and the lower row turns targets into new weights. With the settings of part 9, a step consists of 50,000 moves and one update of the weights, and a training run of 25,000 steps."
%}

There is no separate phase for collecting games and no large memory from which old positions are drawn again. Each
position is used for exactly one update, shortly after it occurred, and is then forgotten.

<br>

## Learning from a single Move

Suppose that the network gives the current position the value $$V_\theta(S_t)$$. One move later, the position is
$$S_{t+1}$$, and there is new information. If the move has ended the game, we know the result. If not, the network can
at least evaluate a position which is one move closer to the end. I write both cases as

$$
\begin{equation}
v_{t+j} =
\begin{cases}
r(S_T) & \text{if the game ends at step } T \le t+j,\\
V_{\theta^-}(S_{t+j}) & \text{otherwise},
\end{cases}
\label{eq:v}
\end{equation}
$$

where $$\theta^-$$ are the weights of the target network, which we can imagine as a slightly older copy of $$\theta$$
for the moment. The simplest form of temporal difference learning {% cite Sutton88 --file thesis %}, known from
{% include series_link.liquid series="connect4-rl" part=3 text="part 3" %} as TD(0), takes the value one move ahead as
the target:

\begin{equation}
\delta_t = v_{t+1} - V_\theta(S_t).
\label{eq:tderror}
\end{equation}

If the TD error $$\delta_t$$ is positive, the game has developed better for Yellow than expected, and the value of
$$S_t$$ has to increase. Compared with the Frozen Lake, the equation has lost two parts. There is no discount, and there
is no reward for an ordinary move. It may seem strange that the second player does not appear in it either, although
$$S_t$$ and $$S_{t+1}$$ always belong to different players. The reason is that both values are given from Yellow's point
of view. If it is Red's turn in $$S_t$$ and Red makes its best move, the value should stay the same, because a good
estimate already takes into account that Red will do so. In programs which store values from the perspective of the
player to move, the sign has to change with each move, and this is a popular source of errors.

In fact, a correct value function makes all TD errors of the best moves vanish. For the best moves, $$v_{t+1}$$ is the
maximum over all afterstates if Yellow is to move and the minimum if Red is, so $$\delta_t=0$$ is nothing but the
minimax recursion of part 7. Learning with equation \eqref{eq:tderror} means to look for a function which satisfies this
recursion, guided by the positions which occur in actual games.

#### The long Way back to the Opening

At the beginning of the training, all values are zero, and equation \eqref{eq:tderror} yields zero for nearly all
positions. The only exceptions are the positions from which the game was decided with the very next move. Their values
change first. The positions one move before them can learn something as soon as these values are different from zero,
then the positions two moves before them, and so on. The question of which of the many earlier moves deserves the credit
for a win is known as the **credit assignment problem**, and TD(0) answers it very slowly.

This can be illustrated with a thought experiment. A table with one value per position, all of them zero at first,
learns from a single game which lasts 30 moves and ends with a win. The same game is replayed again and again, and each
time, all values move half of the way towards their targets. The left half of the next figure shows how the win spreads.
With each replay, it advances by half a position on average, and the value of the empty board reaches 0.5 only after 59
replays. The right half shows the same experiment with the target which we actually use, and which needs 21 replays.

{% include figure.liquid
   path="assets/img/2026-08-13-self-play-td-lambda-training-loop/credit-assignment.png"
   alt="Two heat maps of the values of 30 positions over the number of replays; the win reaches the opening after 59 replays with one-step targets and after 21 with the lambda-return."
   class="img-fluid rounded z-depth-1 imgcenter" zoomable=true width="100%"
   caption="A table of values learns from one game with 30 moves which is replayed over and over. Each row of the two images shows the values of all positions after a certain number of replays, from the empty board on the left to the last position before the win on the right. The orange line marks the first replay after which a position has reached a value of 0.5. The step size is 0.5 in both cases."
%}

The experiment can be repeated in the following widget, with the replays one at a time or as an animation. The colour of
each cell is the value of a position, and an orange bar below a cell marks a value of at least 0.5. The sliders change
the step size, the length of the game and the settings λ and n of the target, which the next section explains.

<link rel="stylesheet" href="{{ '/assets/css/connect4-widgets.css' | relative_url }}" />

<div class="c4bb c4td" data-c4-credit></div>

<script src="{{ '/assets/js/connect4-td.js' | relative_url }}"></script>
<script src="{{ '/assets/js/connect4-td-widgets.js' | relative_url }}"></script>

<br>

## The truncated λ-Return

Nothing forces us to look only one move ahead. Two or five moves later, we know even more about the position, and
$$v_{t+2}$$ or $$v_{t+5}$$ could serve as the target just as well as $$v_{t+1}$$. A distant target transports the result
of the game back in larger leaps, but it also depends on more moves, and each of them might have been a mistake. Instead
of choosing one distance, the **truncated λ-return** {% cite Cichosz95 --file thesis %} takes a weighted average of all
distances up to a limit:

\begin{equation}
G_t^\lambda = \sum_{j=1}^{n+1} w_j\,v_{t+j}, \qquad
w_j = (1-\lambda)\,\lambda^{j-1} \ \text{ for } j\le n, \qquad w_{n+1} = \lambda^n .
\label{eq:lambdareturn}
\end{equation}

Each additional move reduces the weight by the factor $$\lambda$$, and the last value receives whatever is left, so that
the weights add up to one. For $$\lambda=0$$, we are back at TD(0). For $$\lambda=1$$, the entire weight lies on the most
distant value, which is the result of the game if it ends in time and an estimate of the network otherwise. With the
settings $$\lambda=0.7$$ and $$n=5$$, the weights are

| Moves ahead $$j$$ |     1 |     2 |     3 |     4 |     5 |     6 |
| ----------------- | ----: | ----: | ----: | ----: | ----: | ----: |
| Weight $$w_j$$    | 0.300 | 0.210 | 0.147 | 0.103 | 0.072 | 0.168 |

The target thus looks up to six moves ahead, i.e. one more than the parameter $$n$$ suggests. On average, the distance is

\begin{equation}
\sum_{j=1}^{n+1} j\,w_j = \sum_{j=0}^{n}\lambda^j = \frac{1-\lambda^{n+1}}{1-\lambda} \approx 2.94
\label{eq:lookahead}
\end{equation}

moves, which explains the result of the thought experiment. Information travels back 2.94 times as fast as with one-step
targets, and 59 replays divided by 2.94 are about 20.

If the game ends after $$m\le n$$ moves, all further values in equation \eqref{eq:lambdareturn} are equal to the result.
Their weights add up to $$\lambda^{m-1}$$, so the result of the game receives the complete rest of the weight. This is
why positions close to the end learn mostly from what really happened, whereas positions in the opening learn from
estimates only.

The weights for other settings can be explored in the next widget. The third slider lets the game end within the window,
so that the result of the game takes the place of the more distant values.

<div class="c4bb c4td" data-c4-lambda-weights data-lambda="0.7" data-n="5"></div>

The usual description of TD(λ) works in the opposite direction. It leaves an **eligibility trace** on each weight, which
fades away with the factor $$\lambda$$, and lets a TD error act on all weights according to their traces. This is how we
trained our agents in 2014 {% cite Thill14 --file thesis %}. The two views belong together, as
{% include series_link.liquid series="connect4-rl" part=5 text="part 5" %} explains, but they are equivalent only under
conditions which are not met here, since the weights change after each move and the updates pass through an optimizer.
With thousands of boards, the forward view is simply more convenient. A trace would have to be stored for each board
*and* each weight it has touched, while the forward view needs a few numbers per board.

#### The Ring Buffer

The price for looking ahead is a delay. The target of $$S_t$$ is complete only after $$n+1=6$$ moves have been played,
and until then, the position has to be stored. For this purpose, the loop uses a ring buffer with six slots, each of
which holds one step of all boards: the three integers which describe the position, its value $$V_{\theta^-}$$, and
whether the next move was random and whether it ended the game, and with which result. After each move, the oldest slot
is evaluated and then overwritten. The sum in equation \eqref{eq:lambdareturn} does not have to be computed explicitly,
because it can be folded up from the far end:

```python
# Bootstrap from current value or terminal reward
G = torch.where(done, board.reward().float(), target_net(board).float())
for k in range(n_truncate - 1, -1, -1):
    bk, bk1 = (oldest + k) % buf_size, (oldest + k + 1) % buf_size
    G = torch.where(
        buf_done[bk], buf_reward[bk], (1 - lam) * buf_V[bk1] + lam * G
    )
```

The loop starts with the most distant value and walks back to the oldest position. In each iteration, `G` is the target
of the position in slot `bk1`, and the last line turns it into the target of the position before it. The `where` takes
care of the games which ended in between. When a board has finished its game, the next slot already contains the empty
board of a new one, and the values of this new game must not leak into the targets of the old one. If the move in slot
`bk` ended the game, everything which was accumulated so far is therefore replaced by the result. In this way, the six
slots may contain the end of one game and the beginning of another, and no board ever has to wait.

#### An Example

The next figure shows the end of a game which the trained agent of part 9 played against itself with
$$\varepsilon=0.1$$. After ten moves, Yellow is to move, and the agent considers c the best move, with a value of 0.95
for the resulting position. The random generator decides otherwise, and Yellow plays e instead. The network believes that
this throws away the advantage and gives the position a value of only 0.05. This is the value we want to update.

{% include figure.liquid
   path="assets/img/2026-08-13-self-play-td-lambda-training-loop/worked-example.png"
   alt="Six consecutive Connect-4 positions with their values; after a random move with value 0.05, the values rise to 0.87, 0.91 and 0.98, and Yellow wins."
   class="img-fluid rounded z-depth-1 imgcenter" zoomable=true width="100%"
   caption="The last moves of a self-play game of the trained agent. The white dot marks the stone which was played last. Below each position, V is its value according to the network, and the weights are those with which the values enter the target of the framed position. Since the game ends four moves after it, the result has the weight 0.7³ = 0.343."
%}

The following four moves are all greedy, and they tell a different story. Red's most stubborn reply already has the value
0.87, and three moves later Yellow has four in a row. The target is

$$
G^\lambda = 0.3\cdot0.874 + 0.21\cdot0.913 + 0.147\cdot0.979 + 0.343\cdot1 = 0.941,
$$

and the TD error is $$0.941-0.051=0.890$$. The solver agrees with the target, by the way. The move e wins as well, just
two moves later than c, and the network had simply misjudged it. The example also shows what exploration is good for.
The greedy agent would have played c each time and would never have found out that its opinion of e was wrong.

The following widget computes the targets for all positions of this game and of seven further games which the same agent
played against itself. It uses the same procedure as the training loop, and for $$\lambda=0.7$$, $$n=5$$ and the position
after 11 moves of the first game, it arrives at the target of the figure. The upper part shows the values of all
positions, and the bars in the lower part show with which weights they enter the target of the selected position.
Positions in which a random move was made are not updated, for reasons which the next section explains. The checkbox
switches to the alternative described at the end of that section, in which the targets end at the next random move.

<div class="c4bb c4td" data-c4-td-game data-games="{{ '/assets/data/2026-08-13-self-play-td-lambda-training-loop/selfplay-games.json' | relative_url }}"></div>

<br>

## Random Moves and their Consequences

In the example, the position *after* the random move was updated. The position *before* it requires more care, since its
successor was not chosen because it was good, but by chance. Most of the time, a random move is a bad one, and a
position does not become worse because somebody made a mistake in it. If Yellow has a winning position and throws the win
away with a random move, then the value after the move is low, but the position before it still deserves a high value. The
loop therefore skips the update of a position if the move which was made in it was random, with one exception:

```python
update_mask = buf_done[oldest] | ~buf_random[oldest]

loss = F.mse_loss(V_pred[update_mask], G[update_mask])
```

If the random move ended the game, the position is used nevertheless. This looks like an arbitrary rule, but there is a
good argument for it. A move can end the game in two ways. Either it completes four in a row, and then the greedy policy
would have won immediately as well, because no estimate is better than a certain win. Or it fills the last cell of the
board, and then there was no other move. In both cases, the random move did exactly what the greedy one would have
achieved, and the result is a perfect target. Such transitions are rare but valuable, since the results are the only
source of truth in the whole procedure. Altogether, about 90.2% of the boards take part in each update.

The mask concerns only the move made in the position itself, however. The later moves in the window may be random as
well, and their consequences do enter the target. The probability that at least one of the next five moves is random is
$$1-0.9^5=41\%$$, and if we add up the weights of all values which lie behind such a move, they amount to 17% of the
target on average. (Both numbers ignore that the game might end earlier.) As a consequence, the network does not learn
the value under perfect play of both sides, but something in between. A position in which a single careless move loses
the game is rated a little worse for the player in danger than it should be, since such moves do occur.

The alternative would be to end the target before the next random move, i.e. to use the value of the last position which
was reached by greedy moves only. In the language of eligibility traces, this means to reset the traces after a random
move. In my Master's thesis of 2015, I compared both options {% cite ThillMA15 --file thesis %}, and
{% include series_link.liquid series="connect4-rl" part=5 text="part 5" %} describes the experiments. The agents with
resetting and replacing traces ($$\lambda=0.8$$) learned faster than those with accumulating traces ($$\lambda=0.5$$):
they needed 305,000 instead of 370,000 training games until their success rate, the average score against a
perfect-playing Minimax agent, crossed 80% for the first time. The agents without resetting, however, were stronger in
the end, with a success rate of 92.3% compared with 90.6%. Without resetting, on the other hand, the training broke down
completely for $$\lambda\ge0.9$$, probably because the consequences of random moves were then carried back too far. The
loop of this post does not reset either, but its window limits how far back these consequences can reach. Apart from
the position in which the random move was made, which is not updated, they enter the targets of at most the five
positions before it.

<br>

## The Gradient Step

We now have a target for each position and can treat the rest almost like an ordinary regression problem. The loss is the
mean squared difference between values and targets,

\begin{equation}
L(\theta) = \frac{1}{|\mathcal{B}|}\sum_{b\in\mathcal{B}} \bigl(V_\theta(S_b) - G_b^\lambda\bigr)^2 ,
\label{eq:loss}
\end{equation}

and the targets are regarded as constants, even though they were computed by a network. In the n-tuple network, the value
is the hyperbolic tangent of a sum of 400 weights. The derivative of the value with respect to one of these weights is
therefore simply $$1-V_\theta(S_b)^2$$, the same for all of them, and zero for all weights which the position does not
address. (Some weights occur twice in the sum, because a pattern and its mirror image can lead to the same table entry.
They count twice.) The gradient of a weight $$\theta_i$$ is

\begin{equation}
\frac{\partial L}{\partial\theta_i} = \frac{2}{|\mathcal{B}|}\sum_{b\in\mathcal{B}} c_i(S_b)\,\bigl(V_\theta(S_b) - G_b^\lambda\bigr)\,\bigl(1-V_\theta(S_b)^2\bigr),
\label{eq:gradient}
\end{equation}

where $$c_i(S_b)\in\{0,1,2\}$$ counts how often the position uses the weight. A batch with 45,000 positions performs 18
million lookups, which concentrate on about 640,000 different weights, or 2.4% of the network. Each of them collects the
opinions of 28 positions on average, and many of these disagree with each other.

#### The Size of an Update

The gradient determines the direction in which a value moves. With plain gradient descent, the distance would depend on
the size of the TD error, on the size of the batch and on how many positions share a weight. The loop uses the
optimizer Adam {% cite Kingma15 --file thesis %} instead, which divides the (smoothed) gradient of each weight by its
typical magnitude. Weights with small and with large gradients thus move at a similar speed, roughly $$\alpha$$ per step
as long as the gradients agree about the direction. For an n-tuple network, this is very useful, as some weights are used
by thousands of positions in each batch and others only once in a while.

It also gives the learning rate a concrete meaning. If all 400 weights of a position move by $$\alpha=3\cdot10^{-4}$$ in
the same direction, their sum changes by 0.12, which is a useful order of magnitude for what one step can achieve. For
the position of the example, I performed such a step with a freshly initialized optimizer, whose first step has exactly
this size. The sum of the weights was 0.051 and becomes 0.171, and the value increases from 0.05 to
$$\tanh(0.171)=0.17$$. Presenting only this position to the network again and again, it takes 17 steps until its value
exceeds 0.9.

Since the weights are shared, the update changes other positions as well. The mirror image of the position always
receives the same value. The following table shows by how much the values of all positions of the game up to the updated
one (after move 11) have changed, although the earlier ones did not take part in the update:

| Position after move | 1      | 2 | 3      | 4 | 5      | 6 | 7      | 8 | 9      | 10 | 11     |
| ------------------- | -----: | -: | -----: | -: | -----: | -: | -----: | -: | -----: | --: | -----: |
| Change of the value | +0.014 | 0 | +0.009 | 0 | +0.022 | 0 | +0.019 | 0 | +0.034 | 0  | +0.118 |

As we saw in part 7, the two players have separate tables, and an update of a position in which Red is to move cannot
affect any position in which Yellow is to move. The positions with the same player to move, however, change by up to 0.03.

#### Clipping and the Learning Rate

Two further details complete the update. Before the optimizer sees the gradient, it is scaled down if its norm exceeds
0.1. As Adam normalizes the gradient anyway, scaling all gradients by the same factor would have no effect. What
clipping does is to limit the influence of single steps whose gradient is much larger than usual. The logs of the ten
runs of part 9 show that this happened in 99% of the (logged) steps at the beginning, up to step 1,000, but only in 36%
of them after step 15,000. At least for the final strength, it hardly seems to matter. In the sweeps described in part
9, other thresholds and even no clipping at all led to agents of similar strength.

The learning rate decreases exponentially towards $$10^{-6}$$, but so slowly that it is still $$2.3\cdot10^{-4}$$ after
25,000 steps. For the runs of part 9, it is almost a constant. (In the notebook, the decay factor is called `gamma`. It
has nothing to do with a discount of rewards.)

<br>

## The Target Network

The values $$v_{t+j}$$ in the targets do not come from the network which is being trained, but from a second one with the
same structure. After each gradient step, its weights move a small step towards those of the trained network:

\begin{equation}
\theta^- \leftarrow (1-\tau)\,\theta^- + \tau\,\theta .
\label{eq:polyak}
\end{equation}

The reason is the table in the previous section. An update of one position also changes the values of similar positions
two, four or six moves away, and among them are the very positions from which its target was computed. The targets would
follow each movement of the network immediately, including the wrong ones. The second network reacts with a delay and
smooths out the fluctuations from step to step.
{% include series_link.liquid series="connect4-rl" part=6 text="Part 6" %} deals with this problem in more detail.

According to equation \eqref{eq:polyak}, $$\theta^-$$ is an average of all earlier versions of $$\theta$$, in which the
version of $$k$$ steps ago has the weight $$\tau(1-\tau)^k$$. The average age of these versions is $$(1-\tau)/\tau$$,
which amounts to 5.7 steps for $$\tau=0.15$$. This is a very short memory. In their work on continuous control with deep
networks, Lillicrap et al. used the same kind of update with $$\tau=0.001$$ {% cite Lillicrap16 --file thesis %}, which
corresponds to an average age of 999 steps. Their batches consisted of at most 64 transitions, however, whereas a step
of our loop averages over 45,000 positions from as many different games, so there is presumably much less noise to be
smoothed out.

The two networks thus have different tasks. The trained network chooses the moves, so that each improvement affects the
games immediately, and the target network judges where these moves have led.

<br>

## The complete Loop

With these parts, the training step can be written down. The following code is taken from the [training
notebook](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/lab2/1_train_ntuple_net.ipynb),
in which I have replaced the parts which we already know, the logging and unused options by comments:

```python
for step in range(n_steps + 1):
    idx = step % buf_size

    # ── 1. Store current state ─────────────────────────────────────────
    buf_all[idx] = board.all_tokens
    buf_active[idx] = board.active_tokens
    buf_moves[idx] = board.moves_left
    with torch.no_grad():
        buf_V[idx] = target_net(board).float()

    # ── 2. Select action — ε-greedy afterstate search ─────────────────
    randomize = torch.rand((B,), device=device) < epsilon
    buf_random[idx] = randomize
    # ... best_mv: greedy or random move, chosen with ntuple_net (part 7) ...

    # ── 3. Play move, record done & reward ────────────────────────────
    board.play_masks(best_mv)
    done = board.done()
    buf_done[idx] = done
    buf_reward[idx] = torch.where(
        done, board.reward().float(), torch.zeros(B, device=device)
    )

    # ── 4. Compute truncated λ-return and gradient step ───────────────
    if step >= n_truncate:
        oldest = (step - n_truncate) % buf_size
        # ... G: truncated λ-return, as above ...

        oldest_board = BoardBatch(
            buf_all[oldest], buf_active[oldest], buf_moves[oldest]
        )
        V_pred = ntuple_net(oldest_board)
        update_mask = buf_done[oldest] | ~buf_random[oldest]

        loss = F.mse_loss(V_pred[update_mask], G[update_mask])
        opt.zero_grad(set_to_none=True)
        loss.backward()
        # ... clipping of the gradient to a norm of 0.1 ...
        opt.step()
        scheduler.step()

    # ── 5. Polyak-update target network ───────────────────────────────
    with torch.no_grad():
        for p_t, p_o in zip(target_net.parameters(), ntuple_net.parameters()):
            p_t.data.mul_(1 - tau).add_(p_o.data, alpha=tau)

    # ... 6. log metrics and evaluate the agent every 1,000 steps ...

    # ── 7. Reset finished games ────────────────────────────────────────
    board.reset(done)
```

There is no loop over the boards anywhere. Within a step, Python iterates only over the seven columns when it constructs
the afterstates and over the five stages of the folding. Everything else consists of operations on tensors with 50,000
entries per slot, and these stay on the GPU from the first step to the last.

The order of the operations matters in two places. The value of the current position is stored before the move is played,
since the move changes the board in place. The finished games are reset at the very end, because the reward and the
bootstrap value in the fourth block still need the final positions. The first gradient step takes place in step 5
(counted from zero), when the oldest position in the buffer has seen the six moves which its target requires.

<br>

## The Training seen from the Inside

Part 9 shows how strong the agents become. The notebook also logs a number of internal quantities every 100 steps, and
these are more instructive for understanding the loop. The next figure compares three of them for the ten runs of part 9.

{% include figure.liquid
   path="assets/img/2026-08-13-self-play-td-lambda-training-loop/training-log.png"
   alt="Three curves over the training steps: the loss stays at about 0.04 from step 1,000 on, while the mean absolute value and the win rate keep rising."
   class="img-fluid rounded z-depth-1 imgcenter" zoomable=true width="100%"
   caption="Loss, mean magnitude of the values and win rate against perfect play during the ten training runs of part 9 (thin lines: single runs, thick lines: their mean). The loss and the values were logged every 100 steps for the current batch, and the win rate was measured every 1,000 steps in 50 games with the agent moving first. The horizontal axes are logarithmic."
%}

The loss behaves in a way which would be alarming in ordinary supervised learning. It decreases from 0.056 at step 100
to 0.038 at step 1,000, and from then on, the mean of the ten runs stays between 0.034 and 0.040. At step 25,000, it is
still 0.038. During the same period, the win rate of the agents rises from 39% to 97%. If we had nothing but the loss to
look at, there would be no reason to continue the training after these 1,000 steps, which take about 20 seconds on the
GPU of part 9.

There are two reasons for this behavior. The first one can be seen in the middle of the figure. The targets are computed
from the network itself, and they change together with it. At the beginning, the network rates most positions close to
zero, and it is easy to be consistent with oneself if one has no opinion. Later on, it commits itself. The mean magnitude
of the values rises from 0.24 to 0.57, and larger values also allow larger errors. The loss measures how well the network
agrees with its own predictions a few moves later, and not how well it plays.

The second reason is the exploration. I let the released agent of part 9 play against itself on 5,000 boards without
changing its weights, and computed the squared errors of 1.36 million updates. Their mean is 0.0380, the same as in the
log of this agent's training run. The errors are distributed very unevenly, however:

| Moves within the window of the target | Share of the updates | Mean squared error | Share of the loss |
| ------------------------------------- | -------------------: | -----------------: | ----------------: |
| only greedy moves                     |                  62% |             0.0081 |               13% |
| at least one later random move        |                  38% |             0.0870 |               87% |

Most of the loss comes from targets in which somebody made a random move after the position to be updated. No network
can predict when this happens, and hence further training can remove only a small part of this error. What the network
can still improve is mainly the much smaller error of the first row. A loss which no longer decreases is therefore not a
sign that the agent has stopped learning, and the only reliable way to observe its progress is to let it play.

<br>

## Summary and Outlook

We have gone through all parts of a loop which turns an n-tuple network without any knowledge into a strong Connect-4
player. The truncated λ-return combines what is known one to six moves later into a single target, and a small ring buffer
is sufficient to compute it for thousands of boards at the same time. Positions which were left by a random move are not
updated, unless this move ended the game. Adam gives the changes of all weights a similar size, no matter how often a
weight is used, and a second network provides the values for the targets. The loss says little about the progress,
since most of it is caused by random moves which nobody can predict. For the same reason, the values which the loop
learns are those of an agent which makes a random move from time to time, and not exactly the values of perfect play.

{% include series_link.liquid series="connect4-rl" part=9 text="Part 9" %} shows how strong the agents of this loop
become. It evaluates them against perfect play and against weaker opponents, and the trained agent can be challenged
directly in the browser.

<br>

## Source Code

- **Training loop** —
  [`lab2/1_train_ntuple_net.ipynb`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/lab2/1_train_ntuple_net.ipynb)
  in the repository [techdays26](https://github.com/MarkusThill/techdays26), the notebook with which the agents of part 9
  were trained
- **Interactive notebook** —
  [`lab2/0_problem_illustration.ipynb`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/lab2/0_problem_illustration.ipynb),
  with widgets for the credit assignment, the weights of the λ-return and the targets of single positions, which the
  widgets of this post recreate in JavaScript
- **Figures and numbers of this post** — `make_connect4_training_figures.py` in `tools/connect4_rl/` in the
  [source of this blog](https://github.com/MarkusThill/MarkusThill.github.io/tree/master/tools/connect4_rl); the worked
  example and the squared errors of the released agent are computed with `connect4_training.py` and `ntuple_kernel.c`,
  a CPU version of the network and the loop, which `check_connect4_training.py` compares with the notebook
- **Widgets of this post** — `connect4-td.js` (weights, replays and targets) and `connect4-td-widgets.js` in
  [`assets/js/`](https://github.com/MarkusThill/MarkusThill.github.io/tree/master/assets/js);
  `export_td_widget_data.py` and `check_td_widgets.mjs` in `tools/connect4_rl/` compare the targets with those of the
  training loop
- **Self-play games of the target widget** —
  [`assets/data/2026-08-13-self-play-td-lambda-training-loop/`](https://github.com/MarkusThill/MarkusThill.github.io/tree/master/assets/data/2026-08-13-self-play-td-lambda-training-loop),
  with a description of all fields
- **Logs of the ten runs of part 9** —
  [`assets/data/2026-08-27-near-perfect-connect4-in-five-minutes/`](https://github.com/MarkusThill/MarkusThill.github.io/tree/master/assets/data/2026-08-27-near-perfect-connect4-in-five-minutes)
- **BitBully** — [GitHub](https://github.com/MarkusThill/BitBully) · [PyPI](https://pypi.org/project/bitbully/)

<br>

## References

<div class="publications">
{% bibliography --file thesis --cited --group_by none %}
</div>

**Related post:** [Counting the Realisable States of an
N-Tuple]({% post_url 2026-08-06-counting-realisable-ntuple-states %}).
