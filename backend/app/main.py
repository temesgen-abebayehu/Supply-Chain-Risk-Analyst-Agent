from datetime import date, datetime, timedelta, timezone
import logging
from urllib.request import Request, urlopen
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .arrival_service import due_arrival_prompts
from .auth import create_token, hash_password, token_user_id, verify_password
from .gemini_service import chat_about_risk, explain_plan, suggest_hs_code
from .followup_service import process_due_followups
from .optimizer_service import OPTIMIZER_PLAN_VERSION, plan_document, solve_order_plan
from .repository import MongoRepository
from .port_service import countries, ports
from .route_service import port_route
from .currency_service import quote_rate
from .risk_service import calculate_risk
from .observability import configure_logging
from .schemas import AgentChatRequest, AgentChatResponse, AgentDecisionRequest, ArrivalRequest, AuthResponse, DecisionRequest, HsCodeConfirmation, HsCodeSuggestionRequest, ImporterProfile, LoginRequest, OrderCreate, OrderPlan, Overview, PlanDecisionRequest, PlanSolveRequest, Product, ProductCreate, RegisterRequest, Risk, RunResult, SettingsResponse, SettingsUpdate, Signal, SourcingAnalysis, SourcingRequest, Supplier, SupplierCreate, UserResponse
from .sourcing_service import analyze_sourcing
from .signal_clients import SignalClientError, currency_signal, earthquake_signals, news_signals, weather_signals
from .workspace import WorkspaceError, check_supplier_reply, create_calendar_reminder, create_renudge_draft, send_plan_email, send_supplier_email

app = FastAPI(title="Supply Chain Risk Analyst API", version="1.0.0")
configure_logging()
logger = logging.getLogger("supply_chain_agent")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
repository = MongoRepository(settings.mongodb_uri, settings.mongodb_database)


def utc_now():
    return datetime.now(timezone.utc)


def require_scheduler_key(x_scheduler_key: str | None = Header(default=None)):
    if settings.scheduler_key and x_scheduler_key != settings.scheduler_key:
        raise HTTPException(401, "Invalid scheduler key")


def current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Login required")
    user_id = token_user_id(authorization.split(" ", 1)[1], settings.auth_secret)
    user = repository.get(repository.users, user_id) if user_id else None
    if not user:
        raise HTTPException(401, "Invalid or expired login token")
    return user


@app.post("/api/auth/register", response_model=AuthResponse, status_code=201)
def register(payload: RegisterRequest):
    email = payload.email.strip().lower()
    if repository.users.find_one({"email": email}):
        raise HTTPException(409, "An account with this email already exists")
    user = repository.insert(repository.users, {"id": f"usr-{uuid4().hex[:10]}", "name": payload.name.strip(), "email": email, "password_hash": hash_password(payload.password), "created_at": utc_now()})
    public = {"id": user["id"], "name": user["name"], "email": user["email"]}
    return {"access_token": create_token(user["id"], settings.auth_secret), "user": public}


@app.post("/api/auth/login", response_model=AuthResponse)
def login(payload: LoginRequest):
    user = repository.clean(repository.users.find_one({"email": payload.email.strip().lower()}))
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(401, "Invalid email or password")
    public = {"id": user["id"], "name": user["name"], "email": user["email"]}
    return {"access_token": create_token(user["id"], settings.auth_secret), "user": public}


@app.get("/api/auth/me", response_model=UserResponse)
def me(user: dict = Depends(current_user)):
    return {"id": user["id"], "name": user["name"], "email": user["email"]}


def configured_settings(owner_id: str | None = None) -> dict:
    stored = repository.get_settings(owner_id)
    defaults = SettingsResponse().model_dump()
    return {
        "risk_threshold": stored.get("risk_threshold", defaults["risk_threshold"]),
        "base_currency": stored.get("base_currency", defaults["base_currency"]),
        "delay_rules": {**defaults["delay_rules"], **stored.get("delay_rules", {})},
        "planning": {**defaults["planning"], **stored.get("planning", {})},
    }


def importer_profile(owner_id: str | None = None) -> dict:
    return (repository.get_settings(owner_id) or {}).get("importer_profile") or {}


def order_with_signals(order: dict) -> dict:
    return {**normalized_order(order, order.get("owner_id")), "signals": repository.list_signals(order["id"])}


