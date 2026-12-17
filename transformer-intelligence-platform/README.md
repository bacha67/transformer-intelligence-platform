# Transformer Intelligence Platform (prototype)

Prototype for the KAMA / Ethiopian Electric Utility challenge
**"Know every transformer's load"** (Track 1A).

> **All data in this prototype is SIMULATED.** It is shaped like the situation
> in the challenge brief but it is not EEU data. Every threshold and factor is
> a placeholder that EEU engineers must replace.

## What it does

1. **Know.** Every transformer is labelled MEASURED (has a meter), ESTIMATED
   (calculated from its customers, shown with a range) or UNKNOWN. Estimates
   are never shown as measurements.
2. **Flag.** Ranks transformers by utilization and lists the unmetered ones to
   measure first.
3. **Act.** A new-connection checker estimates the effect of new customers and
   returns LIKELY OK / ENGINEERING REVIEW / NOT RECOMMENDED / NEEDS
   MEASUREMENT, with nearby alternatives. It supports an engineer's decision;
   it approves nothing.

Not included yet: load forecasting with machine learning, a real map, alert
delivery, per-phase analysis. See "Next steps".

## Run it (Mac or Linux)

You need Python 3.9 or newer (check with `python3 --version`).

```bash
cd transformer-intelligence-platform
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m tip.generate_data        # creates data/tip.db (simulated)
uvicorn tip.main:app --reload      # starts the server
```

Open http://127.0.0.1:8000 for the dashboard, or
http://127.0.0.1:8000/docs for the interactive API documentation.

Run the tests:

```bash
python -m pytest -q
```

No Docker and no PostgreSQL are needed. The database is a single SQLite file.
The same tables can be moved to PostgreSQL later.

## Project layout

```
tip/
  config.py         all thresholds and factors (placeholders), in one place
  db.py             database tables
  generate_data.py  builds the SIMULATED network (100 transformers, 15 metered)
  estimation.py     load estimate from customers + calibration
  analysis.py       one clean row per transformer, status, actions, validation
  connection.py     new-connection checker
  main.py           FastAPI endpoints and dashboard server
static/index.html   the dashboard (plain HTML + JavaScript, no build step)
tests/              automated tests
docs/STUDY_NOTES.md plain-language notes on the problem
```

## API (see /docs for details)

| Endpoint | Purpose |
|---|---|
| `GET /api/summary` | counts, calibration, thresholds |
| `GET /api/transformers` | ranked list, filters: district, source, status |
| `GET /api/transformers/{id}` | one transformer with 7-day series (if metered) |
| `POST /api/connection-check` | check a new connection |
| `GET /api/meter-next` | unmetered transformers to measure first |
| `GET /api/validation` | estimator accuracy (simulation only) |

## Replacing simulated data with EEU data (after selection)

Only the loading step changes.
1. Write an importer that fills `transformers`, `customers` and
   `meter_readings` (see `tip/db.py` for the columns).
2. Delete the `synthetic_truth` table. It exists only for the simulation.
3. Review every value in `tip/config.py` with EEU engineers (limits, power
   factor, peak-to-average ratios).
4. Check calibration and the error range on the real metered transformers.
5. Never commit real EEU data to GitHub (`data/real/` is in `.gitignore`).

## Honest limits

* Simulated data only. The simulator shares some ideas with the estimator, so
  the accuracy on the dashboard is optimistic. Real accuracy must be measured
  on EEU's data.
* In the simulation 15 % of transformers are metered. In reality it is about
  1.4 % (about 1,000 of 71,610), so calibration will be harder.
* Limits (60/80/90/100 %) and the 80 % planning limit are placeholders.
* This estimates **load**, not the physical health of a transformer.

## Next steps

1. Load forecasting for metered transformers (start with a seasonal baseline,
   keep machine learning only if it beats the baseline).
2. Per-phase analysis (EEU has per-phase meters in Hawassa).
3. A real map and alerts to engineers.
4. Importer for EEU's files once the data format is known.
