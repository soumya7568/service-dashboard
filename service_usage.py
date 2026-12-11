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


def _period_metrics(rows):
    requests = sum(row["requests"] for row in rows)
    errors = sum(row["errors"] for row in rows)
    costs = [row["cost_usd"] for row in rows if row["cost_usd"] is not None]
    latencies = [row["p95_ms"] for row in rows if row["p95_ms"] is not None]
    return {
        "days": len({row["date"] for row in rows}),
        "rows": len(rows),
        "requests": requests,
        "errors": errors,
        "error_rate": errors / requests if requests else None,
        "cost_usd": round(fsum(costs), 2) if costs else None,
        "cost_samples": len(costs),
        "median_p95_ms": median(latencies) if latencies else None,
        "p95_samples": len(latencies),
    }


def summarize_usage(rows):
    """Compare the last seven calendar days with all earlier data per service.

    Windows share a dataset-wide cutoff. Error rates are fractions, and
    median_p95_ms is the median of recorded p95 values in a window.
    """
    dated_rows = [(date.fromisoformat(row["date"]), row) for row in rows]
    if not dated_rows:
        return {"as_of": None, "latest_7_days_start": None, "services": {}}

    as_of = max(day for day, _ in dated_rows)
    latest_start = as_of - timedelta(days=6)
    services = defaultdict(lambda: {"latest_7_days": [], "earlier": []})
    for day, row in dated_rows:
        period = "latest_7_days" if day >= latest_start else "earlier"
        services[row["service"]][period].append(row)

    return {
        "as_of": as_of.isoformat(),
        "latest_7_days_start": latest_start.isoformat(),
        "services": {
            service: {
                period: _period_metrics(period_rows)
                for period, period_rows in periods.items()
            }
            for service, periods in sorted(services.items())
        },
    }
