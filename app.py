import json
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from statistics import mean

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from service_usage import clean_usage, compare_periods, period_metrics, summarize_usage

ROOT = Path(__file__).resolve().parent
ERROR_RATE_ALERT_PP = 0.5
LATENCY_ALERT_FRACTION = 0.25


@asynccontextmanager
async def lifespan(app):
    with (ROOT / "service-usage.json").open(encoding="utf-8") as source:
        rows, fixes = clean_usage(json.load(source))
    app.state.rows = rows
    app.state.fixes = fixes
    app.state.summary = summarize_usage(rows)
    yield


app = FastAPI(title="Service Health", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


def regression_signals(periods):
    latest, earlier = periods["latest_7_days"], periods["earlier"]
    signals = []
    current_rate, previous_rate = latest["error_rate"], earlier["error_rate"]
    if current_rate is not None and previous_rate is not None:
        change_pp = round((current_rate - previous_rate) * 100, 10)
        if change_pp >= ERROR_RATE_ALERT_PP:
            signals.append({
                "metric": "error_rate", "earlier": previous_rate, "latest": current_rate,
            })
    current_p95, previous_p95 = latest["median_p95_ms"], earlier["median_p95_ms"]
    if current_p95 is not None and previous_p95 and (
        current_p95 >= previous_p95 * (1 + LATENCY_ALERT_FRACTION)
    ):
        signals.append({
            "metric": "p95_ms", "earlier": previous_p95, "latest": current_p95,
        })
    return signals


def daily_trend(rows, start, end, *, fleet):
    by_day = defaultdict(list)
    for row in rows:
        by_day[row["date"]].append(row)

    points = []
    day = start
    while day <= end:
        day_key = day.isoformat()
        metrics = period_metrics(by_day.get(day_key, []))
        cost_incomplete = fleet and metrics["cost_samples"] < metrics["rows"]
        points.append({
            "date": day_key,
            "error_rate": metrics["error_rate"],
            "p95_ms": metrics["median_p95_ms"],
            "cost_usd": None if cost_incomplete else metrics["cost_usd"],
            "cost_incomplete": cost_incomplete,
        })
        day += timedelta(days=1)
    return points


@app.get("/", include_in_schema=False)
def dashboard_page():
    return FileResponse(ROOT / "dashboard.html")


@app.get("/api/dashboard")
def dashboard_data(request: Request, service: str | None = None):
    state = request.app.state
    summary = state.summary
    services = summary["services"]
    if service is not None and service not in services:
        raise HTTPException(status_code=404, detail="Unknown service")
    fleet = service is None
    rows = state.rows if fleet else [
        row for row in state.rows if row["service"] == service
    ]

    latest_start = summary["latest_7_days_start"]
    data_start = min((row["date"] for row in state.rows), default=None)
    trend = []
    if data_start:
        trend = daily_trend(
            rows, date.fromisoformat(data_start), date.fromisoformat(summary["as_of"]),
            fleet=fleet,
        )

    alerts = []
    for name, comparison in services.items():
        signals = regression_signals(comparison)
        if signals:
            alerts.append({"service": name, "signals": signals})
    alerts.sort(key=lambda alert: (-len(alert["signals"]), alert["service"]))

    periods = compare_periods(rows, latest_start)
    period_days = {"latest_7_days": [], "earlier": []}
    for point in trend:
        period = "latest_7_days" if point["date"] >= latest_start else "earlier"
        period_days[period].append(point)
    for period, days in period_days.items():
        daily_costs = [day["cost_usd"] for day in days if day["cost_usd"] is not None]
        periods[period]["avg_daily_cost_usd"] = mean(daily_costs) if daily_costs else None
        periods[period]["incomplete_cost_days"] = [
            day["date"] for day in days if day["cost_incomplete"]
        ]

    slowest_service = None
    if fleet:
        latest_p95s = (
            {"service": name, "median_p95_ms": comparison["latest_7_days"]["median_p95_ms"]}
            for name, comparison in services.items()
        )
        slowest_service = max(
            (entry for entry in latest_p95s if entry["median_p95_ms"] is not None),
            key=lambda entry: entry["median_p95_ms"],
            default=None,
        )

    return {
        "as_of": summary["as_of"],
        "data_start": data_start,
        "latest_7_days_start": latest_start,
        "services": list(services),
        "selected_service": service,
        "periods": periods,
        "alerts": alerts,
        "slowest_service": slowest_service,
        "trend": trend,
        "fixes": state.fixes,
    }


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
