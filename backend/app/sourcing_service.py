from __future__ import annotations

from datetime import datetime, timedelta, timezone
from statistics import median
from uuid import uuid4

from .repository import MongoRepository
from .schemas import SourcingRequest
from .sourcing_clients import SourcingProviderError, comtrade_unit_values, currency_volatility, logistics_scores, tariff_rate


def analyze_sourcing(request: SourcingRequest, repository: MongoRepository, settings, product: dict | None) -> dict:
    product_name = request.product_name or (product or {}).get("name") or "Unnamed product"
    hs_code = request.hs_code or (product or {}).get("hs_code")
    if not hs_code:
        raise ValueError("An HS code is required. Ask for a suggestion, then confirm it before sourcing analysis.")
    if request.product_id and product and not product.get("hs_code_confirmed") and not request.hs_code:
        raise ValueError("The product HS code must be confirmed before sourcing analysis")
    year = datetime.now(timezone.utc).year - 1
    rankings = []
    warnings = []
    for country in request.origin_countries:
        cache_id = f"sourcing:{hs_code}:{country}:{request.destination_country}:{year}:{(product or {}).get('currency', 'USD')}"
        cached = None if request.refresh else repository.get_trade_cache(cache_id)
        cached_payload = (cached or {}).get("payload", {}) if cached and datetime.fromisoformat(str(cached["expires_at"])) > datetime.now(timezone.utc) else {}
        source_records = list(cached_payload.get("sources", []))
        try:
            if "unit_value" in cached_payload:
                unit_value = cached_payload.get("unit_value")
            else:
                unit_value, source = comtrade_unit_values(hs_code, country, request.destination_country, year, settings.external_request_timeout_seconds, settings.comtrade_api_key)
                source_records.append(source)
        except SourcingProviderError as error:
            unit_value = None
            warnings.append(str(error))
        freight = float(request.freight_estimates.get(country, 0))
        try:
            if "tariff" in cached_payload:
                tariff = cached_payload.get("tariff")
            else:
                tariff, tariff_source = tariff_rate(hs_code, country, request.destination_country, settings.external_request_timeout_seconds, settings.wits_api_url, settings.wits_api_key)
                source_records.append(tariff_source)
        except SourcingProviderError as error:
            tariff = None
            warnings.append(str(error))
        try:
            if "logistics" in cached_payload and "on_time" in cached_payload:
                logistics, on_time = cached_payload.get("logistics"), cached_payload.get("on_time")
            else:
                logistics, on_time, logistics_source = logistics_scores(country, settings.external_request_timeout_seconds)
                source_records.append(logistics_source)
        except SourcingProviderError as error:
            logistics, on_time = None, None
            warnings.append(str(error))
        volatility = None
        try:
            if "volatility" in cached_payload:
                volatility = cached_payload.get("volatility")
            else:
                volatility, currency_source = currency_volatility((product or {}).get("currency", "USD"), "KES", settings.external_request_timeout_seconds)
                source_records.append(currency_source)
        except SourcingProviderError as error:
            warnings.append(str(error))
        repository.save_trade_cache({"id": cache_id, "source": "sourcing providers", "hs_code": hs_code, "origin_country": country, "destination_country": request.destination_country, "fetched_at": datetime.now(timezone.utc), "expires_at": datetime.now(timezone.utc) + timedelta(days=30), "payload": {"unit_value": unit_value, "tariff": tariff, "logistics": logistics, "on_time": on_time, "volatility": volatility, "sources": [item for item in source_records if item]}})
        landed = (unit_value * (1 + tariff) + freight) if unit_value is not None and tariff is not None else None
        adjusted = None
        if landed is not None:
            reliability_factor = request.reliability_weight * ((5 - on_time) / 5) if on_time is not None else 0
            currency_factor = request.currency_weight * (volatility or 0)
            adjusted = round(landed * (1 + reliability_factor + currency_factor), 4)
        rankings.append({"country": country, "unit_value": unit_value, "tariff_rate": tariff, "freight_per_unit": freight, "landed_cost": round(landed, 4) if landed is not None else None, "logistics_score": logistics, "on_time_score": on_time, "currency_volatility": volatility, "adjusted_cost": adjusted, "estimated": True, "sources": [item for item in source_records if item]})
    rankings.sort(key=lambda item: item["adjusted_cost"] if item["adjusted_cost"] is not None else float("inf"))
    backup = [item["country"] for item in rankings if item["adjusted_cost"] is not None][:3]
    concentration_warning = None
    if len(request.origin_countries) == 1:
        concentration_warning = "All requested sourcing volume is concentrated in one country."
    return {"id": f"source-{uuid4().hex[:8]}", "product_id": request.product_id, "product_name": product_name, "hs_code": hs_code, "hs_code_confirmed": bool((product or {}).get("hs_code_confirmed") or request.hs_code), "destination_country": request.destination_country, "created_at": datetime.now(timezone.utc), "refreshed_at": datetime.now(timezone.utc), "rankings": rankings, "concentration_warning": concentration_warning, "backup_countries": backup, "warnings": sorted(set(warnings))}
