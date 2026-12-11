"""Fuel stations: build the geocoded file once, load it once, find stations near a route."""
import csv
from functools import lru_cache

import numpy as np
from django.conf import settings
from scipy.spatial import cKDTree

from .geo import city_point

EARTH_RADIUS_MILES = 3958.8
STATION_FIELDS = ["id", "name", "address", "city", "state", "price", "lat", "lon"]


# ---------------------------------------------------------------------------
# Build step (run once with: python manage.py build_stations <fuel prices csv>)
# ---------------------------------------------------------------------------
def _pick(row, *names):
    """Read a column by any of several header names, ignoring case and spaces."""
    lowered = {k.strip().lower(): v for k, v in row.items() if k}
    for name in names:
        if name in lowered and str(lowered[name]).strip() != "":
            return str(lowered[name]).strip()
    return ""


def build_stations_file(source_path, output_path):
    """Read the raw fuel price CSV, add lat/lon, keep the cheapest price per station.

    Returns a small report dict with counts.
    """
    best = {}   # station key -> record with the lowest price
    report = {"rows": 0, "no_price": 0, "no_location": 0, "kept": 0}

    with open(source_path, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            report["rows"] += 1
            price_text = _pick(row, "retail price", "price", "retail_price").replace("$", "")
            try:
                price = float(price_text)
            except ValueError:
                report["no_price"] += 1
                continue

            city = _pick(row, "city")
            state = _pick(row, "state").upper()
            lat_text, lon_text = _pick(row, "lat", "latitude"), _pick(row, "lon", "lng", "longitude")
            if lat_text and lon_text:
                lat, lon = float(lat_text), float(lon_text)
            else:
                point = city_point(city, state) if city and state else None
                if not point:
                    report["no_location"] += 1
                    continue
                lat, lon = point

            record = {
                "id": _pick(row, "opis truckstop id", "id", "truckstop id"),
                "name": _pick(row, "truckstop name", "name"),
                "address": _pick(row, "address"),
                "city": city,
                "state": state,
                "price": price,
                "lat": round(lat, 5),
                "lon": round(lon, 5),
            }
            key = (record["id"] or record["name"], record["address"], city, state)
            if key not in best or price < best[key]["price"]:
                best[key] = record

    with open(output_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=STATION_FIELDS)
        writer.writeheader()
        writer.writerows(best.values())
    report["kept"] = len(best)
    return report


# ---------------------------------------------------------------------------
# Runtime: load the file once into numpy arrays
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def load_stations():
    """Return (records, xyz) where xyz is each station as a 3D point on the earth (miles)."""
    path = settings.FUEL_ROUTE["STATIONS_FILE"]
    with open(path, newline="", encoding="utf-8") as handle:
        records = [
            {**row, "price": float(row["price"]), "lat": float(row["lat"]), "lon": float(row["lon"])}
            for row in csv.DictReader(handle)
        ]
    if not records:
        raise RuntimeError("stations file is empty. Run: python manage.py build_stations <csv>")
    lat = np.array([r["lat"] for r in records])
    lon = np.array([r["lon"] for r in records])
    return records, _to_xyz(lat, lon)


def _to_xyz(lat_deg, lon_deg):
    """Lat/lon to 3D points. Straight distance between points is a good match to the
    ground distance for the short gaps we measure (a few miles)."""
    lat, lon = np.radians(lat_deg), np.radians(lon_deg)
    return EARTH_RADIUS_MILES * np.column_stack(
        (np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat))
    )


# ---------------------------------------------------------------------------
# Find stations close to a route
# ---------------------------------------------------------------------------
def route_mile_markers(coords, total_miles):
    """Distance along the route (miles) at every route point.

    coords is a list of [lon, lat]. The numbers are scaled so the last one equals the
    distance the routing API reported.
    """
    lonlat = np.asarray(coords, dtype=float)
    lat, lon = np.radians(lonlat[:, 1]), np.radians(lonlat[:, 0])
    dlat, dlon = np.diff(lat), np.diff(lon)
    a = np.sin(dlat / 2) ** 2 + np.cos(lat[:-1]) * np.cos(lat[1:]) * np.sin(dlon / 2) ** 2
    steps = 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a))
    miles = np.concatenate(([0.0], np.cumsum(steps)))
    if miles[-1] > 0:
        miles *= total_miles / miles[-1]
    return miles


def stations_near_route(coords, total_miles, max_off_route_miles):
    """Stations within max_off_route_miles of the route.

    Returns a list of (station_record, mile_marker, off_route_miles).
    A KD-tree on the route points makes this fast: one lookup per station.
    """
    records, station_xyz = load_stations()
    lonlat = np.asarray(coords, dtype=float)
    route_xyz = _to_xyz(lonlat[:, 1], lonlat[:, 0])
    markers = route_mile_markers(coords, total_miles)

    tree = cKDTree(route_xyz)
    distances, indexes = tree.query(station_xyz, distance_upper_bound=max_off_route_miles)

    near = []
    for i in np.flatnonzero(np.isfinite(distances)):
        near.append((records[i], float(markers[indexes[i]]), float(distances[i])))
    return near
