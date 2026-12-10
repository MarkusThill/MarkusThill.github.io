---
layout: post
title: "Connect-4 as a Reinforcement Learning Problem&#58; Bitboards, Afterstates and N-Tuple Networks"
modified: 2026-07-30T09:00:51+01:00
categories: [ML, programming]
description: "The building blocks of a Connect-4 agent that learns from self-play: thousands of games in parallel on bitboards, values for the positions after a move instead of for state-action pairs, an n-tuple network which replaces the value table, and the policy that turns its values into moves."
tags: [reinforcement learning, n-tuple networks, self-play, bitboards, Connect-4, AI, python]
thumbnail: assets/img/2026-07-30-connect4-as-a-reinforcement-learning-problem/thumbnail.png
giscus_comments: true
toc:
  beginning: true
share: true
date: 2026-07-30T09:00:51+01:00
pretty_table: false
related_posts: true
tabs: true
series: connect4-rl
series_part: 7
---

{% include series_connect4_rl.liquid %}

On the Frozen Lake of {% include series_link.liquid series="connect4-rl" part=3 text="part 3" %}, an agent learned to
act from nothing but its own experience, and every number it learned fitted into a single figure. Connect-4 is a
different matter. The game has about $$4.5\cdot 10^{12}$$ positions {% cite Edelkamp08 --file thesis %}, a second
player who wants the opposite of what the first one wants, and not a single reward before the game is over. Before any
learning can start, we therefore have to decide what a state, an action and a reward are in this game, which quantity
the agent should estimate, and which function can take the place of the table.

This post answers these questions and builds the agent up to the point where it can play, but has not learned anything
yet. It needs four components: an environment which simulates thousands of games at the same time, the idea of judging
the position after a move instead of the move itself, an n-tuple network as the value function, and a policy which
turns values into moves. Training is the subject of
{% include series_link.liquid series="connect4-rl" part=8 text="part 8" %}. To show what the components are capable
of, however, I will borrow the weights of the trained agent from
{% include series_link.liquid series="connect4-rl" part=9 text="part 9" %} in a few places and compare its judgement
with that of a perfect solver.

<!--more-->

## Notation

Columns carry the letters a to g and rows the numbers 1 to 6, counted from the bottom. Yellow always makes the first
move, and all values are given from Yellow's point of view.

| Symbol                        | Type        | Description                                                                                                    |
| ----------------------------- | ----------- | -------------------------------------------------------------------------------------------------------------- |
| $$s$$                         | state       | A position, i.e. the stones on the board and the player to move                                                |
| $$a$$                         | action      | A column into which the player to move drops a stone                                                           |
| $$\mathcal{A}(s)$$            | set         | Legal actions in $$s$$: all columns which are not full                                                         |
| $$f(s,a)$$                    | state       | Afterstate: the position after action $$a$$ in $$s$$, with the other player to move                            |
| $$r(s)$$                      | scalar      | Reward of a finished game: $$+1$$ if Yellow has won, $$-1$$ if Red has won, $$0$$ for a draw                    |
| $$\gamma$$                    | scalar      | Reward discount, $$\gamma=1$$ throughout the post                                                              |
| $$V(s)$$                      | function    | Estimated value of a position, between $$-1$$ and $$+1$$                                                       |
| $$V^*(s),\ Q^*(s,a)$$         | function    | Values of positions and of actions if both players play perfectly                                              |
| $$\varepsilon$$               | probability | Exploration rate of the $$\varepsilon$$-greedy policy                                                          |
| $$B$$                         | integer     | Number of boards which are simulated in parallel                                                               |
| $$M,\ N$$                     | integers    | Number of patterns (n-tuples) and number of cells per pattern, here $$M=200$$ and $$N=8$$                       |
| $$x_{m,i}(s)$$                | 0 … 3       | Content of the $$i$$-th cell of pattern $$m$$: 0 empty, 1 yellow, 2 red, 3 empty and reachable                 |
| $$T_m(s)$$                    | integer     | Table index of pattern $$m$$ in position $$s$$                                                                 |
| $$\bar{s}$$                   | state       | Mirror image of $$s$$ along the middle column                                                                  |
| $$p(s)$$                      | player      | The player to move in $$s$$                                                                                    |
| $$W_{p,m}[T]$$                | scalar      | Weight with the index $$T$$ in the table of pattern $$m$$ and player $$p$$                                      |

<br>

## Connect-4 as a Decision Problem

The vocabulary of the previous parts carries over directly. A state is a position together with the player to move, an
action is one of at most seven columns, and an episode is one game. The following table places the game next to the
Frozen Lake:

