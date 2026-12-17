# Architecture

```
GitHub repository (public)
├── engine/                 Python 3, standard library only
│   ├── rules.py            game rules, Lucky Star eras, prize tiers, UK draw calendar (zoneinfo)
│   ├── sources.py          adapters: National Lottery XML/CSV, win2day archive mirror, euro-millions.com
│   ├── store.py            draws.json database: validation, de-duplication, source priority, gaps, CSV export
│   ├── history.py          incremental feature store (past draws only; prevents look-ahead)
│   ├── strategies.py       13 selection strategies + seeded PRNG (rng.py)
│   ├── popularity.py       heuristic "how commonly chosen is this line" score
│   ├── analysis.py         statistical tests -> data/analysis.json
│   ├── backtest.py         walk-forward backtest with cache -> data/backtest.json
│   ├── predictions.py      sealed, hash-chained recommendation ledger + evaluation
│   ├── pipeline.py         CLI / scheduler orchestration, status.json, error handling
│   └── site_build.py       assembles the static site with data into _site/
├── site/                   static front-end (HTML/CSS/JS, Chart.js vendored)
│   └── js/engine.js        bit-identical JavaScript port of the strategies (browser generator)
├── data/                   the permanent database (committed by the automation)
│   ├── draws.json / .csv   every draw with sources, flags, jackpots, prize tiers where available
│   ├── corrections.json    documented, evidence-backed data corrections
│   ├── predictions/        one sealed file per draw - never modified
│   ├── evaluations.json    results of each recommendation
│   ├── analysis.json, backtest.json, backtest_cache.json, status.json
│   └── raw/                latest raw downloads with SHA-256 (provenance)
├── tests/                  unit, integration, scheduling (GMT/BST) and Python/JS parity tests
└── .github/workflows/      scheduler.yml (automation + deploy), tests.yml (CI)
```

**Why this design:** it has no server and no database service that could go to sleep (free Supabase projects pause after a week of inactivity), and no keys to leak. Git gives a permanent, auditable, timestamped history of every data change and recommendation. GitHub Actions supplies free scheduling and compute, and GitHub Pages free hosting.

**Resilience:** each source is fetched with retries and time limits. If one fails, the others are still used. If all fail, the stored data is used and the failure is reported. The site is static, so it stays up even when an update fails.

**Source priority:** National Lottery (100) > win2day (80) > euro-millions.com (60). A lower-priority source can add a missing draw or fill empty details. It can never overwrite numbers from a higher-priority source. Disagreements are logged as conflicts, and corrections are logged in `change_log`.

**Completeness check:** the official feed gives the draw number of the latest draw. When the number of stored draws equals that number, the database is verifiably complete, and every draw is numbered.
