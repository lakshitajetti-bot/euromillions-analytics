"""Walk-forward backtesting of every strategy against random baselines.

For each historical draw t (after a warm-up year), each strategy generates
lines using ONLY draws 0..t-1, the lines are scored against draw t, and only
then is draw t added to the history. No parameter is tuned on the results,
so there is nothing to overfit; the split-half check below verifies that
apparent 'good' performance does not persist (which is what randomness
predicts).

Results are cached per draw so the twice-weekly update only computes new draws.
"""
from __future__ import annotations

import hashlib
import json
import math
import os

from . import mathx, rules, store
from .history import History
from .rng import Rng, seed_from
from .strategies import STRATEGIES, STRATEGY_IDS, STRATEGY_VERSION, generate_lines

LINES_PER_DRAW = 3
WARMUP = 52
N_BASELINES = 30
CACHE_PATH = os.path.join(store.DATA_DIR, "backtest_cache.json")
OUT_PATH = os.path.join(store.DATA_DIR, "backtest.json")


def _draw_key(d):
    return f"{d['date']}:{','.join(map(str, d['main']))}+{','.join(map(str, d['stars']))}"


def _digest(draws):
    h = hashlib.sha256()
    for d in draws:
        h.update(_draw_key(d).encode())
    return h.hexdigest()


def score_lines(lines, draw):
    """Return (sum main matches, sum star matches, n prize lines, list of 'm+s' strings)."""
    dm, ds = set(draw["main"]), set(draw["stars"])
    mm = sm = prize = 0
    ms = []
    for ln in lines:
        a = len(dm.intersection(ln["main"]))
        b = len(ds.intersection(ln["stars"]))
        mm += a
        sm += b
        if rules.prize_tier(a, b) is not None:
            prize += 1
        ms.append(f"{a}+{b}")
    return mm, sm, prize, ms


def _load_cache():
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def run(draws: list[dict], progress=False) -> dict:
    cache = _load_cache()
    config = {"version": STRATEGY_VERSION, "k": LINES_PER_DRAW, "warmup": WARMUP, "baselines": N_BASELINES}
    rows = []
    if cache and cache.get("config") == config:
        n_cached = len(cache["rows"])
        if n_cached and WARMUP + n_cached <= len(draws) and \
                _digest(draws[: WARMUP + n_cached]) == cache.get("digest"):
            rows = cache["rows"]
    h = History()
    for d in draws[: WARMUP + len(rows)]:
        h.add(d)
    for t in range(WARMUP + len(rows), len(draws)):
        target = draws[t]
        smax = target["star_max"]
        row = {"date": target["date"], "smax": smax, "s": {}, "b": []}
        for sid in STRATEGY_IDS:
            rng = Rng(seed_from("backtest", sid, target["date"], STRATEGY_VERSION))
            lines = generate_lines(sid, h, rng, smax, LINES_PER_DRAW, set())
            mm, sm, pz, ms = score_lines(lines, target)
            row["s"][sid] = [mm, sm, pz, ms]
        for b in range(N_BASELINES):
            rng = Rng(seed_from("baseline", b, target["date"]))
            lines = generate_lines("random", h, rng, smax, LINES_PER_DRAW, set())
            mm, sm, pz, _ = score_lines(lines, target)
            row["b"].append([mm, sm, pz])
        rows.append(row)
        h.add(target)
        if progress and t % 200 == 0:
            print(f"  backtest {t}/{len(draws)}", flush=True)
    with open(CACHE_PATH, "w", encoding="utf-8") as fh:
        json.dump({"config": config, "digest": _digest(draws[: WARMUP + len(rows)]), "rows": rows}, fh,
                  separators=(",", ":"))
    result = summarise(rows)
    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)
    return result


def _expected(row):
    smax = row["smax"]
    k = LINES_PER_DRAW
    p_any = sum(rules.tier_probabilities(smax).values())
    return k * 0.5, k * 4.0 / smax, k * p_any


def _metric_stats(values, expected):
    diffs = [v - e for v, e in zip(values, expected)]
    T = len(diffs)
    m = mathx.mean(diffs)
    sd = math.sqrt(mathx.variance(diffs)) if T > 1 else float("nan")
    se = sd / math.sqrt(T) if T > 1 else float("nan")
    z = m / se if se and se > 0 else 0.0
    return {"mean_excess_per_draw": m, "se": se, "z": z, "p": mathx.two_sided_p_from_z(z),
            "ci95": [m - 1.96 * se, m + 1.96 * se]}