|             | Frozen Lake (part 3)                  | Connect-4                                         |
| ----------- | ------------------------------------- | ------------------------------------------------- |
| States      | 64                                    | about $$4.5\cdot 10^{12}$$                         |
| Actions     | 4                                     | up to 7                                           |
| Transitions | random on slippery ice                | deterministic and known in advance                |
| Rewards     | $$+1$$ for the goal, $$-1$$ for a hole | $$+1$$, $$0$$ or $$-1$$ at the end of the game     |
| Discount    | $$\gamma=0.9$$                        | $$\gamma=1$$                                       |
| Players     | 1                                     | 2 with opposite goals                             |

Two of these rows make the game easier than the lake. A move always has exactly one consequence, and we can compute it
without consulting the environment, which will turn out to be very useful below. Furthermore, since a game ends after
at most 42 moves, there is no need for a discount, and a win is worth the same whether it takes ten moves or forty.
With $$\gamma=1$$, the value of a position has a simple interpretation: it is the probability that Yellow wins minus
the probability that Red wins, given the way both of them play.

The remaining differences make it harder. There is no intermediate reward which would tell the agent whether it is on
the right track, and I did not add one. One could, for instance, reward three stones in a row, but this would encode
my own idea of good play, and an idea which is often wrong, since a row of three is worthless if its open ends are
blocked. The agent has to find out on its own which positions are promising.

The second player changes the meaning of the best action. I use a single reward for both players, seen from Yellow's
side, so that Yellow tries to make it as large as possible and Red tries to make it as small as possible. If both play
perfectly, the values satisfy

$$
\begin{equation}
V^{\ast}(s) =
\begin{cases}
r(s) & \text{if the game is over in } s,\\
\max_{a\in\mathcal{A}(s)} V^{\ast}\bigl(f(s,a)\bigr) & \text{if Yellow is to move},\\
\min_{a\in\mathcal{A}(s)} V^{\ast}\bigl(f(s,a)\bigr) & \text{if Red is to move}.
\end{cases}
\label{eq:minimax}
\end{equation}
$$

This is the minimax recursion which
{% include series_link.liquid series="connect4-search" part=2 text="the series on tree search" %} evaluates by brute
force and a good deal of pruning. Here we want to learn an approximation $$V\approx V^*$$ instead. In **self-play**,
one and the same agent makes the moves of both sides, always with the same function $$V$$, once as the maximizing and
once as the minimizing player. This has a practical advantage over training against a separate opponent: the agent
always meets an opponent of its own strength, weak at the beginning and strong at the end.

<br>

## Many Games at once

A learning agent needs a lot of games. The training runs of part 9 consist of 1.25 billion moves, which is hopeless if
every move passes through a Python loop. The environment
[`BoardBatch`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/src/techdays26/torch_board.py)
therefore never handles a single game. It stores $$B$$ games in three integer tensors of length $$B$$, and each of its
operations advances all games together:

| Tensor          | Content                                                                           |
| --------------- | --------------------------------------------------------------------------------- |
| `all_tokens`    | bitboard with all stones of both players                                          |
| `active_tokens` | bitboard with the stones of the player to move                                    |
| `moves_left`    | number of free cells; if it is even, Yellow is to move                            |

This is the board representation of BitBully, and I described in
{% include series_link.liquid series="connect4-search" part=3 text="part 3 of the search series" %} how it works: each
column occupies nine bits of a 64-bit integer, a single addition yields all landing cells, and a few shifts detect
four in a row. All of these operations consist of integer arithmetic without any case distinctions, which is why they
apply to a tensor with 50,000 entries just as well as to a single number. The three tensors describe the state
completely. Legal moves, the player to move, the end of the game and the reward can all be derived from them.

Playing a move is a good example of the style in which such code has to be written. In a batch, the requested move may
be legal on one board and illegal on the next, but an `if` per board is out of the question. Instead, the result of
the legality check becomes a bit mask:

```python
def _apply_move(self, mv: torch.Tensor, legal: torch.Tensor) -> torch.Tensor:
    """Apply move bitboards (mv) where legal, in-place. Returns legal mask."""
    # ... checks of device and data type ...

    mask = -legal.to(torch.int64)  # -1 where legal else 0
    mv = mv & mask  # illegal -> 0

    # strict C++ semantics: only switch player if legal
    self.active_tokens ^= self.all_tokens & mask
    self.all_tokens ^= mv
    self.moves_left -= legal.to(self.moves_left.dtype)
    return legal
```

In two's complement, $$-1$$ is a word in which every bit is set, so `x & mask` is either `x` or zero. On boards with
an illegal move, all three updates then change nothing. The order of the two XOR operations matters, by the way. The
first one exchanges the stones of the active player for those of the opponent, and it has to run before the new stone
is placed. Otherwise, the new stone would end up in the hands of the wrong player.

