from backend.app.risk_service import calculate_risk


def test_risk_calculation_matches_design_formula():
    order = {
        "id": "ord-1",
        "product": "Filters",
        "supplier_id": "sup-1",
        "route": "Origin → Port",
        "stock": 180,
        "daily_sales": 20,
        "unit_price": 18,
        "currency": "USD",
        "lead_time_days": 15,
        "signals": [{"type": "Storm", "source": "test", "detail": "storm", "delay_days": 5, "observed_at": "2026-01-01T00:00:00Z"}],
    }
    risk = calculate_risk(order, [{"id": "sup-1", "name": "Supplier", "location": "Origin"}], {}, 0)
    assert risk.days_cover == 9
    assert risk.gap_days == 11
    assert risk.revenue_at_risk == 3960
    assert risk.status == "Needs review"


def test_no_exposure_is_monitoring():
    order = {
        "id": "ord-2",
        "product": "Cables",
        "supplier_id": "sup-1",
        "route": "Origin → Port",
        "stock": 1000,
        "daily_sales": 10,
        "unit_price": 2,
        "currency": "USD",
        "lead_time_days": 10,
        "signals": [],
    }
    risk = calculate_risk(order, [{"id": "sup-1", "name": "Supplier", "location": "Origin"}], {}, 0)
    assert risk.gap_days == 0
    assert risk.revenue_at_risk == 0
    assert risk.status == "Monitoring"
