from datetime import date, timedelta

from .schemas import Risk


def calculate_risk(order: dict, suppliers: list[dict], decisions: dict, threshold: float) -> Risk:
    supplier = next((item for item in suppliers if item["id"] == order["supplier_id"]), None)
    delay_days = round(sum(signal.get("delay_days", 0) for signal in order.get("signals", [])), 1)
    days_cover = round(order["stock"] / order["daily_sales"], 1)
    gap_days = round(max(0, order["lead_time_days"] + delay_days - days_cover), 1)
    revenue = round(gap_days * order["daily_sales"] * order["unit_price"], 2)
    other_suppliers = [item for item in suppliers if item.get("id") != order.get("supplier_id") and item.get("available", True)]
    action = "Wait and monitor" if gap_days == 0 else "Expedite current supplier" if gap_days <= 4 or not other_suppliers else "Order from backup supplier"
    currency_change = 0.0
    currency_percent = 0.0
    for signal in order.get("signals", []):
        if signal.get("type") != "Currency":
            continue
        metadata = signal.get("metadata", {})
        current_rate = float(metadata.get("current_rate", 0) or 0)
        order_rate = float(metadata.get("order_rate", order.get("order_exchange_rate") or 0) or 0)
        quantity = float(order.get("quantity", 0) or 0)
        if current_rate and order_rate and quantity:
            currency_change += (current_rate - order_rate) * quantity * order["unit_price"]
            currency_percent = ((current_rate - order_rate) / order_rate) * 100
    currency_change = round(currency_change, 2)
    currency_percent = round(currency_percent, 2)
    risk_order = {key: value for key, value in order.items() if key not in {"supplier", "supplier_location", "delay_days", "delay", "days_cover", "gap_days", "revenue_at_risk", "stockout_date", "recommended_action", "recommended", "status", "currency_cost_change", "currency_cost_change_percent"}}
    return Risk(
        **risk_order,
        supplier=supplier["name"] if supplier else "Unknown supplier",
        supplier_location=supplier.get("location") if supplier else None,
        delay_days=delay_days,
        delay=delay_days,
        days_cover=days_cover,
        gap_days=gap_days,
        revenue_at_risk=revenue,
        stockout_date=(date.today() + timedelta(days=round(days_cover))).isoformat(),
        recommended_action=action,
        recommended=action,
        status=decisions.get(order["id"]) or ("Needs review" if revenue > threshold else "Monitoring"),
        currency_cost_change=currency_change,
        currency_cost_change_percent=currency_percent,
    )