Games of different lengths are the second difficulty of a batch. After a number of moves, some boards are finished and
others are not, and waiting for the longest game would leave most of the batch idle. The method `reset` therefore sets
just the finished boards back to the empty position, again with masks, and these boards start a new game while the
others continue. After a short while, the batch contains games in all phases, as the following figure shows for eight
boards.

{% include figure.liquid
   path="assets/img/2026-07-30-connect4-as-a-reinforcement-learning-problem/parallel-games.png"
   alt="Eight Connect-4 boards in different phases of the game; Red has just won on the first one."
   class="img-fluid rounded z-depth-1 imgcenter" zoomable=true width="100%"
   caption="A batch of eight games with random moves after 42 steps. In each step, every board receives one move. On board 0, Red has just completed four in the second row, so this board will be set back to the empty position before the next step, while the other seven games continue. Board 6 was reset only a few steps ago."
%}

How much the batch helps can be seen even without a GPU. I measured how many random moves per second the environment
performs on an Intel Core i7-3520M, a laptop CPU from 2012, including the choice of the moves, the detection of
finished games and the reset:

| Boards $$B$$ | Moves per second (rounded) |
| -----------: | -------------------------: |
|            1 |                        700 |
|           10 |                      7,000 |
|          100 |                     70,000 |
|        1,000 |                    500,000 |
|       10,000 |                  2,000,000 |
|       50,000 |                  2,600,000 |

Up to about 1,000 boards, a step takes almost the same time regardless of the size of the batch, because nearly all of
the time is spent on calling the tensor operations and hardly any on the arithmetic. Only for larger batches does the
arithmetic itself become noticeable, and this is the part which a GPU takes over. The numbers vary by about a quarter
between repeated measurements, so only their magnitude is meaningful.

#### A first Value Estimate from random Games

With this environment, we can already estimate a value, using the Monte Carlo method of part 3. The policy to be
evaluated is the simplest one possible: both players choose uniformly among the legal columns. The following function
plays $$n$$ such games from the empty board to the end. Finished games receive an empty move, which is illegal and
therefore has no effect, so every game is counted exactly once:

```python
def play_random_games(n: int, generator: torch.Generator) -> tuple[torch.Tensor, torch.Tensor]:
    """Play n random games to the end; return their rewards and their lengths in moves."""
    board = BoardBatch.empty(n, "cpu")
    for _ in range(N_CELLS):
        mv = random_moves(board, board.generate_legal_moves(), generator)
        board.play_masks(torch.where(board.done(), 0, mv))  # finished games stand still
    return board.reward(), N_CELLS - board.moves_left
```

One million games take about 16 seconds on the laptop. Yellow wins 55.6% of them, Red 44.2%, and 0.25% end in a draw,
after 21.3 moves on average. Since the reward arrives only at the end and is not discounted, the return of a game is
simply its result, and the mean result of $$0.114$$ (with a standard error of $$0.001$$) estimates the value of the
empty board under random play. The first move is therefore an advantage even for players who do not know what they are
doing. With perfect play, the value of the same position is $$+1$$, as Yellow can force a win. Once more, a value
belongs to a policy and not to a position as such.

<br>

## Afterstates

On the Frozen Lake, the agent learned a value for each pair of state and action, because it did not know where an
action would take it. In Connect-4, we know exactly where it leads. Dropping a stone into column $$a$$ turns the
position $$s$$ into the position $$f(s,a)$$, which is called the **afterstate** of the move
{% cite SuttonBarto18 --file thesis %}. Since nothing random happens on the way and no reward is paid for the move
itself, the value of an action is the value of its afterstate,

\begin{equation}
Q^{\ast}(s,a) = V^{\ast}\bigl(f(s,a)\bigr),
\label{eq:afterstate}
\end{equation}

and the agent can do without action values altogether. To choose a move, it looks at the up to seven positions which
it can create and takes the best one.

Equation \eqref{eq:afterstate} does not merely replace one notation by another, because several moves can lead to the
same afterstate. In the next figure, Yellow holds d1 and e1 in one position and e1 and f1 in the other, and adds the
missing stone in both cases. These are two different states and two different actions, and a table of action values
would have to learn their values separately. They result in the same position, however, and what happens from there on
cannot depend on how it came about. A value function for afterstates has only one entry for both, and it learns from
the games which passed through either of them.

{% include figure.liquid
   path="assets/img/2026-07-30-connect4-as-a-reinforcement-learning-problem/afterstate-equivalence.png"
   alt="Two different positions in which Yellow completes the stones d1, e1 and f1 by different moves, leading to the same position."
   class="img-fluid rounded z-depth-1 imgcenter" zoomable=true width="100%"
   caption="Two different pairs of state and action with the same afterstate. In state A, Yellow plays f (dashed circle), and in state B, Yellow plays d. Both moves lead to the position on the right, in which it is Red's turn."
%}