def summarise(rows: list[dict]) -> dict:
    k = LINES_PER_DRAW
    T = len(rows)
    exp = [_expected(r) for r in rows]
    tier_p = rules.tier_probabilities(rules.STAR_MAX)
    out = {"generated_at": store.now_iso(), "draws_tested": T, "lines_per_draw": k,
           "first_draw": rows[0]["date"] if rows else None, "last_draw": rows[-1]["date"] if rows else None,
           "warmup_draws": WARMUP, "n_random_baselines": N_BASELINES,
           "expected": {"main_matches_per_line": 0.5,
                        "star_matches_per_line_current": 4 / rules.STAR_MAX,
                        "prize_rate_per_line_current": sum(tier_p.values())},
           "strategies": {}, "baselines": {}}
    # random baselines distribution
    base_rates = []
    base_main = []
    for b in range(N_BASELINES):
        base_rates.append(sum(r["b"][b][2] for r in rows) / (T * k))
        base_main.append(sum(r["b"][b][0] for r in rows) / (T * k))
    out["baselines"] = {"prize_rate": base_rates, "main_mean": base_main,
                        "prize_rate_range": [min(base_rates), max(base_rates)] if base_rates else None,
                        "main_mean_range": [min(base_main), max(base_main)] if base_main else None}
    pvals = {}
    half = T // 2
    for sid in STRATEGY_IDS:
        mm = [r["s"][sid][0] for r in rows]
        sm = [r["s"][sid][1] for r in rows]
        pz = [r["s"][sid][2] for r in rows]
        dist = {}
        for r in rows:
            for key in r["s"][sid][3]:
                dist[key] = dist.get(key, 0) + 1
        prize_rate = sum(pz) / (T * k)
        main_mean = sum(mm) / (T * k)
        st_main = _metric_stats(mm, [e[0] for e in exp])
        st_star = _metric_stats(sm, [e[1] for e in exp])
        st_prize = _metric_stats(pz, [e[2] for e in exp])
        first = _metric_stats(pz[:half], [e[2] for e in exp[:half]])
        second = _metric_stats(pz[half:], [e[2] for e in exp[half:]])
        recent = {}
        for w in (100, 250):
            if T >= w:
                recent[str(w)] = {"prize_rate": sum(pz[-w:]) / (w * k), "main_mean": sum(mm[-w:]) / (w * k)}
        pct = sum(1 for b in base_rates if b < prize_rate) / max(1, len(base_rates))
        tiers = {}
        for key, c in dist.items():
            a, b = map(int, key.split("+"))
            t = rules.prize_tier(a, b)
            if t:
                tiers[str(t)] = tiers.get(str(t), 0) + c
        # cumulative prize-rate series (sampled) for charts
        series, acc, acc_e = [], 0, 0.0
        step = max(1, T // 120)
        for i, (v, e) in enumerate(zip(pz, exp)):
            acc += v
            acc_e += e[2]
            if i % step == 0 or i == T - 1:
                series.append([rows[i]["date"], round(acc - acc_e, 3)])
        out["strategies"][sid] = {
            "name": STRATEGIES[sid]["name"], "family": STRATEGIES[sid]["family"],
            "summary": STRATEGIES[sid]["summary"],
            "lines": T * k, "prize_lines": sum(pz), "prize_rate": prize_rate,
            "main_mean": main_mean, "star_mean": sum(sm) / (T * k),
            "main_matches": st_main, "star_matches": st_star, "prize": st_prize,
            "first_half_z": first["z"], "second_half_z": second["z"],
            "baseline_percentile": pct, "recent": recent,
            "match_distribution": dict(sorted(dist.items())), "tier_counts": tiers,
            "cumulative_excess_prizes": series,
        }
        pvals[sid] = st_prize["p"]
    # Multiple-comparison correction (all non-control strategies)
    tested = [s for s in STRATEGY_IDS if s != "random"]
    holm = mathx.holm([pvals[s] for s in tested])
    bh = mathx.benjamini_hochberg([pvals[s] for s in tested])
    for s, ph, pb in zip(tested, holm, bh):
        out["strategies"][s]["p_holm"] = ph
        out["strategies"][s]["p_bh"] = pb
    out["strategies"]["random"]["p_holm"] = pvals["random"]
    out["strategies"]["random"]["p_bh"] = pvals["random"]
    # Persistence / overfitting check across halves
    fz = [out["strategies"][s]["first_half_z"] for s in STRATEGY_IDS]
    sz = [out["strategies"][s]["second_half_z"] for s in STRATEGY_IDS]
    rho = mathx.spearman(fz, sz)
    out["persistence"] = {
        "spearman_first_vs_second_half": rho,
        "interpretation": (
            "Strategy rankings in the first half of history do not predict rankings in the second half "
            "(as expected if all strategies are equivalent to random)." if not (rho == rho) or abs(rho) < 0.5 else
            "Rankings show some consistency between halves; check whether any strategy is individually significant.")}
    for sid, st in out["strategies"].items():
        sig = st["p_holm"] < 0.05
        direction = "better" if st["prize"]["z"] > 0 else "worse"
        if sid == "random":
            verdict = "Control strategy. Its deviation from theory shows the size of pure chance."
        elif sig:
            verdict = (f"Statistically significant after Holm correction ({direction} than random). "
                       "Treat with caution and confirm on future draws before trusting it.")
        else:
            verdict = ("No evidence of performance different from random selection "
                       f"(prize-rate z = {st['prize']['z']:+.2f}, Holm-adjusted p = {st['p_holm']:.2f}).")
        st["verdict"] = verdict
        st["significant"] = sig
    out["any_significant"] = any(out["strategies"][s]["significant"] for s in tested)
    out["conclusion"] = (
        "At least one strategy shows a statistically significant difference after correction. Because "
        "draws are physically random, this is most likely a false positive or data issue and must be "
        "confirmed out-of-sample." if out["any_significant"] else
        "No strategy performs significantly differently from random selection after correcting for "
        "multiple comparisons. This is exactly what independent, fair draws predict.")
    return out
