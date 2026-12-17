"""Data source adapters. Each returns a list of draw records (see store.make_record).

Sources, in order of authority:
  1. The National Lottery (UK official operator) - CSV of the last ~180 days,
     including draw numbers and UK Millionaire Maker codes.
  2. lottery-archive (GitHub mirror of win2day.at, the Austrian official
     operator) - complete numbers history since 13 Feb 2004.
  3. euro-millions.com yearly history pages - used ONLY to fill
     jackpot amounts / winner counts and to cross-check, never to override
     official numbers.

Every fetch is time-limited and retried; a failing source never stops the
pipeline - the failure is recorded and the other sources are still used.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import time
import urllib.error
import urllib.request

from . import store

USER_AGENT = "Mozilla/5.0 (compatible; personal-euromillions-analytics/1.0)"

ARCHIVE_URL = "https://raw.githubusercontent.com/daowa89/lottery-archive/main/eu/euromillions/results.csv"
NATIONAL_LOTTERY_CSV = "https://www.national-lottery.co.uk/results/euromillions/draw-history/csv"
EM_COM_YEAR_URL = "https://www.euro-millions.com/results-history-{year}"

RAW_DIR = os.path.join(store.DATA_DIR, "raw")


class SourceError(Exception):
    pass


def fetch(url: str, timeout: int = 30, retries: int = 3) -> str:
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                       "Accept": "text/csv,text/html,application/json,*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                return raw.decode("utf-8-sig", errors="replace")
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            last = exc
            time.sleep(2 * (attempt + 1))
    raise SourceError(f"{url}: {last}")


def save_raw(name: str, text: str) -> dict:
    os.makedirs(RAW_DIR, exist_ok=True)
    path = os.path.join(RAW_DIR, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return {"file": f"data/raw/{name}", "sha256": hashlib.sha256(text.encode()).hexdigest(),
            "fetched_at": store.now_iso(), "bytes": len(text)}


# --------------------------------------------------------------------------- archive

def parse_archive_csv(text: str) -> list[dict]:
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        try:
            out.append(store.make_record(
                row["date"].strip(),
                [int(row[f"n{i}"]) for i in range(1, 6)],
                [int(row["s1"]), int(row["s2"])],
                "win2day"))
        except (KeyError, ValueError):
            continue
    return out


def fetch_archive() -> tuple[list[dict], dict]:
    text = fetch(ARCHIVE_URL)
    meta = save_raw("archive_results.csv", text)
    recs = parse_archive_csv(text)
    if len(recs) < 100:
        raise SourceError(f"archive returned only {len(recs)} rows")
    return recs, meta


# --------------------------------------------------------------- national lottery

def _parse_nl_date(s: str) -> str:
    s = s.strip()
    for fmt in ("%d-%b-%Y", "%d-%b-%y", "%Y-%m-%d", "%d/%m/%Y", "%a %d %b %Y"):
        try:
            return dt.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"unrecognised date {s!r}")


def parse_national_lottery_csv(text: str) -> list[dict]:
    reader = csv.reader(io.StringIO(text))
    header = None
    out = []
    for row in reader:
        if not row or not any(c.strip() for c in row):
            continue
        if header is None:
            header = [h.strip().lower() for h in row]
            continue
        rec = dict(zip(header, (c.strip() for c in row)))
        try:
            date = _parse_nl_date(rec.get("drawdate") or rec.get("draw date"))
            balls = [int(rec[f"ball {i}"]) for i in range(1, 6)]
            stars = [int(rec["lucky star 1"]), int(rec["lucky star 2"])]
        except (KeyError, ValueError, TypeError):
            continue
        dn = rec.get("drawnumber") or rec.get("draw number")
        out.append(store.make_record(
            date, balls, stars, "national-lottery",
            draw_number=int(dn) if dn and dn.isdigit() else None,
            uk_millionaire_maker=rec.get("uk millionaire maker") or None))
    return out


def _xml_text(el, path, default=None):
    node = el.find(path)
    return node.text.strip() if node is not None and node.text else default


def parse_national_lottery_xml(text: str) -> list[dict]:
    """Parse the official draw-history XML feed (the CSV URL now redirects to it).

    Contains draw number, numbers, prize-tier winner counts (all countries and
    UK with UK prize values), UK Millionaire Maker code and the jackpot.
    """
    import xml.etree.ElementTree as ET
    root = ET.fromstring(text)
    out = []
    for game in root.iter("game"):
        try:
            date = _xml_text(game, "draw/draw-date")
            balls = sorted(int(b.text) for b in game.findall("balls/ball"))
            stars = sorted(int(b.text) for b in game.findall("balls/bonus-ball"))
        except (TypeError, ValueError):
            continue
        dn = _xml_text(game, "draw/draw-number")
        prizes = []
        tiers_all = {t.get("level"): t for t in game.findall("winners/prize-tiers[@country='All']/prize-tier")}
        tiers_uk = {t.get("level"): t for t in game.findall("winners/prize-tiers[@country='UK']/prize-tier")}
        from .rules import PRIZE_TIERS
        for level, m, st in PRIZE_TIERS:
            a, u = tiers_all.get(str(level)), tiers_uk.get(str(level))
            if a is None and u is None:
                continue
            w_all = _xml_text(a, "number-of-winners") if a is not None else None
            w_uk = _xml_text(u, "number-of-winners") if u is not None else None
            total_uk = _xml_text(u, "win-value") if u is not None else None
            n_uk = int(w_uk) if w_uk and w_uk.isdigit() else None
            tot = float(total_uk.replace(",", "")) if total_uk else None
            prizes.append({"tier": level, "match": f"{m}+{st}",
                           "winners_all": int(w_all) if w_all and w_all.isdigit() else None,
                           "winners_uk": n_uk, "uk_total_gbp": tot,
                           "uk_prize_each_gbp": round(tot / n_uk, 2) if tot and n_uk else None})
        jp_winners = prizes[0]["winners_all"] if prizes and prizes[0]["tier"] == 1 else None
        jp = _xml_text(game, "jackpot-amount")
        jackpot = {"amount": float(jp.replace(",", "")), "currency": "GBP"} if jp else None
        out.append(store.make_record(
            date, balls, stars, "national-lottery",
            draw_number=int(dn) if dn and dn.isdigit() else None,
            prizes=prizes or None, jackpot_gbp=jackpot, jackpot_winners=jp_winners,
            rollover=(jp_winners == 0) if jp_winners is not None else None,
            uk_millionaire_maker=_xml_text(game, "balls/raffles/raffle")))
    return out


def fetch_national_lottery() -> tuple[list[dict], dict]:
    text = fetch(NATIONAL_LOTTERY_CSV)
    if text.lstrip().startswith("<?xml") or text.lstrip().startswith("<draw-results"):
        meta = save_raw("national_lottery.xml", text)
        recs = parse_national_lottery_xml(text)
    else:
        meta = save_raw("national_lottery.csv", text)
        recs = parse_national_lottery_csv(text)
    if not recs:
        raise SourceError("National Lottery CSV contained no parsable draws")
    return recs, meta


# ------------------------------------------------------------- euro-millions.com

_MONEY = re.compile(r"(€|&euro;|£|&pound;)\s?([\d,]+(?:\.\d+)?)")


def parse_em_com_year(html: str, year: int) -> list[dict]:
    """Parse a euro-millions.com 'results-history-YYYY' page.

    Each result row links to /results/DD-MM-YYYY and lists five 'ball' items,
    two 'lucky-star' items, the jackpot (in euro) and 'Jackpot Won!' when it
    was won (otherwise it rolled over). Rows that don't parse are skipped.
    """
    out = []
    for m in re.finditer(r'href="/results/(\d{2})-(\d{2})-(\d{4})"', html):
        d, mth, y = m.groups()
        if int(y) != year:
            continue
        date = f"{y}-{mth}-{d}"
        chunk = html[m.end(): m.end() + 4000]
        nxt = re.search(r'href="/results/\d{2}-\d{2}-\d{4}"', chunk)
        if nxt:
            chunk = chunk[: nxt.start()]
        balls = [int(x) for x in re.findall(r'class="[^"]*\bball\b[^"]*"[^>]*>\s*(\d{1,2})\s*<', chunk)]
        stars = [int(x) for x in re.findall(r'class="[^"]*\blucky-star\b[^"]*"[^>]*>\s*(\d{1,2})\s*<', chunk)]
        if len(balls) != 5 or len(stars) != 2:
            continue
        jackpot = None
        money = _MONEY.search(chunk)
        if money:
            amount = float(money.group(2).replace(",", ""))
            jackpot = {"amount": amount, "currency": "EUR" if "eur" in money.group(1) or money.group(1) == "€" else "GBP"}
        won = "Jackpot Won" in chunk
        try:
            out.append(store.make_record(date, balls, stars, "euro-millions.com",
                                         jackpot=jackpot, rollover=not won))
        except ValueError:
            continue
    seen, uniq = set(), []
    for r in out:
        if r["date"] not in seen:
            seen.add(r["date"])
            uniq.append(r)
    return uniq


def fetch_em_com_recent() -> tuple[list[dict], dict]:
    """Current year (and previous year early in January) for jackpot info and cross-checks."""
    today = dt.date.today()
    years = [today.year] if today.month > 1 else [today.year - 1, today.year]
    return fetch_em_com_years(years)


def fetch_em_com_years(years: list[int]) -> tuple[list[dict], dict]:
    recs, errors = [], []
    for y in years:
        try:
            html = fetch(EM_COM_YEAR_URL.format(year=y), timeout=30, retries=2)
            recs += parse_em_com_year(html, y)
            time.sleep(1.0)  # be polite
        except SourceError as exc:
            errors.append(str(exc))
    if not recs:
        raise SourceError("euro-millions.com: nothing parsed. " + "; ".join(errors[:3]))
    return recs, {"years": years, "errors": errors, "fetched_at": store.now_iso()}


# --------------------------------------------------------------- corrections

CORRECTIONS_PATH = os.path.join(store.DATA_DIR, "corrections.json")


def load_corrections() -> dict:
    if not os.path.exists(CORRECTIONS_PATH):
        return {"remove": [], "flag": []}
    with open(CORRECTIONS_PATH, encoding="utf-8") as fh:
        return json.load(fh)