def normalized_order(order: dict, owner_id: str | None = None) -> dict:
    supplier_query = {"id": order.get("supplier_id")}
    if owner_id:
        supplier_query["owner_id"] = owner_id
    supplier = repository.clean(repository.suppliers.find_one(supplier_query)) if order.get("supplier_id") else None
    profile = importer_profile(owner_id or order.get("owner_id"))
    normalized = {**order}
    normalized.setdefault("route", "Route not configured")
    if supplier and profile.get("destination_port"):
        normalized.update({"route": f"{supplier.get('port', 'Origin port')} -> {profile['destination_port']}", "origin_port": supplier.get("port"), "destination_port": profile.get("destination_port")})
        if not normalized.get("due_date"):
            mode = normalized.get("shipping_mode") or "sea"
            lead_time = normalized.get("lead_time_days") or supplier.get(f"{mode}_lead_time_days")
            if lead_time:
                try:
                    start = date.fromisoformat(str(normalized.get("order_date"))) if normalized.get("order_date") else utc_now().date()
                except ValueError:
                    start = utc_now().date()
                normalized["due_date"] = (start + timedelta(days=float(lead_time))).isoformat()
    return normalized


def risk_for(order: dict) -> Risk:
    owner_id = order.get("owner_id")
    suppliers = [repository.clean(item) for item in repository.suppliers.find({"owner_id": owner_id})] if owner_id else repository.list(repository.suppliers)
    return calculate_risk(order_with_signals(order), suppliers, {}, configured_settings(owner_id)["risk_threshold"])


def prepare_order(payload: OrderCreate, owner_id: str | None = None) -> dict:
    supplier = repository.clean(repository.suppliers.find_one({"id": payload.supplier_id, **({"owner_id": owner_id} if owner_id else {})}))
    if not supplier:
        raise HTTPException(400, "supplier_id does not match a supplier")
    if supplier.get("latitude") is None or supplier.get("longitude") is None:
        raise HTTPException(400, "Select the supplier origin port again so its coordinates can be saved")
    if payload.product_id and not repository.clean(repository.products.find_one({"id": payload.product_id, **({"owner_id": owner_id} if owner_id else {})})):
        raise HTTPException(400, "product_id does not match a product")
    importer = (repository.get_settings(owner_id) or {}).get("importer_profile")
    if not importer:
        raise HTTPException(400, "Complete importer setup before creating an order")
    mode = payload.shipping_mode or "sea"
    lead_time = supplier.get(f"{mode}_lead_time_days", 0)
    if not lead_time or lead_time <= 0:
        raise HTTPException(400, f"No {mode} transit time is configured for this supplier")
    order_date = payload.order_date or utc_now().date()
    due_date = order_date + timedelta(days=float(lead_time))
    origin_port = supplier["port"]
    destination_port = importer["destination_port"]
    route = f"{origin_port} → {destination_port}"
    route_details = port_route(
        {"name": origin_port, "latitude": supplier["latitude"], "longitude": supplier["longitude"]},
        {"name": destination_port, "latitude": importer["destination_latitude"], "longitude": importer["destination_longitude"]},
        lead_time,
    )
    try:
        exchange = quote_rate(payload.currency, importer.get("base_currency", "USD"), repository, settings.external_request_timeout_seconds)
    except RuntimeError as error:
        raise HTTPException(503, f"Exchange rate is unavailable; order was not created: {error}") from error
    return {
        **payload.model_dump(mode="json"),
        "route": route,
        "origin_port": origin_port,
        "destination_port": destination_port,
        "origin_facility_type": supplier.get("facility_type", "seaport"),
        "destination_facility_type": importer.get("destination_facility_type", "seaport"),
        "lead_time_days": lead_time,
        "order_date": order_date.isoformat(),
        "due_date": due_date.isoformat(),
        "route_details": route_details,
        "order_exchange_rate": exchange["rate"],
        "exchange_rate_source": exchange["source"],
        "exchange_rate_observed_on": exchange["observed_on"],
        "currency": payload.currency.upper(),
        "signals": [],
    }


def all_risks(owner_id: str | None = None) -> list[Risk]:
    decisions = {item["order_id"]: item["decision"] for item in repository.actions.find({"type": "decision"}, {"order_id": 1, "decision": 1, "_id": 0})}
    config = configured_settings(owner_id)
    supplier_query = {"owner_id": owner_id} if owner_id else {}
    suppliers = [repository.clean(item) for item in repository.suppliers.find(supplier_query)]
    result = []
    order_query = {"owner_id": owner_id} if owner_id else {}
    for raw in [repository.clean(item) for item in repository.orders.find(order_query)]:
        stored = repository.clean(repository.risks.find_one({"id": raw["id"]})) or {}
        result.append(calculate_risk({**normalized_order(raw, owner_id), "signals": repository.list_signals(raw["id"])}, suppliers, decisions, config["risk_threshold"]))
    return result


@app.get("/health")
def health():
    repository.client.admin.command("ping")
    return {"status": "ok", "service": "supply-chain-risk-analyst", "database": settings.mongodb_database}


