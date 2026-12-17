/* EuroMillions strategy engine - JavaScript twin of engine/{rng,history,strategies,popularity}.py
 * Same seed + same history => identical lines in the browser and in the Python scheduler.
 * (tests/test_parity.py checks this with Node.)  Keep both implementations in sync. */
(function (root) {
  "use strict";

  // ---------------------------------------------------------------- RNG (mulberry32)
  function seedFrom() {
    var parts = Array.prototype.slice.call(arguments).map(String).join("|");
    var bytes = new TextEncoder().encode(parts);
    var h = 0x811c9dc5;
    for (var i = 0; i < bytes.length; i++) { h ^= bytes[i]; h = Math.imul(h, 0x01000193) >>> 0; }
    return h >>> 0;
  }
  function Rng(seed) { this.state = seed >>> 0; }
  Rng.prototype.random = function () {
    this.state = (this.state + 0x6d2b79f5) >>> 0;
    var t = this.state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  Rng.prototype.sample = function (population, k) {
    var pool = population.slice(), out = [];
    for (var i = 0; i < k; i++) {
      var j = i + Math.floor(this.random() * (pool.length - i));
      var tmp = pool[i]; pool[i] = pool[j]; pool[j] = tmp;
      out.push(pool[i]);
    }
    return out;
  };
  Rng.prototype.weightedSample = function (items, weights, k) {
    items = items.slice(); weights = weights.map(function (w) { return Math.max(0, +w); });
    var out = [];
    for (var n = 0; n < k; n++) {
      var total = 0, idx, i;
      for (i = 0; i < weights.length; i++) total += weights[i];
      if (total <= 0) idx = Math.floor(this.random() * items.length);
      else {
        var r = this.random() * total, acc = 0;
        idx = items.length - 1;
        for (i = 0; i < weights.length; i++) { acc += weights[i]; if (r < acc) { idx = i; break; } }
      }
      out.push(items.splice(idx, 1)[0]); weights.splice(idx, 1);
    }
    return out;
  };

  // ---------------------------------------------------------------- features & history
  var PRIMES = new Set([2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47]);
  var DECAY = Math.pow(0.5, 1.0 / 50.0);
  var MAINS = []; for (var q = 1; q <= 50; q++) MAINS.push(q);
  function num(a, b) { return a - b; }
  function range(a, b) { var o = []; for (var i = a; i <= b; i++) o.push(i); return o; }

  function lineFeatures(main) {
    var m = main.slice().sort(num), run = 1, best = 1, i;
    for (i = 1; i < m.length; i++) { run = m[i] === m[i - 1] + 1 ? run + 1 : 1; best = Math.max(best, run); }
    var dec = [0, 0, 0, 0, 0], ld = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0], gaps = [], cons = 0, s = 0, odd = 0, low = 0, pr = 0;
    for (i = 0; i < m.length; i++) {
      dec[Math.floor((m[i] - 1) / 10)]++; ld[m[i] % 10]++; s += m[i];
      if (m[i] % 2) odd++; if (m[i] <= 25) low++; if (PRIMES.has(m[i])) pr++;
      if (i) { gaps.push(m[i] - m[i - 1]); if (m[i] === m[i - 1] + 1) cons++; }
    }
    return { sum: s, odd: odd, low: low, span: m[m.length - 1] - m[0], max_run: best, consecutive_pairs: cons,
      primes: pr, max_decade: Math.max.apply(null, dec), max_same_last_digit: Math.max.apply(null, ld), gaps: gaps };
  }

  function History() {
    this.n = 0; this.draws = [];
    this.main_count = new Array(51).fill(0); this.star_count = new Array(13).fill(0);
    this.star_expected = new Array(13).fill(0); this.main_last = new Array(51).fill(-1);
    this.star_last = new Array(13).fill(-1); this.main_decay = new Array(51).fill(0);
    this.pair = []; for (var i = 0; i < 51; i++) this.pair.push(new Array(51).fill(0));
    this.odd_hist = [0, 0, 0, 0, 0, 0]; this.low_hist = [0, 0, 0, 0, 0, 0];
    this.sums = []; this.spans = [];
  }
  History.prototype.add = function (d) {
    var idx = this.n, i, j, main = d.main, stars = d.stars, smax = d.star_max;
    for (i = 1; i <= 50; i++) this.main_decay[i] *= DECAY;
    for (i = 0; i < main.length; i++) { var x = main[i]; this.main_count[x]++; this.main_last[x] = idx; this.main_decay[x] += 1.0; }
    for (i = 0; i < main.length; i++) for (j = 0; j < main.length; j++) if (i !== j) this.pair[main[i]][main[j]]++;
    for (i = 0; i < stars.length; i++) { this.star_count[stars[i]]++; this.star_last[stars[i]] = idx; }
    for (i = 1; i <= smax; i++) this.star_expected[i] += 2.0 / smax;
    var f = lineFeatures(main);
    this.odd_hist[f.odd]++; this.low_hist[f.low]++; this.sums.push(f.sum); this.spans.push(f.span);
    this.draws.push(d); this.n++;
  };
  History.prototype.windowMainCounts = function (w) {
    var c = new Array(51).fill(0), ds = this.draws.slice(Math.max(0, this.draws.length - w));
    ds.forEach(function (d) { d.main.forEach(function (x) { c[x]++; }); });
    return c;
  };
  History.prototype.mainZ = function () {
    var p = 0.1, e = this.n * p, sd = this.n ? Math.sqrt(this.n * p * (1 - p)) : 1.0, out = [0];
    for (var i = 1; i <= 50; i++) out.push(sd > 0 ? (this.main_count[i] - e) / sd : 0.0);
    return out;
  };
  History.prototype.starZ = function (smax) {
    var out = new Array(13).fill(0);
    for (var s = 1; s <= smax; s++) { var e = this.star_expected[s]; out[s] = e > 0 ? (this.star_count[s] - e) / Math.sqrt(e) : 0.0; }
    return out;
  };
  History.prototype.mainGap = function (i) { return this.main_last[i] >= 0 ? this.n - this.main_last[i] : this.n + 1; };
  History.prototype.starGap = function (s) { return this.star_last[s] >= 0 ? this.n - this.star_last[s] : this.n + 1; };

  // ---------------------------------------------------------------- popularity
  function popularityScore(main, stars, past, lastDraw) {
    var m = main.slice().sort(num), f = lineFeatures(m), score = 0, reasons = [];
    var birthday = m.filter(function (x) { return x <= 31; }).length;
    if (birthday === 5) { score += 30; reasons.push("all five numbers are 31 or lower (birthday range)"); }
    else if (birthday === 4) { score += 14; reasons.push("four numbers in the 1-31 birthday range"); }
    if (m.filter(function (x) { return x <= 12; }).length >= 3) { score += 10; reasons.push("three or more numbers 1-12 (month range)"); }
    if (new Set(f.gaps).size === 1) { score += 25; reasons.push("evenly spaced sequence"); }
    if (f.max_run >= 3) { score += 10 * (f.max_run - 2); reasons.push("run of " + f.max_run + " consecutive numbers"); }
    if (f.max_same_last_digit >= 3) { score += 8; reasons.push("three or more numbers share a last digit"); }
    if (f.max_decade >= 4) { score += 10; reasons.push("four or more numbers in one band of ten"); }
    if (m.filter(function (x) { return x % 5 === 0; }).length >= 3 || m.filter(function (x) { return x % 7 === 0; }).length >= 3) { score += 10; reasons.push("several multiples of 5 or 7"); }
    if (m.indexOf(7) >= 0) score += 3;
    if (stars.indexOf(7) >= 0) score += 2;
    if (f.sum < 90) { score += 8; reasons.push("low total (numbers clustered at the bottom)"); }
    if (past && past.has(m.join(","))) { score += 20; reasons.push("identical main numbers to a previous winning draw"); }
    if (lastDraw && m.filter(function (x) { return lastDraw.indexOf(x) >= 0; }).length >= 3) { score += 10; reasons.push("repeats three or more numbers from the latest draw"); }
    if (!reasons.length) reasons.push("no common player-selection pattern detected");
    return { score: Math.min(100, Math.round(score)), reasons: reasons };
  }

  // ---------------------------------------------------------------- strategies
  function clamp3(z) { return Math.max(-3.0, Math.min(3.0, z)); }
  function uniformLine(rng, smax) { return [rng.sample(MAINS, 5).sort(num), rng.sample(range(1, smax), 2).sort(num)]; }
  function starWZ(h, smax, scale) { var z = h.starZ(smax); return range(1, smax).map(function (s) { return Math.exp(scale * clamp3(z[s])); }); }

  var S = {};
  S.frequency = function (h, rng, smax) {
    var z = h.mainZ();
    var main = rng.weightedSample(MAINS, MAINS.map(function (i) { return Math.exp(clamp3(z[i])); }), 5);
    var stars = rng.weightedSample(range(1, smax), starWZ(h, smax, 1.0), 2);
    return [main.sort(num), stars.sort(num), "Weighted towards numbers drawn more often than expected over all history (weight = exp(z))."];
  };
  S.overdue = function (h, rng, smax) {
    var main = rng.weightedSample(MAINS, MAINS.map(function (i) { return h.mainGap(i); }), 5);
    var stars = rng.weightedSample(range(1, smax), range(1, smax).map(function (s) { return h.starGap(s); }), 2);
    return [main.sort(num), stars.sort(num), "Weighted by draws since each number last appeared - tests the 'overdue numbers' belief."];
  };
  S.odd_even = function (h, rng, smax) {
    var nOdd = rng.random() < 0.5 ? 2 : 3;
    var main = rng.sample(MAINS.filter(function (x) { return x % 2 === 1; }), nOdd).concat(rng.sample(MAINS.filter(function (x) { return x % 2 === 0; }), 5 - nOdd));
    var st = rng.sample(range(1, smax).filter(function (s) { return s % 2 === 1; }), 1).concat(rng.sample(range(1, smax).filter(function (s) { return s % 2 === 0; }), 1));
    return [main.sort(num), st.sort(num), "Forced " + nOdd + " odd / " + (5 - nOdd) + " even main numbers and one odd + one even Lucky Star."];
  };
  S.low_high = function (h, rng, smax) {
    var nLow = rng.random() < 0.5 ? 2 : 3, half = Math.floor(smax / 2);
    var main = rng.sample(range(1, 25), nLow).concat(rng.sample(range(26, 50), 5 - nLow));
    var st = rng.sample(range(1, half), 1).concat(rng.sample(range(half + 1, smax), 1));
    return [main.sort(num), st.sort(num), "Forced " + nLow + " low (1-25) / " + (5 - nLow) + " high (26-50) and one low + one high Lucky Star."];
  };
  function centralBounds(values) {
    var s = values.slice().sort(num);
    if (!s.length) return [0, 1e9];
    return [s[Math.floor(0.2 * (s.length - 1))], s[Math.floor(0.8 * (s.length - 1))]];
  }
  S.profile = function (h, rng, smax, ctx) {
    if (!ctx.sumB) { ctx.sumB = centralBounds(h.sums); ctx.spanB = centralBounds(h.spans); }
    var l;
    for (var t = 0; t < 2000; t++) {
      l = uniformLine(rng, smax); var f = lineFeatures(l[0]);
      if (ctx.sumB[0] <= f.sum && f.sum <= ctx.sumB[1] && ctx.spanB[0] <= f.span && f.span <= ctx.spanB[1] &&
        (f.odd === 2 || f.odd === 3) && (f.low === 2 || f.low === 3) && f.max_run <= 2 && f.max_decade <= 2) break;
    }
    return [l[0], l[1], "Random line accepted only if it matches the typical historical profile: sum " + ctx.sumB[0] + "-" + ctx.sumB[1] + ", spread " + ctx.spanB[0] + "-" + ctx.spanB[1] + ", balanced odd/even and low/high, no run of 3."];
  };
  S.pairs = function (h, rng, smax) {
    var first = rng.weightedSample(MAINS, MAINS.map(function (i) { return h.main_count[i] + 1; }), 1)[0], chosen = [first];
    while (chosen.length < 5) {
      var cand = MAINS.filter(function (x) { return chosen.indexOf(x) < 0; });
      var w = cand.map(function (x) { var t = 1.0; for (var c = 0; c < chosen.length; c++) t += h.pair[chosen[c]][x]; return t; });
      chosen.push(rng.weightedSample(cand, w, 1)[0]);
    }
    var stars = rng.weightedSample(range(1, smax), starWZ(h, smax, 0.5), 2);
    return [chosen.sort(num), stars.sort(num), "Seeded with " + first + ", then built from numbers historically drawn together with those already chosen."];
  };
  S.recency = function (h, rng, smax) {
    var main = rng.weightedSample(MAINS, MAINS.map(function (i) { return h.main_decay[i] + 0.05; }), 5);
    var stars = rng.weightedSample(range(1, smax), range(1, smax).map(function (s) { return h.star_count[s] + 1; }), 2);
    return [main.sort(num), stars.sort(num), "Weighted random using exponentially-decayed frequencies (half-life 50 draws)."];
  };
  function typicality(h, ctx) {
    if (!ctx.typ) {
      var sb = {}, pb = {};
      h.sums.forEach(function (s) { var k = Math.floor(s / 10); sb[k] = (sb[k] || 0) + 1; });
      h.spans.forEach(function (s) { var k = Math.floor(s / 5); pb[k] = (pb[k] || 0) + 1; });
      ctx.typ = [h.n, sb, pb];
    }
    return ctx.typ;
  }
  S.monte_carlo = function (h, rng, smax, ctx) {
    var ty = typicality(h, ctx), n = ty[0], best = null, bestScore = -1e18;
    for (var i = 0; i < 200; i++) {
      var l = uniformLine(rng, smax), f = lineFeatures(l[0]);
      var score = Math.log(((ty[1][Math.floor(f.sum / 10)] || 0) + 1) / (n + 30)) +
        Math.log(((ty[2][Math.floor(f.span / 5)] || 0) + 1) / (n + 10)) +
        Math.log((h.odd_hist[f.odd] + 1) / (n + 6)) + Math.log((h.low_hist[f.low] + 1) / (n + 6));
      if (score > bestScore) { best = l; bestScore = score; }
    }
    return [best[0], best[1], "Monte Carlo: 200 random lines simulated; the one whose sum, spread and balance are most typical of history is kept."];
  };
  S.random = function (h, rng, smax) { var l = uniformLine(rng, smax); return [l[0], l[1], "Pure uniform random selection (control) - like a Lucky Dip."]; };
  S.momentum = function (h, rng, smax) {
    var w50 = h.windowMainCounts(50), win = Math.min(50, h.n), e = win * 0.1, sd = win ? Math.sqrt(win * 0.1 * 0.9) : 1.0;
    var main = rng.weightedSample(MAINS, MAINS.map(function (i) { return Math.exp(clamp3((w50[i] - e) / sd)); }), 5);
    var stars = rng.weightedSample(range(1, smax), starWZ(h, smax, 1.0), 2);
    return [main.sort(num), stars.sort(num), "Favours numbers drawn more than expected in the last 50 draws ('hot streaks')."];
  };
  S.ensemble = function (h, rng, smax, ctx) {
    var votes = new Array(51).fill(0), sv = new Array(13).fill(0);
    ["frequency", "overdue", "odd_even", "low_high", "profile", "pairs", "recency", "monte_carlo", "momentum"].forEach(function (k) {
      var r = S[k](h, rng, smax, ctx); r[0].forEach(function (x) { votes[x]++; }); r[1].forEach(function (x) { sv[x]++; });
    });
    var main = rng.weightedSample(MAINS, MAINS.map(function (i) { return 1.0 + 2.0 * votes[i]; }), 5);
    var stars = rng.weightedSample(range(1, smax), range(1, smax).map(function (s) { return 1.0 + 2.0 * sv[s]; }), 2);
    return [main.sort(num), stars.sort(num), "Nine strategies each propose a line; numbers drawn in proportion to their votes."];
  };
  S.anti_popular = function (h, rng, smax, ctx) {
    if (!ctx.past) ctx.past = new Set(h.draws.map(function (d) { return d.main.join(","); }));
    var last = h.draws.length ? h.draws[h.draws.length - 1].main : null, best = null, bestScore = 1e9;
    for (var i = 0; i < 150; i++) {
      var l = uniformLine(rng, smax), sc = popularityScore(l[0], l[1], ctx.past, last).score;
      if (sc < bestScore) { best = l; bestScore = sc; }
      if (sc === 0) break;
    }
    return [best[0], best[1], "Random lines screened to avoid patterns many players pick. Same odds; lower chance of sharing a prize."];
  };
  function coverageBatch(rng, smax, k) {
    var perm = rng.sample(MAINS, 50), sperm = rng.sample(range(1, smax), smax), out = [];
    for (var i = 0; i < Math.min(k, 10); i++) {
      var j = i % Math.floor(smax / 2);
      out.push([perm.slice(5 * i, 5 * i + 5).sort(num), sperm.slice(2 * j, 2 * j + 2).sort(num)]);
    }
    return out;
  }

  var STRATEGY_IDS = ["frequency", "overdue", "odd_even", "low_high", "profile", "pairs", "recency", "monte_carlo",
    "momentum", "ensemble", "anti_popular", "coverage", "random"];

  function generateLines(sid, h, rng, smax, k, taken) {
    taken = taken || new Set();
    var out = [];
    if (sid === "coverage") {
      var batch, keys;
      for (var a = 0; a < 20; a++) {
        batch = coverageBatch(rng, smax, k);
        keys = batch.map(function (l) { return l[0].join(",") + "+" + l[1].join(","); });
        if (!keys.some(function (key) { return taken.has(key); })) break;
      }
      batch.forEach(function (l, i) {
        taken.add(keys[i]);
        out.push({ main: l[0], stars: l[1], rationale: "Line " + (i + 1) + " of a coverage design - the lines share no main numbers, covering " + 5 * Math.min(k, 10) + " different numbers." });
      });
      return out;
    }
    var ctx = {}, tries = 0;
    while (out.length < k && tries < k * 50) {
      tries++;
      var r = S[sid](h, rng, smax, ctx), key = r[0].join(",") + "+" + r[1].join(",");
      if (taken.has(key)) continue;
      taken.add(key);
      out.push({ main: r[0], stars: r[1], rationale: r[2] });
    }
    return out;
  }

  var api = { seedFrom: seedFrom, Rng: Rng, History: History, lineFeatures: lineFeatures, popularityScore: popularityScore,
    generateLines: generateLines, STRATEGY_IDS: STRATEGY_IDS };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.EMEngine = api;
})(typeof window !== "undefined" ? window : this);
