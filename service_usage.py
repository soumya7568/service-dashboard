"""Clean service usage records and compare service performance over time."""

from collections import defaultdict
from datetime import date, timedelta
from math import fsum
from statistics import median


# The genuine payments row exists that day. This row's traffic, latency, and
# cost fit web-gateway, which is otherwise missing from that day.
_MISLABELED_GATEWAY_ROW = {
    "date": "2026-10-19",
    "service": "Payments-API",
    "region": "ap-south-1",
    "requests": 588035,
    "errors": 737,
    "p95_ms": 46,
    "cost_usd": 147.03,
}


def clean_usage(rows):
    """Return cleaned copies and an audit list with one-based input row numbers."""
    cleaned = []
    fixes = []
    seen = {}
    for row_number, original in enumerate(rows, start=1):
        row = original.copy()
        location = {
            "row_number": row_number,
            "date": row["date"],
            "service": row["service"],
            "region": row["region"],
        }
        if row == _MISLABELED_GATEWAY_ROW:
            row["service"] = "web-gateway"

        signature = tuple(sorted(row.items()))
        if signature in seen:
            fixes.append({
                **location, "action": "drop_duplicate",
                "kept_row_number": seen[signature],
            })
            continue
        seen[signature] = row_number

        if row["service"] != original["service"]:
            fixes.append({
                **location, "action": "relabel_service",
                "before": original["service"], "after": row["service"],
            })
        if row["cost_usd"] is not None and row["cost_usd"] < 0:
            fixes.append({
                **location, "action": "exclude_negative_cost",
                "before": row["cost_usd"], "after": None,
            })
            row["cost_usd"] = None
        if row["p95_ms"] is None:
            fixes.append({
                **location, "action": "exclude_missing_p95",
                "before": None, "after": None,
            })
        cleaned.append(row)

    return cleaned, fixes


def period_metrics(rows):
    """Aggregate observed data for one period or calendar day."""
    requests = sum(row["requests"] for row in rows)
    errors = sum(row["errors"] for row in rows)
    cost_rows = [row for row in rows if row["cost_usd"] is not None]
    costs = [row["cost_usd"] for row in cost_rows]
    daily_latencies = defaultdict(list)
    for row in rows:
        if row["p95_ms"] is not None:
            daily_latencies[row["date"]].append(row["p95_ms"])
    return {
        "days": len({row["date"] for row in rows}),
        "rows": len(rows),
        "requests": requests,
        "errors": errors,
        "error_rate": errors / requests if requests else None,
        "cost_usd": round(fsum(costs), 2) if costs else None,
        "cost_samples": len(costs),
        "cost_days": len({row["date"] for row in cost_rows}),
        "median_p95_ms": (
            median(median(values) for values in daily_latencies.values())
            if daily_latencies else None
        ),
        "p95_samples": sum(map(len, daily_latencies.values())),
    }


def compare_periods(rows, latest_start):
    """Use the same calendar cutoff for a service or the full fleet."""
    earlier, latest = [], []
    for row in rows:
        period = latest if row["date"] >= latest_start else earlier
        period.append(row)
    return {"latest_7_days": period_metrics(latest), "earlier": period_metrics(earlier)}


def summarize_usage(rows):
    """Compare the last seven calendar days with all earlier data per service.

    Windows share a dataset-wide cutoff. Error rates are fractions, and
    median_p95_ms is the median of daily medians of reported p95 values.
    """
    services = defaultdict(list)
    for row in rows:
        services[row["service"]].append(row)
    if not services:
        return {"as_of": None, "latest_7_days_start": None, "services": {}}

    as_of = max(row["date"] for service_rows in services.values() for row in service_rows)
    latest_start = (date.fromisoformat(as_of) - timedelta(days=6)).isoformat()

    return {
        "as_of": as_of,
        "latest_7_days_start": latest_start,
        "services": {
            service: compare_periods(service_rows, latest_start)
            for service, service_rows in sorted(services.items())
        },
    }
