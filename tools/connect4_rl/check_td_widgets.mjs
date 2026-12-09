/**
 * Cross-check the computations of the part 8 widgets (assets/js/connect4-td.js) against Python.
 *
 * The reference file is written by `export_td_widget_data.py`. It contains the weights of the lambda-return
 * (`connect4_training.horizon_weights`), the replayed game of the credit-assignment figure
 * (`connect4_training.replay_one_game`) and, most importantly, the targets which the training loop
 * `connect4_training.train` computes for the stored self-play games, with its ring buffer and the
 * treatment of random moves of the notebook (and of the variant "targets end at random moves").
 *
 * Usage, from the repo root:
 *
 *   node tools/connect4_rl/check_td_widgets.mjs
 */
import fs from "node:fs";
import vm from "node:vm";

const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync("assets/js/connect4-td.js", "utf8"), sandbox, { filename: "connect4-td.js" });
const { C4TD } = sandbox;

const ref = JSON.parse(fs.readFileSync("tools/connect4_rl/data/post08/widget_reference.json", "utf8"));
const data = JSON.parse(fs.readFileSync("assets/data/2026-08-13-self-play-td-lambda-training-loop/selfplay-games.json", "utf8"));
let worst = 0;
let failures = 0;
const compare = (a, b, what) => {
  const d = Math.abs(a - b);
  worst = Math.max(worst, d);
  if (!(d < 1e-9)) {
    failures++;
    if (failures < 10) console.log("mismatch", what, a, b);
  }
};

for (const [key, w] of Object.entries(ref.weights)) {
  const [lam, n] = key.split("_").map(Number);
  C4TD.horizonWeights(lam, n, null).forEach((x, j) => compare(x, w[j], `weights ${key} ${j}`));
}
for (const [key, w] of Object.entries(ref.weights_end)) {
  const [lam, n, end] = key.split("_").map(Number);
  C4TD.horizonWeights(lam, n, end).forEach((x, j) => compare(x, w[j], `weights ${key} ${j}`));
}
let replayed = 0;
for (const [key, V] of Object.entries(ref.replay)) {
  const [lam, n, alpha, length] = key.split("_").map(Number);
  const mine = C4TD.replayOneGame(length, 1, lam, n, alpha, V.length - 1);
  V.forEach((row, r) => row.forEach((x, t) => compare(mine[r][t], x, `replay ${key} ${r} ${t}`)));
  replayed += V.length * length;
}

// The targets: the widget uses the published values (4 decimals), the loop the network's own values.
let targets = 0;
let skipped = 0;
let worstTarget = 0;
const games = data.games.map((g) => ({
  values: g.values,
  result: g.result,
  random: [...g.random].map((c) => c === "1"),
}));
for (const [key, perGame] of Object.entries(ref.targets)) {
  const [lam, n, exploration] = key.split("_");
  games.forEach((game, b) => {
    perGame[b].forEach((G, t) => {
      const mine = C4TD.target(game, t, Number(lam), Number(n), exploration === "cut");
      if ((G === null) !== !mine.update) {
        failures++;
        console.log("update flag differs", key, b, t);
      }
      if (G === null) {
        skipped++;
        return;
      }
      const sum = mine.weights.reduce((a, x) => a + x, 0);
      compare(sum, 1, `sum of the weights ${key} ${b} ${t}`);
      worstTarget = Math.max(worstTarget, Math.abs(mine.G - G));
      targets++;
    });
  });
}
// rounding the values to 4 decimals changes a target by at most 5e-5
if (!(worstTarget < 6e-5)) failures++;

console.log(`weights and replays: ${replayed} values, largest difference ${worst.toExponential(2)}`);
console.log(
  `targets: ${targets} compared (${skipped} positions without update), largest difference ${worstTarget.toExponential(2)} (values rounded to 4 decimals)`
);
console.log(failures ? `${failures} FAILURES` : "all checks passed");
process.exit(failures ? 1 : 0);