@app.get("/api/setup/countries")
def setup_countries():
    return countries(repository, settings.external_request_timeout_seconds)


@app.get("/api/setup/ports")
def setup_ports(country: str = Query(min_length=2, max_length=2)):
    try:
        return ports(country, repository, settings.external_request_timeout_seconds)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error


@app.get("/api/setup/currency-preview")
def setup_currency_preview(quote_currency: str = Query(min_length=3, max_length=3), base_currency: str = Query(min_length=3, max_length=3)):
    try:
        return quote_rate(quote_currency, base_currency, repository, settings.external_request_timeout_seconds)
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error


@app.get("/api/importer-profile", response_model=ImporterProfile | None)
def get_importer_profile(user: dict = Depends(current_user)):
    profile = repository.get_settings(user["id"])
    stored = profile.get("importer_profile")
    return stored


@app.put("/api/importer-profile", response_model=ImporterProfile)
def save_importer_profile(payload: ImporterProfile, user: dict = Depends(current_user)):
    current = repository.get_settings(user["id"])
    profile = payload.model_copy(update={"country": payload.country.upper(), "base_currency": payload.base_currency.upper()})
    repository.save_settings({**current, "importer_profile": profile.model_dump()}, user["id"])
    return profile


@app.get("/health/dependencies")
def dependency_health():
    providers = {
        "mongodb": {"status": "unknown"},
        "open_meteo": {"status": "unknown"},
        "usgs": {"status": "unknown"},
        "frankfurter": {"status": "unknown"},
        "gdelt": {"status": "unknown"},
    }
    try:
        repository.client.admin.command("ping")
        providers["mongodb"] = {"status": "ok"}
    except Exception as error:
        providers["mongodb"] = {"status": "error", "detail": str(error)}
    urls = {
        "open_meteo": "https://api.open-meteo.com/v1/forecast?latitude=0&longitude=0&current=temperature_2m",
        "usgs": "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&limit=1",
        "frankfurter": "https://api.frankfurter.app/latest?from=USD&to=EUR",
        "gdelt": "https://api.gdeltproject.org/api/v2/doc/doc?query=test&mode=artlist&format=json&maxrecords=1",
    }
    for name, url in urls.items():
        try:
            request = Request(url, headers={"User-Agent": "SupplyChainRiskAnalyst/1.0"})
            with urlopen(request, timeout=5):
                providers[name] = {"status": "ok"}
        except Exception as error:
            providers[name] = {"status": "error", "detail": str(error)}
    overall = "ok" if all(item["status"] == "ok" for item in providers.values()) else "degraded"
    return {"status": overall, "providers": providers}


@app.get("/api/overview", response_model=Overview)
def overview(user: dict = Depends(current_user)):
    result = all_risks(user["id"])
    threshold = configured_settings()["risk_threshold"]
    completed = {"sent", "approved", "acknowledged", "shipped", "arrived"}
    actionable = [item for item in result if item.workflow_status not in completed]
    return {"risks": result, "summary": {"orders_monitored": len(result), "orders_at_risk": sum(item.revenue_at_risk > threshold for item in actionable), "revenue_at_risk": sum(item.revenue_at_risk for item in actionable), "signals_checked": sum(len(item.signals) for item in result), "last_run": repository.latest_run()}}


@app.post("/api/agent/chat", response_model=AgentChatResponse)
def agent_chat(payload: AgentChatRequest, user: dict = Depends(current_user)):
    order = repository.get(repository.orders, payload.order_id)
    if not order or order.get("owner_id") != user["id"]:
        raise HTTPException(404, "Order not found")
    try:
        return chat_about_risk(risk_for(order).model_dump(mode="json"), payload.message, settings.gemini_api_key)
    except RuntimeError as error:
        raise HTTPException(502, str(error)) from error


@app.post("/api/agent/orders/{order_id}/prepare-recovery", response_model=OrderPlan, status_code=201)
def prepare_recovery(order_id: str, user: dict = Depends(current_user)):
    order = repository.get(repository.orders, order_id)
    if not order or order.get("owner_id") != user["id"]:
        raise HTTPException(404, "Order not found")
    existing = repository.plans.find_one({"order_id": order_id, "owner_id": user["id"], "approval_status": "pending"}, sort=[("created_at", -1)])
    if existing and existing.get("optimizer_version") == OPTIMIZER_PLAN_VERSION:
        return repository.clean(existing)
    approved = repository.plans.find_one({"order_id": order_id, "owner_id": user["id"], "approval_status": "approved"}, sort=[("created_at", -1)])
    if approved:
        if order.get("workflow_status") not in {"sent", "acknowledged", "shipped", "arrived"}:
            repository.replace(repository.orders, order_id, {**order, "workflow_status": "sent"})
        return repository.clean(approved)
    suppliers = [repository.clean(item) for item in repository.suppliers.find({"owner_id": user["id"], "available": True})]
    if not suppliers:
        raise HTTPException(400, "No available suppliers are configured")
    result = solve_order_plan(order, suppliers, configured_settings()["planning"], risk_for(order).model_dump())
    plan = repository.insert(repository.plans, {**plan_document(order_id, result), "owner_id": user["id"]})
    repository.replace(repository.orders, order_id, {**order, "workflow_status": "awaiting_approval"})
    repository.add_action({"id": f"action-{uuid4().hex[:8]}", "type": "recovery_plan_prepared", "order_id": order_id, "plan_id": plan["id"], "owner_id": user["id"], "created_at": utc_now(), "status": "completed"})
    return plan