How much this saves can be counted. Starting from the empty board, I let the batched environment play every legal move
in every unfinished position, and compared the number of pairs of state and action with the number of different
positions they lead to:

| Stones on the board after the move | Pairs of state and action | Different afterstates | Pairs per afterstate |
| ---------------------------------: | ------------------------: | --------------------: | -------------------: |
|                                  3 |                       343 |                   238 |                 1.44 |
|                                  5 |                     7,840 |                 4,263 |                 1.84 |
|                                  7 |                   114,947 |                54,859 |                 2.10 |
|                                  9 |                 1,272,355 |               558,186 |                 2.28 |
|                                 11 |                11,171,052 |             4,568,683 |                 2.45 |

The numbers of positions agree with the [known sequence](https://oeis.org/A212693), which also serves as a test of the
move generation and the win detection. For positions with eleven stones, there are almost two and a half times as many
pairs of state and action as there are values to be learned, and the factor is still growing slowly. For the
single-player game 2048, Szubert and Jaśkowski compared the two alternatives in learning experiments. After 500,000
training games, the best agent with afterstate values won 91% of its games and the best one with action values 50%
{% cite Szubert14 --file thesis %}.

In a game with two players, afterstates have a further pleasant property. The position which Yellow leaves behind is
the very position in which Red has to make a decision. Afterstates are thus not a new kind of object next to the
states. Apart from the empty board, every position is the afterstate of somebody's move, and a single function $$V$$
covers the positions of both players. A step of the learning problem is accordingly a single move by one of the
players, rather than a move and the reply to it.

<br>

## The N-Tuple Network

What remains is the function $$V$$ itself. A table with $$4.5\cdot 10^{12}$$ entries is out of reach, and it would be
of little use even if we could store it, since most of its entries would never be visited during training. The
alternative is to approximate $$V$$ by a function with far fewer parameters
({% include series_link.liquid series="connect4-rl" part=4 text="part 4" %}). An **n-tuple network** remains
surprisingly close to a table. Instead of one gigantic table for the whole board, it uses many small ones, each of
which sees only a few cells, and it adds up their entries. The idea goes back to Bledsoe and Browning, who used it to
recognize printed characters {% cite Bledsoe59 --file thesis %}, and Lucas brought it to board games with an agent for
Othello {% cite Lucas08 --file thesis %}. We applied it to Connect-4 in 2012 {% cite Thill12 --file thesis %}, and the
network described here follows the same design, with more patterns.

#### From Cells to a Table Index

A pattern, or n-tuple, is a fixed list of $$N=8$$ cells. Each of them is in one of four conditions: it is empty and
cannot be reached yet (0), it holds a yellow stone (1) or a red stone (2), or it is empty and the next stone in its
column would land there (3). The distinction between the two kinds of empty cells encodes gravity. Three yellow stones
next to a reachable cell are an immediate threat, whereas the same three stones next to an unreachable cell are a
threat for later at best. The eight contents $$x_{m,i}$$ are then read as the digits of a number in base 4,

\begin{equation}
T_m(s) = \sum_{i=0}^{N-1} x_{m,i}(s)\,4^i ,
\label{eq:index}
\end{equation}

which lies between 0 and $$4^8-1 = 65{,}535$$ and selects one entry of the table which belongs to this pattern. The
next figure shows an example. The first pattern of the agent consists of the cells a1, b1, b2, c1, c2, c3, d2 and d4,
and in the position shown on the left it reads the following digits:

| Cell            |        a1 |  b1 |        b2 |     c1 |        c2 |    c3 |    d2 |     d4 |
| --------------- | --------: | --: | --------: | -----: | --------: | ----: | ----: | -----: |
| Content         | reachable | Red | reachable | Yellow | reachable | empty |   Red |    Red |
| $$x_i$$         |         3 |   2 |         3 |      1 |         3 |     0 |     2 |      2 |
| $$4^i$$         |         1 |   4 |        16 |     64 |       256 | 1,024 | 4,096 | 16,384 |
| $$x_i\cdot4^i$$ |         3 |   8 |        48 |     64 |       768 |     0 | 8,192 | 32,768 |

The products add up to the index 41,851.

{% include figure.liquid
   path="assets/img/2026-07-30-connect4-as-a-reinforcement-learning-problem/ntuple-lookup.png"
   alt="A Connect-4 position with the eight cells of a pattern marked on the left and those of its mirror image on the right, each with its digit."
   class="img-fluid rounded z-depth-1 imgcenter" zoomable=true width="100%"
   caption="Left: the first of the 200 patterns on a position with nine stones, in which Red is to move. The digit in each of the eight framed cells encodes its content, and reachable cells are colored green. Right: the mirror image of the pattern on the same position, which reads other cells and therefore leads to another index in the same table."
%}

In the code, this computation runs for all boards, all patterns and all cells in one go. The tensor `masks` contains
one word per pattern and cell in which just the bit of this cell is set, so that a bitwise AND with a bitboard tells
whether there is a stone in it:

```python
def table_positions(self, patterns_bitidx: torch.Tensor) -> torch.Tensor:
    # ... masks: [1,M,N], all_tok and act_tok: [B,1,1] ...
    occupied = (all_tok & masks) != 0  # [B,M,N] bool
    is_active = (act_tok & masks) != 0  # [B,M,N] bool

    # reachable = landing squares only
    reachable_mask = self.legal_moves_mask().view(B, 1, 1)  # [B,1,1]
    reachable = (~occupied) & ((reachable_mask & masks) != 0)  # [B,M,N] bool

    # ... yellow and red follow from is_active and the player to move ...

    # s in {0,1,2,3}
    s = torch.zeros((B, M, N), device=dev, dtype=torch.int64)
    s = torch.where(reachable, torch.full_like(s, 3), s)
    s = torch.where(yellow, torch.full_like(s, 1), s)
    s = torch.where(red, torch.full_like(s, 2), s)

    # cached weights: [1,1,N]
    w = self._weights_base4(dev, N)
    return (s * w).sum(dim=2)  # [B,M]
```

#### The Choice of the Patterns

The agent uses $$M=200$$ patterns, and none of them was designed by hand. Each one is the trace of a random walk. It
starts in a random cell and moves on to one of the up to eight neighboring cells until it has visited eight different
ones. The cells of a pattern are therefore connected, which makes sense in a game about connected stones, but apart
from this the patterns contain no knowledge about Connect-4. 70 of them are the patterns of our experiments from 2012,
and I generated the other 130 for the current agent. The following figure shows six of them and how often each cell of
the board is used.

{% include figure.liquid
   path="assets/img/2026-07-30-connect4-as-a-reinforcement-learning-problem/ntuple-patterns.png"
   alt="Six patterns of eight connected cells each, and a map of the board with the number of patterns per cell, which is highest in the middle."
   class="img-fluid rounded z-depth-1 imgcenter" zoomable=true width="100%"
   caption="Left: six of the 200 patterns. Right: number of patterns which contain each cell, where the mirror images described in the next section are included. A random walk crosses the middle of the board more often than its corners, so the cells c3 and e3 belong to 125 of the 400 patterns and the corners a1 and g1 to only 27."
%}

The choice is not entirely harmless. In 2012, we repeated the training with ten different sets of random patterns.
Nine of them led to agents of similar strength, whereas one set failed completely, and it did so each time the
training was repeated {% cite Thill12 --file thesis %}. At that time, a set consisted of 70 patterns. I would expect a
larger set to be less sensitive to bad luck, but I have not examined this for the 200 patterns used here.

#### Mirror Images and separate Tables for the Players

Two details of the design have a large effect on how efficiently the weights are used. The first one is symmetry. A
position and its mirror image along the middle column have the same value, and the network should not have to learn
this from experience. Each pattern is therefore evaluated twice, once as it is and once reflected, as shown in the
right half of the figure with the digits, and both indices refer to the same table. The value of a position is thereby
exactly equal to the value of its mirror image, whatever the weights are, and each game teaches the network something
about both sides of the board.

The second detail is less obvious. Each pattern has two tables, one for positions in which Yellow is to move and one
for positions in which Red is to move. At first glance this looks wasteful, but the same eight cells can mean very
different things depending on whose turn it is. If three yellow stones lie next to a reachable cell, Yellow wins
immediately if it is Yellow's turn, while Red can still close the gap if it is Red's. In our experiments of 2012, this
was the decisive step. With a single table per pattern, even the best experiment stayed below a success rate of 58%
against a Minimax player, and with separate tables we reached 80% for the first time {% cite Thill12 --file thesis %}.

#### The Sum of 400 Weights

Taken together, the value of a position is the sum of 400 weights, squashed into the range between $$-1$$ and $$+1$$
by the hyperbolic tangent:

\begin{equation}
V(s) = \tanh\Bigl(\sum_{m=1}^{M} \bigl(W_{p,m}[T_m(s)] + W_{p,m}[T_m(\bar{s})]\bigr)\Bigr), \qquad p = p(s).
\label{eq:ntuple}
\end{equation}

The implementation computes the indices of all patterns and their mirror images in a single call, with the 200
reflected patterns appended to the original ones, and then reads the weights with one indexing operation each:

```python
class NTupleNetwork(nn.Module):
    def __init__(self, n_tuple_list: list[list[int]]):
        # ... patterns and mirrored patterns as tensors of bit indices ...

        # Two players × M LUTs × K entries
        # 0 = Yellow, 1 = Red
        self.W = nn.Parameter(torch.zeros(2, self.M, self.K))

    def forward(self, board: BoardBatch) -> torch.Tensor:
        """Returns [B] tensor in [-1, 1]."""
        # [B, 2M] table indices — original + mirrored patterns in one call
        T_2M = board.table_positions(self.n_tuple_tensor_2M)
        T = T_2M[:, : self.M]
        T_mir = T_2M[:, self.M :]
        # ... player_idx: 0 or 1 per board, m_idx: 0 ... M-1 ...

        # Gather: W[player_idx[b], m, T[b,m]]
        w = self.W[
            player_idx.unsqueeze(1),  # [B,1]
            m_idx.unsqueeze(0),  # [1,M]
            T,  # [B,M]
        ]  # -> [B,M]
        w_mir = self.W[player_idx.unsqueeze(1), m_idx.unsqueeze(0), T_mir]

        # Sum over patterns (and symmetry): [B]
        score = (w + w_mir).sum(dim=1)
        return torch.tanh(score)
```

In the position of the example, it is Red's turn. The trained agent finds the weight $$-0.0041$$ at the index 41,851
of Red's table for the first pattern and the weight $$+0.0065$$ at the index 41,207 for its mirror image. Single
weights are small and say little about the position. Among the 400 weights of this position, the average magnitude is
0.006 and the largest one is 0.14. Their sum is 0.421, which results in $$V=\tanh(0.421)=0.398$$, a moderate advantage
for Yellow.

The whole network has $$2\cdot200\cdot65{,}536 = 26{,}214{,}400$$ weights, which is a lot for a board with 42 cells,
but very little compared with the number of positions. Moreover, only a fraction of them is ever used. Because of
gravity, most combinations of eight cell contents cannot occur on a board, and at most 8.1% of the weights can become
different from zero during training. The
[side post on realisable n-tuple states]({% post_url 2026-08-06-counting-realisable-ntuple-states %}) derives this
number. Evaluating a position touches just 400 of the weights, and the gradient of its value is zero for all others.
There are no matrix multiplications at all, and the network is nevertheless able to represent complicated
relationships between the cells of a pattern, since each combination of contents has a weight of its own. What it
cannot represent, apart from the $$\tanh$$, is an interaction between cells which have no pattern in common.

<br>

## Generalization through shared Weights

In a table with one entry per position, learning about one position has no influence on any other. In the n-tuple
network, two positions with the same player to move share a weight whenever some pattern, or its mirror image, reads
the same contents in both of them. Each update therefore also changes the values of positions which look similar in
some part of the board, including positions which have never occurred before. This is the generalization we are after,
and it can be measured. I let the trained agent play 500 games against itself with $$\varepsilon=0.1$$ and determined
how many of the 400 weights of a position had also been used for an earlier position of the same game:

| Distance in moves       |   1 |   2 |   4 |   6 |   8 |  10 |  12 |
| ----------------------- | --: | --: | --: | --: | --: | --: | --: |
| Weights in common       |  0% | 56% | 36% | 23% | 14% |  9% |  5% |

A single stone usually changes two cells, its own one and the one above, which becomes reachable. Two moves thus
affect about four of the 42 cells, but 44% of the weights, because each cell belongs to many patterns. After twelve
moves, only one weight in twenty is still the same. The similarity which the network perceives is therefore a rather
local one.

The zero in the first column is not a measurement artifact. Two consecutive positions differ in the player to move, so
they use different tables and cannot have a single weight in common. A gradient step for one position consequently
leaves the estimates of its direct neighbors in the same game untouched, whereas the positions two, four or six moves
away change along with it. In temporal difference learning, the estimates of later positions serve as the targets for
earlier ones, so this coupling means that the targets move whenever the network learns. This is the problem behind the
target network of {% include series_link.liquid series="connect4-rl" part=6 text="part 6" %}.

<br>

## The ε-greedy Afterstate Policy

The last component turns values into moves. The greedy move leads to the best afterstate from the perspective of the
player to move,

$$
\begin{equation}
a^{\ast}(s) =
\begin{cases}
\arg\max_{a\in\mathcal{A}(s)} V\bigl(f(s,a)\bigr) & \text{if Yellow is to move},\\
\arg\min_{a\in\mathcal{A}(s)} V\bigl(f(s,a)\bigr) & \text{if Red is to move},
\end{cases}
\label{eq:greedy}
\end{equation}
$$

where $$V$$ is replaced by the reward $$r$$ if the move ends the game. With probability $$\varepsilon$$, the agent
plays a uniformly random legal move instead. Exploration is indispensable here. Connect-4 is deterministic, and two
deterministic players would repeat the same game over and over again. The function
[`best_afterstate_values`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/src/techdays26/training.py)
computes both candidates, the greedy and the random move, in one pass over the legal moves. Its central loop has at
most seven iterations, independent of the number of boards:

```python
for mv in board.iter_move_masks(moves_mask):
    active = mv != 0
    # ... stop if no board has a move left; tmp is a copy of board ...
    legal = tmp.play_masks(mv)
    active = active & legal

    r = tmp.reward().to(torch.float32)
    v = net(tmp).to(torch.float32)
    v = v + 1e-4 * torch.randn_like(v)
    val = torch.where(torch.isnan(r), v, r)

    better = (
        torch.where(yellow_to_move, val > best_val, val < best_val) & active
    )
    best_val = torch.where(better, val, best_val)
    best_mv = torch.where(better, mv, best_mv)

    seen = seen + active.to(seen.dtype)
    replace = active & (
        torch.rand((B,), device=dev) < (1.0 / seen.to(torch.float32))
    )
    rand_mv = torch.where(replace, mv, rand_mv)
    rand_val = torch.where(replace, val, rand_val)
```

In iteration $$k$$, the variable `mv` holds the $$k$$-th legal move of each board, or zero if the board has fewer
moves. The method `reward` returns `NaN` for unfinished games, so the line with `isnan` uses the value of the network
while the game is running and the reward when it is over. The tiny random number added to $$v$$ decides between moves
with equal values, which is important at the beginning of the training, when all weights are zero.

The last block draws the random move, and it does so without knowing in advance how many legal moves a board has. The
$$k$$-th move replaces the current candidate with probability $$1/k$$. A particular move $$j$$ out of $$n$$ is the
final choice if it is accepted and none of the later moves replaces it, which happens with probability

\begin{equation}
\frac{1}{j}\prod_{k=j+1}^{n}\Bigl(1-\frac{1}{k}\Bigr) = \frac{1}{j}\cdot\frac{j}{j+1}\cdot\frac{j+1}{j+2}\cdots\frac{n-1}{n} = \frac{1}{n},
\label{eq:reservoir}
\end{equation}

i.e. all moves are equally likely. This technique is known as **reservoir sampling**, and the function `random_moves`
from the beginning of this post works in the same way. On a GPU, the function uses a variant of the loop which first
collects the up to seven afterstates of all boards and then evaluates them in a single call of the network. The choice
of the moves is by far the most expensive part of playing. On the laptop mentioned above, the network chooses about
1,200 moves per second, compared with the millions of random moves in the table further above, so a GPU is worthwhile
mainly because of the network and not because of the game.

#### The Agent before Training

At this point, the agent is complete and can play, although all of its weights are still zero. One might expect it to
be indistinguishable from the random player. It is not, however. In 4,000 games of an untrained network against
itself, without exploration, Yellow won 60% and Red 40%, and the games lasted only 14.0 moves on average, instead of
the 21.3 moves of random play. The reason is the line with `isnan`. A move which completes four in a row has the value
$$+1$$ or $$-1$$, and everything else has a value close to zero, so the agent never misses an immediate win. As a
check, I let one million games be played by a random player which wins whenever it can, without any network, and
obtained the same numbers (60.3%, 39.7% and 14.0 moves). What the untrained agent does not do is defend itself. A
position in which the opponent can win with the next move has the value zero, just like any other. That such positions
are bad, and that those which lead to them are bad as well, is precisely what it has to learn.

#### The Agent after Training

The next figure shows what the same policy does with the weights of the trained agent from part 9. For two positions,
it contains the values of all afterstates, together with the true outcome of each move as computed by
[BitBully](https://github.com/MarkusThill/BitBully). In the upper position, the middle column is already full, so
Yellow has six moves, and only one of them, f, preserves the win. The agent gives it a value of $$+0.40$$, it rates
the only drawing move b close to zero, and all losing moves are clearly negative. In the lower position, it is Red's
turn, and the smallest value belongs to the only move which wins for Red. The ranking of the other moves is not
flawless, though. The agent prefers e with a value of $$+0.36$$, which loses for Red, to g with a value of $$+0.44$$,
which would lead to a draw. For the choice of the move, this makes no difference here, since f is better than both.

{% include figure.liquid
   path="assets/img/2026-07-30-connect4-as-a-reinforcement-learning-problem/afterstate-values.png"
   alt="Two positions and bar charts with the value of each possible move; in both cases the trained agent chooses the only winning move, f."
   class="img-fluid rounded z-depth-1 imgcenter" zoomable=true width="100%"
   caption="Afterstate values of the trained agent in two positions, one with Yellow and one with Red to move. The colors of the bars and the labels below them give the outcome of each move with perfect play of both sides, as computed by BitBully. The dashed circle marks the greedy move, which is the only winning one in both positions. I chose the positions because their moves lead to all three possible outcomes."
%}

Since I picked these two examples, they say little about the general quality of the values. For a fairer impression, I
drew 10,000 positions at random from all 182,383 unfinished positions with eight stones. In 6,292 of them the choice
matters, as not all legal moves lead to the same outcome with perfect play. In 88% of these positions, the greedy move
preserves the best possible outcome, compared with 37% for a random legal move. Many of these positions would never
occur between two sensible players, so this number should not be confused with the playing strength of the agent,
which is the subject of part 9. It does show, however, that its values are useful far beyond the usual lines of play,
and also that they are not free of errors.

The video shows a complete game of the greedy policy against BitBully at full strength. The upper position of the
figure occurs in this game after the eighth move. Yellow's values increase slowly from $$0.30$$ at the first move to
more than $$0.9$$ in the final phase, although the agent looks only one move ahead and BitBully delays its defeat as
long as possible. Yellow completes four in a row with its 21st stone, which is the last one it has.

{% include video.liquid
   path="assets/video/2026-07-30-connect4-as-a-reinforcement-learning-problem-agent-vs-bitbully.mp4"
   class="img-fluid rounded z-depth-1 imgcenter" controls=true loop=true muted=true width="720"
   caption="The trained agent (Yellow) against BitBully at full strength (Red). The bars show the values of all afterstates from which the agent chose its last move, with the greedy move in green. Both players are deterministic in this setting, so there is only this one game: the agent plays without exploration, and BitBully prefers central columns among equally good moves. According to BitBully, each of the agent's 21 moves preserves the win."
%}

You can play against the same agent in your browser in
{% include series_link.liquid series="connect4-rl" part=9 text="part 9" %}. The version used there, and in the
evaluations of that post, additionally avoids moves after which the opponent could win immediately. This rule is not
part of the policy described here, which is the one used during training, where the agent has to discover such
mistakes on its own.

<br>

## Summary and Outlook

We have translated Connect-4 into the language of reinforcement learning and assembled an agent from four components.
The environment stores thousands of games in three tensors and advances all of them with the same bit operations.
Because the consequence of a move is known, the agent evaluates afterstates instead of actions, which leaves fewer
values to be learned and allows one function to serve both players. This function is an n-tuple network, a sum of 400
entries from many small tables which are selected by the contents of eight cells each. Finally, the policy compares
the values of all afterstates, with Yellow maximizing and Red minimizing, and occasionally plays a random move.

The network has some limitations which should be kept in mind. Its patterns are tied to the $$7\times 6$$ board, so
nothing it learns can be transferred to a board of a different size. The patterns are random, and there are probably
better sets. Its weights also do not explain themselves, as the value of a position is spread over 400 small numbers,
none of which has a meaning on its own.

So far, the only thing this agent knows is how to complete four in a row when the opportunity is already there.
{% include series_link.liquid series="connect4-rl" part=8 text="The next part" %} adds the training loop, in which the
agent plays against itself on 50,000 boards and adjusts its weights after each move, and
{% include series_link.liquid series="connect4-rl" part=9 text="part 9" %} shows how far it gets within a few minutes.

<br>

## Source Code

- **Environment, network and policy** —
  [`torch_board.py`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/src/techdays26/torch_board.py),
  [`ntuple_network.py`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/src/techdays26/ntuple_network.py),
  [`ntuples.py`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/src/techdays26/ntuples.py) and
  [`training.py`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/src/techdays26/training.py)
  in the repository [techdays26](https://github.com/MarkusThill/techdays26)
- **Interactive notebook** —
  [`lab2/0_problem_illustration.ipynb`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/lab2/0_problem_illustration.ipynb),
  with widgets for the bitboards, the parallel games, the afterstates and the patterns
- **Experiments, figures and video of this post** — `connect4_environment.py` and `make_connect4_environment_figures.py` in
  `tools/connect4_rl/` in the
  [source of this blog](https://github.com/MarkusThill/MarkusThill.github.io/tree/master/tools/connect4_rl); all numbers are
  stored in `data/post07/numbers.json`
- **Weights of the trained agent** — release
  [ntuple-agent-v1](https://github.com/MarkusThill/techdays26/releases/tag/ntuple-agent-v1) of techdays26
- **BitBully** — [GitHub](https://github.com/MarkusThill/BitBully) · [PyPI](https://pypi.org/project/bitbully/)

<br>

## References

<div class="publications">
{% bibliography --file thesis --cited --group_by none %}
</div>

**Related posts:** [Building Intelligent Agents for Connect-4: Board Representations]({% post_url 2026-01-29-connect-4-board-representations %});
[Counting the Realisable States of an N-Tuple]({% post_url 2026-08-06-counting-realisable-ntuple-states %}).
