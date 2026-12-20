"""OR-Tools replenishment optimizer for the Version 2 order plan."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from uuid import uuid4


class OptimizerError(RuntimeError):
    pass


OPTIMIZER_PLAN_VERSION = 2


def _mode_data(supplier: dict, mode: str) -> tuple[float, float, float]:
    if mode == "air":
        return (float(supplier.get("air_lead_time_days", 0) or 0), float(supplier.get("air_freight_per_unit", 0) or 0), 1.0)
    return (float(supplier.get("sea_lead_time_days", 0) or 0), float(supplier.get("sea_freight_per_unit", 0) or 0), 1.0)


def _supplier_cost(supplier: dict, order: dict, mode: str) -> float:
    price = float(supplier.get("unit_price", 0) or order.get("unit_price", 0) or 0)
    _, freight, _ = _mode_data(supplier, mode)
    tariff = float(supplier.get("tariff_rate", 0) or 0)
    return round(price * (1 + tariff) + freight, 4)


def _arrival_week(supplier: dict, mode: str, delay: float, horizon: int) -> int:
    lead, _, _ = _mode_data(supplier, mode)
    if lead <= 0:
        lead = 7 if mode == "sea" else 3
    return max(1, min(horizon + 1, math.ceil((lead + delay) / 7)))


def _fallback(order: dict, suppliers: list[dict], horizon: int, penalty: float, budget: float) -> dict:
    candidates = [(supplier, mode, _supplier_cost(supplier, order, mode)) for supplier in suppliers if supplier.get("available", True) for mode in ("sea", "air")]
    if not candidates:
        return {"status": "infeasible", "source": "fallback", "order_lines": [], "total_cost": 0, "scenarios": [], "limiting_constraint": "No available supplier or shipping mode"}
    supplier, mode, unit_cost = min(candidates, key=lambda item: item[2])
    demand = float(order["daily_sales"]) * 7 * horizon
    lead_week = _arrival_week(supplier, mode, 0, horizon)
    capacity = float(supplier.get("weekly_capacity", 0) or 0)
    maximum_available = capacity * horizon if capacity > 0 else demand
    existing_quantity = max(0, float(order.get("quantity", 0) or 0))
    remaining_demand = max(0, math.ceil(demand - existing_quantity))
    quantity = min(max(float(supplier.get("minimum_order_quantity", 0) or 0), remaining_demand) if remaining_demand else 0, math.floor(maximum_available))
    if budget and unit_cost * quantity > budget:
        quantity = max(0, math.floor(budget / unit_cost))
    lines = [{"supplier_id": supplier["id"], "supplier": supplier["name"], "week": 1, "quantity": int(quantity), "shipping_mode": mode, "unit_landed_cost": unit_cost, "total_cost": round(quantity * unit_cost, 2)}] if quantity else []
    shortage = max(0, demand - quantity)
    total = round(sum(line["total_cost"] for line in lines) + shortage * penalty, 2)
    scenarios = [{"name": name, "total_cost": total, "units_short": round(shortage, 2)} for name in ("normal", "delayed", "severe")]
    return {"status": "fallback", "source": "fallback", "order_lines": lines, "total_cost": total, "scenarios": scenarios, "limiting_constraint": "Budget" if budget and quantity < demand else f"Fallback plan uses {supplier['name']} with arrival in week {lead_week}"}


def solve_order_plan(order: dict, suppliers: list[dict], settings: dict, risk: dict) -> dict:
    try:
        from ortools.sat.python import cp_model
    except ImportError:
        return _fallback(order, suppliers, settings["planning_horizon_weeks"], settings["shortage_penalty_per_unit"], settings["weekly_budget"] * settings["planning_horizon_weeks"])

    horizon = settings["planning_horizon_weeks"]
    budget = settings["weekly_budget"] * horizon
    penalty = settings["shortage_penalty_per_unit"]
    cap = settings["supplier_concentration_cap"]
    available = [supplier for supplier in suppliers if supplier.get("available", True)]
    if not available:
        return _fallback(order, suppliers, horizon, penalty, budget)
    if penalty <= 0:
        # A zero shortage penalty must not make stockouts invisible. Use a
        # strong internal penalty so the optimizer first avoids shortages and
        # then minimizes the purchase cost. Explicit user penalties remain in
        # control when configured.
        maximum_unit_cost = max(_supplier_cost(supplier, order, mode) for supplier in available for mode in ("sea", "air"))
        penalty = max(1.0, maximum_unit_cost * (horizon + 1))
    scale = 100
    model = cp_model.CpModel()
    max_quantity = max(1, math.ceil(float(order["daily_sales"]) * 7 * horizon * 2))
    variables = {}
    used = {}
    for supplier in available:
        for mode in ("sea", "air"):
            for week in range(1, horizon + 1):
                key = (supplier["id"], mode, week)
                variables[key] = model.NewIntVar(0, max_quantity, f"q_{supplier['id']}_{mode}_{week}")
                used[key] = model.NewBoolVar(f"use_{supplier['id']}_{mode}_{week}")
                minimum = math.ceil(float(supplier.get("minimum_order_quantity", 0) or 0))
                model.Add(variables[key] <= max_quantity * used[key])
                if minimum:
                    model.Add(variables[key] >= minimum * used[key])

    total_units = sum(variables.values())
    if budget:
        model.Add(sum(int(round(_supplier_cost(supplier, order, mode) * scale)) * variable for (supplier_id, mode, week), variable in variables.items() for supplier in available if supplier["id"] == supplier_id) <= int(round(budget * scale)))
    if len(available) >= 2:
        for supplier in available:
            model.Add(sum(variable for (supplier_id, mode, week), variable in variables.items() if supplier_id == supplier["id"]) * 100 <= int(cap * 100) * total_units)

    scenarios = {"normal": 0, "delayed": float(risk.get("delay_days", 0) or 0), "severe": float(risk.get("delay_days", 0) or 0) * 2}
    shortage_vars = {}
    scenario_costs = {}
    weekly_demand = max(0, int(math.ceil(float(order["daily_sales"]) * 7)))
    initial_stock = int(math.floor(float(order.get("stock", 0))))
    existing_supplier = next((supplier for supplier in available if supplier.get("id") == order.get("supplier_id")), None)
    existing_mode = order.get("shipping_mode") or "sea"
    existing_quantity = max(0, int(math.floor(float(order.get("quantity", 0) or 0))))
    required_units = max(0, weekly_demand * horizon - initial_stock - existing_quantity)
    if required_units:
        model.Add(total_units >= required_units)
    for supplier in available:
        capacity = float(supplier.get("weekly_capacity", 0) or 0)
        if capacity > 0:
            for week in range(1, horizon + 1):
                model.Add(sum(variable for (supplier_id, mode, order_week), variable in variables.items() if supplier_id == supplier["id"] and order_week == week) <= math.floor(capacity))
    for scenario, delay in scenarios.items():
        inventory = initial_stock
        shortages = []
        existing_arrival_week = _arrival_week(existing_supplier, existing_mode, delay, horizon) if existing_supplier and existing_quantity else None
        for week in range(1, horizon + 1):
            arrivals = []
            for (supplier_id, mode, order_week), variable in variables.items():
                if _arrival_week(next(item for item in available if item["id"] == supplier_id), mode, delay, horizon) + order_week - 1 == week:
                    arrivals.append(variable)
            shortage = model.NewIntVar(0, max_quantity * horizon, f"short_{scenario}_{week}")
            inventory_var = model.NewIntVar(0, max_quantity * horizon + initial_stock, f"inventory_{scenario}_{week}")
            balance = model.NewIntVar(-weekly_demand, max_quantity * horizon + initial_stock, f"balance_{scenario}_{week}")
            existing_arrivals = existing_quantity if existing_arrival_week == week else 0
            model.Add(balance == inventory + existing_arrivals + sum(arrivals) - weekly_demand)
            model.AddMaxEquality(inventory_var, [balance, 0])
            model.AddMaxEquality(shortage, [-balance, 0])
            inventory = inventory_var
            shortages.append(shortage)
        shortage_vars[scenario] = shortages
        purchase_cost = sum(int(round(_supplier_cost(supplier, order, mode) * scale)) * variable for (supplier_id, mode, week), variable in variables.items() for supplier in available if supplier["id"] == supplier_id)
        scenario_costs[scenario] = model.NewIntVar(0, 10**12, f"cost_{scenario}")
        model.Add(scenario_costs[scenario] == purchase_cost + int(round(penalty * scale)) * sum(shortages))
    worst_cost = model.NewIntVar(0, 10**12, "worst_cost")
    for scenario_cost in scenario_costs.values():
        model.Add(worst_cost >= scenario_cost)
    model.Minimize(worst_cost)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = min(10, settings.get("optimizer_timeout_seconds", 10))
    solver.parameters.num_search_workers = 8
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return _fallback(order, available, horizon, penalty, budget)
    lines = []
    for (supplier_id, mode, week), variable in variables.items():
        quantity = solver.Value(variable)
        if quantity:
            supplier = next(item for item in available if item["id"] == supplier_id)
            unit_cost = _supplier_cost(supplier, order, mode)
            lines.append({"supplier_id": supplier_id, "supplier": supplier["name"], "week": week, "arrival_week": _arrival_week(supplier, mode, 0, horizon) + week - 1, "quantity": quantity, "shipping_mode": mode, "unit_landed_cost": unit_cost, "total_cost": round(quantity * unit_cost, 2)})
    if required_units and not lines:
        return _fallback(order, available, horizon, penalty, budget)
    scenario_result = [{"name": scenario, "total_cost": round(solver.Value(cost) / scale, 2), "units_short": round(sum(solver.Value(item) for item in shortage_vars[scenario]), 2)} for scenario, cost in scenario_costs.items()]
    return {"status": "feasible", "source": "optimizer", "order_lines": lines, "total_cost": round(solver.Value(worst_cost) / scale, 2), "scenarios": scenario_result, "limiting_constraint": "Budget" if budget and abs(sum(line["total_cost"] for line in lines) - budget) < 1 else "Demand and supplier capacity"}


def plan_document(order_id: str, result: dict) -> dict:
    return {"id": f"plan-{uuid4().hex[:8]}", "order_id": order_id, "created_at": datetime.now(timezone.utc), "approval_status": "pending", "optimizer_version": OPTIMIZER_PLAN_VERSION, **result}
