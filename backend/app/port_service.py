from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from urllib.request import Request, urlopen


# This list is only the selector's country catalogue. Port names and coordinates
# come from the port lookup below and are cached in MongoDB.
COUNTRIES = [
    ("AU", "Australia"), ("BE", "Belgium"), ("BR", "Brazil"),
    ("CA", "Canada"), ("CL", "Chile"), ("CN", "China"),
    ("CO", "Colombia"), ("DJ", "Djibouti"), ("DE", "Germany"),
    ("EG", "Egypt"), ("ET", "Ethiopia"), ("FR", "France"),
    ("GB", "United Kingdom"), ("GH", "Ghana"), ("GR", "Greece"),
    ("IN", "India"), ("ID", "Indonesia"), ("IT", "Italy"),
    ("JP", "Japan"), ("KE", "Kenya"), ("KR", "South Korea"),
    ("MA", "Morocco"), ("MX", "Mexico"), ("MZ", "Mozambique"),
    ("NL", "Netherlands"), ("NG", "Nigeria"), ("NO", "Norway"),
    ("OM", "Oman"), ("PK", "Pakistan"), ("PT", "Portugal"),
    ("SA", "Saudi Arabia"), ("SG", "Singapore"), ("ZA", "South Africa"),
    ("ES", "Spain"), ("LK", "Sri Lanka"), ("TZ", "Tanzania"),
    ("TH", "Thailand"), ("TR", "Türkiye"), ("AE", "United Arab Emirates"),
    ("US", "United States"), ("VN", "Vietnam"),
]

# Used only when the public lookup is temporarily unavailable. These are real
# major ports, not generated coordinates. A lookup result is always preferred.
FALLBACK_PORTS = {
    "CN": [{"id": "CNNSA", "name": "Shanghai", "facility_type": "seaport", "latitude": 31.2304, "longitude": 121.4737}, {"id": "CNNGB", "name": "Ningbo-Zhoushan", "facility_type": "seaport", "latitude": 29.8683, "longitude": 121.5440}],
    "ET": [{"id": "ETDIR", "name": "Modjo Dry Port", "facility_type": "dry_port", "latitude": 8.6040, "longitude": 39.1180}],
    "KE": [{"id": "KEMBA", "name": "Mombasa", "facility_type": "seaport", "latitude": -4.0435, "longitude": 39.6682}],
    "DJ": [{"id": "DJJIB", "name": "Djibouti", "facility_type": "seaport", "latitude": 11.5886, "longitude": 43.1456}],
    "US": [{"id": "USHOU", "name": "Houston", "facility_type": "seaport", "latitude": 29.7604, "longitude": -95.3698}, {"id": "USLAX", "name": "Los Angeles", "facility_type": "seaport", "latitude": 33.7405, "longitude": -118.2775}],
}


def countries(repository=None, timeout: int = 10) -> list[dict[str, str]]:
    cache_id = "countries:all"
    if repository:
        cached = repository.get_trade_cache(cache_id)
        if cached and cached.get("countries") and cached.get("expires_at", datetime.min.replace(tzinfo=timezone.utc)) > datetime.now(timezone.utc):
            return cached["countries"]
        try:
            request = Request("https://restcountries.com/v3.1/all?fields=cca2,name", headers={"User-Agent": "SupplyChainRiskAnalyst/1.0 (setup)"})
            with urlopen(request, timeout=timeout) as response:
                rows = json.loads(response.read().decode("utf-8"))
            result = sorted(({"code": row["cca2"], "name": row["name"]["common"]} for row in rows if row.get("cca2") and row.get("name", {}).get("common")), key=lambda item: item["name"])
            repository.save_trade_cache({"id": cache_id, "source": "REST Countries", "countries": result, "expires_at": datetime.now(timezone.utc) + timedelta(days=30)})
            return result
        except Exception:
            pass
    return [{"code": code, "name": name} for code, name in COUNTRIES]


def _lookup(country_code: str, timeout: int) -> list[dict]:
    query = quote(f"seaport, {country_code}")
    url = f"https://nominatim.openstreetmap.org/search?format=jsonv2&limit=30&countrycodes={country_code.lower()}&q={query}"
    request = Request(url, headers={"User-Agent": "SupplyChainRiskAnalyst/1.0 (route setup)"})
    with urlopen(request, timeout=timeout) as response:
        rows = json.loads(response.read().decode("utf-8"))
    result = []
    for row in rows:
        try:
            latitude = float(row["lat"])
            longitude = float(row["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        name = row.get("display_name", "").split(",")[0].strip()
        if name:
            result.append({"id": row.get("osm_id", name), "name": name, "facility_type": "seaport", "latitude": latitude, "longitude": longitude})
    return result


def _lookup_country_location(country_code: str, timeout: int) -> list[dict]:
    country_name = next(name for code, name in COUNTRIES if code == country_code)
    query = quote(country_name)
    url = f"https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&countrycodes={country_code.lower()}&q={query}"
    request = Request(url, headers={"User-Agent": "SupplyChainRiskAnalyst/1.0 (country routing estimate)"})
    with urlopen(request, timeout=timeout) as response:
        rows = json.loads(response.read().decode("utf-8"))
    if not rows:
        return []
    row = rows[0]
    try:
        latitude = float(row["lat"])
        longitude = float(row["lon"])
    except (KeyError, TypeError, ValueError):
        return []
    return [{
        "id": f"{country_code}COUNTRY",
        "name": f"{country_name} (country location)",
        "facility_type": "country_location",
        "latitude": latitude,
        "longitude": longitude,
        "routing_estimate": True,
    }]


def ports(country_code: str, repository, timeout: int) -> list[dict]:
    code = country_code.upper().strip()
    if not any(item[0] == code for item in COUNTRIES):
        raise ValueError("Select a supported country")
    cache_id = f"ports:{code}"
    cached = repository.get_trade_cache(cache_id)
    expires_at = cached.get("expires_at") if cached else None
    if isinstance(expires_at, datetime) and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if cached and expires_at and expires_at > datetime.now(timezone.utc):
        return [{**item, "facility_type": item.get("facility_type") or ("dry_port" if str(item.get("id")) == "ETDIR" else "seaport")} for item in cached.get("ports", [])]
    try:
        result = _lookup(code, timeout)
    except Exception:
        result = []
    if not result:
        result = FALLBACK_PORTS.get(code, [])
    if not result:
        try:
            result = _lookup_country_location(code, timeout)
        except Exception:
            result = []
    if not result:
        return []
    repository.save_trade_cache({"id": cache_id, "source": "OpenStreetMap Nominatim", "ports": result, "expires_at": datetime.now(timezone.utc) + timedelta(days=30)})
    return result
