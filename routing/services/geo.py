"""Offline place lookup for the USA.

We do not call a geocoding API. That keeps the number of calls to the free map API
at one (the route itself). A place can be given as:

  * "lat,lon"                      for example "40.7128,-74.0060"
  * "City, ST"                     for example "Austin, TX"
  * anything with a 5 digit ZIP    for example "1600 Pennsylvania Ave, Washington, DC 20500"

Cities and ZIP codes come from the `zipcodes` package, which ships its data inside the
package, so no network is needed.
"""
import re
from functools import lru_cache

import zipcodes

# Contiguous USA box. Roads between Alaska or Hawaii and the rest do not exist.
USA_LAT_RANGE = (24.0, 50.0)
USA_LON_RANGE = (-125.5, -66.5)

STATE_NAMES = {
    "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR", "CALIFORNIA": "CA",
    "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE", "DISTRICT OF COLUMBIA": "DC",
    "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI", "IDAHO": "ID", "ILLINOIS": "IL",
    "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS", "KENTUCKY": "KY", "LOUISIANA": "LA",
    "MAINE": "ME", "MARYLAND": "MD", "MASSACHUSETTS": "MA", "MICHIGAN": "MI", "MINNESOTA": "MN",
    "MISSISSIPPI": "MS", "MISSOURI": "MO", "MONTANA": "MT", "NEBRASKA": "NE", "NEVADA": "NV",
    "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ", "NEW MEXICO": "NM", "NEW YORK": "NY",
    "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND", "OHIO": "OH", "OKLAHOMA": "OK", "OREGON": "OR",
    "PENNSYLVANIA": "PA", "RHODE ISLAND": "RI", "SOUTH CAROLINA": "SC", "SOUTH DAKOTA": "SD",
    "TENNESSEE": "TN", "TEXAS": "TX", "UTAH": "UT", "VERMONT": "VT", "VIRGINIA": "VA",
    "WASHINGTON": "WA", "WEST VIRGINIA": "WV", "WISCONSIN": "WI", "WYOMING": "WY",
}
STATE_CODES = set(STATE_NAMES.values())

_LATLON = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
_ZIP = re.compile(r"\b(\d{5})(?:-\d{4})?\b")


class PlaceError(ValueError):
    """The place text could not be turned into a point in the USA."""


def normalize_city(name):
    """Make city names comparable: 'St. Louis' and 'SAINT LOUIS' become the same."""
    text = re.sub(r"[^A-Za-z ]", " ", name or "").upper()
    words = []
    for word in text.split():
        words.append({"ST": "SAINT", "MT": "MOUNT", "FT": "FORT"}.get(word, word))
    return " ".join(words)


@lru_cache(maxsize=1)
def _city_index():
    """{(STATE, CITY): (lat, lon)} where the point is the mean of the city's ZIP codes."""
    sums = {}
    for z in zipcodes.list_all():
        if not z.get("lat") or not z.get("long"):
            continue
        lat, lon = float(z["lat"]), float(z["long"])
        names = [z["city"]] + list(z.get("acceptable_cities") or [])
        for name in names:
            key = (z["state"], normalize_city(name))
            total = sums.setdefault(key, [0.0, 0.0, 0])
            total[0] += lat
            total[1] += lon
            total[2] += 1
    return {key: (s[0] / s[2], s[1] / s[2]) for key, s in sums.items()}


def city_point(city, state):
    """Return (lat, lon) for a city and a 2 letter state code, or None."""
    return _city_index().get((state.strip().upper(), normalize_city(city)))


def _in_usa(lat, lon):
    return USA_LAT_RANGE[0] <= lat <= USA_LAT_RANGE[1] and USA_LON_RANGE[0] <= lon <= USA_LON_RANGE[1]


def resolve_place(text):
    """Turn user text into {"label", "lat", "lon"}. Raises PlaceError if it cannot."""
    text = (text or "").strip()
    if not text:
        raise PlaceError("Location is empty.")

    match = _LATLON.match(text)
    if match:
        lat, lon = float(match.group(1)), float(match.group(2))
        if not _in_usa(lat, lon):
            raise PlaceError(f"'{text}' is outside the contiguous USA.")
        return {"label": f"{lat:.4f},{lon:.4f}", "lat": lat, "lon": lon}

    zip_match = _ZIP.search(text)
    if zip_match:
        found = zipcodes.matching(zip_match.group(1))
        if found and found[0].get("lat"):
            lat, lon = float(found[0]["lat"]), float(found[0]["long"])
            if _in_usa(lat, lon):
                return {"label": f"{found[0]['city']}, {found[0]['state']} {found[0]['zip_code']}",
                        "lat": lat, "lon": lon}

    # "City, ST" or "City, State Name" or "City ST"
    parts = [p.strip() for p in text.split(",") if p.strip()]
    candidates = []
    if len(parts) >= 2:
        candidates.append((parts[-2], parts[-1]))
    words = text.replace(",", " ").split()
    if len(words) >= 2:
        candidates.append((" ".join(words[:-1]), words[-1]))
    for city, state in candidates:
        state = re.sub(r"\d{5}(-\d{4})?", "", state).strip().upper()
        state = STATE_NAMES.get(state, state)
        if state in STATE_CODES:
            point = city_point(city, state)
            if point and _in_usa(*point):
                return {"label": f"{city.strip().title()}, {state}", "lat": point[0], "lon": point[1]}

    raise PlaceError(
        f"Could not find '{text}'. Use 'City, ST', a 5 digit ZIP code, or 'lat,lon'."
    )