@app.post("/api/agent/orders/{order_id}/decision")
def agent_decision(order_id: str, payload: AgentDecisionRequest, user: dict = Depends(current_user)):
    order = repository.get(repository.orders, order_id)
    if not order or order.get("owner_id") != user["id"]:
        raise HTTPException(404, "Order not found")
    plan = repository.get(repository.plans, payload.plan_id)
    if not plan or plan.get("order_id") != order_id or plan.get("owner_id") != user["id"]:
        raise HTTPException(404, "Recovery plan not found for this order")
    result = decide_plan(payload.plan_id, PlanDecisionRequest(decision=payload.decision), user)
    status = "approved" if payload.decision == "Approved" else "rejected"
    repository.replace(repository.orders, order_id, {**order, "workflow_status": status})
    return repository.clean({**result, "workflow_status": status})


@app.get("/api/agent/orders/{order_id}/timeline")
def order_timeline(order_id: str, user: dict = Depends(current_user)):
    if not repository.orders.find_one({"id": order_id, "owner_id": user["id"]}):
        raise HTTPException(404, "Order not found")
    return [repository.clean(item) for item in repository.actions.find({"order_id": order_id, "owner_id": user["id"]}, {"_id": 0}).sort("created_at", -1).limit(50)]


@app.get("/api/risks", response_model=list[Risk])
def list_risks(user: dict = Depends(current_user)):
    return all_risks(user["id"])


@app.get("/api/suppliers", response_model=list[Supplier])
def list_suppliers(user: dict = Depends(current_user)):
    return [repository.clean(item) for item in repository.suppliers.find({"owner_id": user["id"]})]


@app.post("/api/suppliers", response_model=Supplier, status_code=201)
def create_supplier(payload: SupplierCreate, user: dict = Depends(current_user)):
    return repository.insert(repository.suppliers, {"id": f"sup-{uuid4().hex[:8]}", "owner_id": user["id"], **payload.model_dump(), "country": payload.country.upper(), "currency": payload.currency.upper()})


@app.put("/api/suppliers/{supplier_id}", response_model=Supplier)
def update_supplier(supplier_id: str, payload: SupplierCreate, user: dict = Depends(current_user)):
    if not repository.suppliers.find_one({"id": supplier_id, "owner_id": user["id"]}):
        raise HTTPException(404, "Supplier not found")
    updated = repository.replace(repository.suppliers, supplier_id, {"id": supplier_id, "owner_id": user["id"], **payload.model_dump(), "country": payload.country.upper(), "currency": payload.currency.upper()})
    if not updated:
        raise HTTPException(404, "Supplier not found")
    return updated


@app.delete("/api/suppliers/{supplier_id}")
def delete_supplier(supplier_id: str, user: dict = Depends(current_user)):
    if not repository.suppliers.find_one({"id": supplier_id, "owner_id": user["id"]}):
        raise HTTPException(404, "Supplier not found")
    if repository.orders.find_one({"supplier_id": supplier_id, "owner_id": user["id"]}):
        raise HTTPException(409, "Supplier is referenced by an order")
    if not repository.delete(repository.suppliers, supplier_id):
        raise HTTPException(404, "Supplier not found")
    return {"ok": True}


@app.get("/api/products", response_model=list[Product])
def list_products(user: dict = Depends(current_user)):
    return [repository.clean(item) for item in repository.products.find({"owner_id": user["id"]})]


@app.post("/api/products", response_model=Product, status_code=201)
def create_product(payload: ProductCreate, user: dict = Depends(current_user)):
    return repository.insert(repository.products, {"id": f"prod-{uuid4().hex[:8]}", "owner_id": user["id"], **payload.model_dump()})


@app.post("/api/products/suggest-hs-code")
def suggest_product_hs_code(payload: HsCodeSuggestionRequest):
    return suggest_hs_code(payload.product_description, settings.gemini_api_key)


