---
layout: post
series: connect4-rl
series_part: 5
title: "Eligibility Traces & TD(λ)&#58; The Bias–Variance Dial"
modified: 2026-07-02T09:00:51+01:00
categories: [ML, programming]
description: "n-step returns, the λ-return and eligibility traces: how TD(λ) moves between one-step TD and Monte Carlo, how the backward view with eligibility traces follows from the λ-return, and how much the traces sped up the learning of Connect-4 agents with n-tuple networks."
tags: [reinforcement learning, temporal difference learning, eligibility traces, Monte Carlo, Connect-4, AI, python]
thumbnail: assets/img/2026-07-02-eligibility-traces-td-lambda/three-ways.png
giscus_comments: true
toc:
  beginning: true
share: true
date: 2026-07-02T09:00:51+01:00
pretty_table: false
related_posts: true
tabs: true
---

{% include series_connect4_rl.liquid %}

The interactive notebook for this post is
[`lab2/0_problem_illustration.ipynb`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/lab2/0_problem_illustration.ipynb)
in my repository [techdays26](https://github.com/MarkusThill/techdays26). Its sections on n-step returns and TD(λ)
contain the widgets which this post recreates in the browser.

In Connect-4, as in many other board games, the only reward is the result at the end of a game. A learning agent
therefore has to solve what is called the **temporal credit assignment problem**: a single win or loss, which arrives
after up to 42 moves, has to be distributed over all the moves which led to it. In
{% include series_link.liquid series="connect4-rl" part=3 text="part 3" %} we met the two classical answers on the
Frozen Lake. Monte Carlo waits until an episode is over and moves the estimate of each visited state towards the
return which actually followed, whereas TD(0) updates after every single step, with the next reward plus the current
estimate of the next state as its target. Monte Carlo has to wait for the end of each episode and its targets are
noisy, and TD(0) passes information backwards by only one state per update.

TD(λ) {% cite Sutton88 --file thesis %} connects the two methods. A single parameter $$\lambda$$ shifts it continuously
from one-step TD ($$\lambda=0$$) to Monte Carlo ($$\lambda=1$$), and with it the balance between the bias and the
variance of the targets. In my workshop on reinforcement learning, one slide showed the three approaches next to each
other, and this post fills in what lies behind the one in the middle. It follows the derivation in my Master's thesis
{% cite ThillMA15 --file thesis %}, from n-step returns and the λ-return (the forward view) to the **eligibility
traces** (the backward view), which compute the same updates step by step without looking into the future. It closes
with the results of the thesis, in which eligibility traces made the learning of Connect-4 agents with n-tuple networks
1.5 to 2 times faster.

<!--more-->

## Notation

| Symbol                                  | Type       | Description                                                                                                  |
| --------------------------------------- | ---------- | ------------------------------------------------------------------------------------------------------------ |
| $$t,\ k,\ T$$                           | time step  | $$t$$ and $$k$$ count the steps of an episode; the episode ends at step $$T$$                                 |
| $$S_t$$                                 | state      | State at step $$t$$; in Connect-4, the position after a move (the afterstate of part 7)                      |
| $$R_{t+1}$$                             | scalar     | Reward for the step from $$S_t$$ to $$S_{t+1}$$; in Connect-4 zero until the end, then the result of the game |
| $$\gamma$$                              | scalar     | Discount factor, $$0\le\gamma\le1$$; Connect-4 uses $$\gamma=1$$                                              |
| $$\boldsymbol\theta$$                   | vector     | Weights of the value function, e.g. the entries of the look-up tables of an n-tuple network                  |
| $$V_{\boldsymbol\theta}(s)$$            | function   | Estimated value of state $$s$$; written $$V(s)$$ where the weights are fixed                                 |
| $$\nabla_{\boldsymbol\theta}V(S_t)$$    | vector     | Gradient of the value with respect to the weights                                                            |
| $$\alpha$$                              | scalar     | Step size of the weight updates                                                                              |
| $$U_t$$                                 | scalar     | Target for the value of $$S_t$$                                                                              |
| $$G_t$$                                 | scalar     | Return: the discounted sum of all rewards after step $$t$$, equation \eqref{eq:return}                       |
| $$n$$                                   | integer    | Number of rewards in an n-step return                                                                        |
| $$G_{t:t+n}$$                           | scalar     | n-step return, equation \eqref{eq:nstep}                                                                     |
| $$\lambda$$                             | scalar     | Trace-decay parameter, $$0\le\lambda\le1$$                                                                    |
| $$G^\lambda_t$$                         | scalar     | λ-return: weighted average of all n-step returns of step $$t$$, equation \eqref{eq:lambdareturn}             |
| $$h$$                                   | time step  | Horizon of a truncated λ-return; the target of $$S_t$$ uses nothing beyond $$S_h$$                          |
| $$G^\lambda_{t:h}$$                     | scalar     | Truncated λ-return, equation \eqref{eq:truncated}                                                            |
| $$\delta_t$$                            | scalar     | TD error of step $$t$$, equation \eqref{eq:tderror}                                                          |
| $$\mathbf{e}_t$$                        | vector     | Eligibility traces after step $$t$$, one for each weight, equation \eqref{eq:trace}                          |
| $$\varepsilon$$                         | scalar     | Probability of a random move during the training                                                             |

<br>

## Three Ways to the Goal

All methods of this post learn the weights of a value function in the same way. For each visited state $$S_t$$, they
choose a target $$U_t$$, measure the error of the current estimate with the squared loss
$$\tfrac12\big[U_t - V_{\boldsymbol\theta}(S_t)\big]^2$$, and take a step of gradient descent on it, with the target
treated as a constant:

$$
\begin{equation}
\boldsymbol\theta \leftarrow \boldsymbol\theta + \alpha\,\big[U_t - V_{\boldsymbol\theta}(S_t)\big]\,\nabla_{\boldsymbol\theta}V_{\boldsymbol\theta}(S_t).
\label{eq:sgd}
\end{equation}
$$

The methods differ only in the target. The following figure, which I redrew from a slide of my workshop, puts the
three choices next to each other.

{% include figure.liquid
   path="assets/img/2026-07-02-eligibility-traces-td-lambda/three-ways.png"
   alt="Three panels: Monte Carlo uses the complete return, TD(lambda) a weighted average of n-step returns, one-step TD the next reward plus the estimate of the next state; a bar below runs from Monte Carlo to one-step TD."
   class="img-fluid rounded z-depth-1 imgcenter" zoomable=true width="100%"
   caption="Three targets for the value of S_t. Monte Carlo uses the complete return G_t, which is known only at the end of the episode; one-step TD uses the next reward and the estimate of S_{t+1}. TD(λ) averages all n-step returns: the labels below its states give the weights of the returns which end there, and the shading shows them for λ = 0.6. The last weight, λ^(T−t−1), collects all returns which reach the end of the episode. The bar at the bottom is the dial between the two extremes."
%}

The Monte Carlo target is the **return**, the discounted sum of all rewards until the end of the episode,

$$
\begin{equation}
G_t = R_{t+1} + \gamma R_{t+2} + \gamma^2 R_{t+3} + \dots + \gamma^{T-t-1} R_T.
\label{eq:return}
\end{equation}
$$

It is the actual outcome and therefore has no bias. However, every random step until the end of the episode adds to
its variance, and it is known only when the episode is over. The one-step TD target $$R_{t+1} + \gamma
V_{\boldsymbol\theta}(S_{t+1})$$ is available immediately after the step and depends on a single random transition.
In exchange, it relies on the estimate of the next state, which is wrong as long as the agent is still learning, so
that the target is biased. Both methods converge under certain assumptions, and TD methods usually perform slightly
better in practice {% cite Sutton88 SuttonBarto98 --file thesis %}. TD(λ) lies between the two. Its target is a
weighted average of returns of different lengths, and the price for combining the advantages of both methods is the
additional parameter $$\lambda$$.

<br>

## The Credit Assignment Problem

The slowness of one-step TD can be seen in a simple example from my thesis. Assume that an inexperienced agent always
follows the same policy in an environment which gives a reward only at the end of each episode, and that each episode
lasts $$T$$ steps and visits every state only once. After the first episode, the agent receives the final reward and
updates the estimate of $$S_{T-1}$$. During the second episode, the estimates of $$S_{T-1}$$ and $$S_{T-2}$$ change,
and so on, so that $$T-1$$ repetitions of the episode are needed until the reward affects the estimate of $$S_0$$.
For large $$T$$, this makes learning slow. On the other hand, if the agent follows its policy anyway, all states could
receive the final reward at once. It therefore seems reasonable to assign some of the credit for a reward also to
the states which preceded the current one, since they led the agent to where it is. Monte Carlo methods follow this
idea in the extreme, by using the complete return as the target of every visited state. In part 3, the same effect was
visible on the Frozen Lake: on a route of 14 steps, the TD(0) estimate of the start state changed for the first time
in the 14th episode.

The following widget, a JavaScript version of a widget from my workshop notebook, repeats the example for Connect-4.
A table with one value per position, all of them zero at first, learns from a single game which ends with a win and is
replayed over and over. The upper row uses one-step targets and the lower row the truncated λ-return, which a later
section explains. Each cell shows the value of one position, from the empty board on the left to the last position before
the win on the right, and an orange line marks a value of at least 0.5. The slider $$n$$ is the setting `n_truncate`
of the training notebook, which uses the values of the next $$n+1$$ positions. With a step size of 1 and a game of 30
moves, the empty board learns something only in the 30th replay with one-step targets, but already in the fifth with
$$\lambda=0.7$$ and $$n=5$$, the settings of the agent of
{% include series_link.liquid series="connect4-rl" part=8 text="part 8" %}. With the step size 0.5, which the widget
starts with, its value reaches 0.5 after 59 and 21 replays, respectively.

<link rel="stylesheet" href="{{ '/assets/css/connect4-widgets.css' | relative_url }}" />

<div class="c4bb c4td" data-c4-credit></div>

<script src="{{ '/assets/js/connect4-td.js' | relative_url }}"></script>
<script src="{{ '/assets/js/connect4-td-widgets.js' | relative_url }}"></script>

<br>

## n-step Returns

As a first step towards eligibility traces, the target of $$S_t$$ can use the rewards of the next $$n$$ steps and the
estimate of the state reached after them, instead of a single reward and the estimate of the next state. This gives
the **n-step return** {% cite SuttonBarto98 --file thesis %}

$$
\begin{equation}
G_{t:t+n} = \sum_{i=1}^{n}\gamma^{i-1}R_{t+i} \;+\; \gamma^{n}\,V(S_{t+n}),
\label{eq:nstep}
\end{equation}
$$

which consists of the observed rewards and the discounted estimate of the remaining ones. Any $$n\ge1$$ can be chosen.
For $$n=1$$, equation \eqref{eq:nstep} is the one-step target of TD(0), and every $$n\ge T-t$$ gives the complete
return \eqref{eq:return} of Monte Carlo, since an episode has no rewards after its end and the value of the final
state is zero. In Connect-4, nothing is discounted and only the last move of a game is rewarded, so that the sum
collapses. The n-step return of a position is then simply the estimate of the position $$n$$ moves later, or the
result of the game if it ends before:

| Length                 | n-step return $$G_{t:t+n}$$ | Character                                                          |
| ---------------------- | --------------------------- | ------------------------------------------------------------------ |
| $$n=1$$                | $$V(S_{t+1})$$              | one-step TD: relies heavily on the current estimate                |
| $$1<n<T-t$$            | $$V(S_{t+n})$$              | in between                                                         |
| $$n\ge T-t$$           | $$R_T$$                     | Monte Carlo: the actual result of the game                         |

The length $$n$$ controls the balance between the two sources of error from above. A short return relies heavily on
the current estimate, which may be wrong, and has a large bias but a small variance. A long return contains more of
what actually happened in the game. It is less biased, but every further step adds randomness, so that its variance is
larger.

<br>

## The λ-Return

Instead of choosing a single length $$n$$, we can also average over the n-step returns of all lengths, as long as the
weights of the average add up to one. One particular average is the **λ-return** {% cite SuttonBarto98 --file thesis %},
the target of the forward view of TD(λ):

$$
\begin{equation}
G^\lambda_t = (1-\lambda)\sum_{n=1}^{\infty}\lambda^{n-1}\,G_{t:t+n}.
\label{eq:lambdareturn}
\end{equation}
$$

Each n-step return receives a factor of $$\lambda$$ less weight than the one before. Since the geometric series
$$\sum_{n\ge1}\lambda^{n-1}$$ adds up to $$(1-\lambda)^{-1}$$, the leading factor $$1-\lambda$$ normalises the weights.
In an episode which ends at step $$T$$, all n-step returns with $$n\ge T-t$$ are equal to the return $$G_t$$, so that
the infinite sum becomes a finite one plus a single term which collects the remaining weight:

$$
\begin{equation}
G^\lambda_t = (1-\lambda)\sum_{n=1}^{T-t-1}\lambda^{n-1}\,G_{t:t+n} \;+\; \lambda^{T-t-1}\,G_t.
\label{eq:lambdafinite}
\end{equation}
$$

For $$\lambda=0$$, only the one-step return is left, and for $$\lambda=1$$, all weight is on the complete return.
Without the end of the episode, the average length of the returns would be $$\sum_n n(1-\lambda)\lambda^{n-1} =
1/(1-\lambda)$$ steps, i.e. two steps for $$\lambda=0.5$$ and ten steps for $$\lambda=0.9$$. The next widget recreates two widgets of my workshop notebook, which show the weights for different
values of $$\lambda$$. The second slider, the horizon $$h-t$$, belongs to the next section and can be left at its
maximum for now. The third slider lets the episode end after a given number of steps, so that the complete return
receives the rest of the weight, which for large values of $$\lambda$$ can be larger than the weights before it.

<div class="c4bb c4td" data-c4-lambda-weights data-terms="returns" data-lambda="0.6" data-horizon="20"></div>

With the λ-return as the target, the update \eqref{eq:sgd} becomes

$$
\begin{equation}
\boldsymbol\theta \leftarrow \boldsymbol\theta + \alpha\,\big[G^\lambda_t - V_{\boldsymbol\theta}(S_t)\big]\,\nabla_{\boldsymbol\theta}V_{\boldsymbol\theta}(S_t).
\label{eq:forward}
\end{equation}
$$

The problem with this formulation is that it is acausal: the λ-return of step $$t$$ requires rewards and states which
lie in the future. One way around this is to wait until the episode is over and then to apply the updates of all its
states at once (an offline update), with the weights which were used during the episode:

$$
\begin{equation}
\Delta\boldsymbol\theta = \alpha\sum_{t=0}^{T-1}\big[G^\lambda_t - V(S_t)\big]\,\nabla_{\boldsymbol\theta}V(S_t).
\label{eq:offline}
\end{equation}
$$

This, however, brings back the main drawback of Monte Carlo, since nothing is learned while the episode is running.
The next two sections describe two ways out: stopping the look into the future after a fixed number of steps, and
turning the computation around.

<br>

## The Truncated λ-Return

The first way out is used by the agent of parts 8 and 9. The **truncated λ-return** with the horizon $$h>t$$ uses only
the rewards and estimates up to $$S_h$$ and gives the weight of all longer returns to the longest one which is still
available {% cite SuttonBarto18 --file thesis %}:

$$
\begin{equation}
G^\lambda_{t:h} = (1-\lambda)\sum_{n=1}^{h-t-1}\lambda^{n-1}\,G_{t:t+n} \;+\; \lambda^{h-t-1}\,G_{t:h}.
\label{eq:truncated}
\end{equation}
$$

If the episode ends before $$h$$, equation \eqref{eq:truncated} is the same as equation \eqref{eq:lambdafinite}.
Otherwise, there is one important difference: for $$\lambda=1$$, the truncated λ-return is the $$(h-t)$$-step return,
which still ends with an estimate, and not the Monte Carlo return. The target of $$S_t$$ is complete $$h-t$$ steps
later, so that the update can take place while the game is still running. In Connect-4, the n-step returns are the
values of the positions a few moves ahead. The training loop of my workshop therefore keeps the values of the most
recent positions of each game in a ring buffer and folds them into the target of the oldest position as soon as the
buffer is full or the game has ended. My workshop notebook illustrates this as follows, with $$k=h-t$$ values ahead of
the position $$S_t$$:

```text
step:      t      t+1     t+2       t+3      …    t+k
value:     V₀     V₁      V₂        V₃       …    Vₖ

target for V₀:  (1−λ)·V₁ + (1−λ)·λ·V₂ + (1−λ)·λ²·V₃ + … + λᵏ⁻¹·Vₖ
```

If the game ends within the window, the result of the game takes the place of the value at the end. With
$$\lambda=0.7$$ and the setting `n_truncate=5` of the training notebook, the buffer holds $$k=6$$ values ahead of a
position, which receive the weights 0.300, 0.210, 0.147, 0.103, 0.072 and 0.168. Part 8 shows the code which folds
them up. If the horizon $$h-t$$ is reduced in the widget above, the last bar shows the weight $$\lambda^{h-t-1}$$ of
the longest return.

The next widget, a JavaScript version of the widgets for n-step returns and TD steps of my workshop notebook, computes
these targets for eight games which the trained agent of part 9 played against itself. Part 8 uses the same widget.
The upper part shows the values of all positions of a game, and the bars in the lower part show with which weights
they enter the target of the selected position. The slider $$n$$ is again `n_truncate`, so that the target looks
$$n+1$$ moves ahead, and for $$\lambda=1$$ it is the $$(n+1)$$-step return. Positions in which a random move was made
are not updated, for reasons which the next sections explain, and the checkbox lets the targets end at the next random
move, which corresponds to resetting the traces.

<div class="c4bb c4td" data-c4-td-game data-no-example data-games="{{ '/assets/data/2026-08-13-self-play-td-lambda-training-loop/selfplay-games.json' | relative_url }}"></div>

<br>

## From the Forward to the Backward View

The second way out turns the computation around. Instead of looking forward from each state to the rewards which
follow it, each error which occurs is sent backwards to the states which preceded it. Sutton and Barto describe both
views and show that they are equivalent for offline updates {% cite SuttonBarto98 --file thesis %}, but they do not
show how to arrive at the backward view when starting from the forward view \eqref{eq:forward}. The following
derivation from the appendix of my thesis does this, along the lines of their proof of the equivalence. The weights
stay fixed during the episode, as in the offline update \eqref{eq:offline}, so that I write $$V$$ for
$$V_{\boldsymbol\theta}$$. Furthermore, the episode is extended beyond its end with rewards and values of zero, which
allows all sums to run to infinity.

The first step splits the λ-return \eqref{eq:lambdareturn} into the part which consists of rewards and the part which
consists of estimates. With equation \eqref{eq:nstep}, it reads

$$
\begin{equation}
G^\lambda_t = (1-\lambda)\sum_{n=1}^{\infty}\lambda^{n-1}\sum_{i=1}^{n}\gamma^{i-1}R_{t+i}
\;+\; (1-\lambda)\sum_{n=1}^{\infty}\lambda^{n-1}\gamma^{n}\,V(S_{t+n}).
\label{eq:split}
\end{equation}
$$

The double sum of the rewards can be simplified with the identity

$$
\begin{equation}
\sum_{n=1}^{m}\sum_{i=1}^{n}a_{ni} = \sum_{i=1}^{m}\sum_{n=i}^{m}a_{ni},
\label{eq:identity}
\end{equation}
$$

which only changes the order in which the elements $$a_{ni}$$ with $$i\le n$$ are added up (for $$m\to\infty$$, the
sums have to converge, which they do here for $$\lambda<1$$). With the geometric series
$$\sum_{n=i}^{\infty}\lambda^{n-1} = \lambda^{i-1}/(1-\lambda)$$, we obtain

$$
\begin{equation}
\begin{split}
(1-\lambda)\sum_{n=1}^{\infty}\lambda^{n-1}\sum_{i=1}^{n}\gamma^{i-1}R_{t+i}
&= (1-\lambda)\sum_{i=1}^{\infty}\gamma^{i-1}R_{t+i}\sum_{n=i}^{\infty}\lambda^{n-1} \\
&= (1-\lambda)\sum_{i=1}^{\infty}\gamma^{i-1}R_{t+i}\,\frac{\lambda^{i-1}}{1-\lambda}
= \sum_{i=1}^{\infty}(\gamma\lambda)^{i-1}R_{t+i}.
\end{split}
\label{eq:rewardpart}
\end{equation}
$$

The second sum of equation \eqref{eq:split} can be rearranged by multiplying out the factor $$1-\lambda$$:

$$
\begin{equation}
(1-\lambda)\sum_{n=1}^{\infty}\lambda^{n-1}\gamma^{n}V(S_{t+n})
= \sum_{n=1}^{\infty}(\gamma\lambda)^{n-1}\big[\gamma V(S_{t+n}) - \gamma\lambda V(S_{t+n})\big].
\label{eq:valuepart}
\end{equation}
$$

Inserting both parts back into equation \eqref{eq:split} gives a single sum over the steps after $$t$$:

$$
\begin{equation}
G^\lambda_t = \sum_{n=1}^{\infty}(\gamma\lambda)^{n-1}\big[R_{t+n} + \gamma V(S_{t+n}) - \gamma\lambda V(S_{t+n})\big].
\label{eq:combined}
\end{equation}
$$

The update \eqref{eq:forward} needs the difference between the λ-return and the current estimate. If we write
$$V(S_t)$$ as $$(\gamma\lambda)^0V(S_{t+0})$$ and move it into the sum, each term $$-\gamma\lambda V(S_{t+n})$$ with the
factor $$(\gamma\lambda)^{n-1}$$ joins the next term of the sum, where it becomes $$-V(S_{t+n})$$ with the factor
$$(\gamma\lambda)^{n}$$:

$$
\begin{equation}
G^\lambda_t - V(S_t) = \sum_{n=1}^{\infty}(\gamma\lambda)^{n-1}\big[R_{t+n} + \gamma V(S_{t+n}) - V(S_{t+n-1})\big]
= \sum_{k=t}^{\infty}(\gamma\lambda)^{k-t}\,\delta_k.
\label{eq:errorsum}
\end{equation}
$$

The terms in the brackets are the ordinary **TD errors** of TD(0),

$$
\begin{equation}
\delta_k = R_{k+1} + \gamma V(S_{k+1}) - V(S_k),
\label{eq:tderror}
\end{equation}
$$

and the last step of equation \eqref{eq:errorsum} only renames the index, $$k=t+n-1$$. The error of the forward view is
therefore the sum of all TD errors from step $$t$$ on, discounted by $$\gamma\lambda$$ per step. Inserting this into the
offline update \eqref{eq:offline} and exchanging the two sums with the identity \eqref{eq:identity} once more gives

$$
\begin{equation}
\begin{split}
\Delta\boldsymbol\theta &= \alpha\sum_{t=0}^{T-1}\,\sum_{k=t}^{T-1}(\gamma\lambda)^{k-t}\,\delta_k\,\nabla_{\boldsymbol\theta}V(S_t) \\
&= \alpha\sum_{k=0}^{T-1}\delta_k\sum_{t=0}^{k}(\gamma\lambda)^{k-t}\,\nabla_{\boldsymbol\theta}V(S_t) \\
&= \alpha\sum_{k=0}^{T-1}\delta_k\,\mathbf{e}_k,
\end{split}
\label{eq:swap}
\end{equation}
$$

where the sums end at $$T-1$$ because all TD errors after the end of the episode are zero. The vector

$$
\begin{equation}
\mathbf{e}_k = \sum_{t=0}^{k}(\gamma\lambda)^{k-t}\,\nabla_{\boldsymbol\theta}V(S_t)
= \gamma\lambda\,\mathbf{e}_{k-1} + \nabla_{\boldsymbol\theta}V(S_k), \qquad \mathbf{e}_{-1} = \mathbf{0},
\label{eq:trace}
\end{equation}
$$

contains one **eligibility trace** for each weight. Every step adds the gradient of the current state and lets all
traces decay by the factor $$\gamma\lambda$$, so that the influence of later events on a weight decreases
exponentially with the time since it was active. The sum \eqref{eq:swap} no longer needs any future information, and
each of its terms can be applied as soon as the TD error of its step is known:

$$
\begin{equation}
\boldsymbol\theta_{t+1} = \boldsymbol\theta_t + \alpha\,\delta_t\,\mathbf{e}_t.
\label{eq:tdlambda}
\end{equation}
$$

Together, the equations \eqref{eq:tderror}, \eqref{eq:trace} and \eqref{eq:tdlambda} form the **TD(λ)** algorithm
{% cite Sutton88 --file thesis %}. For $$\lambda=0$$, the trace contains only the current gradient, and the update is
that of TD(0). For $$\lambda=1$$ and $$\gamma=1$$, all states of the episode keep their full trace, and the sum of the
updates is the offline Monte Carlo update.

The derivation holds for offline updates, in which the weights change only at the end of an episode. If the update
\eqref{eq:tdlambda} is applied after every step (online), the estimates in the TD errors change during the episode, and
the two views are only approximately equal. The difference is small if the step size is small, and the online version
has the advantage that the agent can already avoid or seek out certain states during the episode in which it learned
about them. For an n-tuple network, the gradient of a position is non-zero only for the weights which the position
activates, so that most traces are zero at any time.

<br>

## Replacing and Resetting Traces

The traces of equation \eqref{eq:trace} are called **accumulating traces**, since a weight which is active in many
steps adds up a new gradient each time. This can become a problem if the same states are visited many times during an
episode. Consider an agent which selects the same wrong state many times during an episode, but nevertheless receives a
good final reward because it selects a correct state later on. With accumulating traces, the wrong state then most
likely receives more credit for the reward than the correct one, which can slow down the learning. In many board games,
including Connect-4, a position cannot be visited twice in a game, but an n-tuple network generalises, and the same
weights can be active in many positions of a game. Singh and Sutton {% cite Singh96 --file thesis %} proposed
**replacing traces** for this case. Each time a weight is active, its trace is set to the current gradient instead of
adding the gradient to it, while the traces of inactive weights decay as before.

A second question concerns the random moves which are needed for exploration. After a random move, the value of the
new position is usually not a good target for the previous one, and the weight update is skipped. For the traces, my
thesis considered two options: leaving them unchanged, or **resetting** all of them to zero after a random move. With
high exploration rates, both options can weaken the effect of the traces considerably. The following figure from the
thesis shows how the trace of a single weight evolves in the different variants.

{% include figure.liquid
   path="assets/img/2026-07-02-eligibility-traces-td-lambda/trace-variants.png"
   alt="Three time lines: isolated activations of a weight, an accumulating trace that is reset at a random move, and a replacing trace."
   class="img-fluid rounded z-depth-1 imgcenter" zoomable=true width="60%"
   caption="Variants of the eligibility trace of a single weight over time. a: without traces (λ = 0), the weight is only active at isolated steps; the dotted line marks a random move. b: accumulating trace, reset at the random move. c: replacing trace, this time without reset at the random move."
%}

<br>

## TD(λ) for Board Games

With these options, the training of a Connect-4 agent by self-play takes the form of the following algorithm, which I
used in my thesis, based on the algorithm of Konen and Bartz-Beielstein {% cite Konen08 --file thesis %}. It describes
a single training game. The weights are initialised with random values before the first game and carried over from one
game to the next, whereas the traces start anew with each game. The agent plays both sides, with $$p=+1$$ for the first
player (Yellow) and $$p=-1$$ for the second. The option REP selects replacing traces, the option RES resetting traces:

```text
s[0] ← the empty board;  p ← +1
e ← ∇V(s[0])                            # initial eligibility traces
for t = 0, 1, 2, … while s[t] is not final:
    V_old ← V(s[t])
    draw q uniformly from [0, 1]
    if q < ε:                           # explorative move
        s[t+1] ← a random afterstate of s[t]
        if RES: e ← 0
    else:                               # greedy move
        s[t+1] ← the afterstate s' of s[t] which maximises
                     p · R(s')              if s' is final
                     p · (V(s') + R(s'))    otherwise
    δ ← R(s[t+1]) + γ · V(s[t+1]) − V_old   # TD error
    if q ≥ ε or s[t+1] is final:
        θ ← θ + α · δ · e               # weight update
    for every weight i:                 # traces, with the updated weights
        Δe[i] ← ∂V(s[t+1]) / ∂θ[i]
        if REP and weight i is active in s[t+1]:
            e[i] ← Δe[i]
        else:
            e[i] ← γ · λ · e[i] + Δe[i]
    p ← −p                              # the other player moves next
```

The greedy move maximises the expected result for the player to move, since the value always takes the view of the
first player. Random moves are generally not optimal, and the update after them is skipped, except if they end the
game. A move to a final state is assumed to be optimal, since it either completes four in a row or fills the last free
cell of the board. Part 8 uses the same rule and discusses it in more detail.

The traces seem to require a second vector of the same size as the weights. For the n-tuple networks of my thesis,
with 70 tuples of length 8 and one look-up table per player, these were $$4^8\cdot70\cdot2 = 9{,}175{,}040$$ weights,
of which a position activates only 140 (the 70 states of the tuples and their mirrored counterparts). Even a game of
42 moves touches at most 5,880 weights, i.e. 0.06% of the network. It is therefore sufficient to store only the
non-zero traces. I kept them in a self-balanced binary tree, sorted by the index of the weight, and measured that on
average only about 1,800 traces were active during a game, about 5,000 times fewer than a full vector.

<br>

## Eligibility Traces in Connect-4

The results in this section are historical. They come from the experiments of my thesis in 2015, which ran on a CPU
and are not directly comparable to the GPU runs of
{% include series_link.liquid series="connect4-rl" part=9 text="part 9" %}. The agents learned with the algorithm
above, with n-tuple networks of 70 tuples of length 8 and $$\varepsilon=0.1$$. Every 10,000 training games, an agent
played 200 games as the first player against a perfect Minimax player, which varied its moves in the opening, and the
**success rate** is the average score of these games (1 for a win, 0.5 for a draw and 0 for a loss).

Without eligibility traces, the agents needed 565,000 training games until the success rate crossed 80% for the first
time (median of 20 runs). With accumulating traces and $$\lambda=0.5$$, they needed 370,000 games, and with resetting
and replacing traces and $$\lambda=0.8$$ only 305,000. Overall, eligibility traces made the learning 1.5 to 2 times
faster in my thesis. In a sweep over $$\lambda$$ from 0 to 1, values between 0.4 and 0.7 worked best, whereas for
$$\lambda\ge0.9$$ the training broke down completely. The most likely reason is the exploration: random moves create
sequences of moves which are not optimal, and with traces which decay slowly, the resulting wrong rewards are projected
too far back to earlier states. An experiment with resetting traces and $$\lambda=0.9$$ confirmed this, since it
learned about as well as accumulating traces with $$\lambda=0.8$$.

The final strength behaved differently. Accumulating traces raised the final success rate from 90.6% to 92.3%, whereas
the agents with resetting and replacing traces stayed at 90.6%. My assumption in the thesis was that accumulating
traces also pass some credit back over a random move, which tells the positions before it that their values are less
certain than they seem, as long as $$\lambda$$ is small enough that this credit is strongly discounted.

In our paper on eligibility traces for Connect-4 {% cite Thill14 --file thesis %}, we pointed out one reason in
particular why the traces help so much with n-tuple networks. Their activation is very sparse, since each position
activates only about 0.02% ($$\approx 2\cdot70/650{,}000$$) of the weights which are ever active. With eligibility
traces, more weights can learn in parallel from a given reward, or in other words, a weight can learn during a larger
fraction of all steps. If its individual updates are correlated, it learns faster, and if they are not, the net change
of the weight remains small.

<br>

## Eligibility Traces and the Training Loop of Part 8

The agent of parts 8 and 9 does not use eligibility traces. It plays 50,000 games in parallel on a GPU, and part 8
explains why the truncated forward view of equation \eqref{eq:truncated} is the more convenient choice there: a trace
would have to be stored for each game and each weight which it has touched, whereas the forward view only needs the
last few values of each game. The value $$\lambda=0.7$$ of its training notebook lies at the upper end of the range
which worked best in my thesis. Like the algorithm above, the training loop skips the updates which belong to random
moves unless they end the game. The values of the positions after a random move still enter the targets of the
positions before it, which corresponds to traces that are not reset. Part 8 discusses this rule and the alternative of
targets which end at the next random move in more detail.

<br>

## Summary

The λ-return averages n-step returns of all lengths with geometrically decreasing weights, and the parameter
$$\lambda$$ moves the target from the one-step return of TD(0), which is biased by the current estimates, to the
complete return of Monte Carlo, which has a large variance and is known only at the end of an episode. Since the
λ-return looks into the future, it cannot be computed while an episode is running. There are two ways around this.
The truncated λ-return stops after a fixed number of steps, which is what the agent of parts 8 and 9 does with a
horizon of six moves. Eligibility traces turn the computation around, and the derivation from my thesis shows that the
sum of the forward updates of an episode is the same as the sum of the TD errors, each multiplied by a trace which
collects the decaying gradients of the earlier states. The two views are exactly equal only for offline updates, and
approximately equal for small step sizes otherwise.

In the experiments of my thesis, eligibility traces made the n-tuple agents for Connect-4 learn 1.5 to 2 times faster,
with the best results for $$\lambda$$ between 0.4 and 0.7. Larger values failed because random moves sent misleading
rewards too far back, unless the traces were reset after random moves. Replacing and resetting traces made the agents
learn fastest, whereas accumulating traces gave the strongest final agents.

<br>

## Source Code

- **Interactive notebook** —
  [`lab2/0_problem_illustration.ipynb`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/lab2/0_problem_illustration.ipynb)
  in the repository [techdays26](https://github.com/MarkusThill/techdays26), sections on n-step returns and TD(λ), with
  the widgets for the credit assignment (`gui_credit_assignment.py`), the weights of the λ-return (`gui_lambda.py`,
  `gui_lambda_decay.py`) and the targets in self-play games (`gui_nstep.py`, `gui_td_step.py`), which the three widgets
  of this post recreate
- **Training notebook** —
  [`lab2/1_train_ntuple_net.ipynb`](https://github.com/MarkusThill/techdays26/blob/520006a4cbe7ba8d97e635da4790f27d2518db5b/lab2/1_train_ntuple_net.ipynb),
  with the truncated λ-return of the Connect-4 agent (explained in part 8)
- **Widgets of this post** — `connect4-td.js` and `connect4-td-widgets.js` in
  [`assets/js/`](https://github.com/MarkusThill/MarkusThill.github.io/tree/master/assets/js), shared with part 8
- **Figures of this post** — `make_td_lambda_figures.py` in `tools/connect4_rl/` in the
  [source of this blog](https://github.com/MarkusThill/MarkusThill.github.io/tree/master/tools/connect4_rl), which redraws
  the workshop slide and converts the figures of the thesis
- **Master's thesis** —
  [PDF](http://www.gm.fh-koeln.de/~konen/research/PaperPDF/MT-Thill2015-final.pdf) {% cite ThillMA15 --file thesis %};
  as a side note, the Java implementation of its agents with eligibility traces is
  [`TDSAgent.java`](https://github.com/MarkusThill/Connect-Four/blob/2a58844594ac022846385dd3ddc8bbbf0a26eae5/CFour/src/nTupleTD/TDSAgent.java)
  in my repository Connect-Four

<br>

## References

<div class="publications">
{% bibliography --file thesis --cited --group_by none %}
</div>

---

_The derivation, the algorithm and the results in this post are adapted from my
[Master's thesis](http://www.gm.fh-koeln.de/~konen/research/PaperPDF/MT-Thill2015-final.pdf), and the overview of the
three targets from my workshop on reinforcement learning, whose notebooks are in
[techdays26](https://github.com/MarkusThill/techdays26)._
