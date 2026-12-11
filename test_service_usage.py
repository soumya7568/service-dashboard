import json
from pathlib import Path

import pytest

from service_usage import clean_usage, period_metrics, summarize_usage


@pytest.fixture
def source_rows():
    return json.loads(Path(__file__).with_name("service-usage.json").read_text())


def test_cleaning_reports_every_fix_and_preserves_valid_fields(source_rows):
    original = [row.copy() for row in source_rows]
    cleaned, fixes = clean_usage(source_rows)

    assert len(source_rows) == 241
    assert len(cleaned) == 240
    assert source_rows == original
    assert [
        (fix["date"], fix["service"], fix["action"]) for fix in fixes
    ] == [
        ("2026-10-05", "media-resize", "exclude_missing_p95"),
        ("2026-10-09", "search", "exclude_negative_cost"),
        ("2026-10-12", "payments-api", "drop_duplicate"),
        ("2026-10-15", "auth-api", "exclude_missing_p95"),
        ("2026-10-19", "Payments-API", "relabel_service"),
    ]
    by_day_service = {(row["date"], row["service"]): row for row in cleaned}
    assert len(by_day_service) == len(cleaned)
    assert by_day_service["2026-10-05", "media-resize"]["p95_ms"] is None
    assert by_day_service["2026-10-15", "auth-api"]["p95_ms"] is None
    assert by_day_service["2026-10-09", "search"] == {
        **original[fixes[1]["row_number"] - 1], "cost_usd": None,
    }
    assert fixes[1]["before"] == -130.28
    assert fixes[2]["row_number"] == fixes[2]["kept_row_number"] + 1
    assert by_day_service["2026-10-19", "payments-api"]["requests"] == 95398
    assert by_day_service["2026-10-19", "web-gateway"] == {
        **original[fixes[4]["row_number"] - 1], "service": "web-gateway",
    }


def test_summary_compares_all_earlier_days_for_every_service(source_rows):
    cleaned, _ = clean_usage(source_rows)
    summary = summarize_usage(reversed(cleaned))

    assert summary["as_of"] == "2026-10-30"
    assert summary["latest_7_days_start"] == "2026-10-24"
    services = summary["services"]
    assert len(services) == 8
    for service in services.values():
        assert service["latest_7_days"]["days"] == 7
        assert service["earlier"]["days"] == 23

    search = services["search"]
    assert search["earlier"]["cost_samples"] == 22
    assert search["latest_7_days"]["error_rate"] == pytest.approx(42156 / 1564182)
    assert search["latest_7_days"]["median_p95_ms"] == 1102
    assert services["media-resize"]["earlier"]["p95_samples"] == 22
    assert services["auth-api"]["earlier"]["p95_samples"] == 22


def test_summary_exposes_sparse_periods_and_unavailable_metrics(source_rows):
    auth = next(row for row in source_rows if row["service"] == "auth-api")
    report = next(row for row in source_rows if row["service"] == "reports")
    summary = summarize_usage([
        {**auth, "date": "2026-10-24", "requests": 10, "errors": 1},
        {**auth, "date": "2026-10-30", "requests": 90, "errors": 0},
        {**report, "date": "2026-10-23", "requests": 0, "errors": 0,
         "cost_usd": None, "p95_ms": None},
    ])["services"]

    assert summary["auth-api"]["latest_7_days"]["days"] == 2
    assert summary["auth-api"]["latest_7_days"]["error_rate"] == pytest.approx(0.01)
    assert summary["auth-api"]["earlier"]["days"] == 0
    assert summary["reports"]["latest_7_days"]["days"] == 0
    earlier = summary["reports"]["earlier"]
    assert earlier["days"] == 1
    assert earlier["error_rate"] is None
    assert earlier["cost_usd"] is None
    assert earlier["median_p95_ms"] is None


def test_empty_summary():
    assert summarize_usage([]) == {
        "as_of": None, "latest_7_days_start": None, "services": {},
    }


def test_period_p95_gives_each_day_equal_weight(source_rows):
    first = source_rows[0]
    readings = [
        {**first, "p95_ms": 10},
        {**first, "p95_ms": 20},
        {**first, "p95_ms": 30},
        {**first, "date": "2026-10-02", "p95_ms": 100},
    ]
    assert period_metrics(readings)["median_p95_ms"] == 60