@app.post("/api/products/{product_id}/confirm-hs-code", response_model=Product)
def confirm_product_hs_code(product_id: str, payload: HsCodeConfirmation):
    product = repository.get(repository.products, product_id)
    if not product:
        raise HTTPException(404, "Product not found")
    product.update({"hs_code": payload.hs_code, "hs_code_confirmed": True})
    return repository.replace(repository.products, product_id, product)


@app.put("/api/products/{product_id}", response_model=Product)
def update_product(product_id: str, payload: ProductCreate, user: dict = Depends(current_user)):
    if not repository.products.find_one({"id": product_id, "owner_id": user["id"]}):
        raise HTTPException(404, "Product not found")
    updated = repository.replace(repository.products, product_id, {"id": product_id, "owner_id": user["id"], **payload.model_dump()})
    if not updated:
        raise HTTPException(404, "Product not found")
    repository.orders.update_many(
        {"product_id": product_id, "owner_id": user["id"]},
        {"$set": {"product": payload.name}},
    )
    return updated


@app.delete("/api/products/{product_id}")
def delete_product(product_id: str, user: dict = Depends(current_user)):
    if not repository.products.find_one({"id": product_id, "owner_id": user["id"]}):
        raise HTTPException(404, "Product not found")
    if repository.orders.find_one({"product_id": product_id, "owner_id": user["id"]}):
        raise HTTPException(409, "Product is referenced by an order")
    if not repository.delete(repository.products, product_id):
        raise HTTPException(404, "Product not found")
    return {"ok": True}


@app.get("/api/orders", response_model=list[Risk])
def list_orders(user: dict = Depends(current_user)):
    return all_risks(user["id"])


@app.post("/api/orders", response_model=Risk, status_code=201)
def create_order(payload: OrderCreate, user: dict = Depends(current_user)):
    if not repository.suppliers.find_one({"id": payload.supplier_id, "owner_id": user["id"]}):
        raise HTTPException(400, "supplier_id does not match your supplier")
    if payload.product_id and not repository.products.find_one({"id": payload.product_id, "owner_id": user["id"]}):
        raise HTTPException(400, "product_id does not match your product")
    order = repository.insert(repository.orders, {"id": f"ord-{uuid4().hex[:8]}", "owner_id": user["id"], **prepare_order(payload, user["id"])})
    return risk_for(order)


@app.put("/api/orders/{order_id}", response_model=Risk)
def update_order(order_id: str, payload: OrderCreate, user: dict = Depends(current_user)):
    if not repository.orders.find_one({"id": order_id, "owner_id": user["id"]}):
        raise HTTPException(404, "Order not found")
    updated = repository.replace(repository.orders, order_id, {"id": order_id, "owner_id": user["id"], **prepare_order(payload, user["id"])})
    if not updated:
        raise HTTPException(404, "Order not found")
    return risk_for(updated)


@app.delete("/api/orders/{order_id}")
def delete_order(order_id: str, user: dict = Depends(current_user)):
    if not repository.orders.find_one({"id": order_id, "owner_id": user["id"]}):
        raise HTTPException(404, "Order not found")
    if not repository.delete(repository.orders, order_id):
        raise HTTPException(404, "Order not found")
    repository.signals.delete_many({"order_id": order_id})
    repository.risks.delete_one({"id": order_id})
    return {"ok": True}


@app.get("/api/settings", response_model=SettingsResponse)
def get_settings(user: dict = Depends(current_user)):
    return configured_settings(user["id"])


@app.put("/api/settings", response_model=SettingsResponse)
def update_settings(payload: SettingsUpdate, user: dict = Depends(current_user)):
    current = configured_settings(user["id"])
    incoming = payload.model_dump(exclude_none=True)
    result = {
        "risk_threshold": incoming.get("risk_threshold", current["risk_threshold"]),
        "base_currency": incoming.get("base_currency", current["base_currency"]),
        "delay_rules": {**current["delay_rules"], **incoming.get("delay_rules", {})},
        "planning": {**current["planning"], **incoming.get("planning", {})},
    }
    repository.save_settings(result, user["id"])
    return result


