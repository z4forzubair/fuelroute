"""Client for the free OSRM routing API (no key needed).

One call returns the whole route line. The result is cached, so asking for the same
route again (or opening its map page) does not call the API again.
"""
import hashlib

import requests
from django.conf import settings
from django.core.cache import cache

METERS_PER_MILE = 1609.344


class RoutingError(RuntimeError):
    """The routing API failed or found no road route."""


def _cache_key(start, finish):
    raw = f"{start['lat']:.5f},{start['lon']:.5f}|{finish['lat']:.5f},{finish['lon']:.5f}"
    return "route:" + hashlib.md5(raw.encode()).hexdigest()


def get_route(start, finish):
    """Return ({"coords": [[lon, lat], ...], "miles": float, "hours": float}, api_calls).

    api_calls is 1 when the routing API was called and 0 when the answer came from cache.
    """
    key = _cache_key(start, finish)
    cached = cache.get(key)
    if cached is not None:
        return cached, 0

    cfg = settings.FUEL_ROUTE
    url = (
        f"{cfg['OSRM_URL']}/route/v1/driving/"
        f"{start['lon']},{start['lat']};{finish['lon']},{finish['lat']}"
    )
    params = {"overview": "full", "geometries": "geojson", "steps": "false"}
    try:
        response = requests.get(url, params=params, timeout=cfg["OSRM_TIMEOUT_SECONDS"])
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise RoutingError(f"Routing API request failed: {exc}") from exc

    if data.get("code") != "Ok" or not data.get("routes"):
        raise RoutingError(f"No route found ({data.get('code', 'unknown')}).")

    best = data["routes"][0]
    route = {
        "coords": best["geometry"]["coordinates"],
        "miles": best["distance"] / METERS_PER_MILE,
        "hours": best["duration"] / 3600.0,
    }
    cache.set(key, route, cfg["ROUTE_CACHE_SECONDS"])
    return route, 1
