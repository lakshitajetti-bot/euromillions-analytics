"""Recommendation ledger: generate, seal, never modify, evaluate.

Each recommendation batch is written once to data/predictions/<draw-date>.json.
The file contains a SHA-256 hash of its own content plus the hash of the
previous batch (a hash chain), so any later edit is detectable: the
dashboard shows the chain status, and `pipeline verify` fails if a sealed
file was changed. Results are stored separately in data/evaluations.json.
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import os
import secrets

from . import rules, store
from .history import History, line_features
from .popularity import popularity_score
from .rng import Rng, seed_from, sha256_hex
from .strategies import STRATEGIES, STRATEGY_IDS, STRATEGY_VERSION, generate_lines

PRED_DIR = os.path.join(store.DATA_DIR, "predictions")
EVAL_PATH = os.path.join(store.DATA_DIR, "evaluations.json")
LINES_PER_STRATEGY = 3
PRIMARY_SIZE = 5

LIMITATIONS = [
    "EuroMillions draws are random and independent. No method can predict them; every line has the same "
    "1 in 139,838,160 chance of winning the jackpot.",
    "Strategy rankings come from walk-forward backtests. Unless a strategy is marked significant after "
    "multiple-comparison correction, differences between strategies are consistent with luck.",
    "The 'popularity' score is a heuristic based on documented player behaviour. It may reduce the chance of "
    "sharing a jackpot if you win, but it does not change the chance of winning.",
    "The expected return of any EuroMillions ticket is well below its price. Play only for entertainment and "
    "within a budget.",
]


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def seal(batch: dict) -> dict:
    body = {k: v for k, v in batch.items() if k != "hash"}
    batch["hash"] = sha256_hex(canonical(body))
    return batch


def list_batches() -> list[dict]:
    out = []
    for p in sorted(glob.glob(os.path.join(PRED_DIR, "*.json"))):
        with open(p, encoding="utf-8") as fh:
            out.append(json.load(fh))
    out.sort(key=lambda b: (b["draw_date"], b["generated_at"]))
    return out


def batch_path(draw_date: str) -> str:
    return os.path.join(PRED_DIR, f"{draw_date}.json")


def verify_chain() -> dict:
    batches = list_batches()
    problems = []
    prev = None
    for b in batches:
        body = {k: v for k, v in b.items() if k != "hash"}
        if sha256_hex(canonical(body)) != b.get("hash"):
            problems.append(f"{b['draw_date']}: content hash mismatch (file was modified after sealing)")
        if b.get("prev_hash") != prev:
            problems.append(f"{b['draw_date']}: chain link broken")
        prev = b.get("hash")
    return {"ok": not problems, "batches": len(batches), "problems": problems, "head": prev}


def _rank_strategies(backtest: dict | None, live: dict | None) -> list[dict]:
    ranks = []
    for sid in STRATEGY_IDS:
        bt = (backtest or {}).get("strategies", {}).get(sid, {})
        z = bt.get("prize", {}).get("z", 0.0)
        ranks.append({"strategy": sid, "name": STRATEGIES[sid]["name"], "backtest_z": round(z, 3),
                      "backtest_prize_rate": bt.get("prize_rate"),
                      "significant": bt.get("significant", False), "p_holm": bt.get("p_holm"),
                      "significantly_worse": bool(bt.get("significant")) and z < 0,
                      "live": (live or {}).get(sid)})
    ranks.sort(key=lambda r: (-r["backtest_z"], r["strategy"]))
    for i, r in enumerate(ranks, 1):
        r["rank"] = i
    return ranks


def describe_line(main, stars, h: History, past: set) -> dict:
    f = line_features(main)
    n = h.n
    sums = sorted(h.sums)
    below = sum(1 for s in sums if s < f["sum"])
    order = sorted(range(1, 51), key=lambda x: (-h.main_count[x], x))
    rank = {x: i + 1 for i, x in enumerate(order)}
    sz = h.star_z(rules.STAR_MAX)
    srank_order = sorted(range(1, rules.STAR_MAX + 1), key=lambda s: (-sz[s], s))
    srank = {s: i + 1 for i, s in enumerate(srank_order)}
    pop, reasons = popularity_score(main, stars, past, h.draws[-1]["main"] if h.draws else None)
    return {
        "sum": f["sum"], "sum_percentile": round(100 * below / max(1, n)), "odd": f["odd"], "even": 5 - f["odd"],
        "low": f["low"], "high": 5 - f["low"], "span": f["span"], "consecutive_pairs": f["consecutive_pairs"],
        "primes": f["primes"],
        "numbers": [{"n": x, "count": h.main_count[x], "rank": rank[x], "draws_since_seen": h.main_gap(x)} for x in main],
        "stars": [{"n": s, "count": h.star_count[s], "rank_era_adjusted": srank[s], "draws_since_seen": h.star_gap(s)}
                  for s in stars],
        "popularity": pop, "popularity_reasons": reasons,
        "historical_matches": _historical_matches(main, stars, h),
    }


def _historical_matches(main, stars, h: History) -> dict:
    """How this line would have done against every past draw (descriptive only)."""
    best = 0
    tiers = 0
    sm, ss = set(main), set(stars)
    for d in h.draws:
        a = len(sm.intersection(d["main"]))
        b = len(ss.intersection(d["stars"]))
        best = max(best, a)
        if rules.prize_tier(a, b) is not None:
            tiers += 1
    return {"best_main_match": best, "would_have_won_prizes": tiers, "draws_checked": h.n}


def generate(draws: list[dict], draw_date: dt.date, backtest: dict | None, live: dict | None,
             trigger: str, now_utc: dt.datetime | None = None) -> dict:
    now_utc = now_utc or dt.datetime.now(dt.timezone.utc)
    path = batch_path(draw_date.isoformat())
    if os.path.exists(path):
        raise FileExistsError(f"Recommendations for {draw_date} already exist and are sealed")
    history = [d for d in draws if d["date"] < draw_date.isoformat()]
    h = History()
    for d in history:
        h.add(d)
    smax = rules.star_max_for(draw_date)
    salt = secrets.token_hex(4)
    taken: set = set()
    lines = []
    past = {tuple(d["main"]) for d in history}
    for sid in STRATEGY_IDS:
        rng = Rng(seed_from("live", sid, draw_date.isoformat(), salt))
        for ln in generate_lines(sid, h, rng, smax, LINES_PER_STRATEGY, taken):
            lid = f"L{len(lines) + 1:02d}"
            lines.append({"id": lid, "strategy": sid, "strategy_name": STRATEGIES[sid]["name"],
                          "main": ln["main"], "stars": ln["stars"], "rationale": ln["rationale"],
                          "stats": describe_line(ln["main"], ln["stars"], h, past)})
    ranking = _rank_strategies(backtest, live)
    eligible = [r["strategy"] for r in ranking if not r["significantly_worse"] and r["strategy"] != "random"]
    primary, used_numbers = [], set()
    for sid in eligible:
        if len(primary) >= PRIMARY_SIZE:
            break
        cands = [ln for ln in lines if ln["strategy"] == sid]
        cands.sort(key=lambda ln: (ln["stats"]["popularity"], len(used_numbers.intersection(ln["main"])), ln["id"]))
        if cands:
            primary.append(cands[0]["id"])
            used_numbers.update(cands[0]["main"])
    alternatives = []
    for sid in [r["strategy"] for r in ranking]:
        for ln in sorted([ln for ln in lines if ln["strategy"] == sid and ln["id"] not in primary],
                         key=lambda ln: (ln["stats"]["popularity"], ln["id"]))[:1]:
            alternatives.append(ln["id"])
    prev = verify_chain()
    uk = now_utc.astimezone(rules.UK_TZ)
    batch = {
        "schema": 1,
        "draw_date": draw_date.isoformat(),
        "draw_weekday": draw_date.strftime("%A"),
        "generated_at": now_utc.replace(microsecond=0).isoformat(),
        "generated_at_uk": uk.replace(microsecond=0).isoformat(),
        "trigger": trigger,
        "strategy_version": STRATEGY_VERSION,
        "seed_salt": salt,
        "star_max": smax,
        "data_snapshot": {"draws_used": h.n, "last_draw_used": history[-1]["date"] if history else None},
        "lines": lines,
        "shortlist": {
            "primary": primary,
            "alternatives": alternatives,
            "method": (
                "Strategies are ranked by their walk-forward backtest result (prize-winning rate vs. the exact "
                "theoretical rate, as a z-score). Strategies significantly WORSE than random are excluded; the "
                "pure-random control is shown as an alternative. From each of the top five strategies the line with "
                "the lowest popularity score is chosen, preferring lines that overlap least with lines already "
                "picked. Because no ranking is statistically reliable unless marked significant, all lines have "
                "the same chance of winning; the shortlist mainly reduces the chance of sharing a prize and spreads "
                "coverage across different numbers."),
        },
        "strategy_ranking": ranking,
        "limitations": LIMITATIONS,
        "prev_hash": prev["head"],
    }
    seal(batch)
    os.makedirs(PRED_DIR, exist_ok=True)
    with open(path, "x", encoding="utf-8") as fh:  # 'x' = fail if the file exists
        json.dump(batch, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    return batch


def load_evaluations() -> dict:
    if os.path.exists(EVAL_PATH):
        with open(EVAL_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return {"schema": 1, "draws": {}}


def evaluate_all(draws: list[dict]) -> dict:
    """Score every sealed batch whose draw result is now known. Never touches the batch files."""
    ev = load_evaluations()
    by_date = {d["date"]: d for d in draws}
    for b in list_batches():
        res = by_date.get(b["draw_date"])
        if not res:
            continue
        key = b["draw_date"]
        existing = ev["draws"].get(key)
        if existing and existing.get("batch_hash") == b["hash"] and existing["result"]["main"] == res["main"] \
                and existing["result"]["stars"] == res["stars"]:
            continue
        lines = {}
        dm, ds = set(res["main"]), set(res["stars"])
        for ln in b["lines"]:
            a = len(dm.intersection(ln["main"]))
            c = len(ds.intersection(ln["stars"]))
            lines[ln["id"]] = {"main_matches": a, "star_matches": c, "tier": rules.prize_tier(a, c),
                               "matched_main": sorted(dm.intersection(ln["main"])),
                               "matched_stars": sorted(ds.intersection(ln["stars"]))}
        ev["draws"][key] = {"batch_hash": b["hash"], "evaluated_at": store.now_iso(),
                            "result": {"main": res["main"], "stars": res["stars"], "sources": res.get("sources")},
                            "lines": lines}
    ev["summary"] = live_summary(ev)
    with open(EVAL_PATH, "w", encoding="utf-8") as fh:
        json.dump(ev, fh, indent=1)
    return ev


def live_summary(ev: dict) -> dict:
    batches = {b["draw_date"]: b for b in list_batches()}
    per = {}
    for date, e in ev["draws"].items():
        b = batches.get(date)
        if not b:
            continue
        smax = b["star_max"]
        p_any = sum(rules.tier_probabilities(smax).values())
        primary = set(b["shortlist"]["primary"])
        for ln in b["lines"]:
            r = e["lines"].get(ln["id"])
            if not r:
                continue
            for key in (ln["strategy"], "_shortlist" if ln["id"] in primary else None, "_all"):
                if key is None:
                    continue
                s = per.setdefault(key, {"lines": 0, "main_matches": 0, "star_matches": 0, "prizes": 0,
                                         "expected_prizes": 0.0, "best": "0+0", "tiers": {}})
                s["lines"] += 1
                s["main_matches"] += r["main_matches"]
                s["star_matches"] += r["star_matches"]
                s["expected_prizes"] += p_any
                if r["tier"]:
                    s["prizes"] += 1
                    s["tiers"][str(r["tier"])] = s["tiers"].get(str(r["tier"]), 0) + 1
                bm, bs = map(int, s["best"].split("+"))
                if (r["main_matches"], r["star_matches"]) > (bm, bs):
                    s["best"] = f"{r['main_matches']}+{r['star_matches']}"
    for s in per.values():
        s["mean_main_matches"] = round(s["main_matches"] / s["lines"], 4) if s["lines"] else None
        s["expected_prizes"] = round(s["expected_prizes"], 3)
    return {"draws_evaluated": len(ev["draws"]), "by_strategy": per}
