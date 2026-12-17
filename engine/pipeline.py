"""Command-line entry point used by GitHub Actions (and for local runs).

    python -m engine.pipeline auto          # what the scheduler runs
    python -m engine.pipeline update        # refresh draw data only
    python -m engine.pipeline analyse       # statistics + backtest
    python -m engine.pipeline generate [--force-now] [--draw YYYY-MM-DD]
    python -m engine.pipeline evaluate
    python -m engine.pipeline verify        # integrity checks (exit 1 on failure)
    python -m engine.pipeline bootstrap --archive-file path.csv

`auto` decides what to do from the current UK time (GMT/BST handled by
zoneinfo), so the workflow can safely fire at several UTC times.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import traceback

from . import analysis, backtest, predictions, rules, sources, store

STATUS_PATH = os.path.join(store.DATA_DIR, "status.json")
GENERATION_HOUR_UK = 9
RESULTS_GRACE_HOURS = 36


def load_status() -> dict:
    if os.path.exists(STATUS_PATH):
        with open(STATUS_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return {"runs": [], "sources": {}, "alerts": []}


def save_status(st: dict) -> None:
    st["runs"] = st["runs"][-60:]
    with open(STATUS_PATH, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)


def next_generation_time(now_uk: dt.datetime) -> dt.datetime:
    d = now_uk.date()
    for i in range(0, 8):
        day = d + dt.timedelta(days=i)
        if day.weekday() in (0, 3):
            t = dt.datetime.combine(day, dt.time(GENERATION_HOUR_UK), tzinfo=rules.UK_TZ)
            if t > now_uk:
                return t
    raise RuntimeError("unreachable")


# ------------------------------------------------------------------ steps

def step_update(st: dict, log: list) -> dict:
    db = store.load()
    ok_any = False
    plan = [("national-lottery", sources.fetch_national_lottery)]
    latest = db["draws"][-1]["date"] if db["draws"] else None
    plan.append(("win2day", sources.fetch_archive))
    plan.append(("euro-millions.com", sources.fetch_em_com_recent))
    blocked = {c["date"] for c in sources.load_corrections().get("remove", [])}
    apply_corrections(db, log)
    db["draws"].sort(key=lambda r: r["date"])
    for name, fn in plan:
        src = st["sources"].setdefault(name, {})
        try:
            recs, meta = fn()
            summary = store.merge(db, recs, name, blocked)
            src.update({"last_ok": store.now_iso(), "last_result": summary, "raw": meta, "last_error": None})
            log.append(f"{name}: received {summary['received']}, added {summary['added']}, "
                       f"confirmed {summary['confirmed']}, conflicts {summary['conflicts']}")
            ok_any = True
        except Exception as exc:  # a failing source must not stop the run
            src.update({"last_error": f"{store.now_iso()} {exc}"})
            log.append(f"{name}: FAILED ({exc})")
    apply_corrections(db, log)
    db["draws"].sort(key=lambda r: r["date"])
    db["complete_vs_official_sequence"] = store.derive_draw_numbers(db)
    if ok_any:
        store.save(db)
        st["last_data_import"] = store.now_iso()
    st["data_health"] = health(db)
    if latest != (db["draws"][-1]["date"] if db["draws"] else None):
        log.append(f"latest draw now {db['draws'][-1]['date']}")
    if not ok_any:
        raise RuntimeError("all data sources failed; using stored data")
    return db


def apply_corrections(db: dict, log: list) -> None:
    corr = sources.load_corrections()
    flagged = {c["date"]: c for c in corr.get("flag", [])}
    removed = {c["date"]: c for c in corr.get("remove", [])}
    keep = []
    for r in db["draws"]:
        if r["date"] in removed:
            if not any(q.get("date") == r["date"] and q.get("source") == "corrections" for q in db["quarantine"]):
                db["quarantine"].append({"date": r["date"], "source": "corrections", "at": store.now_iso(),
                                         "errors": [removed[r["date"]]["reason"]], "record": r})
                log.append(f"correction: removed {r['date']} ({removed[r['date']]['reason']})")
            continue
        if r["date"] in flagged and "suspect" not in r["flags"]:
            r["flags"].append("suspect")
            r["flag_reason"] = flagged[r["date"]]["reason"]
        keep.append(r)
    db["draws"] = keep


def health(db: dict) -> dict:
    g = store.detect_gaps(db)
    with_jackpot = sum(1 for r in db["draws"] if r.get("jackpot"))
    official = sum(1 for r in db["draws"] if "national-lottery" in r["sources"] or "fdj" in r["sources"])
    multi = sum(1 for r in db["draws"] if len(r["sources"]) > 1)
    return {"complete_vs_official_sequence": db.get("complete_vs_official_sequence", False),
            "latest_official_draw_number": max((r["draw_number"] for r in db["draws"] if r.get("draw_number")), default=None),
            "draws": len(db["draws"]), "first": db["draws"][0]["date"] if db["draws"] else None,
            "last": db["draws"][-1]["date"] if db["draws"] else None,
            "expected_regular_draws": g["expected"], "missing_regular_draws": g["missing"],
            "off_schedule_dates": g["off_schedule"], "quarantined": len(db["quarantine"]),
            "conflicts": len(db["conflicts"]), "with_jackpot_info": with_jackpot,
            "confirmed_by_uk_official": official, "confirmed_by_multiple_sources": multi,
            "suspect": [r["date"] for r in db["draws"] if "suspect" in r["flags"]]}


def step_analyse(db: dict, log: list, sims: int) -> tuple[dict, dict]:
    draws = store.analysis_draws(db)
    a = analysis.run(draws, n_sims=sims)
    log.append(f"analysis: {a['summary']['tests_run']} tests, {a['summary']['significant_after_correction']} significant after correction")
    b = backtest.run(draws)
    log.append(f"backtest: {b['draws_tested']} draws, any significant = {b['any_significant']}")
    return a, b


def load_backtest() -> dict | None:
    if os.path.exists(backtest.OUT_PATH):
        with open(backtest.OUT_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def step_generate(db: dict, draw_date: dt.date, trigger: str, log: list, st: dict) -> dict | None:
    if os.path.exists(predictions.batch_path(draw_date.isoformat())):
        log.append(f"generate: recommendations for {draw_date} already sealed - nothing to do")
        return None
    ev = predictions.load_evaluations()
    live = (ev.get("summary") or {}).get("by_strategy")
    batch = predictions.generate(store.analysis_draws(db), draw_date, load_backtest(), live, trigger)
    st["last_generation"] = {"at": batch["generated_at"], "draw_date": batch["draw_date"], "trigger": trigger,
                             "lines": len(batch["lines"])}
    log.append(f"generate: sealed {len(batch['lines'])} lines for {draw_date} (hash {batch['hash'][:12]})")
    return batch


def step_evaluate(db: dict, log: list, st: dict) -> None:
    ev = predictions.evaluate_all(store.analysis_draws(db))
    st["last_results_check"] = store.now_iso()
    log.append(f"evaluate: {len(ev['draws'])} draws evaluated")


def results_overdue(db: dict, now_uk: dt.datetime) -> list[str]:
    """Scheduled draws that should have results by now but are missing."""
    have = {r["date"] for r in db["draws"]}
    out = []
    for d in rules.expected_draw_dates(now_uk.date() - dt.timedelta(days=14), now_uk.date()):
        draw_dt = dt.datetime.combine(d, rules.DRAW_TIME_UK, tzinfo=rules.UK_TZ)
        if d.isoformat() not in have and now_uk - draw_dt > dt.timedelta(hours=RESULTS_GRACE_HOURS):
            out.append(d.isoformat())
    return out


# ------------------------------------------------------------------ orchestration

def run_auto(args) -> int:
    st = load_status()
    now_uk = rules.uk_now() if not args.now else dt.datetime.fromisoformat(args.now).astimezone(rules.UK_TZ)
    run = {"at": store.now_iso(), "at_uk": now_uk.replace(microsecond=0).isoformat(), "mode": args.mode,
           "event": os.environ.get("GITHUB_EVENT_NAME", "local"), "steps": [], "errors": [], "ok": True}
    log = run["steps"]

    def guard(name, fn, *a, fatal=False):
        try:
            return fn(*a)
        except Exception as exc:
            run["errors"].append(f"{name}: {exc}")
            run["ok"] = False
            traceback.print_exc()
            if fatal:
                raise
            return None

    db = guard("update", step_update, st, log)
    if db is None:
        db = store.load()
        st["data_health"] = health(db)
    if not db["draws"]:
        run["errors"].append("no draw data available")
        return finish(st, run)
    guard("evaluate", step_evaluate, db, log, st)
    want_analysis = args.mode in ("full", "generate") or not os.path.exists(backtest.OUT_PATH) \
        or (st.get("last_analysis_draw") != db["draws"][-1]["date"])
    if want_analysis:
        if guard("analyse", step_analyse, db, log, args.sims) is not None:
            st["last_analysis"] = store.now_iso()
            st["last_analysis_draw"] = db["draws"][-1]["date"]
    # Generation decision (UK local time)
    target = rules.next_draw_date(now_uk)
    gen_reason = None
    if args.mode == "generate":
        gen_reason = "manual"
    elif now_uk.weekday() in (0, 3) and now_uk.hour >= GENERATION_HOUR_UK:
        gen_reason = "scheduled"
    elif now_uk.weekday() in (1, 4) and target == now_uk.date() and now_uk.time() < dt.time(19, 30):
        gen_reason = "catch-up (Monday/Thursday run was missed)"
    if gen_reason:
        batch = guard("generate", step_generate, db, target, gen_reason, log, st)
        if batch:
            guard("evaluate", step_evaluate, db, log, st)
    # Results freshness
    overdue = results_overdue(db, now_uk)
    if overdue:
        run["errors"].append(f"results missing for {', '.join(overdue)} more than {RESULTS_GRACE_HOURS}h after the draw")
        run["ok"] = False
    st["next_draw"] = rules.next_draw_date(now_uk).isoformat()
    st["next_generation_uk"] = next_generation_time(now_uk).isoformat()
    return finish(st, run)


def finish(st: dict, run: dict) -> int:
    chain = predictions.verify_chain()
    st["ledger"] = chain
    if not chain["ok"]:
        run["errors"].append("prediction ledger integrity check failed: " + "; ".join(chain["problems"]))
        run["ok"] = False
    run["ok"] = run["ok"] and not run["errors"]
    st["runs"].append(run)
    st["last_run"] = run["at"]
    if run["ok"]:
        st["last_success"] = run["at"]
    st["automation_status"] = "healthy" if run["ok"] else "attention"
    st["open_errors"] = run["errors"]
    save_status(st)
    print(json.dumps(run, indent=1))
    return 0 if run["ok"] else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="engine.pipeline")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("auto")
    a.add_argument("--mode", default="auto", choices=["auto", "full", "generate", "results"])
    a.add_argument("--now", help="override current time (ISO, for testing)")
    a.add_argument("--sims", type=int, default=1000)
    sub.add_parser("update")
    an = sub.add_parser("analyse")
    an.add_argument("--sims", type=int, default=1000)
    g = sub.add_parser("generate")
    g.add_argument("--draw")
    sub.add_parser("evaluate")
    sub.add_parser("verify")
    bs = sub.add_parser("bootstrap")
    bs.add_argument("--archive-file", required=True)
    bs.add_argument("--em-com-dir")
    bs.add_argument("--nl-file")
    args = p.parse_args(argv)

    if args.cmd == "auto":
        return run_auto(args)
    st = load_status()
    log: list = []
    if args.cmd == "update":
        step_update(st, log)
    elif args.cmd == "analyse":
        step_analyse(store.load(), log, args.sims)
    elif args.cmd == "generate":
        d = dt.date.fromisoformat(args.draw) if args.draw else rules.next_draw_date(rules.uk_now())
        step_generate(store.load(), d, "manual", log, st)
    elif args.cmd == "evaluate":
        step_evaluate(store.load(), log, st)
    elif args.cmd == "verify":
        chain = predictions.verify_chain()
        db = store.load()
        bad = [r["date"] for r in db["draws"] if store.validate_record(r)]
        print(json.dumps({"ledger": chain, "invalid_draws": bad, "health": health(db)}, indent=1))
        return 0 if chain["ok"] and not bad else 1
    elif args.cmd == "bootstrap":
        db = store.load()
        blocked = {c["date"] for c in sources.load_corrections().get("remove", [])}
        with open(args.archive_file, encoding="utf-8") as fh:
            text = fh.read()
        summary = store.merge(db, sources.parse_archive_csv(text), "win2day", blocked)
        if args.em_com_dir:
            for y in range(2004, dt.date.today().year + 1):
                p = os.path.join(args.em_com_dir, f"em{y}.html")
                if os.path.exists(p):
                    with open(p, encoding="utf-8") as fh:
                        log.append(str(store.merge(db, sources.parse_em_com_year(fh.read(), y), "euro-millions.com", blocked)))
        if args.nl_file:
            with open(args.nl_file, encoding="utf-8") as fh:
                log.append(str(store.merge(db, sources.parse_national_lottery_xml(fh.read()), "national-lottery", blocked)))
        apply_corrections(db, log)
        db["draws"].sort(key=lambda r: r["date"])
        db["complete_vs_official_sequence"] = store.derive_draw_numbers(db)
        store.save(db)
        st["data_health"] = health(db)
        st["last_data_import"] = store.now_iso()
        log.append(str(summary))
    save_status(st)
    print("\n".join(log))
    return 0


if __name__ == "__main__":
    sys.exit(main())
