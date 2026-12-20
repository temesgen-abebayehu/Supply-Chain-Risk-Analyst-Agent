from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Signal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["Storm", "Heavy rain", "Earthquake", "News", "Currency", "Scenario"]
    source: str
    detail: str
    delay_days: float = Field(default=0, ge=0)
    observed_at: datetime
    stale: bool = False
    source_url: str | None = None
    metadata: dict[str, float | str] = Field(default_factory=dict)
    estimated: bool = False


class SupplierCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    location: str | None = None
    port: str = Field(min_length=2, max_length=80)
    port_id: str | None = None
    facility_type: str = "seaport"
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    email: str | None = None
    country: str = ""
    unit_price: float = Field(default=0, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    minimum_order_quantity: float = Field(default=0, ge=0)
    sea_lead_time_days: float = Field(default=0, ge=0)
    air_lead_time_days: float = Field(default=0, ge=0)
    sea_freight_per_unit: float = Field(default=0, ge=0)
    air_freight_per_unit: float = Field(default=0, ge=0)
    weekly_capacity: float = Field(default=0, ge=0)
    tariff_rate: float = Field(default=0, ge=0, le=1)
    available: bool = True


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=8, max_length=200)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class UserResponse(BaseModel):
    id: str
    name: str
    email: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class Supplier(SupplierCreate):
    id: str


class ProductCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    sku: str = Field(min_length=1, max_length=80)
    unit_price: float = Field(default=0, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    hs_code: str | None = None
    hs_code_confirmed: bool = False


class Product(ProductCreate):
    id: str


class OrderCreate(BaseModel):
    product: str = Field(min_length=2, max_length=120)
    supplier_id: str
    route: str | None = None
    stock: float = Field(ge=0)
    daily_sales: float = Field(gt=0)
    unit_price: float = Field(ge=0)
    currency: str = Field(min_length=3, max_length=3)
    lead_time_days: float | None = Field(default=None, gt=0)
    product_id: str | None = None
    quantity: float = Field(default=0, ge=0)
    origin_port: str | None = None
    destination_port: str | None = None
    order_exchange_rate: float | None = Field(default=None, gt=0)
    order_date: date | None = None
    due_date: date | None = None
    shipping_mode: Literal["sea", "air"] | None = None
    budget: float | None = Field(default=None, ge=0)
    arrival_status: Literal["pending", "arrived", "late", "not_arrived"] = "pending"
    workflow_status: Literal["open", "at_risk", "plan_ready", "awaiting_approval", "approved", "sent", "acknowledged", "shipped", "arrived", "late", "rejected", "closed"] = "open"
    supplier_confirmation_status: Literal["not_requested", "requested", "acknowledged", "changes_requested"] = "not_requested"
    shipment_status: Literal["not_shipped", "shipped", "in_transit", "delivered"] = "not_shipped"


class Order(OrderCreate):
    id: str
    signals: list[Signal] = Field(default_factory=list)


class DecisionRequest(BaseModel):
    decision: Literal["Approved", "Rejected", "Deferred"]


class Risk(BaseModel):
    id: str
    product: str
    supplier_id: str
    product_id: str | None = None
    quantity: float = 0
    shipping_mode: Literal["sea", "air"] | None = None
    order_date: date | None = None
    due_date: date | None = None
    workflow_status: str = "open"
    arrival_status: str = "pending"
    supplier: str
    supplier_location: str | None = None
    route: str
    stock: float
    daily_sales: float
    unit_price: float
    currency: str
    lead_time_days: float
    signals: list[Signal]
    delay_days: float
    # Short aliases keep the current dashboard compatible while the API moves
    # to explicit field names.
    delay: float
    days_cover: float
    gap_days: float
    revenue_at_risk: float
    stockout_date: str
    recommended_action: str
    recommended: str
    status: str
    quantity: float = 0
    origin_port: str | None = None
    destination_port: str | None = None
    order_exchange_rate: float | None = None
    currency_cost_change: float = 0
    currency_cost_change_percent: float = 0
    order_date: date | None = None
    due_date: date | None = None
    shipping_mode: Literal["sea", "air"] | None = None
    budget: float | None = None
    workflow_status: str = "open"
    supplier_confirmation_status: str = "not_requested"
    shipment_status: str = "not_shipped"


class DelayRules(BaseModel):
    storm_wind_kmh: float = Field(default=60, ge=0)
    storm_delay_days: float = Field(default=2, ge=0)
    heavy_rain_mm: float = Field(default=50, ge=0)
    heavy_rain_delay_days: float = Field(default=1, ge=0)
    earthquake_magnitude: float = Field(default=6, ge=0)
    earthquake_radius_km: float = Field(default=300, gt=0)
    earthquake_delay_days: float = Field(default=5, ge=0)
    currency_change_percent: float = Field(default=3, ge=0)


class PlanningSettings(BaseModel):
    weekly_budget: float = Field(default=0, ge=0)
    planning_horizon_weeks: int = Field(default=12, ge=1, le=52)
    shortage_penalty_per_unit: float = Field(default=0, ge=0)
    optimizer_timeout_seconds: int = Field(default=10, ge=1, le=60)
    supplier_concentration_cap: float = Field(default=0.6, gt=0, le=1)


class SettingsResponse(BaseModel):
    risk_threshold: float = Field(default=0, ge=0)
    base_currency: str = "KES"
    delay_rules: DelayRules = Field(default_factory=DelayRules)
    planning: PlanningSettings = Field(default_factory=PlanningSettings)


class SettingsUpdate(BaseModel):
    risk_threshold: float | None = Field(default=None, ge=0)
    base_currency: str | None = Field(default=None, min_length=3, max_length=3)
    delay_rules: DelayRules | None = None
    planning: PlanningSettings | None = None


class ImporterProfile(BaseModel):
    country: str = Field(min_length=2, max_length=2)
    destination_port: str = Field(min_length=2, max_length=120)
    destination_port_id: str | None = None
    destination_facility_type: str = "seaport"
    destination_latitude: float = Field(ge=-90, le=90)
    destination_longitude: float = Field(ge=-180, le=180)
    base_currency: str = Field(min_length=3, max_length=3)




class RunResult(BaseModel):
    id: str
    completed_at: datetime
    orders_checked: int
    signals_checked: int
    live: bool
    warnings: list[str] = Field(default_factory=list)
    cached: bool = False


class Overview(BaseModel):
    risks: list[Risk]
    summary: dict[str, Any]


class AgentChatRequest(BaseModel):
    order_id: str
    message: str = Field(min_length=2, max_length=1000)


class AgentChatResponse(BaseModel):
    answer: str
    recommendation: str
    evidence: list[str] = Field(default_factory=list)
    source: Literal["Gemini"] = "Gemini"


class AgentDecisionRequest(BaseModel):
    plan_id: str
    decision: Literal["Approved", "Rejected"]


class PlanScenarioResult(BaseModel):
    name: Literal["normal", "delayed", "severe"]
    total_cost: float
    units_short: float


class OrderPlan(BaseModel):
    id: str
    order_id: str | None = None
    status: Literal["draft", "feasible", "fallback", "infeasible"] = "draft"
    source: Literal["optimizer", "fallback", "manual"] = "manual"
    created_at: datetime
    scenarios: list[PlanScenarioResult] = Field(default_factory=list)
    total_cost: float = 0
    limiting_constraint: str | None = None
    explanation: str | None = None
    order_lines: list[dict] = Field(default_factory=list)
    constraints: dict[str, Any] = Field(default_factory=dict)
    approval_status: Literal["pending", "approved", "rejected", "deferred"] = "pending"
    explanation_source: str | None = None


class PlanSolveRequest(BaseModel):
    order_id: str
    budget: float | None = Field(default=None, ge=0)
    horizon_weeks: int | None = Field(default=None, ge=1, le=52)
    shortage_penalty_per_unit: float | None = Field(default=None, ge=0)
    supplier_ids: list[str] | None = None


class PlanExplanation(BaseModel):
    explanation: str
    figures: dict[str, float] = Field(default_factory=dict)
    source: Literal["Gemini", "deterministic fallback"]


class PlanDecisionRequest(BaseModel):
    decision: Literal["Approved", "Rejected", "Deferred"]


class ArrivalRequest(BaseModel):
    status: Literal["arrived", "late", "not_arrived"]
    note: str | None = Field(default=None, max_length=500)


class PlanLine(BaseModel):
    supplier_id: str
    supplier: str
    week: int = Field(ge=1)
    quantity: int = Field(gt=0)
    shipping_mode: Literal["sea", "air"]
    unit_landed_cost: float
    total_cost: float


class TradeCacheRecord(BaseModel):
    id: str
    source: str
    hs_code: str
    origin_country: str
    destination_country: str
    fetched_at: datetime
    expires_at: datetime
    payload: dict


class SourcingRequest(BaseModel):
    product_id: str | None = None
    product_name: str | None = None
    hs_code: str | None = None
    destination_country: str = Field(min_length=2, max_length=3)
    origin_countries: list[str] = Field(min_length=1)
    freight_estimates: dict[str, float] = Field(default_factory=dict)
    reliability_weight: float = Field(default=0.3, ge=0)
    currency_weight: float = Field(default=1.0, ge=0)
    refresh: bool = False


class HsCodeSuggestionRequest(BaseModel):
    product_description: str = Field(min_length=3, max_length=300)


class HsCodeConfirmation(BaseModel):
    hs_code: str = Field(min_length=2, max_length=20)


class CountrySourcingResult(BaseModel):
    country: str
    unit_value: float | None = None
    tariff_rate: float | None = None
    freight_per_unit: float
    landed_cost: float | None = None
    logistics_score: float | None = None
    on_time_score: float | None = None
    currency_volatility: float | None = None
    adjusted_cost: float | None = None
    estimated: bool = True
    sources: list[dict[str, str | int]] = Field(default_factory=list)


class SourcingAnalysis(BaseModel):
    id: str
    product_id: str | None = None
    product_name: str
    hs_code: str
    hs_code_confirmed: bool
    destination_country: str
    created_at: datetime
    refreshed_at: datetime
    rankings: list[CountrySourcingResult]
    concentration_warning: str | None = None
    backup_countries: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
