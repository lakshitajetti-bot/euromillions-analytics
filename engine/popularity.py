"""Heuristic 'popularity' score for a line (0 = unusual, 100 = very commonly chosen).

IMPORTANT: this does NOT change the probability of winning. Every line has
exactly the same chance (1 in 139,838,160 for the jackpot). It estimates how
likely a line is to be *shared* with other players if it did win, based on
well-documented player behaviour in pari-mutuel lotteries:

  * Birthdays/dates: players over-select 1-31 (and 1-12).
  * Patterns: arithmetic sequences, consecutive runs, a single column/decade,
    repeated last digits and multiples of 5/7 are over-selected.
  * 'Lucky' numbers such as 7 are over-selected.
  * Previous winning lines are commonly replayed.

No official per-number sales data for EuroMillions is published, so the
weights below are deliberately simple and transparent. Treat the score as an
ordinal guide only.
"""
from __future__ import annotations

from .history import line_features


def popularity_score(main: list[int], stars: list[int], past_lines: set | None = None,
                     last_draw: list[int] | None = None) -> tuple[int, list[str]]:
    m = sorted(main)
    f = line_features(m)
    score = 0.0
    reasons = []
    birthday = sum(1 for x in m if x <= 31)
    if birthday == 5:
        score += 30
        reasons.append("all five numbers are 31 or lower (birthday range)")
    elif birthday == 4:
        score += 14
        reasons.append("four numbers in the 1-31 birthday range")
    if sum(1 for x in m if x <= 12) >= 3:
        score += 10
        reasons.append("three or more numbers 1-12 (month range)")
    gaps = f["gaps"]
    if len(set(gaps)) == 1:
        score += 25
        reasons.append("evenly spaced sequence")
    if f["max_run"] >= 3:
        score += 10 * (f["max_run"] - 2)
        reasons.append(f"run of {f['max_run']} consecutive numbers")
    if f["max_same_last_digit"] >= 3:
        score += 8
        reasons.append("three or more numbers share a last digit")
    if f["max_decade"] >= 4:
        score += 10
        reasons.append("four or more numbers in one band of ten")
    if sum(1 for x in m if x % 5 == 0) >= 3 or sum(1 for x in m if x % 7 == 0) >= 3:
        score += 10
        reasons.append("several multiples of 5 or 7")
    if 7 in m:
        score += 3
    if 7 in stars:
        score += 2
    if f["sum"] < 90:
        score += 8
        reasons.append("low total (numbers clustered at the bottom)")
    if past_lines and tuple(m) in past_lines:
        score += 20
        reasons.append("identical main numbers to a previous winning draw")
    if last_draw and len(set(m) & set(last_draw)) >= 3:
        score += 10
        reasons.append("repeats three or more numbers from the latest draw")
    if not reasons:
        reasons.append("no common player-selection pattern detected")
    return int(min(100, round(score))), reasons