@app.post("/api/risks/{order_id}/decision")
def decide(order_id: str, payload: DecisionRequest, user: dict = Depends(current_user)):
    order = repository.orders.find_one({"id": order_id, "owner_id": user["id"]})
    if not order:
        raise HTTPException(404, "Order not found")
    existing = repository.actions.find_one({"type": "decision", "order_id": order_id, "owner_id": user["id"], "decision": payload.decision, "status": "completed"})
    if existing:
        return {"ok": True, "duplicate": True, "risk": risk_for(order), "action": repository.clean(existing)}
    risk = risk_for(order)
    action = {"id": f"action-{uuid4().hex[:8]}", "type": "decision", "order_id": order_id, "owner_id": user["id"], "decision": payload.decision, "created_at": utc_now()}
    if payload.decision == "Approved":
        supplier = repository.suppliers.find_one({"id": order["supplier_id"], "owner_id": user["id"]})
        try:
            action["email"] = send_supplier_email(supplier, order, risk.model_dump(), settings.google_credentials_file, settings.google_token_file)
            action["calendar"] = create_calendar_reminder(order, risk.model_dump(), settings.google_credentials_file, settings.google_token_file)
            action["status"] = "completed"
        except Exception as error:
            action["status"] = "failed"
            action["error"] = str(error)
            repository.add_action(action)
            raise HTTPException(503, f"Approval recorded but action could not be completed: {error}") from error
    else:
        action["status"] = "recorded"
    repository.add_action(action)
    return {"ok": True, "risk": risk, "action": action}


@app.post("/api/run", response_model=RunResult, dependencies=[Depends(require_scheduler_key)])
def run_risk_check(live: bool = Query(default=True), refresh: bool = Query(default=False)):
    warnings: list[str] = []
    orders = repository.list(repository.orders)
    suppliers = repository.list(repository.suppliers)
    rules = configured_settings()["delay_rules"]
    cached = False
    if live and settings.enable_live_signals and not refresh:
        latest = repository.latest_run()
        completed_at = (latest or {}).get("details", {}).get("completed_at") if latest else None
        if isinstance(completed_at, str):
            try:
                completed_at = datetime.fromisoformat(completed_at.replace("Z", "+00:00"))
            except ValueError:
                completed_at = None
        if completed_at and completed_at.tzinfo is None:
            completed_at = completed_at.replace(tzinfo=timezone.utc)
        cached = bool(completed_at and utc_now() - completed_at < timedelta(minutes=settings.signal_cache_minutes))
    collect_live = live and settings.enable_live_signals and not cached
    for order in orders:
        supplier = next((item for item in suppliers if item["id"] == order["supplier_id"]), None)
        if not supplier:
            warnings.append(f"Supplier missing for order {order['id']}")
            continue
        collected: list[dict] = []
        existing = repository.list_signals(order["id"])
        if collect_live:
            collectors = [
                ("weather", {"Storm", "Heavy rain"}, lambda: weather_signals(supplier, rules, settings.external_request_timeout_seconds)),
                ("earthquake", {"Earthquake"}, lambda: earthquake_signals(supplier, rules, settings.external_request_timeout_seconds)),
                ("news", {"News"}, lambda: news_signals(supplier, settings.external_request_timeout_seconds, settings.gemini_api_key)),
                ("currency", {"Currency"}, lambda: [currency_signal(order, rules, settings.external_request_timeout_seconds, importer_profile().get("base_currency", configured_settings()["base_currency"]), repository)]),
            ]
            for provider, signal_types, collector in collectors:
                try:
                    collected.extend(signal.model_dump(mode="json") for signal in collector() if signal is not None)
                except SignalClientError as error:
                    warnings.append(str(error))
                    collected.extend({**signal, "stale": True} for signal in existing if signal.get("type") in signal_types)
        else:
            collected = existing
        repository.add_signals(order["id"], collected)
        updated = {**order, "signals": collected}
        risk = calculate_risk(updated, suppliers, {}, configured_settings()["risk_threshold"])
        repository.save_risk(risk.model_dump(mode="json"))
    if collect_live:
        _, followup_warnings = process_due_followups(repository, settings)
        warnings.extend(followup_warnings)
    result = {"id": f"run-{uuid4().hex[:8]}", "completed_at": utc_now(), "orders_checked": len(orders), "signals_checked": sum(len(repository.list_signals(order["id"])) for order in orders), "live": collect_live, "cached": cached, "warnings": warnings}
    if collect_live:
        repository.add_action({"id": f"action-{uuid4().hex[:8]}", "type": "risk_check", "created_at": utc_now(), "details": result})
    return result


@app.post("/api/followups/run", dependencies=[Depends(require_scheduler_key)])
def run_followups():
    checked, warnings = process_due_followups(repository, settings)
    return {"checked": checked, "warnings": warnings}


@app.get("/api/actions")
def actions(user: dict = Depends(current_user)):
    return [repository.clean(item) for item in repository.actions.find({"owner_id": user["id"]}).sort("created_at", -1).limit(50)]


@app.get("/api/arrival-prompts")
def arrival_prompts(user: dict = Depends(current_user)):
    return [item for item in due_arrival_prompts(repository) if item.get("owner_id") == user["id"]]


