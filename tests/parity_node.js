// Usage: node parity_node.js <draws.json> <n_history> <seed_label> <star_max> <k>
const fs = require("fs");
const E = require("../site/js/engine.js");
const [, , path, nHist, label, smax, k] = process.argv;
const db = JSON.parse(fs.readFileSync(path, "utf8"));
const draws = (db.draws || db).filter(d => !(d.flags || []).includes("suspect")).slice(0, +nHist);
const h = new E.History();
draws.forEach(d => h.add(d));
const out = {};
for (const sid of E.STRATEGY_IDS) {
  const rng = new E.Rng(E.seedFrom("parity", sid, label));
  out[sid] = E.generateLines(sid, h, rng, +smax, +k, new Set()).map(l => [l.main, l.stars]);
}
out._rng = (() => { const r = new E.Rng(E.seedFrom("x", 1)); return [r.random(), r.random(), r.random()]; })();
out._pop = E.popularityScore([1, 2, 3, 4, 5], [7, 8], null, null);
process.stdout.write(JSON.stringify(out));
