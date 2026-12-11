import json
import time
from urllib.parse import urlencode

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from .services.geo import PlaceError, resolve_place
from .services.osrm import RoutingError, get_route
from .services.planner import PlanError, Stop, plan_fuel_stops, total_cost
from .services.stations import stations_near_route

MAX_GEOMETRY_POINTS = 2000   # the map line is thinned so the response stays small


def _thin(coords, limit=MAX_GEOMETRY_POINTS):
    """Keep about `limit` points of the line, always keeping the first and last."""
    if len(coords) <= limit:
        return coords
    step = len(coords) / limit
    picked = [coords[int(i * step)] for i in range(limit)]
    picked.append(coords[-1])
    return picked


def build_plan(start_text, finish_text):
    """Do the whole job and return the JSON-ready answer."""
    began = time.perf_counter()
    cfg = settings.FUEL_ROUTE

    start = resolve_place(start_text)
    finish = resolve_place(finish_text)

    route, api_calls = get_route(start, finish)
    near = stations_near_route(route["coords"], route["miles"], cfg["MAX_OFF_ROUTE_MILES"])

    candidates = [Stop(mile=mile, price=rec["price"], ref=(rec, off)) for rec, mile, off in near]
    chosen = plan_fuel_stops(
        candidates,
        total_miles=route["miles"],
        max_range=cfg["MAX_RANGE_MILES"],
        mpg=cfg["MILES_PER_GALLON"],
    )

    fuel_stops = []
    for number, stop in enumerate(chosen, start=1):
        rec, off_route = stop.ref
        fuel_stops.append({
            "stop": number,
            "name": rec["name"],
            "address": rec["address"],
            "city": rec["city"],
            "state": rec["state"],
            "lat": rec["lat"],
            "lon": rec["lon"],
            "mile_marker": round(stop.mile, 1),
            "miles_from_route": round(off_route, 2),
            "price_per_gallon": round(stop.price, 3),
            "gallons_bought": round(stop.gallons, 2),
            "cost": round(stop.cost, 2),
        })

    geometry = {"type": "LineString", "coordinates": _thin(route["coords"])}
    query = urlencode({"start": start_text, "finish": finish_text})
    gallons_needed = route["miles"] / cfg["MILES_PER_GALLON"]

    return {
        "start": start,
        "finish": finish,
        "distance_miles": round(route["miles"], 1),
        "drive_time_hours": round(route["hours"], 2),
        "fuel_stops": fuel_stops,
        "total_fuel_cost": round(total_cost(chosen), 2),
        "total_gallons_bought": round(sum(s.gallons for s in chosen), 2),
        "gallons_used_on_trip": round(gallons_needed, 2),
        "route_geojson": geometry,
        "map_url": reverse("route-map") + "?" + query,
        "routing_api_calls": api_calls,
        "response_ms": round((time.perf_counter() - began) * 1000, 1),
        "assumptions": {
            "max_range_miles": cfg["MAX_RANGE_MILES"],
            "miles_per_gallon": cfg["MILES_PER_GALLON"],
            "start_tank": "full (this first fuel is not counted as money spent)",
            "stations_used_within_miles_of_route": cfg["MAX_OFF_ROUTE_MILES"],
            "station_location": "city and state center, because the price file has no coordinates",
        },
    }


def _read_inputs(request):
    if request.method == "POST" and request.content_type == "application/json":
        try:
            body = json.loads(request.body or b"{}")
        except ValueError:
            return None, None, "Body must be valid JSON."
        if not isinstance(body, dict):
            return None, None, "Body must be a JSON object with 'start' and 'finish'."
        return _as_text(body.get("start")), _as_text(body.get("finish")), None
    data = request.POST if request.method == "POST" else request.GET
    return _as_text(data.get("start")), _as_text(data.get("finish")), None


def _as_text(value):
    """Return the value only when it is text. A number, list or object counts as missing,
    so a bad body gives a clean 400 instead of an error deep in the place lookup."""
    return value if isinstance(value, str) else None


@require_http_methods(["GET", "POST"])
def route_plan(request):
    start, finish, error = _read_inputs(request)
    if error:
        return JsonResponse({"error": error}, status=400)
    if not start or not finish:
        return JsonResponse({"error": "Send both 'start' and 'finish'."}, status=400)

    try:
        return JsonResponse(build_plan(start, finish))
    except PlaceError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except PlanError as exc:
        return JsonResponse({"error": str(exc)}, status=422)
    except RoutingError as exc:
        return JsonResponse({"error": str(exc)}, status=502)
    except FileNotFoundError:
        return JsonResponse(
            {"error": "Stations file missing. Run: python manage.py build_stations <csv>"},
            status=503,
        )


@require_http_methods(["GET"])
def route_map(request):
    """A web page that draws the route and the fuel stops on a map."""
    api_url = reverse("route-plan") + "?" + urlencode(
        {"start": request.GET.get("start", ""), "finish": request.GET.get("finish", "")}
    )
    return render(request, "routing/map.html", {"api_url": api_url})