@app.post("/api/orders/{order_id}/arrival")
def record_arrival(order_id: str, payload: ArrivalRequest, user: dict = Depends(current_user)):
    order = repository.orders.find_one({"id": order_id, "owner_id": user["id"]})
    if not order:
        raise HTTPException(404, "Order not found")
    updated = {**order, "arrival_status": payload.status, "arrival_note": payload.note, "arrival_recorded_at": utc_now()}
    repository.replace(repository.orders, order_id, updated)
    action = repository.add_action({"id": f"action-{uuid4().hex[:8]}", "type": "arrival_confirmation", "order_id": order_id, "owner_id": user["id"], "status": "recorded", "arrival_status": payload.status, "note": payload.note, "created_at": utc_now()})
    logger.info("arrival recorded for order %s: %s", order_id, payload.status)
    return {"ok": True, "order": repository.get(repository.orders, order_id), "action": action}


@app.get("/api/plans", response_model=list[OrderPlan])
def list_plans(user: dict = Depends(current_user)):
    return [repository.clean(item) for item in repository.plans.find({"owner_id": user["id"]})]


@app.get("/api/plans/{plan_id}", response_model=OrderPlan)
def get_plan(plan_id: str, user: dict = Depends(current_user)):
    plan = repository.clean(repository.plans.find_one({"id": plan_id, "owner_id": user["id"]}))
    if not plan:
        raise HTTPException(404, "Plan not found")
    return plan


@app.get("/api/plans/{plan_id}/approval-preview")
def approval_preview(plan_id: str, user: dict = Depends(current_user)):
    plan = repository.get(repository.plans, plan_id)
    if not plan or plan.get("owner_id") != user["id"]:
        raise HTTPException(404, "Plan not found")
    raw_order = repository.orders.find_one({"id": plan.get("order_id"), "owner_id": user["id"]})
    order = normalized_order(raw_order, user["id"]) if raw_order else None
    if not order:
        raise HTTPException(404, "The plan's order no longer exists")
    suppliers = {item["id"]: repository.clean(item) for item in repository.suppliers.find({"owner_id": user["id"]})}
    selected_ids = {line.get("supplier_id") for line in plan.get("order_lines", []) if line.get("supplier_id") in suppliers}
    selected = [suppliers[item] for item in selected_ids]
    lines = [line for line in plan.get("order_lines", []) if line.get("supplier_id") in selected_ids]
    allocation = "\n".join(f"- Week {line['week']}: {line['quantity']} units by {line['shipping_mode']}" for line in lines)
    recipients = [supplier.get("email") for supplier in selected if supplier.get("email")]
    recipient_details = [{"supplier": supplier.get("name"), "email": supplier.get("email")} for supplier in selected if supplier.get("email")]
    latest_decision = repository.actions.find_one({"type": "plan_decision", "plan_id": plan_id, "owner_id": user["id"], "decision": "Approved", "status": "completed"}, sort=[("created_at", -1)])
    calendar = latest_decision.get("calendar") if latest_decision else None
    return {
        "email": {
            "to": recipients,
            "recipient_details": recipient_details,
            "cc": (repository.get(repository.users, user["id"]) or {}).get("email"),
            "subject": f"Order plan confirmation: {order['product']}",
            "body": f"Hello,\n\nPlease confirm the following order plan for {order['product']}:\n{allocation}\n\nPlease reply with the earliest confirmed delivery date.\n\nRegards",
            "supplier_email_missing": [supplier.get("name") for supplier in selected if not supplier.get("email")],
        },
        "calendar": {
            "title": f"Follow up: {order['product']} supplier",
            "description": f"Check supplier response for {order['route']}.",
            "due_date": order.get("due_date"),
            "scheduled_for": (calendar or {}).get("scheduled_for"),
            "created_after_approval": True,
        },
    }


@app.post("/api/plans/solve", response_model=OrderPlan, status_code=201)
def solve_plan(payload: PlanSolveRequest, user: dict = Depends(current_user)):
    order = repository.orders.find_one({"id": payload.order_id, "owner_id": user["id"]})
    if not order:
        raise HTTPException(404, "Order not found")
    supplier_ids = set(payload.supplier_ids or [])
    suppliers = [repository.clean(item) for item in repository.suppliers.find({"owner_id": user["id"]}) if not supplier_ids or item["id"] in supplier_ids]
    if not suppliers:
        raise HTTPException(400, "No suppliers are available for planning")
    config = configured_settings(user["id"])["planning"]
    if payload.horizon_weeks is not None:
        config["planning_horizon_weeks"] = payload.horizon_weeks
    if payload.shortage_penalty_per_unit is not None:
        config["shortage_penalty_per_unit"] = payload.shortage_penalty_per_unit
    if payload.budget is not None:
        config["weekly_budget"] = payload.budget / config["planning_horizon_weeks"]
    risk = risk_for(order)
    result = solve_order_plan(order, suppliers, config, risk.model_dump())
    plan = {**plan_document(order["id"], result), "owner_id": user["id"]}
    return repository.insert(repository.plans, plan)


