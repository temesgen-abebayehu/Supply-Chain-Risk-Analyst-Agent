from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from urllib.parse import quote
from urllib.request import Request, urlopen


def _fetch_rate(quote_currency: str, base_currency: str, timeout: int) -> tuple[float, str]:
    quote_currency = quote_currency.upper()
    base_currency = base_currency.upper()
    if quote_currency == base_currency:
        return 1.0, "same currency"
    urls = [
        (f"https://open.er-api.com/v6/latest/{quote(quote_currency)}", "ExchangeRate-API"),
        (f"https://api.frankfurter.app/latest?from={quote(quote_currency)}&to={quote(base_currency)}", "Frankfurter"),
    ]
    for url, source in urls:
        try:
            request = Request(url, headers={"User-Agent": "SupplyChainRiskAnalyst/1.0"})
            with urlopen(request, timeout=timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
            rate = (data.get("rates") or {}).get(base_currency)
            if rate is not None and float(rate) > 0:
                return float(rate), source
        except Exception:
            continue
    raise RuntimeError(f"No exchange-rate provider returned {quote_currency}/{base_currency}")


def quote_rate(quote_currency: str, base_currency: str, repository, timeout: int) -> dict:
    quote_currency = quote_currency.upper()
    base_currency = base_currency.upper()
    today = datetime.now(timezone.utc).date().isoformat()
    cache_id = f"fx:{quote_currency}:{base_currency}:current"
    cached = repository.get_trade_cache(cache_id)
    expires_at = cached.get("expires_at") if cached else None
    if isinstance(expires_at, datetime) and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if cached and cached.get("rate") and expires_at and expires_at > datetime.now(timezone.utc):
        current = cached
    else:
        rate, source = _fetch_rate(quote_currency, base_currency, timeout)
        current = {"id": cache_id, "source": source, "rate": rate, "quote_currency": quote_currency, "base_currency": base_currency, "observed_on": today, "expires_at": datetime.now(timezone.utc) + timedelta(hours=6)}
        repository.save_trade_cache(current)

    snapshot_id = f"fx:{quote_currency}:{base_currency}:snapshot:{today}"
    repository.save_trade_cache({"id": snapshot_id, "source": current["source"], "rate": current["rate"], "quote_currency": quote_currency, "base_currency": base_currency, "observed_on": today, "expires_at": datetime.now(timezone.utc) + timedelta(days=30)})
    snapshots = list(repository.trade_cache.find({"id": {"$regex": f"^fx:{quote_currency}:{base_currency}:snapshot:"}}, {"_id": 0}).sort("observed_on", -1).limit(8))
    previous = next((item for item in snapshots if item.get("observed_on") != today), None)
    percent = 0.0 if not previous else round(((float(current["rate"]) - float(previous["rate"])) / float(previous["rate"])) * 100, 2)
    return {"quote_currency": quote_currency, "base_currency": base_currency, "rate": round(float(current["rate"]), 8), "previous_rate": round(float(previous["rate"]), 8) if previous else None, "change_percent": percent, "trend_available": previous is not None, "source": current["source"], "observed_on": today}
