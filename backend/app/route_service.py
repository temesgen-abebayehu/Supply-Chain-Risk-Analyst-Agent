from __future__ import annotations

from math import asin, cos, radians, sin, sqrt


def port_route(origin: dict, destination: dict, transit_days: float | None = None) -> dict:
    lat1, lon1 = radians(float(origin["latitude"])), radians(float(origin["longitude"]))
    lat2, lon2 = radians(float(destination["latitude"])), radians(float(destination["longitude"]))
    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1
    distance_km = 6371 * 2 * asin(sqrt(sin(delta_lat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(delta_lon / 2) ** 2))
    return {
        "origin": origin["name"],
        "destination": destination["name"],
        "label": f"{origin['name']} → {destination['name']}",
        "port_separation_km": round(distance_km),
        "transit_days": transit_days,
        "transit_source": "supplier quote" if transit_days else None,
        "route_source": "port coordinates",
        "route_status": "estimate",
    }
