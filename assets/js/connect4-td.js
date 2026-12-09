/**
 * The targets of the TD(lambda) training loop of the Connect-4 series (part 8), for the interactive widgets.
 *
 * `target()` follows the ring buffer of the training notebook (`lab2/1_train_ntuple_net.ipynb`) step by step:
 * it starts with the value of the position after the newest move in the buffer and folds the stored values back
 * to the oldest position. Instead of a number it returns the weight of every value, so that the widgets can show
 * where the target comes from. `tools/connect4_rl/check_td_widgets.mjs` compares the results with the targets
 * which the training loop computes.
 */
(function (global) {
  "use strict";

  /** Weights of the values 1, 2, ... moves ahead; `end`: the game ends after this many moves (null: later). */
  function horizonWeights(lam, n, end) {
    const last = end ? Math.min(n + 1, end) : n + 1;
    const w = [];
    for (let j = 1; j < last; j++) w.push((1 - lam) * lam ** (j - 1));
    w.push(lam ** (last - 1));
    return w;
  }

  /**
   * Target of the position after t moves of a stored game.
   *
   * game.values[k]: value of the position after k moves (k < T), game.result: outcome after T moves,
   * game.random[k]: whether move k + 1, made in the position after k moves, was a random one.
   * With `cut`, a target ends at the next position in which a random move was made (the variant
   * "targets end at random moves"); otherwise the loop of the notebook is followed.
   *
   * Returns the target G, the weight of every value (index T: the result), and whether the position
   * takes part in the update (not if its own move was random and did not end the game).
   */
  function target(game, t, lam, n, cut) {
    const T = game.values.length;
    const done = (k) => k + 1 === T; // the move made after k moves ends the game
    const unit = (k) => {
      const w = new Float64Array(T + 1);
      w[k] = 1;
      return w;
    };
    let w = unit(Math.min(t + n + 1, T));
    for (let k = n - 1; k >= 0; k--) {
      const i = t + k;
      if (i >= T) continue; // the board has already started a new game; the result below replaces all of it
      if (cut && i + 1 < T && game.random[i + 1] && !done(i + 1)) w = unit(i + 1);
      if (done(i)) w = unit(T);
      else {
        const mixed = unit(i + 1).map((x, j) => (1 - lam) * x + lam * w[j]);
        w = mixed;
      }
    }
    let G = 0;
    for (let k = 0; k <= T; k++) if (w[k]) G += w[k] * (k === T ? game.result : game.values[k]);
    return { G, weights: w, update: done(t) || !game.random[t] };
  }

  /**
   * A table of values, zero at first, learns from the same game again and again (the thought experiment of part 8).
   * Returns V[r][t], the value of the position after t moves after r replays.
   */
  function replayOneGame(length, reward, lam, n, alpha, replays) {
    const V = [new Array(length).fill(0)];
    for (let r = 0; r < replays; r++) V.push(replayOnce(V[V.length - 1], reward, lam, n, alpha));
    return V;
  }

  function replayOnce(old, reward, lam, n, alpha) {
    const length = old.length;
    return old.map((v, t) => {
      const w = horizonWeights(lam, n, length - t);
      let G = 0;
      w.forEach((x, j) => (G += x * (t + j + 1 < length ? old[t + j + 1] : reward)));
      return v + alpha * (G - v);
    });
  }

  global.C4TD = { horizonWeights, target, replayOneGame, replayOnce };
})(typeof window !== "undefined" ? window : globalThis);
