/* EuroStats front-end. Static site: reads JSON produced by the Python engine. */
(function () {
  "use strict";
  var D = {};            // loaded data
  var charts = [];       // live Chart.js instances (destroyed on re-render)
  var timers = [];
  var main = document.getElementById("main");
  var CFG = window.EM_CONFIG || { repo: "" };
  var STRAT_ORDER = ["frequency", "overdue", "odd_even", "low_high", "profile", "pairs", "recency", "monte_carlo",
    "momentum", "ensemble", "anti_popular", "coverage", "random"];
  var STRAT_NAMES = { optimised_shortlist: "Optimised shortlist", frequency: "Frequency-weighted", overdue: "Overdue / cold numbers", odd_even: "Balanced odd/even",
    low_high: "Balanced low/high", profile: "Historical distribution profile", pairs: "Pair co-occurrence",
    recency: "Recency-weighted random", monte_carlo: "Monte Carlo typicality", momentum: "Short-term momentum",
    ensemble: "Ensemble vote", anti_popular: "Anti-popular", coverage: "Coverage design (wheel)", random: "Pure random (control)" };

  // ------------------------------------------------------------------ utilities
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  function fmtP(p) { if (p == null || isNaN(p)) return "n/a"; if (p < 0.0001) return "<0.0001"; return p < 0.001 ? p.toExponential(1) : p.toFixed(3); }
  function fmtPct(x, d) { return x == null ? "n/a" : (100 * x).toFixed(d == null ? 2 : d) + "%"; }
  function fmtNum(x, d) { return x == null || isNaN(x) ? "n/a" : (+x).toFixed(d == null ? 2 : d); }
  function sgn(x, d) { return (x >= 0 ? "+" : "") + fmtNum(x, d); }
  function dateObj(iso) { var p = iso.split("-"); return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2], 12)); }
  function fmtDate(iso, long) {
    if (!iso) return "n/a";
    return dateObj(iso.slice(0, 10)).toLocaleDateString("en-GB", long ? { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" } : { weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  }
  function fmtDateTime(iso) {
    if (!iso) return "never";
    var d = new Date(iso);
    if (isNaN(d)) return esc(iso);
    return d.toLocaleString("en-GB", { timeZone: "Europe/London", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) + " UK";
  }
  function ago(iso) {
    if (!iso) return "";
    var s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (s < 0) return "in " + human(-s);
    return human(s) + " ago";
  }
  function human(s) { if (s < 90) return Math.round(s) + "s"; if (s < 5400) return Math.round(s / 60) + " min"; if (s < 172800) return Math.round(s / 3600) + " h"; return Math.round(s / 86400) + " days"; }
  function ukParts(date) {
    var f = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/London", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, weekday: "short" });
    var o = {}; f.formatToParts(date).forEach(function (p) { o[p.type] = p.value; });
    return { y: +o.year, m: +o.month, d: +o.day, h: +o.hour % 24, mi: +o.minute, s: +o.second, wd: o.weekday };
  }
  function ukWallToDate(y, m, d, h, mi) { // UK wall-clock time -> Date (handles GMT/BST)
    var guess = Date.UTC(y, m - 1, d, h, mi);
    for (var i = 0; i < 2; i++) {
      var p = ukParts(new Date(guess));
      var asUtc = Date.UTC(p.y, p.m - 1, p.d, p.h, p.mi);
      guess += Date.UTC(y, m - 1, d, h, mi) - asUtc;
    }
    return new Date(guess);
  }
  function isDrawDay(iso) { var wd = dateObj(iso).getUTCDay(); return wd === 2 || wd === 5; }
  function nextDraw() {
    var now = new Date(), p = ukParts(now);
    for (var i = 0; i < 8; i++) {
      var dd = new Date(Date.UTC(p.y, p.m - 1, p.d + i, 12));
      var iso = dd.toISOString().slice(0, 10);
      if (!isDrawDay(iso)) continue;
      var t = ukWallToDate(dd.getUTCFullYear(), dd.getUTCMonth() + 1, dd.getUTCDate(), 20, 45);
      if (t > now) return { iso: iso, at: t };
    }
  }
  function nextGeneration() {
    var now = new Date(), p = ukParts(now);
    for (var i = 0; i < 8; i++) {
      var dd = new Date(Date.UTC(p.y, p.m - 1, p.d + i, 12)), wd = dd.getUTCDay();
      if (wd !== 1 && wd !== 4) continue;
      var t = ukWallToDate(dd.getUTCFullYear(), dd.getUTCMonth() + 1, dd.getUTCDate(), 9, 0);
      if (t > now) return t;
    }
  }
  function todayUK() { var p = ukParts(new Date()); return p.y + "-" + String(p.m).padStart(2, "0") + "-" + String(p.d).padStart(2, "0"); }

  function balls(mainN, stars, opts) {
    opts = opts || {};
    var hm = opts.hitMain || [], hs = opts.hitStars || [];
    var h = '<div class="balls' + (opts.small ? " sm" : "") + '" aria-label="Numbers ' + mainN.join(", ") + ", Lucky Stars " + stars.join(", ") + '">';
    mainN.forEach(function (n) { h += '<span class="ball' + (opts.result ? (hm.indexOf(n) >= 0 ? " hit" : " dim") : "") + '">' + n + "</span>"; });
    h += '<span class="sep"></span>';
    stars.forEach(function (n) { h += '<span class="star' + (opts.result ? (hs.indexOf(n) >= 0 ? " hit" : " dim") : "") + '">' + n + "</span>"; });
    return h + "</div>";
  }
  function pill(text, kind) { return '<span class="pill"><span class="dot ' + (kind || "neutral") + '"></span>' + esc(text) + "</span>"; }
  function tierText(t) { return t ? "Tier " + t + " prize" : "No prize"; }
  var TIER_MATCH = { 1: "5+2", 2: "5+1", 3: "5+0", 4: "4+2", 5: "4+1", 6: "3+2", 7: "4+0", 8: "2+2", 9: "3+1", 10: "3+0", 11: "1+2", 12: "2+1", 13: "2+0" };
  function prizeTier(m, s) { for (var k in TIER_MATCH) if (TIER_MATCH[k] === m + "+" + s) return +k; return null; }

  function destroyCharts() { charts.forEach(function (c) { c.destroy(); }); charts = []; timers.forEach(clearInterval); timers = []; }

  // ------------------------------------------------------------------ charts
  function baseOpts(extra) {
    var tc = css("--text-secondary"), gc = css("--grid");
    var o = {
      responsive: true, maintainAspectRatio: false, animation: { duration: 250 },
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: { backgroundColor: css("--surface-3"), titleColor: css("--text-primary"), bodyColor: css("--text-primary"),
          borderColor: css("--axis"), borderWidth: 1, padding: 8, cornerRadius: 8, boxPadding: 4 }
      },
      scales: {
        x: { grid: { display: false }, ticks: { color: tc, font: { size: 11 }, maxRotation: 0, autoSkipPadding: 6 }, border: { color: css("--axis") } },
        y: { grid: { color: gc }, ticks: { color: tc, font: { size: 11 } }, border: { display: false } }
      }
    };
    return deepMerge(o, extra || {});
  }
  function deepMerge(a, b) {
    Object.keys(b).forEach(function (k) {
      if (b[k] && typeof b[k] === "object" && !Array.isArray(b[k]) && a[k] && typeof a[k] === "object") deepMerge(a[k], b[k]);
      else a[k] = b[k];
    });
    return a;
  }
  function chart(id, cfg) {
    var el = document.getElementById(id);
    if (!el || !window.Chart) return null;
    var c = new Chart(el.getContext("2d"), cfg);
    charts.push(c);
    return c;
  }
  function obsVsExp(id, labels, observed, expected, opts) {
    opts = opts || {};
    return chart(id, {
      type: "bar",
      data: { labels: labels, datasets: [
        { type: "line", label: "Expected (random)", data: expected, borderColor: css("--text-secondary"), borderDash: [5, 4], borderWidth: 2, pointRadius: 0, pointHitRadius: 8, tension: 0, order: 0 },
        { label: opts.obsLabel || "Observed", data: observed, backgroundColor: opts.color || css("--series-1"), borderRadius: { topLeft: 4, topRight: 4 }, borderSkipped: "bottom", maxBarThickness: 28, barPercentage: 0.86, categoryPercentage: 0.92, order: 1 }
      ] },
      options: baseOpts({ scales: { y: { beginAtZero: !opts.noZero }, x: { title: opts.xTitle ? { display: true, text: opts.xTitle, color: css("--text-secondary") } : undefined } } })
    });
  }
  function legend(items) {
    return '<div class="legend">' + items.map(function (it) {
      return "<span><i class=\"" + (it.kind || "") + "\" style=\"background:" + it.color + "\"></i>" + esc(it.label) + "</span>";
    }).join("") + "</div>";
  }
  function legOE(obsLabel, color) { return legend([{ label: obsLabel || "Observed", color: color || css("--series-1") }, { label: "Expected if random", color: "", kind: "dash" }]); }
  function seqColor(t) { // sequential blue ramp, t in [0,1]
    var ramp = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"];
    t = Math.max(0, Math.min(1, t)); var i = Math.min(ramp.length - 1, Math.floor(t * ramp.length));
    return ramp[i];
  }
  function divColor(z) { // diverging blue(-) / grey / red(+), z clipped to +-3
    var neg = ["#383838", "#1b64be", "#338ced", "#84b9f3"], pos = ["#383838", "#b8433f", "#eb6263", "#f5a3a3"];
    var light = document.documentElement.getAttribute("data-theme") === "light" || (!document.documentElement.getAttribute("data-theme") && matchMedia("(prefers-color-scheme: light)").matches);
    var mid = light ? "#efefef" : "#383838";
    var a = Math.min(3, Math.abs(z)), step = a < 0.75 ? 0 : a < 1.5 ? 1 : a < 2.25 ? 2 : 3;
    if (step === 0) return mid;
    return z < 0 ? ["", "#84b9f3", "#338ced", "#1757ac"][step] : ["", "#f5a3a3", "#eb6263", "#b8433f"][step];
  }
  function tableHTML(cols, rows, opts) {
    opts = opts || {};
    var h = '<div class="table-wrap"' + (opts.maxH ? ' style="max-height:' + opts.maxH + 'px"' : "") + "><table" + (opts.id ? ' id="' + opts.id + '"' : "") + "><thead><tr>";
    cols.forEach(function (c, i) { h += "<th class=\"" + (c.r ? "r " : "") + (opts.sortable ? "sortable" : "") + "\" data-i=\"" + i + "\">" + esc(c.t) + "</th>"; });
    h += "</tr></thead><tbody>";
    rows.forEach(function (r) { h += "<tr>" + r.map(function (v, i) { return "<td class=\"" + (cols[i].r ? "r " : "") + (cols[i].wrap ? "wrap" : "") + "\"" + (cols[i].sortKey ? ' data-v="' + esc(cols[i].sortKey(v)) + '"' : "") + ">" + (cols[i].html ? v : esc(v)) + "</td>"; }).join("") + "</tr>"; });
    return h + "</tbody></table></div>";
  }
  function makeSortable(table) {
    if (!table) return;
    $all("th.sortable", table).forEach(function (th) {
      th.addEventListener("click", function () {
        var i = +th.getAttribute("data-i"), body = table.tBodies[0], rows = Array.prototype.slice.call(body.rows);
        var dir = th.getAttribute("data-dir") === "asc" ? "desc" : "asc";
        $all("th", table).forEach(function (t) { t.removeAttribute("data-dir"); });
        th.setAttribute("data-dir", dir);
        rows.sort(function (a, b) {
          var x = a.cells[i].getAttribute("data-v") || a.cells[i].textContent, y = b.cells[i].getAttribute("data-v") || b.cells[i].textContent;
          var nx = parseFloat(x), ny = parseFloat(y);
          var c = (!isNaN(nx) && !isNaN(ny)) ? nx - ny : x.localeCompare(y);
          return dir === "asc" ? c : -c;
        });
        rows.forEach(function (r) { body.appendChild(r); });
      });
    });
  }

  // ------------------------------------------------------------------ data helpers
  function batches() { return ((D.predictions || {}).batches || []).slice().sort(function (a, b) { return a.draw_date < b.draw_date ? -1 : 1; }); }
  function evalFor(date) { return ((D.evaluations || {}).draws || {})[date]; }
  function lineById(b, id) { for (var i = 0; i < b.lines.length; i++) if (b.lines[i].id === id) return b.lines[i]; }
  function latestDraw() { var d = D.draws.draws; return d[d.length - 1]; }
  function historyFor() {
    var h = new EMEngine.History();
    D.draws.draws.forEach(function (d) { if ((d.flags || []).indexOf("suspect") < 0) h.add(d); });
    return h;
  }
  var _hist = null;
  function hist() { if (!_hist) _hist = historyFor(); return _hist; }

  function describeJS(mainN, stars, h) {
    var f = EMEngine.lineFeatures(mainN), below = h.sums.filter(function (s) { return s < f.sum; }).length;
    var order = []; for (var i = 1; i <= 50; i++) order.push(i);
    order.sort(function (a, b) { return h.main_count[b] - h.main_count[a] || a - b; });
    var past = new Set(h.draws.map(function (d) { return d.main.join(","); }));
    var pop = EMEngine.popularityScore(mainN, stars, past, h.draws.length ? h.draws[h.draws.length - 1].main : null);
    var best = 0, prizes = 0, sm = new Set(mainN), ss = new Set(stars);
    h.draws.forEach(function (d) {
      var a = d.main.filter(function (x) { return sm.has(x); }).length, b = d.stars.filter(function (x) { return ss.has(x); }).length;
      if (a > best) best = a; if (prizeTier(a, b)) prizes++;
    });
    var sz = h.starZ(12), so = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].sort(function (a, b) { return sz[b] - sz[a] || a - b; });
    return { sum: f.sum, sum_percentile: Math.round(100 * below / Math.max(1, h.n)), odd: f.odd, even: 5 - f.odd, low: f.low, high: 5 - f.low,
      span: f.span, consecutive_pairs: f.consecutive_pairs, primes: f.primes,
      numbers: mainN.map(function (x) { return { n: x, count: h.main_count[x], rank: order.indexOf(x) + 1, draws_since_seen: h.mainGap(x) }; }),
      stars: stars.map(function (s) { return { n: s, count: h.star_count[s], rank_era_adjusted: so.indexOf(s) + 1, draws_since_seen: h.starGap(s) }; }),
      popularity: pop.score, popularity_reasons: pop.reasons,
      historical_matches: { best_main_match: best, would_have_won_prizes: prizes, draws_checked: h.n } };
  }

  function explainHTML(line) {
    var s = line.stats;
    if (!s) return "";
    return '<details class="explain"><summary>Why this line? Statistics &amp; reasoning</summary>' +
      "<p>" + esc(line.rationale) + "</p><dl>" +
      "<dt>Sum</dt><dd>" + s.sum + " (higher than " + s.sum_percentile + "% of past draws)</dd>" +
      "<dt>Odd / even</dt><dd>" + s.odd + " / " + s.even + "</dd>" +
      "<dt>Low / high</dt><dd>" + s.low + " / " + s.high + " (low = 1-25)</dd>" +
      "<dt>Spread</dt><dd>" + s.span + "</dd><dt>Consecutive pairs</dt><dd>" + s.consecutive_pairs + "</dd><dt>Primes</dt><dd>" + s.primes + "</dd>" +
      "<dt>Numbers</dt><dd>" + s.numbers.map(function (x) { return x.n + ": drawn " + x.count + "&times;, rank " + x.rank + "/50, last seen " + x.draws_since_seen + " draws ago"; }).join("<br>") + "</dd>" +
      "<dt>Lucky Stars</dt><dd>" + s.stars.map(function (x) { return x.n + ": drawn " + x.count + "&times;, era-adjusted rank " + x.rank_era_adjusted + "/12, last seen " + x.draws_since_seen + " draws ago"; }).join("<br>") + "</dd>" +
      "<dt>Popularity</dt><dd>" + s.popularity + "/100 &mdash; " + esc(s.popularity_reasons.join("; ")) + "</dd>" +
      "<dt>Past draws</dt><dd>Best ever match " + s.historical_matches.best_main_match + " main numbers; would have won a prize in " + s.historical_matches.would_have_won_prizes + " of " + s.historical_matches.draws_checked + " past draws (expected &asymp; " + Math.round(s.historical_matches.draws_checked * 0.077) + " by chance).</dd>" +
      "</dl></details>";
  }

  function lineCard(line, o) {
    o = o || {};
    var ev = o.ev, head = "";
    var res = ev ? ev.lines[line.id] : null;
    if (res) head = '<span class="tag">' + res.main_matches + "+" + res.star_matches + (res.tier ? " &middot; Tier " + res.tier : "") + "</span>";
    else if (o.pending) head = '<span class="tag">Awaiting draw</span>';
    return '<div class="line-card' + (o.primary ? " primary" : "") + '">' +
      '<div class="line-meta"><span class="small"><b>' + esc(line.id || "") + "</b> &middot; " + esc(line.strategy_name || STRAT_NAMES[line.strategy] || line.strategy) + "</span>" + head + "</div>" +
      balls(line.main, line.stars, res ? { result: true, hitMain: res.matched_main, hitStars: res.matched_stars } : {}) +
      '<div class="line-meta"><span class="tiny muted">Popularity ' + (line.stats ? line.stats.popularity : "?") + "/100 &middot; sum " + (line.stats ? line.stats.sum : "?") + "</span></div>" +
      (o.draw ? playBtn(o.draw, line) : "") +
      explainHTML(line) + "</div>";
  }

  // ------------------------------------------------------------------ "My tickets" (saved on this device only)
  var MY_KEY = "em-mytickets";
  function myTickets() { try { return JSON.parse(localStorage.getItem(MY_KEY) || "[]"); } catch (e) { return []; } }
  function saveTickets(t) { try { localStorage.setItem(MY_KEY, JSON.stringify(t)); return true; } catch (e) { alert("Could not save on this device (private browsing?)."); return false; } }
  function ticketKey(draw, m, st) { return draw + "|" + m.join(",") + "|" + st.join(","); }
  function findTicket(draw, m, st) { var k = ticketKey(draw, m, st), t = myTickets(); for (var i = 0; i < t.length; i++) if (ticketKey(t[i].draw, t[i].main, t[i].stars) === k) return i; return -1; }
  function playBtn(draw, line) {
    var on = findTicket(draw, line.main, line.stars) >= 0;
    return '<button type="button" class="btn ' + (on ? "" : "secondary ") + 'play-btn" data-draw="' + esc(draw) + '" data-main="' + line.main.join(",") + '" data-stars="' + line.stars.join(",") +
      '" data-src="' + esc((line.id ? line.id + " \u00b7 " : "") + (line.strategy_name || STRAT_NAMES[line.strategy] || "")) + '">' + (on ? "\u2713 I played this line" : "\u2606 I played this line") + "</button>";
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest(".play-btn");
    if (!b) return;
    var m = b.getAttribute("data-main").split(",").map(Number), st = b.getAttribute("data-stars").split(",").map(Number), d = b.getAttribute("data-draw");
    var t = myTickets(), i = findTicket(d, m, st);
    if (i >= 0) t.splice(i, 1); else t.push({ draw: d, main: m, stars: st, src: b.getAttribute("data-src") || "Site line", added: new Date().toISOString() });
    if (saveTickets(t)) { b.textContent = i >= 0 ? "\u2606 I played this line" : "\u2713 I played this line"; b.classList.toggle("secondary", i >= 0); }
  });
  function drawByDate(iso) { var d = D.draws.draws; for (var i = d.length - 1; i >= 0; i--) if (d[i].date === iso) return d[i]; return null; }
  function ticketResult(t) {
    var d = drawByDate(t.draw);
    if (!d) return null;
    var hm = t.main.filter(function (x) { return d.main.indexOf(x) >= 0; }), hs = t.stars.filter(function (x) { return d.stars.indexOf(x) >= 0; });
    var tier = prizeTier(hm.length, hs.length), gbp = null;
    if (tier && d.prizes) d.prizes.forEach(function (p) { if (p.tier === tier) gbp = p.uk_prize_each_gbp; });
    return { draw: d, hm: hm, hs: hs, tier: tier, gbp: gbp };
  }
  function money(x) { return "\u00a3" + x.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }

  function prizeTable(d) {
    if (!d.prizes) return "";
    return '<details class="explain" style="margin-top:8px"><summary>Prize breakdown</summary>' + tableHTML([{ t: "Tier" }, { t: "Match" }, { t: "Winners (all)", r: true }, { t: "UK winners", r: true }, { t: "UK prize each", r: true }],
      d.prizes.map(function (p) { return [p.tier, p.match, p.winners_all == null ? "n/a" : p.winners_all.toLocaleString("en-GB"), p.winners_uk == null ? "n/a" : p.winners_uk.toLocaleString("en-GB"), p.uk_prize_each_gbp == null ? "n/a" : "\u00a3" + p.uk_prize_each_gbp.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })]; })) + "</details>";
  }

  // ------------------------------------------------------------------ pages
  var pages = {};

  pages.dashboard = function () {
    var nd = nextDraw(), last = latestDraw(), st = D.status || {}, bs = batches();
    var upcoming = null;
    for (var i = bs.length - 1; i >= 0; i--) if (bs[i].draw_date >= todayUK() && !evalFor(bs[i].draw_date)) { upcoming = bs[i]; break; }
    var health = st.data_health || {};
    var statusKind = st.automation_status === "healthy" ? "good" : st.automation_status ? "critical" : "neutral";
    var h = '<div class="page-head"><div><h1>Dashboard</h1><p class="muted">Statistically informed EuroMillions selections, generated automatically every Monday and Thursday at 9:00 UK time.</p></div></div>';
    h += '<div class="grid g-4">' +
      '<div class="card"><div class="kpi-label">Next draw</div><div class="kpi-value">' + fmtDate(nd.iso) + '</div><div class="countdown" id="countdown"></div><div class="kpi-sub" style="margin-top:6px">Draw approx. 8:45pm UK &middot; sales close 7:30pm</div></div>' +
      '<div class="card"><div class="kpi-label">Latest result &middot; ' + fmtDate(last.date) + "</div>" + '<div style="margin:10px 0">' + balls(last.main, last.stars) + "</div>" +
      '<div class="kpi-sub">' + (last.jackpot ? "Jackpot &euro;" + Math.round(last.jackpot.amount).toLocaleString("en-GB") + (last.jackpot_gbp ? " (&pound;" + Math.round(last.jackpot_gbp.amount).toLocaleString("en-GB") + ")" : "") + (last.rollover === true ? " &middot; not won, rolls over" : last.rollover === false ? " &middot; won" : "") : "Jackpot information not available") +
      (last.draw_number ? " &middot; draw #" + last.draw_number : "") + "</div>" + prizeTable(last) + "</div>" +
      '<div class="card hide-m"><div class="kpi-label">Automation</div><div style="margin:8px 0">' + pill(st.automation_status === "healthy" ? "All systems normal" : st.automation_status ? "Needs attention" : "Not yet run", statusKind) + "</div>" +
      '<div class="kpi-sub">Last successful run: ' + fmtDateTime(st.last_success) + "<br>Last data import: " + fmtDateTime(st.last_data_import) + "</div></div>" +
      '<div class="card hide-m"><div class="kpi-label">Historical database</div><div class="kpi-value num">' + (health.draws || D.draws.draws.length).toLocaleString("en-GB") + ' <span class="kpi-sub">draws</span></div>' +
      '<div class="kpi-sub">' + fmtDate(health.first || D.draws.draws[0].date) + " &rarr; " + fmtDate(health.last || last.date) + "<br>" + ((health.missing_regular_draws || []).length ? (health.missing_regular_draws.length + " scheduled dates unaccounted for") : "No gaps detected") + "</div></div>" +
      "</div>";
    if (st.open_errors && st.open_errors.length) h += '<div class="notice bad" style="margin-top:16px"><b>Automation problem:</b> ' + esc(st.open_errors.join(" | ")) + ' &mdash; see <a href="#automation">Automation</a>.</div>';

    // recommendations
    h += '<div class="card" style="margin-top:16px"><div class="card-head"><h2>' + (upcoming ? "Recommendations for " + fmtDate(upcoming.draw_date, true) : "Recommendations") + "</h2>";
    if (upcoming) h += '<span class="small muted">Generated ' + fmtDateTime(upcoming.generated_at) + " &middot; sealed #" + esc(upcoming.hash.slice(0, 10)) + "</span>";
    h += "</div>";
    if (upcoming) {
      h += '<p class="small muted">Primary shortlist (' + upcoming.shortlist.primary.length + ' lines). Every line has the same 1 in 139,838,160 jackpot chance; these 5 lines share no numbers or stars, which gives the best chance of winning at least one prize (about 36% per draw), and they avoid numbers other players often pick, so a win is less likely to be shared. <a href="#method">How it works</a></p>';
      h += '<div class="line-grid">' + upcoming.shortlist.primary.map(function (id) { return lineCard(lineById(upcoming, id), { primary: true, pending: true, draw: upcoming.draw_date }); }).join("") + "</div>";
      h += '<p class="small" style="margin-top:10px">Bought a ticket? Tap <b>\u2606 I played this line</b> on the lines you used, or add your own numbers in <a href="#mine">My tickets</a>. They are checked automatically after the draw.</p>';
      h += '<details style="margin-top:14px"><summary>Alternative lines (' + upcoming.shortlist.alternatives.length + ") and all " + upcoming.lines.length + " generated lines</summary>" +
        '<div class="line-grid" style="margin-top:10px">' + upcoming.shortlist.alternatives.map(function (id) { return lineCard(lineById(upcoming, id), { pending: true, draw: upcoming.draw_date }); }).join("") + "</div>" +
        '<p class="small" style="margin-top:10px"><a href="#history">See every line in Prediction History &rarr;</a></p></details>';
    } else {
      h += '<p class="muted">No recommendations are waiting for a draw. The next set will be generated automatically on <b>' + fmtDateTime((nextGeneration() || new Date()).toISOString()) + "</b>. You can also make lines now in the <a href=\"#generator\">Generator</a>.</p>";
    }
    h += "</div>";

    h += '<div class="card show-m" style="margin-top:16px"><div class="kpi-label">System</div><div style="margin:8px 0">' + pill(st.automation_status === "healthy" ? "Automation normal" : st.automation_status ? "Needs attention" : "Not yet run", statusKind) + '</div><div class="kpi-sub">Last update ' + fmtDateTime(st.last_success) + " &middot; " + (health.draws || D.draws.draws.length) + " draws stored</div></div>";
    // previous recommendations
    var done = bs.filter(function (b) { return evalFor(b.draw_date); }).slice(-3).reverse();
    h += '<div class="grid g-2" style="margin-top:16px"><div class="card"><div class="card-head"><h2>Previous recommendations</h2><a class="small" href="#history">All &rarr;</a></div>';
    if (!done.length) h += '<p class="muted">Results appear here after the first recommended draw has taken place.</p>';
    done.forEach(function (b) {
      var ev = evalFor(b.draw_date), best = "0+0", prizes = 0;
      b.lines.forEach(function (l) { var r = ev.lines[l.id]; if (!r) return; if (r.tier) prizes++; var bm = best.split("+").map(Number); if (r.main_matches > bm[0] || (r.main_matches === bm[0] && r.star_matches > bm[1])) best = r.main_matches + "+" + r.star_matches; });
      h += '<div style="padding:10px 0;border-bottom:1px solid var(--border)"><div class="line-meta"><b>' + fmtDate(b.draw_date) + '</b><span class="small muted">Best ' + best + " &middot; " + prizes + " of " + b.lines.length + " lines won a prize</span></div>" +
        '<div class="small muted" style="margin:4px 0">Result</div>' + balls(ev.result.main, ev.result.stars, { small: true }) +
        '<div class="small muted" style="margin:8px 0 4px">Primary shortlist</div>' +
        b.shortlist.primary.map(function (id) { var l = lineById(b, id), r = ev.lines[id]; return '<div class="line-meta" style="margin-bottom:4px">' + balls(l.main, l.stars, { small: true, result: true, hitMain: r.matched_main, hitStars: r.matched_stars }) + '<span class="tag">' + r.main_matches + "+" + r.star_matches + (r.tier ? " Tier " + r.tier : "") + "</span></div>"; }).join("") + "</div>";
    });
    h += "</div>";
    // performance
    var sm = ((D.evaluations || {}).summary || {}).by_strategy || {}, all = sm._all, sl = sm._shortlist;
    h += '<div class="card"><div class="card-head"><h2>Live performance</h2><a class="small" href="#strategies">Strategy comparison &rarr;</a></div>';
    if (all) {
      h += '<dl class="kv"><dt>Lines evaluated</dt><dd class="num">' + all.lines + "</dd><dt>Prize-winning lines</dt><dd class=\"num\">" + all.prizes + " (random expectation &asymp; " + fmtNum(all.expected_prizes, 1) + ")</dd>" +
        "<dt>Average main matches</dt><dd class=\"num\">" + fmtNum(all.mean_main_matches, 3) + " (random expectation 0.500)</dd><dt>Best line so far</dt><dd>" + all.best + "</dd>" +
        (sl ? "<dt>Shortlist prizes</dt><dd class=\"num\">" + sl.prizes + " of " + sl.lines + " lines (expected &asymp; " + fmtNum(sl.expected_prizes, 1) + ")</dd>" : "") + "</dl>";
    } else h += '<p class="muted">No recommended draws have been completed yet.</p>';
    var bt = D.backtest || {};
    if (bt.conclusion) h += '<div class="notice info" style="margin-top:12px"><b>Backtest over ' + (bt.draws_tested || 0).toLocaleString("en-GB") + " historical draws:</b> " + esc(bt.conclusion) + "</div>";
    h += "</div></div>";

    // frequency chart
    var mf = D.analysis.main_frequency;
    h += '<div class="card" style="margin-top:16px"><div class="card-head"><h2>Main number frequency (all ' + D.analysis.n_draws + ' draws)</h2><a class="small" href="#statistics">Full statistics &rarr;</a></div>' + legOE("Times drawn") +
      '<div class="chart-box"><canvas id="dashFreq" aria-label="Bar chart of how often each main number has been drawn compared with the expected count"></canvas></div>' +
      '<p class="small muted">Overall uniformity test: chi-squared p = ' + fmtP(mf.chi2.p_mc) + " (Monte Carlo). " + (mf.chi2.p_mc < 0.05 ? "Some deviation from uniform." : "Frequencies are consistent with a fair, random draw - the differences between \u2018hot\u2019 and \u2018cold\u2019 numbers are the size chance produces.") + "</p></div>";
    main.innerHTML = h;
    obsVsExp("dashFreq", mf.numbers.map(function (r) { return r.n; }), mf.numbers.map(function (r) { return r.count; }), mf.numbers.map(function () { return mf.expected_per_number; }), { noZero: true });
    var cd = $("#countdown");
    function tick() {
      var s = Math.max(0, (nd.at - new Date()) / 1000), d = Math.floor(s / 86400), hh = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60), ss = Math.floor(s % 60);
      cd.innerHTML = "<div><b>" + d + "</b><span>days</span></div><div><b>" + hh + "</b><span>hrs</span></div><div><b>" + m + "</b><span>min</span></div><div><b>" + ss + "</b><span>sec</span></div>";
      if (s <= 0) { render(); }
    }
    tick(); timers.push(setInterval(tick, 1000));
  };

  pages.generator = function () {
    var h = '<div class="page-head"><div><h1>Number generator</h1><p class="muted">Runs the same strategy engine as the automatic scheduler, in your browser, using all ' + hist().n + " historical draws.</p></div></div>";
    h += '<div class="card"><div class="controls">' +
      '<label>Strategy<select id="gStrat"><option value="__all">Compare all strategies</option>' + STRAT_ORDER.map(function (s) { return '<option value="' + s + '">' + esc(STRAT_NAMES[s]) + "</option>"; }).join("") + "</select></label>" +
      '<label>Lines per strategy<input id="gK" type="number" min="1" max="10" value="3"></label>' +
      '<label>Seed (optional)<input id="gSeed" type="text" placeholder="random" style="width:130px"></label>' +
      '<label>&nbsp;<button class="btn" id="gGo" type="button">Generate</button></label></div>' +
      '<p class="small muted">Using the same seed reproduces the same lines. Lines are unique within a batch. Lucky Stars use the current 1-12 range.</p></div>';
    h += '<div id="gOut" style="margin-top:16px"></div>';
    main.innerHTML = h;
    function go() {
      var sid = $("#gStrat").value, k = Math.max(1, Math.min(10, +$("#gK").value || 3)), seed = $("#gSeed").value.trim() || String(Math.floor(Math.random() * 1e9));
      $("#gSeed").placeholder = "last: " + seed;
      var hh = hist(), taken = new Set(), lines = [];
      (sid === "__all" ? STRAT_ORDER : [sid]).forEach(function (s) {
        var rng = new EMEngine.Rng(EMEngine.seedFrom("manual", s, seed));
        EMEngine.generateLines(s, hh, rng, 12, k, taken).forEach(function (l) {
          l.strategy = s; l.strategy_name = STRAT_NAMES[s]; l.id = "M" + String(lines.length + 1).padStart(2, "0"); l.stats = describeJS(l.main, l.stars, hh); lines.push(l);
        });
      });
      var bt = (D.backtest || {}).strategies || {};
      var out = "";
      if (sid === "__all") {
        out += '<div class="card"><div class="card-head"><h2>Strategy comparison for this batch</h2><span class="small muted">seed ' + esc(seed) + "</span></div>" +
          tableHTML([{ t: "Line" }, { t: "Strategy" }, { t: "Numbers", html: true }, { t: "Sum", r: true }, { t: "Odd/Even" }, { t: "Low/High" }, { t: "Popularity", r: true }, { t: "Backtest prize-rate z", r: true }],
            lines.map(function (l) { var b = bt[l.strategy]; return [l.id, l.strategy_name, balls(l.main, l.stars, { small: true }), l.stats.sum, l.stats.odd + "/" + l.stats.even, l.stats.low + "/" + l.stats.high, l.stats.popularity, b ? sgn(b.prize.z, 2) : "n/a"]; }), { sortable: true, id: "gTable" }) +
          '<p class="small muted" style="margin-top:8px">Backtest z-scores near zero mean no evidence the strategy differs from random. See <a href="#strategies">Strategies</a>.</p></div>';
      }
      out += '<div class="line-grid" style="margin-top:16px">' + lines.map(function (l) { return lineCard(l, { draw: nextDraw().iso }); }).join("") + "</div>";
      $("#gOut").innerHTML = out;
      makeSortable($("#gTable"));
    }
    $("#gGo").addEventListener("click", go);
    go();
  };

  pages.statistics = function () {
    var A = D.analysis, mf = A.main_frequency, sf = A.star_frequency, co = A.combinations, di = A.distributions, te = A.temporal, ra = A.randomness;
    var h = '<div class="page-head"><div><h1>Statistics</h1><p class="muted">' + A.n_draws.toLocaleString("en-GB") + " draws, " + fmtDate(A.first_draw) + " &ndash; " + fmtDate(A.last_draw) + ". Updated " + fmtDateTime(A.generated_at) + ".</p></div></div>";
    h += '<nav class="subnav">' + [["findings", "Findings"], ["freq", "Main numbers"], ["stars", "Lucky Stars"], ["combos", "Pairs & triples"], ["dist", "Distributions"], ["trends", "Trends"], ["days", "Tue vs Fri"], ["random", "Randomness"]].map(function (x) { return '<a href="#statistics" data-jump="' + x[0] + '">' + x[1] + "</a>"; }).join("") + "</nav>";

    // Findings
    var S = A.summary;
    h += '<section class="block" id="s-findings"><div class="card"><div class="card-head"><h2>Key findings</h2>' + pill(S.significant_after_correction + " of " + S.tests_run + " significant after correction", S.significant_after_correction ? "warning" : "good") + "</div>" +
      '<p class="small muted">' + S.tests_run + " hypothesis tests were run. At the 5% level about " + S.expected_false_positives_at_5pct + " would be \u2018significant\u2019 by chance alone, so p-values are adjusted (Benjamini&ndash;Hochberg q, and Holm). " + S.nominal_significant + " test(s) were nominally below 0.05.</p>" +
      tableHTML([{ t: "Area" }, { t: "Hypothesis (null)" }, { t: "p", r: true }, { t: "Adjusted q", r: true }, { t: "Verdict", wrap: true, html: true }, { t: "Detail", wrap: true }],
        A.findings.map(function (f) { return [f.area, f.title, fmtP(f.p), fmtP(f.q_bh), (f.significant ? '<span class="sig">Significant</span> ' : f.nominal_significant ? "<b>Nominal only.</b> " : '<span class="ok">\u2713</span> ') + esc(f.verdict), f.detail]; }), { sortable: true, id: "tFind", maxH: 460 }) + "</div></section>";

    // Main frequency
    h += '<section class="block" id="s-freq"><div class="card"><div class="card-head"><h2>Main number frequencies</h2><div class="seg" id="winSeg">' + ["all", "250", "100", "50", "25", "10"].map(function (w, i) { return '<button type="button" data-w="' + w + '" class="' + (i ? "" : "on") + '">' + (w === "all" ? "All time" : "Last " + w) + "</button>"; }).join("") + "</div></div>" +
      legOE("Times drawn") + '<div class="chart-box tall"><canvas id="cFreq"></canvas></div><div id="freqNote" class="small muted" style="margin-top:8px"></div></div>' +
      '<div class="card" style="margin-top:16px"><div class="card-head"><h3>Every main number</h3><span class="small muted">Click a column to sort. Holm-adjusted p corrects for testing 50 numbers.</span></div>' +
      tableHTML([{ t: "No.", r: true }, { t: "Drawn", r: true }, { t: "Expected", r: true }, { t: "z", r: true }, { t: "p", r: true }, { t: "Holm p", r: true }, { t: "Rate 95% CI" }, { t: "Last 10", r: true }, { t: "Last 25", r: true }, { t: "Last 50", r: true }, { t: "Last 100", r: true }, { t: "Last 250", r: true }, { t: "Draws since seen", r: true }],
        mf.numbers.map(function (r) { return [r.n, r.count, r.expected, sgn(r.z, 2), fmtP(r.p), fmtP(r.p_holm), fmtPct(r.ci95[0], 1) + " \u2013 " + fmtPct(r.ci95[1], 1), r.windows["10"], r.windows["25"], r.windows["50"], r.windows["100"], r.windows["250"], r.draws_since_seen]; }), { sortable: true, id: "tFreq", maxH: 420 }) + "</div></section>";

    // Stars
    var cur = sf.current_era;
    h += '<section class="block" id="s-stars"><div class="grid g-2"><div class="card"><div class="card-head"><h2>Lucky Stars &middot; all eras (era-adjusted)</h2></div>' + legOE("Times drawn", css("--series-2")) +
      '<div class="chart-box"><canvas id="cStars"></canvas></div><p class="small muted">Expected counts account for the range changes (1&ndash;9 until May 2011, 1&ndash;11 until Sep 2016, 1&ndash;12 since). Stars 10&ndash;12 have fewer eligible draws.</p></div>' +
      '<div class="card"><div class="card-head"><h2>Lucky Stars &middot; current 1&ndash;12 era</h2><span class="small muted">' + cur.draws + " draws since " + fmtDate(cur.since) + "</span></div>" + legOE("Times drawn", css("--series-2")) +
      '<div class="chart-box"><canvas id="cStarsCur"></canvas></div><p class="small muted">Chi-squared ' + cur.chi2 + " on " + cur.df + " df, p = " + fmtP(cur.p) + ". " + (cur.p < 0.05 ? "Nominal deviation." : "Consistent with uniform.") + "</p></div>" +
      '<div class="card"><div class="card-head"><h3>Lucky Star pairs (current era)</h3><span class="small muted">expected ' + sf.pairs.expected + " each &middot; p = " + fmtP(sf.pairs.p) + '</span></div><div id="starHeat"></div><p class="tiny muted">Darker = drawn together more often. Hover or tap a cell for the count.</p></div>' +
      '<div class="card"><div class="card-head"><h3>Star detail</h3></div>' + tableHTML([{ t: "Star", r: true }, { t: "Drawn (all)", r: true }, { t: "Expected", r: true }, { t: "z", r: true }, { t: "Holm p", r: true }, { t: "Current era", r: true }, { t: "Last 50", r: true }, { t: "Last 100", r: true }],
        sf.stars.map(function (r) { return [r.n, r.count, r.expected, sgn(r.z, 2), fmtP(r.p_holm), r.current_era_count, r.windows["50"] == null ? "" : r.windows["50"], r.windows["100"] == null ? "" : r.windows["100"]]; }), { sortable: true, id: "tStars" }) + "</div></div></section>";

    // Combinations
    h += '<section class="block" id="s-combos"><div class="grid g-2">' +
      '<div class="card"><div class="card-head"><h2>Most common pairs</h2><span class="small muted">expected ' + co.pairs.expected_per_pair + ' per pair</span></div>' + tableHTML([{ t: "Pair" }, { t: "Times", r: true }], co.pairs.top.slice(0, 15).map(function (p) { return [p.combo.join(" & "), p.count]; })) +
      '<p class="small muted" style="margin-top:8px">The top pair appeared ' + co.pairs.max + " times. In simulated fair histories, a pair at least this common appears with probability " + fmtP(co.pairs.p_mc_max) + " &mdash; " + (co.pairs.p_mc_max < 0.05 ? "unusual." : "entirely normal.") + "</p></div>" +
      '<div class="card"><div class="card-head"><h2>Least common pairs</h2></div>' + tableHTML([{ t: "Pair" }, { t: "Times", r: true }], co.pairs.bottom.slice(0, 15).map(function (p) { return [p.combo.join(" & "), p.count]; })) +
      '<p class="small muted" style="margin-top:8px">' + (co.pairs.never_drawn.length ? "Never drawn together: " + co.pairs.never_drawn.map(function (p) { return p.join("&"); }).join(", ") : "Every one of the 1,225 possible pairs has appeared at least once.") + "</p></div>" +
      '<div class="card span-all"><div class="card-head"><h2>Pair co-occurrence map</h2><span class="small muted">50 &times; 50 &middot; hover/tap for counts</span></div><div style="max-width:720px"><canvas id="pairCanvas" style="width:100%;aspect-ratio:1;touch-action:manipulation"></canvas></div>' +
      '<div class="legend"><span><i style="background:' + seqColor(0.05) + '"></i>rarely together</span><span><i style="background:' + seqColor(0.95) + '"></i>often together</span></div></div>' +
      '<div class="card"><div class="card-head"><h2>Most common triples</h2></div>' + tableHTML([{ t: "Triple" }, { t: "Times", r: true }], co.triples.top.slice(0, 12).map(function (p) { return [p.combo.join(" \u00b7 "), p.count]; })) +
      '<p class="small muted" style="margin-top:8px">' + co.triples.seen.toLocaleString("en-GB") + " of " + co.triples.possible.toLocaleString("en-GB") + " possible triples have appeared (random expectation &asymp; " + Math.round(co.triples.expected_seen).toLocaleString("en-GB") + ").</p></div>" +
      '<div class="card"><div class="card-head"><h2>Four- and five-number repeats</h2></div><p class="small">' + co.quads.n_repeated + " four-number combinations have appeared more than once (random expectation &asymp; " + fmtNum(co.quads.expected_repeated, 0) + ").</p>" +
      tableHTML([{ t: "Four numbers" }, { t: "Times", r: true }], co.quads.repeated.slice(0, 8).map(function (p) { return [p.combo.join(" \u00b7 "), p.count]; }), { maxH: 260 }) +
      '<p class="small" style="margin-top:10px">' + (co.quints.repeated.length ? "Identical five main numbers have been drawn more than once: " + co.quints.repeated.map(function (q) { return q.combo.join(" ") + " (" + q.dates.map(function (d) { return fmtDate(d); }).join(" and ") + ")"; }).join("; ") + "." : "No five-number combination has ever been repeated.") +
      " With " + D.analysis.n_draws + " draws, the expected number of repeated five-number sets is " + fmtNum(co.quints.expected_repeat_pairs, 2) + ". " + (co.full_lines.repeated.length ? "A full 5+2 line has repeated." : "No full 5 + 2 line has ever repeated.") + "</p></div></div></section>";

    // Distributions
    var dk = [["odd", "Odd numbers per draw"], ["low", "Low (1-25) per draw"], ["sum", "Sum of main numbers"], ["span", "Spread (max - min)"], ["consecutive", "Consecutive pairs"], ["primes", "Primes per draw"], ["bands", "Numbers per band"], ["gaps", "Gaps between sorted numbers"], ["max_decade", "Most in one band of ten"], ["max_same_last_digit", "Most sharing a last digit"], ["max_run", "Longest consecutive run"]];
    h += '<section class="block" id="s-dist"><div class="card" style="margin-bottom:16px"><h2>Distributions: observed vs. what randomness predicts</h2><p class="small muted">Expected values are exact (hypergeometric/combinatorial) where a formula exists, otherwise from 40,000 simulated random lines. Sum: mean ' + di.sum.mean + " vs theory " + di.sum.theory_mean + " (z = " + di.sum.mean_z + "); half of all draws sum between " + di.sum.quantiles["0.25"] + " and " + di.sum.quantiles["0.75"] + ".</p>" + legOE("Draws") + '</div><div class="grid g-3">';
    dk.forEach(function (k) {
      var v = di[k[0]]; if (!v) return;
      h += '<div class="card"><div class="card-head"><h3>' + esc(k[1]) + '</h3><span class="tiny muted">p = ' + fmtP(v.p) + '</span></div><div class="chart-box short"><canvas id="cd_' + k[0] + '"></canvas></div></div>';
    });
    h += "</div></section>";

    // Trends
    h += '<section class="block" id="s-trends"><div class="card"><div class="card-head"><h2>Cumulative deviation from expectation</h2><label class="small muted">Numbers (up to 4) <input id="trendNums" type="text" value="' + mf.most_frequent[0] + "," + mf.least_frequent[0] + '" style="width:120px"></label></div>' +
      '<div id="trendLegend"></div><div class="chart-box tall"><canvas id="cTrend"></canvas></div><p class="small muted">How far ahead (+) or behind (&minus;) each number is versus its expected count, over time. Random walks like these drift naturally; a number being \u2018ahead\u2019 does not make it more likely next time.</p></div>' +
      '<div class="grid g-2" style="margin-top:16px"><div class="card"><div class="card-head"><h3>Rolling uniformity test (100-draw windows)</h3></div><div class="chart-box"><canvas id="cRoll"></canvas></div><p class="small muted">' + esc(te.rolling_chi2_100.note) + "</p></div>" +
      '<div class="card"><div class="card-head"><h3>Do hot numbers stay hot?</h3></div>' + tableHTML([{ t: "Block size" }, { t: "Blocks", r: true }, { t: "Mean correlation", r: true }, { t: "p", r: true }], te.hot_number_persistence.tests.map(function (t) { return [t.window + " draws", t.blocks, fmtNum(t.mean_spearman, 3), fmtP(t.p)]; })) +
      '<p class="small muted" style="margin-top:8px">' + esc(te.hot_number_persistence.note) + "</p></div></div>" +
      '<div class="card" style="margin-top:16px"><div class="card-head"><h3>Year-by-year frequency heatmap</h3><span class="small muted">homogeneity across years p = ' + fmtP(te.by_year.p) + '</span></div><div style="overflow-x:auto"><div id="yearHeat" style="min-width:720px"></div></div>' +
      '<div class="legend"><span><i style="background:#1757ac"></i>drawn less than expected that year</span><span><i style="background:' + divColor(0) + '"></i>about as expected</span><span><i style="background:#b8433f"></i>drawn more than expected</span></div></div></section>';

    // Tuesday vs Friday
    var tf = te.tuesday_vs_friday;
    h += '<section class="block" id="s-days"><div class="card"><div class="card-head"><h2>Tuesday vs Friday</h2><span class="small muted">since ' + fmtDate(tf.since) + ": " + tf.tuesday_draws + " Tuesdays, " + tf.friday_draws + " Fridays</span></div>" +
      legend([{ label: "Tuesday", color: css("--series-1") }, { label: "Friday", color: css("--series-2") }]) + '<div class="chart-box tall"><canvas id="cDays"></canvas></div>' +
      '<dl class="kv" style="margin-top:12px"><dt>Main numbers differ by day?</dt><dd>chi-squared ' + tf.main_chi2 + " on " + tf.main_df + " df, p = " + fmtP(tf.main_p) + (tf.main_p < 0.05 ? "" : " &mdash; no evidence of a difference") + "</dd>" +
      "<dt>Lucky Stars differ by day?</dt><dd>p = " + fmtP(tf.star_p) + "</dd><dt>Mean sum</dt><dd>Tue " + tf.mean_sum_tuesday + " vs Fri " + tf.mean_sum_friday + " (p = " + fmtP(tf.sum_diff_p) + ")</dd><dt>Mean odd numbers</dt><dd>Tue " + tf.mean_odd_tuesday + " vs Fri " + tf.mean_odd_friday + "</dd></dl>" +
      '<p class="small muted">Both draws use the same machines and procedures; the analysis shows whether the data behave the same way.</p></div></section>';

    // Randomness
    h += '<section class="block" id="s-random"><div class="grid g-2"><div class="card"><div class="card-head"><h3>Numbers repeated from the previous draw</h3><span class="tiny muted">p = ' + fmtP(ra.repeats_from_previous_draw.p) + "</span></div>" + legOE("Draws") + '<div class="chart-box short"><canvas id="cRep"></canvas></div><p class="small muted">Mean ' + ra.repeats_from_previous_draw.mean + " vs 0.5 expected.</p></div>" +
      '<div class="card"><div class="card-head"><h3>Waiting time between appearances</h3><span class="tiny muted">p = ' + fmtP(ra.waiting_times.p) + "</span></div>" + legOE("Gaps") + '<div class="chart-box short"><canvas id="cWait"></canvas></div><p class="small muted">Mean wait ' + ra.waiting_times.mean + " draws vs 10 expected (geometric). Longest absence: " + ra.waiting_times.longest_absence + " draws.</p></div>" +
      '<div class="card span-all"><div class="card-head"><h3>Serial-dependence tests</h3></div>' + tableHTML([{ t: "Test" }, { t: "Statistic", r: true }, { t: "p", r: true }, { t: "Reading", wrap: true }],
        [["Runs test (sums above/below median)", ra.runs_sum_vs_median.runs + " runs vs " + fmtNum(ra.runs_sum_vs_median.expected, 1), fmtP(ra.runs_sum_vs_median.p), ra.runs_sum_vs_median.p < 0.05 ? "Nominal deviation" : "Consistent with independence"]].concat(
          ra.autocorrelation_sum.map(function (a) { return ["Autocorrelation of sums, lag " + a.lag, "r = " + fmtNum(a.r, 4), fmtP(a.p), a.p < 0.05 ? "Nominal deviation" : "No dependence on earlier draws"]; }))) + "</div></div></section>";

    main.innerHTML = h;
    $all("[data-jump]").forEach(function (a) { a.addEventListener("click", function (e) { e.preventDefault(); var t = document.getElementById("s-" + a.getAttribute("data-jump")); if (t) t.scrollIntoView({ behavior: "smooth" }); }); });
    ["tFind", "tFreq", "tStars"].forEach(function (id) { makeSortable(document.getElementById(id)); });

    var labels50 = mf.numbers.map(function (r) { return r.n; });
    var cf = obsVsExp("cFreq", labels50, mf.numbers.map(function (r) { return r.count; }), labels50.map(function () { return mf.expected_per_number; }), { noZero: true, xTitle: "Main number" });
    function setWin(w) {
      var obs = w === "all" ? mf.numbers.map(function (r) { return r.count; }) : mf.numbers.map(function (r) { return r.windows[w]; });
      var exp = w === "all" ? mf.expected_per_number : +w * 0.1;
      cf.data.datasets[1].data = obs; cf.data.datasets[0].data = labels50.map(function () { return exp; });
      cf.options.scales.y.beginAtZero = w !== "all"; cf.update();
      var info = w === "all" ? mf.chi2 : mf.windows[w];
      $("#freqNote").innerHTML = (w === "all" ? "All-time: chi-squared " + mf.chi2.stat + " on " + mf.chi2.df + " df, Monte Carlo p = " + fmtP(mf.chi2.p_mc) + ". Most frequent: " + mf.most_frequent.slice(0, 5).join(", ") + "; least: " + mf.least_frequent.slice(0, 5).join(", ") + ". The most extreme number has |z| = " + mf.max_abs_z.value + " (p = " + fmtP(mf.max_abs_z.p_mc) + " that a fair history produces one at least this extreme)."
        : "Last " + w + " draws: expected " + exp + " each. Hot: " + info.hot.join(", ") + "; cold: " + info.cold.join(", ") + ". Uniformity Monte Carlo p = " + fmtP(info.p_mc) + (info.p_mc < 0.05 ? " (unusual)." : " - short-window \u2018hot\u2019 and \u2018cold\u2019 numbers are the noise expected in a small sample."));
    }
    $all("#winSeg button").forEach(function (b) { b.addEventListener("click", function () { $all("#winSeg button").forEach(function (x) { x.classList.remove("on"); }); b.classList.add("on"); setWin(b.getAttribute("data-w")); }); });
    setWin("all");

    obsVsExp("cStars", sf.stars.map(function (r) { return r.n; }), sf.stars.map(function (r) { return r.count; }), sf.stars.map(function (r) { return r.expected; }), { color: css("--series-2"), xTitle: "Lucky Star" });
    obsVsExp("cStarsCur", sf.stars.map(function (r) { return r.n; }), cur.counts, cur.counts.map(function () { return cur.expected; }), { color: css("--series-2"), noZero: true, xTitle: "Lucky Star" });
    // star pair heatmap
    var pm = {}, pmax = 0, pmin = 1e9; sf.pairs.all.forEach(function (p) { pm[p.pair.join(",")] = p.count; pmax = Math.max(pmax, p.count); pmin = Math.min(pmin, p.count); });
    var sh = '<div class="heat" style="grid-template-columns:24px repeat(12,1fr)"><div></div>';
    for (var c = 1; c <= 12; c++) sh += '<div class="tiny muted">' + c + "</div>";
    for (var r = 1; r <= 12; r++) {
      sh += '<div class="tiny muted">' + r + "</div>";
      for (c = 1; c <= 12; c++) {
        var key = Math.min(r, c) + "," + Math.max(r, c), v = r === c ? null : pm[key];
        sh += v == null ? "<div></div>" : '<div data-tip="Stars ' + key.replace(",", " & ") + ": " + v + ' times" style="background:' + seqColor((v - pmin) / Math.max(1, pmax - pmin)) + ';color:' + ((v - pmin) / Math.max(1, pmax - pmin) > 0.5 ? "#fff" : "#111") + '">' + v + "</div>";
      }
    }
    $("#starHeat").innerHTML = sh + "</div>";
    bindTips($("#starHeat"));
    drawPairMap(co.pairs.matrix);

    dk.forEach(function (k) {
      var v = di[k[0]]; if (!v) return;
      obsVsExp("cd_" + k[0], v.keys, v.observed, v.expected, { xTitle: null });
    });

    // trends
    var cd = mf.cumulative_deviation, tc = chart("cTrend", { type: "line", data: { labels: cd.dates.map(function (d) { return d.slice(0, 7); }), datasets: [] },
      options: baseOpts({ scales: { x: { ticks: { maxTicksLimit: 8 } } }, plugins: { tooltip: { mode: "index" } } }) });
    function setTrend() {
      var nums = $("#trendNums").value.split(/[ ,;]+/).map(Number).filter(function (n) { return n >= 1 && n <= 50; }).slice(0, 4);
      var cols = ["--series-1", "--series-2", "--series-3", "--series-7"];
      tc.data.datasets = nums.map(function (n, i) { return { label: "No. " + n, data: cd.series[String(n)], borderColor: css(cols[i]), backgroundColor: css(cols[i]), borderWidth: 2, pointRadius: 0, pointHitRadius: 6, tension: 0.15 }; });
      tc.data.datasets.push({ label: "Expected", data: cd.dates.map(function () { return 0; }), borderColor: css("--text-secondary"), borderDash: [5, 4], borderWidth: 1.5, pointRadius: 0 });
      tc.update();
      $("#trendLegend").innerHTML = legend(nums.map(function (n, i) { return { label: "Number " + n, color: css(cols[i]), kind: "line" }; }).concat([{ label: "Expected (0)", kind: "dash" }]));
    }
    $("#trendNums").addEventListener("change", setTrend); setTrend();
    var roll = te.rolling_chi2_100.series;
    chart("cRoll", { type: "line", data: { labels: roll.map(function (x) { return x[0].slice(0, 7); }), datasets: [
      { label: "p-value", data: roll.map(function (x) { return x[2]; }), borderColor: css("--series-1"), borderWidth: 2, pointRadius: 0, pointHitRadius: 6 },
      { label: "p = 0.05", data: roll.map(function () { return 0.05; }), borderColor: css("--critical"), borderDash: [4, 4], borderWidth: 1.5, pointRadius: 0 }] },
      options: baseOpts({ scales: { y: { min: 0, max: 1 }, x: { ticks: { maxTicksLimit: 7 } } } }) });
    // year heatmap
    var yy = mf.yearly, yh = '<div class="heat" style="grid-template-columns:44px repeat(50,1fr)"><div></div>';
    for (var n = 1; n <= 50; n++) yh += '<div class="tiny muted">' + (n % 5 === 0 || n === 1 ? n : "") + "</div>";
    yy.years.forEach(function (y, i) {
      var nd = yy.draws[i], e = nd * 0.1, sd = Math.sqrt(nd * 0.09) || 1;
      yh += '<div class="tiny muted" style="aspect-ratio:auto">' + y + "</div>";
      yy.counts[y].forEach(function (cnt, j) { var z = (cnt - e) / sd; yh += '<div data-tip="' + y + ", number " + (j + 1) + ": " + cnt + " (expected " + e.toFixed(1) + ')" style="background:' + divColor(z) + '"></div>'; });
    });
    $("#yearHeat").innerHTML = yh + "</div>"; bindTips($("#yearHeat"));

    chart("cDays", { type: "bar", data: { labels: labels50, datasets: [
      { label: "Tuesday (per draw)", data: tf.main_counts_tuesday.map(function (c) { return +(c / tf.tuesday_draws).toFixed(4); }), backgroundColor: css("--series-1"), borderRadius: 3, categoryPercentage: 0.8, barPercentage: 0.9 },
      { label: "Friday (per draw)", data: tf.main_counts_friday.map(function (c) { return +(c / tf.friday_draws).toFixed(4); }), backgroundColor: css("--series-2"), borderRadius: 3, categoryPercentage: 0.8, barPercentage: 0.9 }] },
      options: baseOpts({ scales: { y: { min: 0.05, title: { display: true, text: "Share of draws containing the number", color: css("--text-secondary") } }, x: { title: { display: true, text: "Main number", color: css("--text-secondary") } } } }) });
    obsVsExp("cRep", ra.repeats_from_previous_draw.keys, ra.repeats_from_previous_draw.observed, ra.repeats_from_previous_draw.expected, {});
    obsVsExp("cWait", ra.waiting_times.keys.slice(0, 40), ra.waiting_times.observed.slice(0, 40), ra.waiting_times.expected.slice(0, 40), {});
  };

  function bindTips(root) {
    var tip = document.getElementById("tooltip");
    function show(e) {
      var t = e.target.closest("[data-tip]"); if (!t) { tip.style.opacity = 0; return; }
      tip.textContent = t.getAttribute("data-tip"); tip.style.opacity = 1;
      var x = (e.touches ? e.touches[0].clientX : e.clientX), y = (e.touches ? e.touches[0].clientY : e.clientY);
      tip.style.left = Math.min(window.innerWidth - 270, x + 12) + "px"; tip.style.top = (y + 12) + "px";
    }
    root.addEventListener("mousemove", show); root.addEventListener("click", show);
    root.addEventListener("mouseleave", function () { tip.style.opacity = 0; });
  }

  function drawPairMap(matrix) {
    var cv = document.getElementById("pairCanvas"); if (!cv) return;
    var size = cv.clientWidth || 600, dpr = window.devicePixelRatio || 1;
    cv.width = size * dpr; cv.height = size * dpr;
    var ctx = cv.getContext("2d"); ctx.scale(dpr, dpr);
    var cell = size / 50, idx = 0, M = {}, mx = 0, mn = 1e9;
    for (var a = 1; a <= 50; a++) for (var b = a + 1; b <= 50; b++) { var v = matrix[idx++]; M[a + "," + b] = v; mx = Math.max(mx, v); mn = Math.min(mn, v); }
    ctx.fillStyle = css("--surface-2"); ctx.fillRect(0, 0, size, size);
    for (a = 1; a <= 50; a++) for (b = 1; b <= 50; b++) {
      if (a === b) continue;
      var vv = M[Math.min(a, b) + "," + Math.max(a, b)];
      ctx.fillStyle = seqColor((vv - mn) / Math.max(1, mx - mn));
      ctx.fillRect((b - 1) * cell + 0.5, (a - 1) * cell + 0.5, cell - 1, cell - 1);
    }
    var tip = document.getElementById("tooltip");
    function at(e) {
      var r = cv.getBoundingClientRect(), x = (e.touches ? e.touches[0].clientX : e.clientX), y = (e.touches ? e.touches[0].clientY : e.clientY);
      var b2 = Math.floor((x - r.left) / (r.width / 50)) + 1, a2 = Math.floor((y - r.top) / (r.height / 50)) + 1;
      if (a2 < 1 || b2 < 1 || a2 > 50 || b2 > 50 || a2 === b2) { tip.style.opacity = 0; return; }
      tip.textContent = Math.min(a2, b2) + " & " + Math.max(a2, b2) + ": drawn together " + M[Math.min(a2, b2) + "," + Math.max(a2, b2)] + " times";
      tip.style.opacity = 1; tip.style.left = Math.min(window.innerWidth - 270, x + 12) + "px"; tip.style.top = (y + 12) + "px";
    }
    cv.addEventListener("mousemove", at); cv.addEventListener("click", at); cv.addEventListener("mouseleave", function () { tip.style.opacity = 0; });
  }

  pages.history = function () {
    var bs = batches().slice().reverse(), rows = [];
    bs.forEach(function (b) {
      var ev = evalFor(b.draw_date), prim = b.shortlist.primary;
      b.lines.forEach(function (l) { rows.push({ b: b, l: l, ev: ev, r: ev ? ev.lines[l.id] : null, primary: prim.indexOf(l.id) >= 0 }); });
    });
    var h = '<div class="page-head"><div><h1>Prediction history</h1><p class="muted">Every line ever generated, sealed before its draw and never edited afterwards. ' + bs.length + " batches, " + rows.length + " lines.</p></div>" +
      (D.predictions.chain && D.predictions.chain.ok ? pill("Ledger integrity verified", "good") : pill("Ledger integrity problem", "critical")) + "</div>";
    h += '<div class="card"><div class="controls">' +
      '<label>Strategy<select id="hStrat"><option value="">All</option>' + STRAT_ORDER.map(function (s) { return '<option value="' + s + '">' + esc(STRAT_NAMES[s]) + "</option>"; }).join("") + "</select></label>" +
      '<label>From<input type="date" id="hFrom"></label><label>To<input type="date" id="hTo"></label>' +
      '<label>Outcome<select id="hOut"><option value="">Any</option><option value="prize">Won a prize</option><option value="2">2+ main matches</option><option value="3">3+ main matches</option><option value="none">No prize</option><option value="pending">Awaiting draw</option></select></label>' +
      '<label>Lines<select id="hPrim"><option value="">All lines</option><option value="1">Primary shortlist only</option></select></label></div><div id="hSummary" class="small muted"></div></div>' +
      '<div class="card" style="margin-top:16px" id="hTable"></div>';
    main.innerHTML = h;
    function apply() {
      var s = $("#hStrat").value, f = $("#hFrom").value, t = $("#hTo").value, o = $("#hOut").value, p = $("#hPrim").value;
      var sel = rows.filter(function (x) {
        if (s && x.l.strategy !== s) return false;
        if (f && x.b.draw_date < f) return false;
        if (t && x.b.draw_date > t) return false;
        if (p && !x.primary) return false;
        if (o === "pending") return !x.r;
        if (o && !x.r) return false;
        if (o === "prize" && !x.r.tier) return false;
        if (o === "none" && x.r.tier) return false;
        if ((o === "2" || o === "3") && x.r.main_matches < +o) return false;
        return true;
      });
      var ev = sel.filter(function (x) { return x.r; }), prizes = ev.filter(function (x) { return x.r.tier; }).length;
      $("#hSummary").innerHTML = sel.length + " lines shown &middot; " + ev.length + " with results &middot; " + prizes + " prize-winning (random expectation &asymp; " + (ev.length * 0.0771).toFixed(1) + ")";
      var shown = sel.slice(0, 400);
      $("#hTable").innerHTML = sel.length ? tableHTML([{ t: "Draw" }, { t: "Generated" }, { t: "Strategy" }, { t: "Selected", html: true }, { t: "Actual result", html: true }, { t: "Main", r: true }, { t: "Stars", r: true }, { t: "Prize" }],
        shown.map(function (x) {
          return [fmtDate(x.b.draw_date) + (x.primary ? " \u2605" : ""), fmtDateTime(x.b.generated_at), STRAT_NAMES[x.l.strategy] || x.l.strategy,
            balls(x.l.main, x.l.stars, x.r ? { small: true, result: true, hitMain: x.r.matched_main, hitStars: x.r.matched_stars } : { small: true }),
            x.ev ? balls(x.ev.result.main, x.ev.result.stars, { small: true }) : '<span class="muted">awaiting</span>',
            x.r ? x.r.main_matches : "\u2013", x.r ? x.r.star_matches : "\u2013", x.r ? (x.r.tier ? "Tier " + x.r.tier + " (" + TIER_MATCH[x.r.tier] + ")" : "None") : "\u2013"];
        }), { maxH: 700 }) + (sel.length > 400 ? '<p class="small muted">Showing the first 400 lines - narrow the filters to see others.</p>' : "") + '<p class="tiny muted" style="margin-top:8px">\u2605 = primary shortlist. Green highlights mark matched numbers.</p>'
        : '<p class="muted">No lines match these filters yet. Recommendations are generated every Monday and Thursday at 9:00 UK time.</p>';
    }
    ["hStrat", "hFrom", "hTo", "hOut", "hPrim"].forEach(function (id) { document.getElementById(id).addEventListener("change", apply); });
    apply();
  };

  pages.strategies = function () {
    var bt = D.backtest, S = bt.strategies, ids = STRAT_ORDER.filter(function (s) { return S[s]; });
    var sorted = ids.slice().sort(function (a, b) { return S[b].prize.z - S[a].prize.z; });
    var h = '<div class="page-head"><div><h1>Strategy comparison</h1><p class="muted">Walk-forward backtest: for each of ' + bt.draws_tested.toLocaleString("en-GB") + " historical draws (" + fmtDate(bt.first_draw) + " &ndash; " + fmtDate(bt.last_draw) + "), every strategy generated " + bt.lines_per_draw + " lines using only earlier draws.</p></div></div>";
    h += '<div class="notice ' + (bt.any_significant ? "" : "good") + '"><b>Conclusion:</b> ' + esc(bt.conclusion) + "</div>";
    h += '<div class="card" style="margin-top:16px"><div class="card-head"><h2>Prize-winning rate by strategy (95% confidence intervals)</h2></div>' +
      legend([{ label: "Strategy rate & 95% CI", color: css("--series-1") }, { label: "Theoretical rate (random)", kind: "dash" }, { label: "Range of " + bt.n_random_baselines + " independent random baselines", color: "color-mix(in srgb, " + css("--text-secondary") + " 30%, transparent)" }]) +
      '<div class="chart-box tall"><canvas id="cRate"></canvas></div><p class="small muted">If a strategy had real predictive power its interval would sit clearly to the right of the dashed line and outside the grey band of pure-random baselines. Rates differ slightly from 1 in 13 because older draws had fewer Lucky Stars.</p></div>';
    h += '<div class="card" style="margin-top:16px"><div class="card-head"><h2>Leaderboard</h2><span class="small muted">Holm correction for ' + (ids.length - 1) + " strategies tested</span></div>" +
      tableHTML([{ t: "Strategy" }, { t: "Lines", r: true }, { t: "Prize rate", r: true }, { t: "Avg main matches", r: true }, { t: "Avg star matches", r: true }, { t: "Prize z", r: true }, { t: "p", r: true }, { t: "Holm p", r: true }, { t: "vs random baselines", r: true }, { t: "1st-half z", r: true }, { t: "2nd-half z", r: true }, { t: "Last 250 prize rate", r: true }, { t: "Verdict", wrap: true }],
        sorted.map(function (s) { var x = S[s]; return [x.name, x.lines.toLocaleString("en-GB"), fmtPct(x.prize_rate), fmtNum(x.main_mean, 4), fmtNum(x.star_mean, 4), sgn(x.prize.z, 2), fmtP(x.prize.p), fmtP(x.p_holm), "beats " + Math.round(100 * x.baseline_percentile) + "%", sgn(x.first_half_z, 2), sgn(x.second_half_z, 2), x.recent["250"] ? fmtPct(x.recent["250"].prize_rate) : "n/a", x.verdict]; }), { sortable: true, id: "tLead" }) + "</div>";
    h += '<div class="grid g-2" style="margin-top:16px"><div class="card"><div class="card-head"><h2>Overfitting check</h2></div><p class="small">Spearman correlation between strategy z-scores in the first and second halves of history: <b>' + fmtNum(bt.persistence.spearman_first_vs_second_half, 3) + "</b>.</p><p class=\"small muted\">" + esc(bt.persistence.interpretation) + "</p>" + legend([{ label: "One strategy (first-half z vs second-half z)", color: css("--series-1") }]) + '<div class="chart-box"><canvas id="cHalf"></canvas></div></div>' +
      '<div class="card"><div class="card-head"><h2>Cumulative extra prizes vs expectation</h2></div><div class="controls" id="cumPick">' + ids.map(function (s, i) { return '<label style="flex-direction:row;align-items:center;gap:4px"><input type="checkbox" value="' + s + '"' + (s === sorted[0] || s === sorted[sorted.length - 1] || s === "random" ? " checked" : "") + ">" + esc(S[s].name) + "</label>"; }).join("") + '</div><div id="cumLegend"></div><div class="chart-box"><canvas id="cCum"></canvas></div><p class="small muted">Lines drifting above or below zero are random walks; check whether any keeps drifting in the same direction across the whole period. Up to 4 shown.</p></div></div>';
    // match distribution
    var keys = ["0+0", "1+0", "2+0", "3+0", "4+0", "0+1", "1+1", "2+1", "3+1", "0+2", "1+2", "2+2", "3+2"];
    h += '<div class="card" style="margin-top:16px"><div class="card-head"><h2>Matching-number distribution (backtest)</h2><span class="small muted">share of lines; main+stars</span></div>' +
      tableHTML([{ t: "Strategy" }].concat(keys.map(function (k) { return { t: k, r: true }; })).concat([{ t: "4+ main", r: true }]),
        sorted.map(function (s) { var x = S[s], md = x.match_distribution; var big = 0; Object.keys(md).forEach(function (k) { if (+k.split("+")[0] >= 4) big += md[k]; });
          return [x.name].concat(keys.map(function (k) { return fmtPct((md[k] || 0) / x.lines, 1); })).concat([String(big)]); }), { sortable: true }) + "</div>";
    // live
    var live = ((D.evaluations || {}).summary || {}).by_strategy || {};
    h += '<div class="card" style="margin-top:16px"><div class="card-head"><h2>Live performance (real recommendations)</h2></div>';
    if (Object.keys(live).length) h += tableHTML([{ t: "Strategy" }, { t: "Lines", r: true }, { t: "Avg main matches", r: true }, { t: "Prizes", r: true }, { t: "Expected prizes", r: true }, { t: "Best" }],
      Object.keys(live).sort().map(function (s) { var x = live[s]; return [s === "_all" ? "All lines" : s === "_shortlist" ? "Primary shortlist" : (STRAT_NAMES[s] || s), x.lines, fmtNum(x.mean_main_matches, 3), x.prizes, fmtNum(x.expected_prizes, 2), x.best]; }), { sortable: true }) +
      '<p class="small muted" style="margin-top:8px">Live samples are small: it takes thousands of lines before any difference could be detected.</p>';
    else h += '<p class="muted">Live results will appear after the first recommended draw.</p>';
    h += "</div>";
    main.innerHTML = h;
    makeSortable($("#tLead"));
    var exp = bt.expected.prize_rate_per_line_current, br = bt.baselines.prize_rate_range;
    var avgExp = ids.reduce(function (a, s) { return a + (S[s].prize_rate - S[s].prize.mean_excess_per_draw / bt.lines_per_draw); }, 0) / ids.length;
    var bandPlugin = { id: "band", beforeDatasetsDraw: function (c) {
      var x = c.scales.x, a = c.chartArea, g = c.ctx;
      g.save(); g.fillStyle = "color-mix(in srgb, " + css("--text-secondary") + " 22%, transparent)";
      try { g.fillStyle = hexA(css("--text-secondary"), 0.18); } catch (e) {}
      g.fillRect(x.getPixelForValue(br[0]), a.top, x.getPixelForValue(br[1]) - x.getPixelForValue(br[0]), a.bottom - a.top);
      g.strokeStyle = css("--text-secondary"); g.setLineDash([5, 4]); g.lineWidth = 2;
      var px = x.getPixelForValue(avgExp); g.beginPath(); g.moveTo(px, a.top); g.lineTo(px, a.bottom); g.stroke(); g.restore();
    } };
    var ciLo = sorted.map(function (s) { var x = S[s]; return x.prize_rate + x.prize.ci95[0] / bt.lines_per_draw - x.prize.mean_excess_per_draw / bt.lines_per_draw; });
    var ciHi = sorted.map(function (s) { var x = S[s]; return x.prize_rate + x.prize.ci95[1] / bt.lines_per_draw - x.prize.mean_excess_per_draw / bt.lines_per_draw; });
    chart("cRate", { type: "bar", plugins: [bandPlugin], data: { labels: sorted.map(function (s) { return S[s].name; }), datasets: [
      { label: "95% CI", data: sorted.map(function (s, i) { return [ciLo[i], ciHi[i]]; }), backgroundColor: hexA(css("--series-1"), 0.35), borderRadius: 4, barPercentage: 0.35, borderSkipped: false },
      { type: "scatter", label: "Prize rate", data: sorted.map(function (s) { return { x: S[s].prize_rate, y: S[s].name }; }), backgroundColor: css("--series-1"), borderColor: css("--surface-1"), borderWidth: 2, pointRadius: 6 }] },
      options: baseOpts({ indexAxis: "y", interaction: { mode: "nearest", intersect: true }, scales: { x: { type: "linear", min: Math.floor(Math.min.apply(null, ciLo.concat([br[0]])) * 200) / 200, max: Math.ceil(Math.max.apply(null, ciHi.concat([br[1]])) * 200) / 200, ticks: { callback: function (v) { return (v * 100).toFixed(1) + "%"; } }, grid: { display: true, color: css("--grid") } }, y: { type: "category", grid: { display: false } } },
        plugins: { tooltip: { callbacks: { label: function (c) { var s = sorted[c.dataIndex], x = S[s]; return x.name + ": " + fmtPct(x.prize_rate) + " (95% CI " + fmtPct(ciLo[c.dataIndex]) + " to " + fmtPct(ciHi[c.dataIndex]) + "), z " + sgn(x.prize.z, 2); } } } } }) });
    chart("cHalf", { type: "scatter", data: { datasets: [{ label: "Strategies", data: ids.map(function (s) { return { x: S[s].first_half_z, y: S[s].second_half_z, n: S[s].name }; }), backgroundColor: css("--series-1"), borderColor: css("--surface-1"), borderWidth: 2, pointRadius: 6, pointHoverRadius: 8 }] },
      options: baseOpts({ interaction: { mode: "nearest", intersect: true }, scales: { x: { type: "linear", title: { display: true, text: "First-half z", color: css("--text-secondary") }, grid: { display: true, color: css("--grid") } }, y: { title: { display: true, text: "Second-half z", color: css("--text-secondary") } } },
        plugins: { tooltip: { callbacks: { label: function (c) { return c.raw.n + ": " + sgn(c.raw.x, 2) + " \u2192 " + sgn(c.raw.y, 2); } } } } }) });
    var cc = chart("cCum", { type: "line", data: { labels: [], datasets: [] }, options: baseOpts({ scales: { x: { ticks: { maxTicksLimit: 6 } } } }) });
    function setCum() {
      var pick = $all("#cumPick input:checked").map(function (i) { return i.value; }).slice(0, 4), cols = ["--series-1", "--series-2", "--series-3", "--series-7"];
      var first = S[pick[0] || "random"].cumulative_excess_prizes;
      cc.data.labels = first.map(function (p) { return p[0].slice(0, 7); });
      cc.data.datasets = pick.map(function (s, i) { return { label: S[s].name, data: S[s].cumulative_excess_prizes.map(function (p) { return p[1]; }), borderColor: css(cols[i]), backgroundColor: css(cols[i]), borderWidth: 2, pointRadius: 0, pointHitRadius: 6, tension: 0.1 }; });
      cc.update();
      $("#cumLegend").innerHTML = legend(pick.map(function (s, i) { return { label: S[s].name, color: css(cols[i]), kind: "line" }; }));
    }
    $all("#cumPick input").forEach(function (i) { i.addEventListener("change", function () { if ($all("#cumPick input:checked").length > 4) i.checked = false; setCum(); }); });
    setCum();
  };
  function hexA(hex, a) { var m = hex.replace("#", ""); if (m.length === 3) m = m.split("").map(function (c) { return c + c; }).join(""); var n = parseInt(m, 16); return "rgba(" + (n >> 16 & 255) + "," + (n >> 8 & 255) + "," + (n & 255) + "," + a + ")"; }

  pages.automation = function () {
    var st = D.status || {}, h0 = st.data_health || {}, runs = (st.runs || []).slice().reverse();
    var repo = CFG.repo, wf = repo ? "https://github.com/" + repo + "/actions/workflows/scheduler.yml" : null;
    var h = '<div class="page-head"><div><h1>Automation</h1><p class="muted">Runs on GitHub Actions. No computer of yours needs to be on.</p></div>' +
      pill(st.automation_status === "healthy" ? "Healthy" : st.automation_status ? "Needs attention" : "Unknown", st.automation_status === "healthy" ? "good" : st.automation_status ? "critical" : "neutral") + "</div>";
    if (st.open_errors && st.open_errors.length) h += '<div class="notice bad" style="margin-bottom:16px"><b>Errors in the last run:</b><br>' + st.open_errors.map(esc).join("<br>") + "</div>";
    var ng = nextGeneration();
    h += '<div class="grid g-2"><div class="card"><h2>Schedule &amp; status</h2><dl class="kv">' +
      "<dt>Last run</dt><dd>" + fmtDateTime(st.last_run) + ' <span class="muted small">' + ago(st.last_run) + "</span></dd>" +
      "<dt>Last successful run</dt><dd>" + fmtDateTime(st.last_success) + "</dd>" +
      "<dt>Last historical data import</dt><dd>" + fmtDateTime(st.last_data_import) + "</dd>" +
      "<dt>Last results verification</dt><dd>" + fmtDateTime(st.last_results_check) + "</dd>" +
      "<dt>Last generation</dt><dd>" + (st.last_generation ? fmtDateTime(st.last_generation.at) + " for " + fmtDate(st.last_generation.draw_date) + " (" + esc(st.last_generation.trigger) + ")" : "none yet") + "</dd>" +
      "<dt>Next scheduled generation</dt><dd>" + (ng ? fmtDateTime(ng.toISOString()) : "") + "</dd>" +
      "<dt>Next draw</dt><dd>" + fmtDate(nextDraw().iso, true) + "</dd>" +
      "<dt>Last analysis</dt><dd>" + fmtDateTime(st.last_analysis) + "</dd></dl>" +
      '<div class="controls" style="margin-top:14px">' + (wf ? '<a class="btn" href="' + wf + '" target="_blank" rel="noopener">Manual refresh (Run workflow) &#8599;</a>' : "") + '<button class="btn secondary" id="reload" type="button">Reload data</button></div>' +
      '<p class="small muted">Manual refresh opens GitHub; press <b>Run workflow</b> (choose \u201cgenerate\u201d to create lines for the next draw now). The site updates about 2 minutes later.</p></div>' +
      '<div class="card"><h2>Timetable (UK time)</h2>' + tableHTML([{ t: "When" }, { t: "What", wrap: true }], [
        ["Mon & Thu 09:00", "Update data, run statistics & backtests, generate and seal recommendations for the next draw"],
        ["Mon & Thu, later runs", "Catch-up runs if GitHub delayed or skipped the 09:00 run"],
        ["Tue & Fri ~22:00-01:00", "Collect official results and score every recommendation"],
        ["Wed & Sat morning + noon", "Retry results collection; alert if results still missing after 36 h"],
        ["Tue & Fri morning", "Last-chance catch-up generation if the Mon/Thu run failed"]]) +
      '<p class="small muted" style="margin-top:8px">GitHub runs on UTC; the workflow fires at both 08:00 and 09:00 UTC and the engine checks the real UK time, so the switch between GMT and BST is handled automatically.</p></div></div>';
    // sources
    var src = st.sources || {};
    h += '<div class="card" style="margin-top:16px"><h2>Data sources</h2>' + tableHTML([{ t: "Source" }, { t: "Last success" }, { t: "Last result", wrap: true }, { t: "Last error", wrap: true }],
      Object.keys(src).map(function (k) { var s = src[k], r = s.last_result; return [k, fmtDateTime(s.last_ok), r ? r.received + " received, " + r.added + " added, " + r.confirmed + " confirmed, " + r.conflicts + " conflicts, " + r.quarantined + " quarantined" : "", s.last_error || "none"]; })) + "</div>";
    // health
    h += '<div class="grid g-2" style="margin-top:16px"><div class="card"><h2>Data health</h2><dl class="kv">' +
      "<dt>Complete vs official sequence</dt><dd>" + (h0.complete_vs_official_sequence ? '<span class="ok">\u2713 Yes</span> &mdash; every draw up to official draw #' + h0.latest_official_draw_number + " is present" : "Not yet verified") + "</dd>" +
      "<dt>Draws stored</dt><dd>" + (h0.draws || "") + "</dd><dt>Regular draw dates expected</dt><dd>" + (h0.expected_regular_draws || "") + "</dd>" +
      "<dt>Confirmed by UK official source</dt><dd>" + (h0.confirmed_by_uk_official || 0) + "</dd><dt>Confirmed by 2+ sources</dt><dd>" + (h0.confirmed_by_multiple_sources || 0) + "</dd>" +
      "<dt>With jackpot information</dt><dd>" + (h0.with_jackpot_info || 0) + "</dd><dt>Quarantined records</dt><dd>" + (h0.quarantined || 0) + "</dd><dt>Source conflicts</dt><dd>" + (h0.conflicts || 0) + "</dd>" +
      "<dt>Scheduled dates without a record</dt><dd>" + ((h0.missing_regular_draws || []).map(function (d) { return fmtDate(d); }).join(", ") || "none") + "</dd>" +
      "<dt>Records on non-standard days</dt><dd>" + ((h0.off_schedule_dates || []).map(function (d) { return fmtDate(d); }).join(", ") || "none") + "</dd></dl>" +
      '<p class="small muted">Dates are never guessed: a record is only added or corrected from a source. Non-standard days may be genuine moved draws (e.g. holidays) or date errors in a source; they are kept, flagged, and reconciled automatically when an official source covers them.</p>' +
      '<p style="margin-top:10px"><a class="btn secondary" href="data/draws.csv" download>Export all draws (CSV)</a></p></div>' +
      '<div class="card"><h2>Recommendation ledger</h2>' + (D.predictions.chain.ok ? '<div class="notice good">Hash chain verified: ' + D.predictions.chain.batches + " sealed batches, none modified since generation.</div>" : '<div class="notice bad">' + esc(D.predictions.chain.problems.join("; ")) + "</div>") +
      '<p class="small muted" style="margin-top:10px">Each batch stores a SHA-256 hash of its content and of the previous batch. Editing an old recommendation would break the chain and be reported here and by the automated checks.</p>' +
      ((D.draws.quarantine || []).length ? "<h3 style=\"margin-top:14px\">Quarantined records</h3>" + tableHTML([{ t: "Date" }, { t: "Source" }, { t: "Reason", wrap: true }], D.draws.quarantine.map(function (q) { return [q.date, q.source, (q.errors || []).join("; ")]; })) : "") +
      ((D.draws.conflicts || []).length ? "<h3 style=\"margin-top:14px\">Conflicts</h3>" + tableHTML([{ t: "Date" }, { t: "Source" }, { t: "Theirs" }, { t: "Ours" }], D.draws.conflicts.map(function (c) { return [c.date, c.source, c.theirs.main.join(" ") + " + " + c.theirs.stars.join(" "), c.ours.main.join(" ") + " + " + c.ours.stars.join(" ")]; })) : "") + "</div></div>";
    h += '<div class="card" style="margin-top:16px"><h2>Run log</h2>' + tableHTML([{ t: "Started" }, { t: "Trigger" }, { t: "Result" }, { t: "Steps", wrap: true }, { t: "Errors", wrap: true }],
      runs.slice(0, 25).map(function (r) { return [fmtDateTime(r.at), r.event + " / " + r.mode, r.ok ? "\u2713 OK" : "\u2717 Failed", (r.steps || []).join(" \u00b7 "), (r.errors || []).join(" \u00b7 ")]; }), { maxH: 500 }) + "</div>";
    main.innerHTML = h;
    $("#reload").addEventListener("click", function () { load(true); });
  };

  pages.mine = function () {
    var t = myTickets(), nd = nextDraw().iso, today = todayUK();
    // draw dates to choose from: next 4 draws + last 8 results
    var dates = [], d0 = dateObj(nd);
    for (var k = 0; dates.length < 4 && k < 30; k++) { var dd = new Date(d0.getTime() + k * 864e5), iso = dd.toISOString().slice(0, 10); if (isDrawDay(iso)) dates.push(iso); }
    var past = D.draws.draws.slice(-8).reverse().map(function (x) { return x.date; }).filter(function (x) { return dates.indexOf(x) < 0; });
    var played = t.length, won = 0, total = 0, unknown = 0, checked = 0;
    t.forEach(function (x) { var r = ticketResult(x); if (!r) return; checked++; if (r.tier) { won++; if (r.gbp != null) total += r.gbp; else unknown++; } });
    var h = '<div class="page-head"><div><h1>My tickets</h1><p class="muted">Record the lines you actually bought. Each one is checked against the official result automatically.</p></div></div>';
    h += '<div class="grid g-4">' +
      '<div class="card"><div class="kpi-label">Lines recorded</div><div class="kpi-value num">' + played + '</div><div class="kpi-sub">' + checked + " already drawn &middot; cost about " + money(played * 2.5) + " (&pound;2.50 a line)</div></div>" +
      '<div class="card"><div class="kpi-label">Prizes won</div><div class="kpi-value num">' + won + '</div><div class="kpi-sub">out of ' + checked + " drawn lines</div></div>" +
      '<div class="card"><div class="kpi-label">Winnings (UK prize values)</div><div class="kpi-value num">' + money(total) + '</div><div class="kpi-sub">' + (unknown ? unknown + " prize(s) with amount not yet known" : "Official UK amounts per winner") + "</div></div>" +
      '<div class="card"><div class="kpi-label">Next draw</div><div class="kpi-value">' + fmtDate(nd) + '</div><div class="kpi-sub">Tickets close 7:30pm UK</div></div></div>';
    // add own numbers
    var pick = { main: [], stars: [] };
    h += '<div class="card" style="margin-top:16px"><div class="card-head"><h2>Add my own numbers</h2></div>' +
      '<div class="controls"><label>Draw<select id="mDraw">' + dates.map(function (x) { return '<option value="' + x + '">' + fmtDate(x, true) + (x === nd ? " (next)" : "") + "</option>"; }).join("") +
      (past.length ? '<optgroup label="Past draws">' + past.map(function (x) { return '<option value="' + x + '">' + fmtDate(x, true) + "</option>"; }).join("") + "</optgroup>" : "") + "</select></label></div>" +
      '<p class="small muted">Tap 5 numbers and 2 Lucky Stars.</p><div class="picker" id="mMain">' + Array.from({ length: 50 }, function (_, i) { return '<button type="button" class="ball pick" data-n="' + (i + 1) + '">' + (i + 1) + "</button>"; }).join("") + "</div>" +
      '<div class="picker" id="mStars" style="margin-top:10px">' + Array.from({ length: 12 }, function (_, i) { return '<button type="button" class="star pick" data-n="' + (i + 1) + '">' + (i + 1) + "</button>"; }).join("") + "</div>" +
      '<div class="controls" style="margin-top:12px"><button class="btn" type="button" id="mAdd" disabled>Save these numbers</button><button class="btn secondary" type="button" id="mClear">Clear</button><span class="small muted" id="mMsg"></span></div></div>';
    // list
    h += '<div class="card" style="margin-top:16px"><div class="card-head"><h2>My lines</h2></div>';
    if (!t.length) h += '<p class="muted">Nothing recorded yet. On the <a href="#dashboard">Dashboard</a>, tap <b>\u2606 I played this line</b> on the lines you bought, or add your own numbers above.</p>';
    else {
      var byDraw = {};
      t.forEach(function (x, i) { (byDraw[x.draw] = byDraw[x.draw] || []).push(i); });
      Object.keys(byDraw).sort().reverse().forEach(function (dd) {
        var first = ticketResult(t[byDraw[dd][0]]);
        h += '<h3 style="margin:14px 0 6px">' + fmtDate(dd, true) + (first ? ' <span class="small muted">&middot; result ' + balls(first.draw.main, first.draw.stars, { small: true }).replace('class="balls sm"', 'class="balls sm" style="display:inline-flex;vertical-align:middle"') + "</span>" : "") + "</h3>";
        byDraw[dd].forEach(function (i) {
          var x = t[i], r = ticketResult(x), tag;
          if (r) tag = r.tier ? '<span class="tag" style="background:var(--good);color:#fff">Won! ' + r.hm.length + "+" + r.hs.length + " &middot; Tier " + r.tier + (r.gbp != null ? " &middot; " + money(r.gbp) : "") + "</span>" : '<span class="tag">' + r.hm.length + "+" + r.hs.length + " &middot; no prize</span>";
          else tag = '<span class="tag">' + (dd < today || (dd === today && new Date().getUTCHours() >= 23) ? "Result not in yet" : "Awaiting draw") + "</span>";
          h += '<div class="line-card" style="margin-bottom:8px"><div class="line-meta"><span class="small">' + esc(x.src || "") + "</span>" + tag + "</div>" +
            balls(x.main, x.stars, r ? { result: true, hitMain: r.hm, hitStars: r.hs } : {}) +
            '<div class="line-meta"><span class="tiny muted">Added ' + fmtDateTime(x.added) + '</span><button type="button" class="btn secondary" data-del="' + i + '" style="padding:4px 10px;min-height:0">Remove</button></div></div>';
        });
      });
    }
    h += "</div>";
    h += '<div class="card" style="margin-top:16px"><div class="card-head"><h2>Keep a backup</h2></div><p class="small muted">Your lines are saved in this browser on this device only (nothing is sent anywhere). To move them to another phone or keep them safe, copy the backup code and paste it into "Restore" on the other device.</p>' +
      '<div class="controls"><button class="btn secondary" type="button" id="mCopy">Copy backup code</button><button class="btn secondary" type="button" id="mRestore">Restore from a code</button><span class="small muted" id="mBMsg"></span></div></div>';
    main.innerHTML = h;

    function refreshPick() {
      $all("#mMain .pick").forEach(function (b) { b.classList.toggle("on", pick.main.indexOf(+b.getAttribute("data-n")) >= 0); });
      $all("#mStars .pick").forEach(function (b) { b.classList.toggle("on", pick.stars.indexOf(+b.getAttribute("data-n")) >= 0); });
      $("#mAdd").disabled = !(pick.main.length === 5 && pick.stars.length === 2);
      $("#mMsg").textContent = pick.main.length + "/5 numbers, " + pick.stars.length + "/2 stars";
    }
    function toggle(arr, n, max) { var i = arr.indexOf(n); if (i >= 0) arr.splice(i, 1); else if (arr.length < max) arr.push(n); }
    $("#mMain").addEventListener("click", function (e) { var b = e.target.closest(".pick"); if (b) { toggle(pick.main, +b.getAttribute("data-n"), 5); refreshPick(); } });
    $("#mStars").addEventListener("click", function (e) { var b = e.target.closest(".pick"); if (b) { toggle(pick.stars, +b.getAttribute("data-n"), 2); refreshPick(); } });
    $("#mClear").addEventListener("click", function () { pick.main = []; pick.stars = []; refreshPick(); });
    $("#mAdd").addEventListener("click", function () {
      var m = pick.main.slice().sort(function (a, b) { return a - b; }), st = pick.stars.slice().sort(function (a, b) { return a - b; }), d = $("#mDraw").value;
      if (findTicket(d, m, st) >= 0) { $("#mMsg").textContent = "Already saved for that draw."; return; }
      var tt = myTickets(); tt.push({ draw: d, main: m, stars: st, src: "My own numbers", added: new Date().toISOString() });
      if (saveTickets(tt)) render();
    });
    $all("[data-del]").forEach(function (b) { b.addEventListener("click", function () { if (!confirm("Remove this line?")) return; var tt = myTickets(); tt.splice(+b.getAttribute("data-del"), 1); saveTickets(tt); render(); }); });
    $("#mCopy").addEventListener("click", function () {
      var code = btoa(unescape(encodeURIComponent(JSON.stringify(myTickets()))));
      (navigator.clipboard ? navigator.clipboard.writeText(code) : Promise.reject()).then(function () { $("#mBMsg").textContent = "Copied. Paste it into a note or message to keep it."; }, function () { prompt("Copy this backup code:", code); });
    });
    $("#mRestore").addEventListener("click", function () {
      var code = prompt("Paste your backup code:"); if (!code) return;
      try {
        var inc = JSON.parse(decodeURIComponent(escape(atob(code.trim())))), tt = myTickets(), n = 0;
        inc.forEach(function (x) { if (x && x.draw && x.main && x.main.length === 5 && x.stars && x.stars.length === 2 && findTicket(x.draw, x.main, x.stars) < 0) { tt.push(x); n++; } });
        tt.sort(function (a, b) { return a.draw < b.draw ? -1 : 1; });
        if (saveTickets(tt)) { alert(n + " line(s) restored."); render(); }
      } catch (e) { alert("That code could not be read."); }
    });
    refreshPick();
  };

  pages.method = function () {
    main.innerHTML = '<div class="page-head"><div><h1>Method &amp; limitations</h1></div></div><div class="card prose">' +
      "<h2>What this platform does</h2><p>It keeps a validated database of every EuroMillions draw since 13 February 2004, runs a battery of statistical tests on it, generates number selections with 13 independently implemented strategies, seals every recommendation before the draw, and scores it afterwards. Everything runs automatically on free infrastructure.</p>" +
      "<h2>The honest bottom line</h2><ul><li>Every valid line has exactly the same chance: <b>1 in 139,838,160</b> for the jackpot and about <b>1 in 13</b> for any prize.</li><li>The draw machines have no memory. Past frequencies, gaps, pairs and trends do not change future probabilities.</li><li>The strategies are tested to find out whether any of them behaves differently from random selection, not on the assumption that one will. So far none does after proper correction, which is what fair draws predict.</li><li>The one lever that is genuinely supported by evidence is <b>avoiding popular combinations</b>. It cannot raise your chance of winning, but it can reduce the chance of sharing a prize with other winners.</li></ul>" +
      "<h2>Strategies</h2><ul>" + STRAT_ORDER.map(function (s) { var x = (D.backtest.strategies || {})[s]; return "<li><b>" + esc(STRAT_NAMES[s]) + "</b> &mdash; " + esc(x ? x.summary : "") + "</li>"; }).join("") + "</ul>" +
      "<h2>How the shortlist is chosen</h2><p>" + esc((batches().slice(-1)[0] || { shortlist: { method: "" } }).shortlist.method) + "</p>" +
      "<h2>Statistical safeguards</h2><ul><li><b>Walk-forward backtesting:</b> each historical prediction uses only draws before it, so future information can't leak in.</li><li><b>No tuning on results:</b> strategy parameters are fixed in advance and versioned; nothing is optimised on the backtest, so there's nothing to overfit.</li><li><b>Random baselines:</b> 30 independent random-selection runs show how much variation pure luck produces.</li><li><b>Multiple-comparison correction:</b> Holm (family-wise) and Benjamini&ndash;Hochberg (false discovery rate) adjustments.</li><li><b>Monte Carlo tests</b> wherever textbook approximations are unreliable (short windows, maximum statistics, pair counts).</li><li><b>Without-replacement correction:</b> because each draw has 5 distinct numbers, frequency chi-squared statistics are rescaled by (k&minus;1)/(k&minus;m).</li><li><b>Rule changes:</b> Lucky Star analysis is era-adjusted (1&ndash;9, 1&ndash;11, 1&ndash;12).</li><li><b>Split-half persistence check</b> for overfitting.</li><li><b>Tamper-evident ledger:</b> recommendations are hash-chained and never edited.</li></ul>" +
      "<h2>Data sources</h2><ul><li><b>The National Lottery</b> (UK official) &mdash; latest draw, official draw number, prize-tier winners and UK prize values, UK Millionaire Maker; always takes priority.</li><li><b>win2day.at</b> (Austrian official operator) via the open lottery-archive mirror &mdash; full numbers history since 2004.</li><li><b>euro-millions.com</b> &mdash; independent results archive used to cross-check every draw and to supply historical jackpot amounts; never overrides an official source.</li><li>Cross-checking found 4 date-entry errors, 1 duplicate and 7 missing draws in the archive mirror; these are documented in <code>data/corrections.json</code>. The database now holds every draw up to the latest official draw number.</li><li>Records that fail validation, or exactly duplicate another draw, are quarantined, never silently used. Missing information is shown as \u201cnot available\u201d, never estimated.</li></ul>" +
      "<h2>Play responsibly</h2><p>The expected return of a EuroMillions ticket is well below its cost. Set a budget you are comfortable losing. Free, confidential support: <a href=\"https://www.begambleaware.org\" target=\"_blank\" rel=\"noopener\">BeGambleAware</a> &middot; National Gambling Helpline 0808 8020 133.</p>" +
      "<h2>Appearance</h2><p>The site follows your device's light/dark setting. <button class=\"btn secondary\" type=\"button\" id=\"mTheme\">Switch theme</button></p></div>";
    $("#mTheme").addEventListener("click", toggleTheme);
  };

  // ------------------------------------------------------------------ router, theme, loading
  function route() { var r = (location.hash || "#dashboard").slice(1).split("/")[0]; return pages[r] ? r : "dashboard"; }
  function render() {
    destroyCharts();
    var r = route();
    $all(".nav a").forEach(function (a) { a.classList.toggle("active", a.getAttribute("data-route") === r); if (a.getAttribute("data-route") === r) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
    try { pages[r](); } catch (e) { console.error(e); main.innerHTML = '<div class="notice bad">This page could not be displayed: ' + esc(e.message) + "</div>"; }
    document.title = ({ dashboard: "Dashboard", generator: "Generator", statistics: "Statistics", history: "History", strategies: "Strategies", automation: "Automation", method: "Method", mine: "My tickets" }[r]) + " \u00b7 EuroStats";
  }
  function toggleTheme() {
    var cur = document.documentElement.getAttribute("data-theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
    var nx = cur === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", nx);
    try { localStorage.setItem("em-theme", nx); } catch (e) {}
    render();
  }
  try { var saved = localStorage.getItem("em-theme"); if (saved) document.documentElement.setAttribute("data-theme", saved); } catch (e) {}
  document.getElementById("themeToggle").addEventListener("click", toggleTheme);

  function getJSON(name, bust) { return fetch("data/" + name + (bust ? "?t=" + Date.now() : ""), { cache: bust ? "no-store" : "default" }).then(function (r) { if (!r.ok) throw new Error(name + ": HTTP " + r.status); return r.json(); }); }
  function load(bust) {
    var names = ["draws", "analysis", "backtest", "predictions", "evaluations", "status"];
    return Promise.all(names.map(function (n) { return getJSON(n + ".json", bust); })).then(function (res) {
      names.forEach(function (n, i) { D[n] = res[i]; });
      _hist = null;
      render();
    }).catch(function (e) { main.innerHTML = '<div class="notice bad">Could not load data: ' + esc(e.message) + "</div>"; });
  }
  window.addEventListener("hashchange", function () { render(); main.focus({ preventScroll: true }); window.scrollTo(0, 0); });
  load(true);
})();
