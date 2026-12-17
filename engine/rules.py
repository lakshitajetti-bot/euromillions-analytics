"""EuroMillions game rules, rule eras, prize tiers and draw calendar.

Everything here is a fact about the game, not a statistical opinion.

Rule history (main numbers have always been 5 from 1-50):
  * 13 Feb 2004 - 6 May 2011 : 2 Lucky Stars from 1-9, Friday draws only
  * 10 May 2011 - 23 Sep 2016: 2 Lucky Stars from 1-11, Tuesday + Friday
  * 24 Sep 2016 - present    : 2 Lucky Stars from 1-12, Tuesday + Friday
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from math import comb
from zoneinfo import ZoneInfo

UK_TZ = ZoneInfo("Europe/London")
MAIN_MAX = 50
MAIN_PICK = 5
STAR_PICK = 2
FIRST_DRAW = dt.date(2004, 2, 13)
TUESDAY_START = dt.date(2011, 5, 10)
# Approximate UK draw time (National Lottery: "approx 8.45pm").
DRAW_TIME_UK = dt.time(20, 45)


@dataclass(frozen=True)
class Era:
    key: str
    start: dt.date
    end: dt.date | None  # inclusive end, None = current
    star_max: int
    draw_days: tuple[int, ...]  # Python weekday numbers (Mon=0)
    label: str


ERAS: tuple[Era, ...] = (
    Era("2004", dt.date(2004, 2, 13), dt.date(2011, 5, 9), 9, (4,), "Stars 1-9, Fridays only"),
    Era("2011", dt.date(2011, 5, 10), dt.date(2016, 9, 23), 11, (1, 4), "Stars 1-11, Tue+Fri"),
    Era("2016", dt.date(2016, 9, 24), None, 12, (1, 4), "Stars 1-12, Tue+Fri"),
)
CURRENT_ERA = ERAS[-1]
STAR_MAX = CURRENT_ERA.star_max


def era_for(date: dt.date) -> Era:
    for era in ERAS:
        if date >= era.start and (era.end is None or date <= era.end):
            return era
    raise ValueError(f"{date} is before the first EuroMillions draw")


def star_max_for(date: dt.date) -> int:
    return era_for(date).star_max


# Current prize structure: 13 tiers (main matches, star matches).
PRIZE_TIERS: tuple[tuple[int, int, int], ...] = (
    (1, 5, 2), (2, 5, 1), (3, 5, 0), (4, 4, 2), (5, 4, 1), (6, 3, 2), (7, 4, 0),
    (8, 2, 2), (9, 3, 1), (10, 3, 0), (11, 1, 2), (12, 2, 1), (13, 2, 0),
)
_TIER_LOOKUP = {(m, s): t for t, m, s in PRIZE_TIERS}


def prize_tier(main_matches: int, star_matches: int) -> int | None:
    """Return the prize tier (1 = jackpot) or None for no prize."""
    return _TIER_LOOKUP.get((main_matches, star_matches))


def p_main_matches(k: int) -> float:
    """Exact probability that a single line matches k of the 5 main numbers."""
    return comb(5, k) * comb(MAIN_MAX - 5, 5 - k) / comb(MAIN_MAX, 5)


def p_star_matches(k: int, star_max: int = STAR_MAX) -> float:
    return comb(2, k) * comb(star_max - 2, 2 - k) / comb(star_max, 2)


def tier_probabilities(star_max: int = STAR_MAX) -> dict[int, float]:
    return {t: p_main_matches(m) * p_star_matches(s, star_max) for t, m, s in PRIZE_TIERS}


def jackpot_odds(star_max: int = STAR_MAX) -> int:
    return comb(MAIN_MAX, 5) * comb(star_max, 2)


def is_draw_day(date: dt.date) -> bool:
    return date.weekday() in era_for(date).draw_days if date >= FIRST_DRAW else False


def expected_draw_dates(start: dt.date, end: dt.date) -> list[dt.date]:
    """Regular scheduled draw dates in [start, end] (no ad-hoc/moved draws)."""
    out, d = [], max(start, FIRST_DRAW)
    while d <= end:
        if is_draw_day(d):
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def next_draw_date(now_uk: dt.datetime) -> dt.date:
    """Next draw whose draw time has not yet passed (UK local time)."""
    d = now_uk.date()
    if is_draw_day(d) and now_uk.time() < DRAW_TIME_UK:
        return d
    d += dt.timedelta(days=1)
    while not is_draw_day(d):
        d += dt.timedelta(days=1)
    return d


def uk_now() -> dt.datetime:
    return dt.datetime.now(tz=UK_TZ)


def validate_line(mains, stars, star_max: int = STAR_MAX) -> list[str]:
    """Return a list of validation problems (empty = valid)."""
    errs = []
    if len(mains) != 5 or len(set(mains)) != 5:
        errs.append("need 5 unique main numbers")
    if any((not isinstance(n, int)) or n < 1 or n > MAIN_MAX for n in mains):
        errs.append("main numbers must be integers 1-50")
    if len(stars) != 2 or len(set(stars)) != 2:
        errs.append("need 2 unique Lucky Stars")
    if any((not isinstance(n, int)) or n < 1 or n > star_max for n in stars):
        errs.append(f"Lucky Stars must be integers 1-{star_max}")
    return errs
