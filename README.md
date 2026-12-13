# Fuel Route API

A Django API. You give it a start and a finish in the USA. It returns:

- the driving route (as GeoJSON) and a map page,
- the best places to buy fuel on the way (lowest total cost),
- the total money spent on fuel.

Vehicle: 500 miles of range on a full tank, 10 miles per gallon.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Put the fuel price file from the assignment in data/, then build the station list once:
python manage.py build_stations data/fuel-prices.csv

# 2. Start the server
python manage.py runserver
```

## Use it

```bash
curl -X POST http://127.0.0.1:8000/api/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": "New York, NY", "finish": "Los Angeles, CA"}'
```

`GET /api/route/?start=New York, NY&finish=Los Angeles, CA` works too.

A place can be `City, ST`, any text with a 5 digit ZIP code, or `lat,lon`.

Open the map in a browser: `http://127.0.0.1:8000/api/route/map/?start=New York, NY&finish=Los Angeles, CA`
(the JSON answer also has a `map_url` field).

### Answer fields

| Field | Meaning |
|---|---|
| `distance_miles`, `drive_time_hours` | From the routing API |
| `fuel_stops` | Each stop: name, address, city, state, lat/lon, `mile_marker`, `miles_from_route`, `price_per_gallon`, `gallons_bought`, `cost` |
| `total_fuel_cost` | Money spent at the stops (dollars) |
| `gallons_used_on_trip` | Distance / 10 |
| `route_geojson` | The route line, ready for any map |
| `routing_api_calls` | 1 when the map API was called, 0 when the route came from cache |
| `response_ms` | Time spent in our code |

Errors come back as JSON: `400` bad place, `422` no valid plan (gap bigger than 500 miles),
`502` routing API failed, `503` station file missing.

## How it works (the short version)

1. **Places** (`services/geo.py`). Start and finish are turned into points with a local
   ZIP and city table (the `zipcodes` package). No geocoding API call.
2. **Route** (`services/osrm.py`). One call to the free OSRM API returns the full road
   geometry. The result is cached, so the same route never costs a second call.
3. **Stations near the route** (`services/stations.py`). The fuel file has no coordinates,
   so `build_stations` gives each station the center of its city (from the ZIP table), once.
   At request time a KD-tree over the route points finds every station within 10 miles of the
   route in one step, and gives it a mile marker along the route.
4. **Cheapest plan** (`services/planner.py`). A greedy method, which is exactly optimal for
   this problem: at a station, if a cheaper station is in reach, buy only enough fuel to
   reach it. If not, fill the tank and go to the cheapest station in reach. The destination
   counts as a station with price 0, so near the end we buy only what we need.
   A test checks it against a slow exact search on 400 random trips.

Speed: after the one routing call, the work in our code takes about 10 ms for a cross
country route (30,000 route points, 8,000 stations).

## Assumptions (please read)

- The tank is **full at the start**, and that first fuel is **not** counted as money spent.
  So a trip shorter than 500 miles has no stops and costs 0.
- Stations are placed at the **center of their city**, because the price file has no
  coordinates. Position error is a few miles. `build_stations` also accepts a file that
  already has `lat` and `lon` columns, and then uses them.
- Only stations within 10 miles of the route are used (`MAX_OFF_ROUTE_MILES` in settings).
  Widen or narrow this in `FUEL_ROUTE` to trade realism against the cheapest price found.
  The detour is not added to the cost.
- Contiguous USA only.

## Tests

```bash
python manage.py test
```

The routing API is replaced by a fake in the tests, so they need no internet.
