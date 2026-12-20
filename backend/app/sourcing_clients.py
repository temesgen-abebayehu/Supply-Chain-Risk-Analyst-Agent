"""External data adapters used by sourcing analysis.

Provider failures are returned to the caller as warnings; no synthetic trade or
tariff values are generated. User-provided freight estimates remain usable.
"""

from __future__ import annotations

import json
import math
import statistics
from datetime import date, timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class SourcingProviderError(RuntimeError):
    pass


COUNTRY_CODES = {"KE": 404, "KEN": 404, "CN": 156, "CHN": 156, "US": 840, "USA": 840, "IN": 356, "IND": 356, "TR": 792, "TUR": 792, "AE": 784, "ARE": 784, "GB": 826, "GBR": 826}


def get_json(url: str, timeout: int, headers: dict[str, str] | None = None) -> dict:
    request = Request(url, headers={"User-Agent": "SupplyChainRiskAnalyst/1.0", **(headers or {})})
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as error:
        raise SourcingProviderError(f"Provider request failed: {url}: {error}") from error


def country_code(country: str) -> int:
    value = str(country).upper().strip()
    if value.isdigit():
        return int(value)
    if value not in COUNTRY_CODES:
        raise SourcingProviderError(f"No UN Comtrade code configured for country '{country}'")
    return COUNTRY_CODES[value]


def comtrade_unit_values(hs_code: str, origin: str, destination: str, year: int, timeout: int, api_key: str | None) -> tuple[float | None, dict]:
    params = {"reporterCode": country_code(destination), "partnerCode": country_code(origin), "cmdCode": hs_code, "flowCode": "M", "period": year, "partner2Code": 0, "motCode": 0, "customsCode": "C00", "breakdownMode": "classic", "includeDesc": "true"}
    url = "https://comtradeapi.un.org/public/v1/preview/C/A/HS?" + urlencode(params)
    headers = {"Ocp-Apim-Subscription-Key": api_key} if api_key else None
    data = get_json(url, timeout, headers)
    rows = data.get("data", [])
    values = []
    for row in rows:
        trade_value = row.get("primaryValue") or row.get("customsValue") or row.get("cifvalue")
        quantity = row.get("netWgt") or row.get("qty") or row.get("quantity")
        try:
            if float(quantity) > 0 and float(trade_value) >= 0:
                values.append(float(trade_value) / float(quantity))
        except (TypeError, ValueError):
            continue
    return (round(statistics.median(values), 4) if values else None), {"provider": "UN Comtrade", "year": year, "url": url}


def tariff_rate(hs_code: str, origin: str, destination: str, timeout: int, api_url: str | None, api_key: str | None) -> tuple[float | None, dict]:
    if not api_url:
        raise SourcingProviderError("WITS_API_URL is not configured")
    url = api_url.rstrip("/") + "?" + urlencode({"hs_code": hs_code, "origin": origin, "destination": destination})
    data = get_json(url, timeout, {"Authorization": f"Bearer {api_key}"} if api_key else None)
    value = data.get("tariff_rate", data.get("rate"))
    if value is None:
        raise SourcingProviderError(f"WITS response did not contain a tariff rate for {origin}")
    return float(value), {"provider": "WITS/TRAINS", "year": int(data.get("year", date.today().year)), "url": url}


def logistics_scores(country: str, timeout: int) -> tuple[float | None, float | None, dict]:
    # World Bank indicator API: overall LPI and timeliness/on-time score.
    code = country.upper()
    overall_url = f"https://api.worldbank.org/v2/country/{code}/indicator/LP.LPI.OVRL.XQ?format=json&date=2023"
    ontime_url = f"https://api.worldbank.org/v2/country/{code}/indicator/LP.LPI.ONTR.XQ?format=json&date=2023"
    overall = get_json(overall_url, timeout)
    ontime = get_json(ontime_url, timeout)
    overall_value = (overall[1][0].get("value") if len(overall) > 1 and overall[1] else None)
    ontime_value = (ontime[1][0].get("value") if len(ontime) > 1 and ontime[1] else None)
    return (float(overall_value) if overall_value is not None else None, float(ontime_value) if ontime_value is not None else None, {"provider": "World Bank LPI", "year": 2023, "url": overall_url})


def currency_volatility(currency: str, base_currency: str, timeout: int) -> tuple[float | None, dict]:
    if currency.upper() == base_currency.upper():
        return 0, {"provider": "Frankfurter", "year": date.today().year, "url": ""}
    weekly_rates = []
    current = date.today()
    for index in range(53):
        day = current - timedelta(days=index * 7)
        url = f"https://api.frankfurter.app/{day.isoformat()}?from={currency.upper()}&to={base_currency.upper()}"
        data = get_json(url, timeout)
        rate = (data.get("rates") or {}).get(base_currency.upper())
        if rate:
            weekly_rates.append(float(rate))
    if len(weekly_rates) < 3:
        return None, {"provider": "Frankfurter", "year": current.year, "url": ""}
    changes = [(weekly_rates[i] / weekly_rates[i + 1]) - 1 for i in range(len(weekly_rates) - 1) if weekly_rates[i + 1]]
    return round(statistics.stdev(changes) * math.sqrt(52), 6), {"provider": "Frankfurter", "year": current.year, "url": "https://api.frankfurter.app/"}
