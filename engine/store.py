"""Permanent draw database (data/draws.json) with provenance, validation,
de-duplication, gap detection and CSV export.

Design rules
  * Draws are never deleted automatically. A record only changes when a
    higher-priority (more official) source supplies different values, and the
    change is logged in `change_log` with the previous values.
  * Every record lists the sources that supplied or confirmed it.
  * Unknown fields (jackpot, winners, prize tiers) are stored as null and
    shown as "not available" - never estimated or invented.
  * Rows that fail validation are quarantined, not imported.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
from typing import Any

from . import rules

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("EM_DATA_DIR", os.path.join(ROOT, "data"))
DRAWS_PATH = os.path.join(DATA_DIR, "draws.json")
CSV_PATH = os.path.join(DATA_DIR, "draws.csv")

SOURCE_PRIORITY = {
    "national-lottery": 100,   # Official UK operator (Allwyn / The National Lottery)
    "fdj": 95,                 # Official French operator (Francaise des Jeux)
    "win2day": 80,             # Official Austrian operator, via the lottery-archive mirror
    "euro-millions.com": 60,   # Independent results site (used only for enrichment / gaps)
    "manual-correction": 90,   # Documented corrections in data/corrections.json
}
DETAIL_FIELDS = ("draw_number", "jackpot", "jackpot_gbp", "jackpot_winners", "rollover", "prizes", "uk_millionaire_maker")


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def make_record(date: str, main, stars, source: str, **extra) -> dict[str, Any]:
    d = dt.date.fromisoformat(date)
    era = rules.era_for(d)
    rec = {
        "date": date,
        "weekday": d.strftime("%a"),
        "main": sorted(int(x) for x in main),
        "stars": sorted(int(x) for x in stars),
        "era": era.key,
        "star_max": era.star_max,
        "draw_number": None,
        "jackpot": None,          # {"amount": float, "currency": "EUR"|"GBP"}
        "jackpot_winners": None,  # int
        "rollover": None,         # bool
        "prizes": None,           # list of {tier, match, winners, prize, currency}
        "uk_millionaire_maker": None,
        "sources": [source],
        "flags": [],
    }
    for k, v in extra.items():
        if k in DETAIL_FIELDS and v is not None:
            rec[k] = v
    return rec


def validate_record(rec: dict) -> list[str]:
    errs = []
    try:
        d = dt.date.fromisoformat(rec["date"])
    except Exception:
        return ["invalid date"]
    if d < rules.FIRST_DRAW:
        errs.append("date before first EuroMillions draw")
    if d > dt.date.today() + dt.timedelta(days=1):
        errs.append("date in the future")
    errs += rules.validate_line(rec["main"], rec["stars"], rules.star_max_for(d) if d >= rules.FIRST_DRAW else 12)
    return errs


def empty_db() -> dict:
    return {
        "schema": 1,
        "description": "EuroMillions draw history. Numbers sorted ascending. null = information not available.",
        "updated_at": None,
        "draws": [],
        "quarantine": [],
        "conflicts": [],
        "change_log": [],
        "import_log": [],
    }


def load() -> dict:
    if not os.path.exists(DRAWS_PATH):
        return empty_db()
    with open(DRAWS_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def save(db: dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    db["draws"].sort(key=lambda r: r["date"])
    db["updated_at"] = now_iso()
    db["import_log"] = db.get("import_log", [])[-200:]
    tmp = DRAWS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(db, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, DRAWS_PATH)
    export_csv(db)


def export_csv(db: dict, path: str | None = None) -> str:
    path = path or CSV_PATH
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["date", "weekday", "n1", "n2", "n3", "n4", "n5", "s1", "s2", "star_range",
                "draw_number", "jackpot_amount", "jackpot_currency", "jackpot_winners", "rollover",
                "sources", "flags"])
    for r in db["draws"]:
        jp = r.get("jackpot") or {}
        w.writerow([r["date"], r["weekday"], *r["main"], *r["stars"], f"1-{r['star_max']}",
                    r.get("draw_number") or "", jp.get("amount", ""), jp.get("currency", ""),
                    "" if r.get("jackpot_winners") is None else r["jackpot_winners"],
                    "" if r.get("rollover") is None else ("yes" if r["rollover"] else "no"),
                    ";".join(r.get("sources", [])), ";".join(r.get("flags", []))])
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(buf.getvalue())
    return buf.getvalue()


def _best_priority(rec) -> int:
    return max((SOURCE_PRIORITY.get(s, 0) for s in rec.get("sources", [])), default=0)


def merge(db: dict, incoming: list[dict], source: str, blocked: set | None = None) -> dict:
    """Merge validated records from one source. Returns a summary dict.

    `blocked` holds dates that documented corrections (data/corrections.json)
    have removed as erroneous; records for those dates are ignored.
    """
    summary = {"source": source, "at": now_iso(), "received": len(incoming), "added": 0,
               "confirmed": 0, "enriched": 0, "conflicts": 0, "quarantined": 0, "corrected": 0,
               "ignored_by_corrections": 0}
    blocked = blocked or set()
    by_date = {r["date"]: r for r in db["draws"]}
    by_combo = {(tuple(r["main"]), tuple(r["stars"])): r for r in db["draws"]}
    prio = SOURCE_PRIORITY.get(source, 0)
    for rec in incoming:
        if rec.get("date") in blocked:
            summary["ignored_by_corrections"] += 1
            continue
        errs = validate_record(rec)
        if errs:
            summary["quarantined"] += 1
            q = {"date": rec.get("date"), "source": source, "errors": errs, "record": rec, "at": now_iso()}
            if q not in db["quarantine"]:
                db["quarantine"].append(q)
            continue
        existing = by_date.get(rec["date"])
        if existing is None:
            dup = by_combo.get((tuple(rec["main"]), tuple(rec["stars"])))
            if dup is not None:
                # Identical 5+2 on two dates is ~1 in 140 million per pair: treat as data error.
                summary["quarantined"] += 1
                db["quarantine"].append({"date": rec["date"], "source": source, "at": now_iso(),
                                         "errors": [f"identical numbers to draw {dup['date']} (probable duplicate)"],
                                         "record": rec})
                continue
            db["draws"].append(rec)
            by_date[rec["date"]] = rec
            by_combo[(tuple(rec["main"]), tuple(rec["stars"]))] = rec
            summary["added"] += 1
            continue
        same = existing["main"] == rec["main"] and existing["stars"] == rec["stars"]
        if same:
            if source not in existing["sources"]:
                existing["sources"].append(source)
                summary["confirmed"] += 1
        elif prio > _best_priority(existing):
            db["change_log"].append({"at": now_iso(), "date": rec["date"], "source": source,
                                     "previous": {"main": existing["main"], "stars": existing["stars"],
                                                  "sources": list(existing["sources"])},
                                     "new": {"main": rec["main"], "stars": rec["stars"]}})
            existing["main"], existing["stars"] = rec["main"], rec["stars"]
            existing["sources"] = [source]
            summary["corrected"] += 1
        else:
            c = {"date": rec["date"], "source": source, "theirs": {"main": rec["main"], "stars": rec["stars"]},
                 "ours": {"main": existing["main"], "stars": existing["stars"], "sources": existing["sources"]}}
            if not any(x.get("date") == c["date"] and x.get("source") == source for x in db["conflicts"]):
                db["conflicts"].append({**c, "at": now_iso()})
            summary["conflicts"] += 1
            continue
        # Enrich missing details (never overwrite known values with lower-priority ones)
        changed = False
        for f in DETAIL_FIELDS:
            v = rec.get(f)
            if v is None:
                continue
            if existing.get(f) is None:
                existing[f] = v
                changed = True
            elif existing.get(f) != v and prio > SOURCE_PRIORITY.get(existing.get("detail_source", ""), 0):
                existing[f] = v
                changed = True
            else:
                continue
            existing["detail_source"] = source
        if changed:
            summary["enriched"] += 1
    db["import_log"].append(summary)
    return summary


def detect_gaps(db: dict, until: dt.date | None = None) -> dict:
    """Compare stored draws with the regular Tue/Fri schedule."""
    dates = {dt.date.fromisoformat(r["date"]) for r in db["draws"]}
    if not dates:
        return {"missing": [], "off_schedule": [], "expected": 0, "present": 0}
    until = until or max(dates)
    expected = set(rules.expected_draw_dates(rules.FIRST_DRAW, until))
    missing = sorted(expected - dates)
    off = sorted(d for d in dates if d not in expected)
    return {"expected": len(expected), "present": len(dates & expected),
            "missing": [d.isoformat() for d in missing], "off_schedule": [d.isoformat() for d in off]}


def derive_draw_numbers(db: dict) -> bool:
    """If the record is complete (count == latest official draw number), number every draw.

    Returns True when the database is verified complete against the official sequence.
    """
    official = [r for r in db["draws"] if r.get("draw_number") and "national-lottery" in r["sources"]]
    if not official:
        return False
    latest = max(official, key=lambda r: r["date"])
    idx = [i for i, r in enumerate(db["draws"]) if r["date"] == latest["date"]][0]
    if idx + 1 != latest["draw_number"]:
        return False
    for i, r in enumerate(db["draws"][: idx + 1]):
        if r.get("draw_number") is None:
            r["draw_number"] = i + 1
            r["draw_number_derived"] = True
    return True


def analysis_draws(db: dict) -> list[dict]:
    """Draws eligible for statistical analysis (excludes records flagged as suspect)."""
    return [r for r in db["draws"] if "suspect" not in r.get("flags", [])]
