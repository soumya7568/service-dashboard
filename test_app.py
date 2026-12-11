import asyncio

import httpx
import pytest

from app import app, lifespan, regression_signals


def get(path):
    async def request():
        async with lifespan(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            return await client.get(path)

    return asyncio.run(request())


def test_page_and_static_assets():
    page = get("/")
    assert page.status_code == 200
    assert "Needs attention" in page.text
    assert "Daily trend" in page.text
    assert "Median of daily p95" in page.text
    assert "Data fixes" in page.text
    assert get("/static/dashboard.js").status_code == 200
    assert get("/static/dashboard.css").status_code == 200


def test_dashboard_reports_worsening_and_slowest_services():
    response = get("/api/dashboard")
    assert response.status_code == 200
    data = response.json()
    assert data["as_of"] == "2026-10-30"
    assert data["latest_7_days_start"] == "2026-10-24"
    assert len(data["services"]) == 8
    assert len(data["fixes"]) == 5
    alert, = data["alerts"]
    assert alert["service"] == "search"
    assert {signal["metric"] for signal in alert["signals"]} == {"error_rate", "p95_ms"}
    assert data["slowest_service"] == {"service": "search", "median_p95_ms": 1102}
    assert data["periods"]["latest_7_days"]["median_p95_ms"] == 175
    assert data["periods"]["earlier"]["median_p95_ms"] == 166


def test_fleet_cost_excludes_incomplete_days_from_trend_and_average():
    data = get("/api/dashboard").json()
    incomplete, = (point for point in data["trend"] if point["cost_incomplete"])
    assert incomplete["date"] == "2026-10-09"
    assert incomplete["cost_usd"] is None
    assert incomplete["error_rate"] is not None
    assert incomplete["p95_ms"] is not None

    latest = data["periods"]["latest_7_days"]
    earlier = data["periods"]["earlier"]
    assert latest["incomplete_cost_days"] == []
    assert earlier["incomplete_cost_days"] == ["2026-10-09"]
    assert latest["avg_daily_cost_usd"] == pytest.approx(latest["cost_usd"] / 7)
    assert earlier["avg_daily_cost_usd"] == pytest.approx(12360 / 22)


def test_service_filter_updates_metrics_and_trend_and_keeps_fleet_alerts():
    response = get("/api/dashboard?service=search")
    assert response.status_code == 200
    data = response.json()
    assert data["selected_service"] == "search"
    assert data["slowest_service"] is None
    assert data["periods"]["latest_7_days"]["median_p95_ms"] == 1102
    earlier = data["periods"]["earlier"]
    assert earlier["avg_daily_cost_usd"] == pytest.approx(earlier["cost_usd"] / 22)
    assert len(data["trend"]) == 30
    assert data["trend"][8]["cost_usd"] is None
    assert data["trend"][8]["p95_ms"] == 248
    assert data["trend"][-1]["p95_ms"] == 1389
    auth = get("/api/dashboard?service=auth-api").json()
    assert auth["alerts"] == data["alerts"]
    assert auth["trend"][8]["cost_usd"] == 37.01
    assert auth["trend"][8]["cost_incomplete"] is False
    assert get("/api/dashboard?service=unknown").status_code == 404


def test_alert_thresholds_are_inclusive_and_require_comparable_data():
    earlier = {"error_rate": 0.01, "median_p95_ms": 100}
    latest = {"error_rate": 0.015, "median_p95_ms": 125}
    assert len(regression_signals({"earlier": earlier, "latest_7_days": latest})) == 2

    latest = {"error_rate": 0.0149, "median_p95_ms": None}
    assert regression_signals({"earlier": earlier, "latest_7_days": latest}) == []
