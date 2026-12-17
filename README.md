# EuroStats: personal EuroMillions analytics

A self-running website that keeps a verified history of every EuroMillions draw, analyses it statistically, generates and seals number selections every **Monday and Thursday at 09:00 UK time**, checks them against the official results every Tuesday and Friday, and tracks how every strategy performs against random selection.

> EuroMillions draws are random and independent. Every line has the same 1 in 139,838,160 jackpot chance, and nothing here changes that. The platform measures this honestly instead of claiming an edge.

## Using it

Open the website (the GitHub Pages address, `https://<your-username>.github.io/<repo-name>/`). On iPhone, tap **Share → Add to Home Screen** to use it like an app.

| Page | What you'll find |
|---|---|
| **Dashboard** | Next draw and countdown, latest result, **this draw's recommended lines**, previous results, live performance, system status |
| **Generator** | Make your own lines with any strategy (or compare them all), with an explanation for each line |
| **Statistics** | Frequencies (all-time and the last 10/25/50/100/250 draws), Lucky Stars, pairs/triples, distributions, trends, Tuesday vs Friday, and randomness tests, each with corrected p-values |
| **History** | Every line ever generated, with the actual result and matches. You can filter by date, strategy and outcome |
| **Strategies** | Backtest leaderboard, comparison with random baselines, confidence intervals, an overfitting check, and live results |
| **Automation** | Run log, errors, data-source health, ledger integrity, CSV export and a manual-refresh button |
| **Method** | How everything works, its limitations, and links to responsible-gambling support |

## What runs automatically (you don't need to do anything)

GitHub Actions (free) runs `.github/workflows/scheduler.yml`:

* **Mon & Thu 09:00 UK:** the run updates the data, re-runs all statistics and backtests, then generates and seals recommendations for the next day's draw. Later catch-up runs cover any run GitHub delays or skips. GMT and BST are handled automatically.
* **Tue & Fri night, then Wed & Sat:** the run collects the official results, scores every line and updates the performance figures.
* Every run commits the updated data to this repository and republishes the website.
* **If something goes wrong:** the dashboard shows a red notice, and the workflow opens a GitHub issue called "EuroStats automation needs attention". GitHub emails you about the issue and about the failed run.

## Maintenance (rarely needed)

* **Manual refresh:** go to Automation → *Manual refresh* (or the repository's **Actions → Scheduler → Run workflow**). Choose `generate` to create lines for the next draw immediately.
* **Failure email:** open the issue link to see what failed. Data sources sometimes go down for a few hours. The next scheduled run normally fixes it, and you can then close the issue.
* **Inactivity:** GitHub pauses scheduled workflows in repositories with no activity for 60 days. The automatic data commits count as activity. If GitHub ever shows a "workflow disabled" banner, press **Enable workflow**.
* **Data corrections:** only edit `data/corrections.json`, and add the evidence for each change. Never hand-edit `data/predictions/` files: they are hash-chained, and the automation refuses to publish modified ones.

## Costs

All of it runs free for a personal project: a public GitHub repository, GitHub Actions (unlimited minutes for public repositories) and GitHub Pages. No API keys, database server or paid AI service is needed. The repository has to be **public** for free Pages hosting. It contains only public lottery data and no secrets.

## Running locally (optional, for developers)

```bash
python -m unittest discover -s tests -t .     # 42 tests (Node needed for the JS parity test)
python -m engine.pipeline auto                # one scheduler run
python -m engine.site_build && python -m http.server -d _site 8000
```

It uses the Python 3.10+ standard library only. There are no packages to install.

See `docs/ARCHITECTURE.md` and `docs/METHODOLOGY.md` for details.
