# Service health dashboard

A morning view of service regressions, latency, and cost from `service-usage.json`.

## Setup and run

Use Python 3.10 or newer. Run these commands from the project directory on macOS or Linux.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open [the dashboard](http://127.0.0.1:8000). Run `python -m pytest` in the activated environment. The app reads the JSON at startup, so restart it after replacing the snapshot.

## Metrics and alerts

The cards compare the latest seven calendar days ending on the last date in the file with all earlier days. The service filter applies to the cards and chart. Alerts always check all services.

- **Error rate** divides total errors by total requests. Change is in percentage points.
- **Median of daily p95** takes the median of the reported p95 readings for each day, then the median of those daily values for the period. The all-services card also identifies the service with the highest seven-day median. Change is in milliseconds.
- **Cost per day** averages daily reported USD totals. The fleet view marks any day with an excluded cost as incomplete and skips the entire day in the average. Change is in USD per day.

A service needs attention if its error rate rises by **at least 0.5 percentage points** or its median daily p95 rises by **at least 25%** from a positive baseline.

## Data fixes and assumptions

- Removed the exact `payments-api` duplicate on October 12.
- Relabeled October 19's `Payments-API` row as `web-gateway` based on its traffic, latency, and cost. The expected gateway row was missing and the genuine payments row was present.
- Skipped two null p95 readings and excluded the unexplained negative `search` cost on October 9. Kept the other metrics from those rows.

## One thing I’d change

Collect latency histograms so the dashboard can calculate a request-weighted fleet p95. Daily p95 summaries only support comparisons of reported percentiles.
