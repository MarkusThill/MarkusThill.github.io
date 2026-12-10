/**
 * Interactive widgets of parts 5 and 8 of the reinforcement-learning series (TD(lambda) and its training loop).
 *
 *   <div class="c4bb c4td" data-c4-lambda-weights></div>      weights of the truncated lambda-return
 *   <div class="c4bb c4td" data-c4-credit></div>              a table of values learns from one replayed game
 *   <div class="c4bb c4td" data-c4-td-game data-games="…"></div>  targets in stored self-play games
 *
 * All computations are in `connect4-td.js`, which `tools/connect4_rl/check_td_widgets.mjs` compares with the
 * training loop. The widgets are recreations of the ipywidgets `gui_lambda`, `gui_lambda_decay`,
 * `gui_credit_assignment`, `gui_nstep` and `gui_td_step` of the techdays26 notebook `lab2/0_problem_illustration.ipynb`.
 */
(function () {
  "use strict";

  if (typeof document === "undefined") return;
  const TD = window.C4TD;
  const SVG = "http://www.w3.org/2000/svg";
  const LETTERS = "abcdefg";
  const fmt = (x, d = 3) => x.toFixed(d).replace("-", "−");
  const signed = (x, d = 3) => (x >= 0 ? "+" : "−") + Math.abs(x).toFixed(d);
  const factor = (x) => (x < 0 ? `(${fmt(x)})` : fmt(x));
  const round3 = (x) => Math.round(x * 1000) / 1000;

  // Width of a chart in SVG units: its width in pixels (within limits), so that the text keeps its size on small screens.
  function chartWidth(svg) {
    const w = Math.round(svg.getBoundingClientRect().width);
    return w ? Math.min(Math.max(w, 300), 760) : 640;
  }

  function redrawOnResize(svg, redraw) {
    if (typeof ResizeObserver === "undefined") return;
    let drawn = chartWidth(svg);
    new ResizeObserver(() => {
      const w = chartWidth(svg);
      if (w !== drawn) {
        drawn = w;
        redraw();
      }
    }).observe(svg);
  }

  function el(tag, attrs = {}, parent = null, text = null) {
    const node = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (text !== null) node.textContent = text;
    if (parent) parent.appendChild(node);
    return node;
  }

  function slider(label, min, max, step, value, unit = "") {
    return `<label class="c4td-slider">${label}
      <input type="range" min="${min}" max="${max}" step="${step}" value="${value}" />
      <output></output>${unit}</label>`;
  }

  // ---------------------------------------------------------------------------------------------------------------
  // 1. Weights of the truncated lambda-return
  // ---------------------------------------------------------------------------------------------------------------
  // data-terms="returns" (part 5) labels the bars as n-step returns of an episode; the default (part 8) as values of
  // positions a number of moves ahead. The weights are the same.
  const TERMS = {
    values: {
      sizeLabel: "n",
      size: (root) => [0, 12, root.dataset.n || 5],
      toN: (v) => v,
      endLabel: "game ends after",
      unit: (k) => `${k} move${k > 1 ? "s" : ""}`,
      legend: "(1 − λ) λ<sup>j−1</sup>: value of the network j moves ahead",
      what: (j, isEnd) => (isEnd ? "the result of the game" : `the value ${j} move${j > 1 ? "s" : ""} ahead`),
      tick: (j, isEnd) => (isEnd ? "result" : String(j)),
      axis: "moves ahead j",
      rest: (k, isEnd) => (isEnd ? "the result of the game" : `the value ${k} moves ahead`),
      mean: (m) => `On average, the target looks ${m} moves ahead`,
      ends: { 0: " (λ = 0: one-step targets, TD(0)).", 1: " (λ = 1: all weight on the most distant value)." },
    },
    returns: {
      sizeLabel: "horizon h − t",
      size: (root) => [1, 20, root.dataset.horizon || 8],
      toN: (v) => v - 1,
      endLabel: "episode ends after",
      unit: (k) => `${k} step${k > 1 ? "s" : ""}`,
      legend: "(1 − λ) λ<sup>n−1</sup>: weight of the n-step return G<sub>t:t+n</sub>",
      what: (j, isEnd) => (isEnd ? "the complete return G_t" : `the ${j}-step return`),
      tick: (j, isEnd) => (isEnd ? "Gₜ" : String(j)),
      axis: "length n of the n-step return",
      rest: (k, isEnd) => (isEnd ? "the complete return Gₜ" : `the ${k}-step return`),
      mean: (m) => `On average, the return is ${m} steps long`,
      ends: { 0: " (λ = 0: the one-step target of TD(0)).", 1: " (λ = 1: all weight on the longest return)." },
    },
  };

  function buildWeights(root) {
    const terms = TERMS[root.dataset.terms] || TERMS.values;
    const [sizeMin, sizeMax, sizeValue] = terms.size(root);
    root.innerHTML = `
      <div class="c4bb-controls c4td-sliders">
        ${slider("λ", 0, 1, 0.01, root.dataset.lambda || 0.7)}
        ${slider(terms.sizeLabel, sizeMin, sizeMax, 1, sizeValue)}
        ${slider(terms.endLabel, 1, terms.toN(+sizeValue) + 2, 1, terms.toN(+sizeValue) + 2)}
      </div>
      <svg class="c4td-chart" role="img" aria-label="Weights of the truncated lambda-return"></svg>
      <div class="c4bb-legend">
        <span><i class="c4bb-sw c4td-estimate"></i>${terms.legend}</span>
        <span><i class="c4bb-sw c4td-rest"></i><span data-role="rest"></span></span>
      </div>
      <p class="c4td-readout" aria-live="polite"></p>`;
    const [lamIn, nIn, endIn] = root.querySelectorAll("input");
    const outputs = root.querySelectorAll("output");
    const svg = root.querySelector("svg");

    function render() {
      const lam = +lamIn.value;
      const n = terms.toN(+nIn.value);
      endIn.max = n + 2; // n + 2: the game (episode) does not end within the window
      const end = +endIn.value <= n + 1 ? +endIn.value : null;
      outputs[0].textContent = lam.toFixed(2);
      outputs[1].textContent = nIn.value;
      outputs[2].textContent = end ? terms.unit(end) : `≥ ${terms.unit(n + 2)}`;
      const w = TD.horizonWeights(lam, n, end);

      svg.replaceChildren();
      const VW = chartWidth(svg),
        VH = VW < 480 ? 210 : 250;
      svg.setAttribute("viewBox", `0 0 ${VW} ${VH}`);
      const L = 46,
        R = 12,
        T = 18,
        B = 42,
        W = VW - L - R,
        H = VH - T - B;
      const y = (v) => T + H * (1 - v);
      for (const g of [0, 0.25, 0.5, 0.75, 1]) {
        el("line", { x1: L, x2: L + W, y1: y(g), y2: y(g), class: "c4td-grid" }, svg);
        el("text", { x: L - 8, y: y(g) + 4, class: "c4td-tick", "text-anchor": "end" }, svg, g.toFixed(2));
      }
      const slot = W / Math.max(w.length, 6);
      const bw = Math.min(46, slot * 0.7);
      w.forEach((v, j) => {
        const cx = L + slot * (j + 0.5);
        const last = j === w.length - 1;
        const bar = el(
          "rect",
          { x: cx - bw / 2, y: y(v), width: bw, height: Math.max(H * v, 0.5), rx: 3, class: last ? "c4td-rest" : "c4td-estimate" },
          svg
        );
        el("title", {}, bar, `weight of ${terms.what(j + 1, last && end)}: ${v.toFixed(4)}`);
        if (slot >= 36) el("text", { x: cx, y: y(v) - 5, class: "c4td-label", "text-anchor": "middle" }, svg, v.toFixed(3));
        el("text", { x: cx, y: T + H + 17, class: "c4td-tick", "text-anchor": "middle" }, svg, terms.tick(j + 1, last && end));
      });
      el("text", { x: L + W / 2, y: VH - 4, class: "c4td-axis", "text-anchor": "middle" }, svg, terms.axis);

      root.querySelector('[data-role="rest"]').textContent =
        `λ${superscript(w.length - 1)} = ${w[w.length - 1].toFixed(3)}: ` + `the rest of the weight goes to ${terms.rest(w.length, Boolean(end))}`;
      const mean = w.reduce((a, v, j) => a + (j + 1) * v, 0);
      root.querySelector(".c4td-readout").textContent =
        `The weights add up to ${w.reduce((a, v) => a + v, 0).toFixed(3)}. ` + terms.mean(mean.toFixed(2)) + (terms.ends[lam] || ".");
    }

    root.querySelectorAll("input").forEach((i) => i.addEventListener("input", render));
    render();
    redrawOnResize(svg, render);
  }

  function superscript(k) {
    const map = { 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹" };
    return String(k)
      .split("")
      .map((c) => map[c])
      .join("");
  }

  // ---------------------------------------------------------------------------------------------------------------
  // 2. Credit assignment: a table of values learns from one replayed game
  // ---------------------------------------------------------------------------------------------------------------
  function buildCredit(root) {
    root.innerHTML = `
      <div class="c4bb-controls">
        <button type="button" data-act="once">Replay once</button>
        <button type="button" data-act="play">Play</button>
        <button type="button" data-act="reset">Reset</button>
        <span class="c4bb-hint" data-role="count" aria-live="polite"></span>
      </div>
      <div class="c4bb-controls c4td-sliders">
        ${slider("λ", 0, 1, 0.05, 0.7)}
        ${slider("n", 0, 10, 1, 5)}
        ${slider("step size", 0.1, 1, 0.05, 0.5)}
        ${slider("moves in the game", 8, 42, 1, 30)}
      </div>
      <div class="c4td-rows"></div>
      <div class="c4bb-legend">
        <span><i class="c4bb-sw c4td-scale"></i>value of the position, from 0 (empty) to 1 (filled)</span>
        <span><i class="c4bb-sw c4td-half"></i>value of at least 0.5</span>
        <span>left: empty board; right: the last position before the win</span>
      </div>`;
    const inputs = root.querySelectorAll("input");
    const outputs = root.querySelectorAll("output");
    const rowsEl = root.querySelector(".c4td-rows");
    const countEl = root.querySelector('[data-role="count"]');
    const playBtn = root.querySelector('[data-act="play"]');
    let rows = [];
    let replays = 0;
    let timer = null;

    function settings() {
      const [lam, n, alpha, length] = [...inputs].map((i) => +i.value);
      outputs[0].textContent = lam.toFixed(2);
      outputs[1].textContent = n;
      outputs[2].textContent = alpha.toFixed(2);
      outputs[3].textContent = length;
      return { lam, n, alpha, length };
    }

    function reset() {
      stop();
      const s = settings();
      replays = 0;
      rows = [
        { title: "one-step target (λ = 0)", lam: 0, n: 0 },
        { title: `λ-return (λ = ${s.lam.toFixed(2)}, n = ${s.n})`, lam: s.lam, n: s.n },
      ].map((r) => ({ ...r, V: new Array(s.length).fill(0), reached: null }));
      rowsEl.replaceChildren();
      for (const r of rows) {
        const wrap = document.createElement("div");
        wrap.className = "c4td-row";
        wrap.innerHTML = `<div class="c4td-row-title">${r.title}</div>
          <div class="c4td-strip" style="grid-template-columns: repeat(${s.length}, 1fr)"></div>
          <div class="c4td-row-note"></div>`;
        r.cells = [...Array(s.length)].map(() => {
          const c = document.createElement("span");
          wrap.querySelector(".c4td-strip").appendChild(c);
          return c;
        });
        r.note = wrap.querySelector(".c4td-row-note");
        rowsEl.appendChild(wrap);
      }
      render();
    }

    function step() {
      const s = settings();
      replays++;
      for (const r of rows) {
        r.V = TD.replayOnce(r.V, 1, r.lam, r.n, s.alpha);
        if (r.reached === null && r.V[0] >= 0.5) r.reached = replays;
      }
      render();
      if (rows.every((r) => r.V[0] > 0.99) || replays >= 400) stop();
    }

    function render() {
      countEl.textContent = `${replays} replay${replays === 1 ? "" : "s"}`;
      for (const r of rows) {
        r.V.forEach((v, t) => {
          r.cells[t].style.setProperty("--v", v.toFixed(3));
          r.cells[t].classList.toggle("c4td-half", v >= 0.5);
          r.cells[t].title = `position after ${t} moves: V = ${v.toFixed(3)}`;
        });
        r.note.textContent = `empty board: V = ${r.V[0].toFixed(2)}` + (r.reached ? ` · 0.5 reached after ${r.reached} replays` : "");
      }
    }

    function stop() {
      clearInterval(timer);
      timer = null;
      playBtn.textContent = "Play";
    }

    root.querySelector('[data-act="once"]').addEventListener("click", () => {
      stop();
      step();
    });
    playBtn.addEventListener("click", () => {
      if (timer) return stop();
      timer = setInterval(step, 90);
      playBtn.textContent = "Pause";
    });
    root.querySelector('[data-act="reset"]').addEventListener("click", reset);
    inputs.forEach((i) => i.addEventListener("input", reset));
    reset();
  }

  // ---------------------------------------------------------------------------------------------------------------
  // 3. Targets in self-play games
  // ---------------------------------------------------------------------------------------------------------------
  function buildGame(root) {
    root.innerHTML = `<p class="c4bb-hint">loading the games …</p>`;
    fetch(root.dataset.games)
      .then((r) => {
        if (!r.ok) throw new Error(r.status);
        return r.json();
      })
      .then((data) => setUpGame(root, data.games.map(parseGame)))
      .catch((e) => (root.innerHTML = `<p class="c4bb-hint">The games could not be loaded (${e.message}).</p>`));
  }

  function parseGame(g) {
    return {
      moves: [...g.moves].map((c) => LETTERS.indexOf(c)),
      random: [...g.random].map((c) => c === "1"),
      values: g.values,
      result: g.result,
    };
  }

  // data-no-example (part 5): the first game is not marked as the example discussed in the text (part 8)
  function describe(g, i, markExample) {
    const outcome = g.result > 0 ? "Yellow wins" : g.result < 0 ? "Red wins" : "draw";
    const random = g.random.filter(Boolean).length;
    return `${i === 0 && markExample ? "example of the post: " : ""}${g.moves.length} moves, ${outcome}, ${random} random move${random === 1 ? "" : "s"}`;
  }

  function setUpGame(root, games) {
    root.innerHTML = `
      <div class="c4bb-controls">
        <label class="c4td-select">game <select data-opt="game">${games
          .map((g, i) => `<option value="${i}">${i + 1}: ${describe(g, i, !("noExample" in root.dataset))}</option>`)
          .join("")}</select></label>
      </div>
      <div class="c4bb-controls c4td-sliders">
        <span class="c4td-slider">position after
          <button type="button" data-act="prev" aria-label="previous position">◀</button>
          <input type="range" min="0" max="1" step="1" value="0" aria-label="number of moves played" />
          <button type="button" data-act="next" aria-label="next position">▶</button>
          <output></output> moves</span>
        ${slider("λ", 0, 1, 0.01, 0.7)}
        ${slider("n", 0, 10, 1, 5)}
        <label class="c4td-check"><input type="checkbox" /> targets end at random moves</label>
      </div>
      <div class="c4td-game">
        <div class="c4td-board-wrap">
          <div class="c4td-board" role="img"></div>
          <p class="c4td-caption"></p>
        </div>
        <svg class="c4td-chart" role="img" aria-label="Values of the positions of the game and the weights of the target"></svg>
      </div>
      <div class="c4bb-legend">
        <span><i class="c4bb-sw c4td-estimate"></i>value in the target (bars: its weight)</span>
        <span><i class="c4bb-sw c4td-rest"></i>result of the game in the target</span>
        <span><i class="c4bb-sw c4td-random-sw"></i>position reached by a random move</span>
        <span><i class="c4bb-sw c4td-target-sw"></i>target G of the selected position</span>
      </div>
      <p class="c4td-readout" aria-live="polite"></p>`;
    const gameSel = root.querySelector("select");
    const [tIn, lamIn, nIn, cutIn] = root.querySelectorAll("input");
    const outputs = root.querySelectorAll("output");
    const board = root.querySelector(".c4td-board");
    const svg = root.querySelector("svg");
    const cells = [];
    for (let row = 5; row >= 0; row--)
      for (let col = 0; col < 7; col++) {
        const c = document.createElement("span");
        board.appendChild(c);
        cells.push({ c, row, col });
      }
    let game = games[0];

    function selectGame() {
      game = games[+gameSel.value];
      tIn.max = game.values.length - 1;
      tIn.value = gameSel.value === "0" ? 11 : Math.min(+tIn.value, game.values.length - 1);
      render();
    }

    function render() {
      const t = +tIn.value;
      const lam = +lamIn.value;
      const n = +nIn.value;
      const T = game.values.length;
      outputs[0].textContent = t;
      outputs[1].textContent = lam.toFixed(2);
      outputs[2].textContent = n;
      const { G, weights, update } = TD.target(game, t, lam, n, cutIn.checked);

      // the board after t moves
      const heights = new Array(7).fill(0);
      const owner = {};
      game.moves.slice(0, t).forEach((col, k) => (owner[`${col},${heights[col]++}`] = k));
      for (const { c, row, col } of cells) {
        const k = owner[`${col},${row}`];
        c.className = k === undefined ? "" : k % 2 === 0 ? "c4play-yellow" : "c4play-red";
        if (k === t - 1) c.classList.add(game.random[k] ? "c4td-last-random" : "c4td-last");
      }
      const mover = t % 2 === 0 ? "Yellow" : "Red";
      const next = `${LETTERS[game.moves[t]]}${game.random[t] ? " (random)" : ""}`;
      board.setAttribute("aria-label", `Connect-4 position after ${t} moves`);
      root.querySelector(".c4td-caption").textContent =
        `after ${t} moves, ${mover} to move, next move: ${next}` +
        (t > 0 && game.random[t - 1] ? `; the last move (${LETTERS[game.moves[t - 1]]}) was random` : "");

      drawGameChart(svg, game, t, G, weights);

      const readout = root.querySelector(".c4td-readout");
      const terms = [];
      weights.forEach((w, k) => {
        if (w > 5e-4) terms.push(`${w.toFixed(3)}·${k === T ? `(${signed(game.result, 0)})` : factor(game.values[k])}`);
      });
      const V = game.values[t];
      readout.innerHTML = update
        ? `V = ${fmt(V)}, target G = ${terms.join(" + ")} = <strong>${fmt(G)}</strong>, TD error δ = G − V = <strong>${signed(round3(G) - round3(V))}</strong>.`
        : `No update: the move made in this position (${LETTERS[game.moves[t]]}) was random and did not end the game. ` +
          `The target would have been ${fmt(G)}.`;
    }

    gameSel.addEventListener("change", selectGame);
    [tIn, lamIn, nIn, cutIn].forEach((i) => i.addEventListener("input", render));
    root.querySelector('[data-act="prev"]').addEventListener("click", () => {
      tIn.value = Math.max(0, +tIn.value - 1);
      render();
    });
    root.querySelector('[data-act="next"]').addEventListener("click", () => {
      tIn.value = Math.min(+tIn.max, +tIn.value + 1);
      render();
    });
    selectGame();
    redrawOnResize(svg, render);
  }

  function drawGameChart(svg, game, t, G, weights) {
    svg.replaceChildren();
    const T = game.values.length;
    const VW = chartWidth(svg);
    const L = 46,
      R = 14,
      W = VW - L - R;
    const top = 16,
      h1 = VW < 480 ? 150 : 190,
      gap = 26,
      h2 = 62,
      VH = top + h1 + gap + h2 + 36;
    svg.setAttribute("viewBox", `0 0 ${VW} ${VH}`);
    const r = Math.max(2.5, Math.min(4, (0.45 * W) / T));
    const bw = Math.min(8, (0.8 * W) / T);
    const x = (k) => L + (W * k) / T;
    const y = (v) => top + (h1 * (1 - v)) / 2;
    const yb = (w) => top + h1 + gap + h2 * (1 - w);

    for (const g of [-1, -0.5, 0, 0.5, 1]) {
      el("line", { x1: L, x2: L + W, y1: y(g), y2: y(g), class: g === 0 ? "c4td-zero" : "c4td-grid" }, svg);
      el("text", { x: L - 8, y: y(g) + 4, class: "c4td-tick", "text-anchor": "end" }, svg, g === 0 ? "0" : signed(g, 1));
    }
    el("text", { x: 12, y: top + h1 / 2, class: "c4td-axis", "text-anchor": "middle", transform: `rotate(-90 12 ${top + h1 / 2})` }, svg, "value V");
    for (const g of [0, 1]) {
      el("line", { x1: L, x2: L + W, y1: yb(g), y2: yb(g), class: "c4td-grid" }, svg);
      el("text", { x: L - 8, y: yb(g) + 4, class: "c4td-tick", "text-anchor": "end" }, svg, String(g));
    }
    el("text", { x: 12, y: yb(0.5), class: "c4td-axis", "text-anchor": "middle", transform: `rotate(-90 12 ${yb(0.5)})` }, svg, "weight");
    const step = T > 30 ? 10 : 5;
    for (let k = 0; k <= T; k += step) el("text", { x: x(k), y: yb(0) + 16, class: "c4td-tick", "text-anchor": "middle" }, svg, String(k));
    el("text", { x: L + W / 2, y: VH - 4, class: "c4td-axis", "text-anchor": "middle" }, svg, "moves played");

    // the selected position
    el("line", { x1: x(t), x2: x(t), y1: top, y2: yb(0), class: "c4td-now" }, svg);

    // values and result
    const points = game.values.map((v, k) => `${x(k)},${y(v)}`).join(" ");
    el("polyline", { points, class: "c4td-line" }, svg);
    el("line", { x1: x(T - 1), y1: y(game.values[T - 1]), x2: x(T), y2: y(game.result), class: "c4td-line c4td-dashed" }, svg);
    game.values.forEach((v, k) => {
      const reachedByRandom = k > 0 && game.random[k - 1];
      const inTarget = weights[k] > 5e-4;
      const dot = el(
        "circle",
        {
          cx: x(k),
          cy: y(v),
          r: k === t ? r + 2 : r,
          class: (inTarget ? "c4td-dot-in" : k === t ? "c4td-dot-now" : "c4td-dot") + (reachedByRandom ? " c4td-dot-random" : ""),
        },
        svg
      );
      el("title", {}, dot, `after ${k} moves: V = ${v.toFixed(3)}${reachedByRandom ? " (reached by a random move)" : ""}`);
      if (inTarget)
        el(
          "rect",
          { x: x(k) - bw / 2, y: yb(weights[k]), width: bw, height: Math.max(yb(0) - yb(weights[k]), 0.5), rx: 2, class: "c4td-estimate" },
          svg
        );
    });
    const end = el("rect", { x: x(T) - 5, y: y(game.result) - 5, width: 10, height: 10, class: weights[T] > 5e-4 ? "c4td-rest" : "c4td-dot" }, svg);
    el("title", {}, end, `result of the game: ${signed(game.result, 0)}`);
    if (weights[T] > 5e-4)
      el("rect", { x: x(T) - bw / 2, y: yb(weights[T]), width: bw, height: Math.max(yb(0) - yb(weights[T]), 0.5), rx: 2, class: "c4td-rest" }, svg);

    // target and TD error
    el("line", { x1: x(t), x2: x(t), y1: y(game.values[t]), y2: y(G), class: "c4td-error" }, svg);
    const d = 7;
    const diamond = el(
      "polygon",
      { points: `${x(t)},${y(G) - d} ${x(t) + d},${y(G)} ${x(t)},${y(G) + d} ${x(t) - d},${y(G)}`, class: "c4td-target" },
      svg
    );
    el("title", {}, diamond, `target G = ${G.toFixed(3)}`);
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-c4-lambda-weights]").forEach(buildWeights);
    document.querySelectorAll("[data-c4-credit]").forEach(buildCredit);
    document.querySelectorAll("[data-c4-td-game]").forEach(buildGame);
  });
})();