@app.post("/api/plans/{plan_id}/explain", response_model=OrderPlan)
def explain_order_plan(plan_id: str, user: dict = Depends(current_user)):
    plan = repository.clean(repository.plans.find_one({"id": plan_id, "owner_id": user["id"]}))
    if not plan:
        raise HTTPException(404, "Plan not found")
    try:
        explanation = explain_plan(plan, settings.gemini_api_key)
    except RuntimeError as error:
        raise HTTPException(502, str(error)) from error
    updated = {**plan, "explanation": explanation["explanation"], "explanation_source": explanation["source"], "constraints": {**plan.get("constraints", {}), "gemini_figures": explanation["figures"]}}
    repository.replace(repository.plans, plan_id, updated)
    return updated


@app.post("/api/plans/{plan_id}/decision")
def decide_plan(plan_id: str, payload: PlanDecisionRequest, user: dict = Depends(current_user)):
    plan = repository.clean(repository.plans.find_one({"id": plan_id, "owner_id": user["id"]}))
    if not plan:
        raise HTTPException(404, "Plan not found")
    existing = repository.actions.find_one({"type": "plan_decision", "plan_id": plan_id, "owner_id": user["id"], "decision": payload.decision, "status": "completed"})
    if existing:
        return repository.clean({"ok": True, "duplicate": True, "plan": plan, "action": repository.clean(existing)})
    update_status = {"Approved": "approved", "Rejected": "rejected", "Deferred": "deferred"}[payload.decision]
    order = repository.orders.find_one({"id": plan.get("order_id"), "owner_id": user["id"]}) if plan.get("order_id") else None
    order = normalized_order(order, user["id"]) if order else None
    action = {"id": f"action-{uuid4().hex[:8]}", "type": "plan_decision", "plan_id": plan_id, "order_id": plan.get("order_id"), "owner_id": user["id"], "decision": payload.decision, "created_at": utc_now(), "status": "recorded"}
    if payload.decision == "Approved":
        if not order:
            raise HTTPException(409, "The plan's order no longer exists")
        suppliers = {item["id"]: repository.clean(item) for item in repository.suppliers.find({"owner_id": user["id"]})}
        try:
            selected_supplier_ids = {line["supplier_id"] for line in plan.get("order_lines", []) if line["supplier_id"] in suppliers}
            account = repository.get(repository.users, order.get("owner_id")) if order else None
            action["emails"] = [send_plan_email(suppliers[supplier_id], order, plan, settings.google_credentials_file, settings.google_token_file, (account or {}).get("email")) for supplier_id in selected_supplier_ids]
            action["calendar"] = create_calendar_reminder(order, risk_for(order).model_dump(), settings.google_credentials_file, settings.google_token_file)
            action["status"] = "completed"
        except Exception as error:
            action["status"] = "failed"
            action["error"] = str(error)
            repository.add_action(action)
            raise HTTPException(503, f"Plan approval recorded but external action failed: {error}") from error
    else:
        action["status"] = "completed"
    repository.replace(repository.plans, plan_id, {**plan, "approval_status": update_status})
    repository.add_action(action)
    return repository.clean({"ok": True, "plan": repository.get(repository.plans, plan_id), "action": action})


@app.get("/api/trade-cache/status")
def trade_cache_status(user: dict = Depends(current_user)):
    total = repository.trade_cache.count_documents({})
    active = repository.trade_cache.count_documents({"expires_at": {"$gt": utc_now()}})
    return {"records": total, "active_records": active}


@app.post("/api/sourcing/analyze", response_model=SourcingAnalysis, status_code=201)
def analyze_product_sourcing(payload: SourcingRequest, user: dict = Depends(current_user)):
    product = repository.products.find_one({"id": payload.product_id, "owner_id": user["id"]}) if payload.product_id else None
    if payload.product_id and not product:
        raise HTTPException(404, "Product not found")
    try:
        analysis = analyze_sourcing(payload, repository, settings, product)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    return repository.insert(repository.sourcing, {**analysis, "owner_id": user["id"]})


@app.get("/api/sourcing/{analysis_id}", response_model=SourcingAnalysis)
def get_sourcing_analysis(analysis_id: str, user: dict = Depends(current_user)):
    analysis = repository.sourcing.find_one({"id": analysis_id, "owner_id": user["id"]})
    if not analysis:
        raise HTTPException(404, "Sourcing analysis not found")
    return analysis


