# Statistical methodology

## Principles
1. Under fair draws, every 5+2 line has the same chance of winning (jackpot 1 in 139,838,160 with 12 Lucky Stars).
2. A historical pattern is only reported as significant if it survives multiple-comparison correction. Even then, a significant historical deviation is not evidence that future draws are predictable.
3. Strategies are fixed in advance and versioned (`STRATEGY_VERSION`). They are never tuned on backtest results, so the backtest cannot be overfitted.

## Analysis (data/analysis.json)
* **Frequencies:** main numbers all-time and over the last 10/25/50/100/250 draws. For each number: z-score, Wilson 95% CI and Holm-adjusted p-values. Chi-squared statistics are rescaled by (k−1)/(k−m) because each draw has m distinct numbers out of k (sampling without replacement), and Monte Carlo p-values are used for short windows and for the "most extreme number" statistic.
* **Lucky Stars:** era-adjusted expectations (1–9 until 6 May 2011, 1–11 until 23 Sep 2016, 1–12 after), a current-era test and Lucky Star pairs (66 cells).
* **Combinations:** all pairs (with a Monte Carlo test of the most and least common), triples, four-number combinations, repeated five-number sets and full lines, each compared with the occupancy expectation.
* **Distributions:** odd/even, low/high and primes (hypergeometric); sum (exact distribution by dynamic programming); spread (exact formula); consecutive pairs (exact); number bands; gaps, max per band, shared last digits and longest run (simulated with 40,000 lines).
* **Temporal:** Tuesday vs Friday contingency tests; year-by-year homogeneity; rolling 100-draw uniformity; hot-number persistence (rank correlation between consecutive blocks).
* **Randomness:** runs test, autocorrelation at lags 1–5, repeats from the previous draw, and the distribution of waiting times between appearances (geometric).
* The headline tests are corrected together with Benjamini–Hochberg (q) and Holm.

## Strategies
frequency, overdue, odd_even, low_high, profile, pairs, recency, monte_carlo, momentum, ensemble, anti_popular, coverage, and random (the control). See `engine/strategies.py` for the exact algorithms.

## Walk-forward backtest (data/backtest.json)
For every draw after a one-year warm-up, each strategy generates 3 lines from earlier draws only, using a deterministic seed. Thirty independent random baselines run alongside. The metric is the per-draw count of prize-winning lines minus its exact theoretical expectation for that draw's Lucky Star range. A z-test with the empirical per-draw variance gives each strategy a p-value, and Holm correction is applied across the 12 non-control strategies. The page also reports:
* the percentile of each strategy among the random baselines;
* split-half z-scores and the Spearman correlation of rankings between halves (persistence/overfitting check);
* rolling performance over the last 100 and 250 draws.

## Recommendations
Every Monday and Thursday, all 13 strategies generate 3 lines each (39 unique lines), shown as alternatives and for comparison. The **primary shortlist** is built separately, using the only two things mathematics can genuinely do for a player:

1. **Coverage.** The 5 shortlist lines share no main numbers and no Lucky Stars (25 different numbers, 10 different stars). Each line's chances are unchanged and so is the expected number of prizes, but the prizes are spread out, so the chance of winning *at least one* prize in a draw rises from about 33.1% (5 unrelated lines) to about 36.0% (simulated, 400,000 draws).
2. **Prize sharing.** From 3,000 such disjoint designs, the one with the lowest total popularity score is kept, so that if it wins, the prize is less likely to be split with other players.

Neither changes the jackpot chance of any line (1 in 139,838,160). The alternatives list one line per strategy, ranked by backtest, excluding strategies significantly worse than random. The batch is sealed with a SHA-256 hash that is chained to the previous batch.

## Popular-number avoidance
No official per-number sales data is published for EuroMillions. The popularity score is a transparent heuristic based on documented player behaviour in pari-mutuel lotteries: birthday numbers 1–31, sequences, number patterns, lucky 7, replays of past winning lines and repeats of the latest draw. It is labelled as a heuristic everywhere it appears.
