import json
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote
from urllib.request import Request, urlopen

from .schemas import Signal
from .currency_service import quote_rate
from .gemini_service import classify_news_delay


class SignalClientError(RuntimeError):
    pass


def _get_json(url: str, timeout: int) -> dict:
    request = Request(url, headers={"User-Agent": "SupplyChainRiskAnalyst/1.0"})
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as error:
            last_error = error
            if attempt < 2:
                time.sleep(0.5 * (attempt + 1))
    raise SignalClientError(f"Could not read {url}: {last_error}") from last_error


def weather_signals(supplier: dict, rules: dict, timeout: int) -> list[Signal]:
    url = "https://api.open-meteo.com/v1/forecast?latitude={}&longitude={}&daily=wind_gusts_10m_max,precipitation_sum&forecast_days=1&timezone=UTC".format(supplier["latitude"], supplier["longitude"])
    data = _get_json(url, timeout)
    daily = data.get("daily", {})
    gust = float((daily.get("wind_gusts_10m_max") or [0])[0] or 0)
    rain = float((daily.get("precipitation_sum") or [0])[0] or 0)
    now = datetime.now(timezone.utc)
    signals = []
    if gust >= rules["storm_wind_kmh"]:
        signals.append(Signal(type="Storm", source="Open-Meteo", detail=f"{gust:.0f} km/h gusts forecast near {supplier['port']}", delay_days=rules["storm_delay_days"], observed_at=now, source_url=url))
    if rain >= rules["heavy_rain_mm"]:
        signals.append(Signal(type="Heavy rain", source="Open-Meteo", detail=f"{rain:.0f} mm rain forecast near {supplier['port']}", delay_days=rules["heavy_rain_delay_days"], observed_at=now, source_url=url))
    return signals


def earthquake_signals(supplier: dict, rules: dict, timeout: int) -> list[Signal]:
    start = (date.today() - timedelta(days=1)).isoformat()
    end = date.today().isoformat()
    url = f"https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&latitude={supplier['latitude']}&longitude={supplier['longitude']}&maxradiuskm={rules['earthquake_radius_km']}&minmagnitude={rules['earthquake_magnitude']}&starttime={start}&endtime={end}"
    data = _get_json(url, timeout)
    features = data.get("features", [])
    if not features:
        return []
    strongest = max(features, key=lambda item: item.get("properties", {}).get("mag") or 0)
    props = strongest["properties"]
    return [Signal(type="Earthquake", source="USGS", detail=f"Magnitude {props.get('mag')} earthquake within {rules['earthquake_radius_km']} km of {supplier['port']}", delay_days=rules["earthquake_delay_days"], observed_at=datetime.now(timezone.utc), source_url=props.get("url"))]


def currency_signal(order: dict, rules: dict, timeout: int, target_currency: str = "KES", repository=None) -> Signal | None:
    if order["currency"].upper() == target_currency.upper():
        return None
    if repository:
        try:
            quote = quote_rate(order["currency"], target_currency, repository, timeout)
        except RuntimeError as error:
            raise SignalClientError(str(error)) from error
        current = quote["rate"]
        previous = quote["previous_rate"]
        if not previous:
            return None
        order_rate = float(order.get("order_exchange_rate") or current)
        change = ((current - order_rate) / order_rate) * 100 if order_rate else 0
        if abs(change) < rules["currency_change_percent"]:
            return None
        return Signal(type="Currency", source=quote["source"], detail=f"{order['currency']}/{target_currency} moved {change:+.1f}% since the order rate", delay_days=0, observed_at=datetime.now(timezone.utc), source_url=None, metadata={"current_rate": current, "previous_rate": previous, "order_rate": order_rate, "change_percent": change})
    current_day = date.today()
    previous_day = current_day - timedelta(days=7)
    current_url = f"https://api.frankfurter.app/{current_day.isoformat()}?from={quote(order['currency'])}&to={quote(target_currency)}"
    previous_url = f"https://api.frankfurter.app/{previous_day.isoformat()}?from={quote(order['currency'])}&to={quote(target_currency)}"
    current = float((_get_json(current_url, timeout).get("rates") or {}).get(target_currency, 0))
    previous = float((_get_json(previous_url, timeout).get("rates") or {}).get(target_currency, 0))
    if not current or not previous:
        return None
    change = ((current - previous) / previous) * 100
    if abs(change) < rules["currency_change_percent"] and not order.get("order_exchange_rate"):
        return None
    return Signal(type="Currency", source="Frankfurter", detail=f"{order['currency']}/{target_currency} moved {change:+.1f}% in 7 days", delay_days=0, observed_at=datetime.now(timezone.utc), source_url=current_url, metadata={"current_rate": current, "previous_rate": previous, "order_rate": order.get("order_exchange_rate") or current, "change_percent": change})


def news_signals(supplier: dict, timeout: int, gemini_api_key: str | None = None) -> list[Signal]:
    query = quote(f'("{supplier["port"]}" OR "{supplier["name"]}") (strike OR closure OR fire)')
    url = f"https://api.gdeltproject.org/api/v2/doc/doc?query={query}&mode=artlist&format=json&maxrecords=10&sort=datedesc"
    data = _get_json(url, timeout)
    articles = data.get("articles", [])
    if not articles:
        return []
    article = articles[0]
    title = article.get("title", "Potential disruption reported")
    delay, estimated = classify_news_delay(title, gemini_api_key)
    return [Signal(type="News", source="GDELT + Gemini", detail=title, delay_days=delay, observed_at=datetime.now(timezone.utc), source_url=article.get("url"), estimated=estimated)]
