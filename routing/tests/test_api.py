"""API tests. The routing API is replaced by a fake, so these tests need no internet."""
import csv
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
from django.conf import settings
from django.core.cache import cache
from django.test import Client, TestCase, override_settings

from routing.services import geo, stations
from routing.services.osrm import RoutingError
from routing.services.stations import build_stations_file, load_stations


def straight_route(start, finish, points=3000, miles=2800.0):
    """A fake route: a straight line with many points, like a real road geometry."""
    lons = np.linspace(start["lon"], finish["lon"], points)
    lats = np.linspace(start["lat"], finish["lat"], points)
    return {"coords": np.column_stack((lons, lats)).tolist(), "miles": miles, "hours": miles / 60}


class GeoTests(TestCase):
    def test_city_state(self):
        place = geo.resolve_place("Austin, TX")
        self.assertAlmostEqual(place["lat"], 30.3, delta=0.4)
        self.assertAlmostEqual(place["lon"], -97.7, delta=0.4)

    def test_full_address_uses_zip(self):
        place = geo.resolve_place("1600 Pennsylvania Ave NW, Washington, DC 20500")
        self.assertEqual(place["label"], "Washington, DC 20500")

    def test_lat_lon_and_state_name(self):
        self.assertEqual(geo.resolve_place("40.7128,-74.0060")["lat"], 40.7128)
        self.assertEqual(geo.resolve_place("Denver, Colorado")["label"], "Denver, CO")

    def test_outside_usa_and_unknown_are_rejected(self):
        with self.assertRaises(geo.PlaceError):
            geo.resolve_place("48.85,2.35")           # Paris
        with self.assertRaises(geo.PlaceError):
            geo.resolve_place("Nowhereville, ZZ")

    def test_city_name_forms_match(self):
        self.assertEqual(geo.normalize_city("St. Louis"), geo.normalize_city("SAINT LOUIS"))


class ApiTests(TestCase):
    def setUp(self):
        cache.clear()
        load_stations.cache_clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        # A raw price file shaped like the assignment file, for the build step.
        raw = Path(self.tmp.name) / "raw.csv"
        with open(raw, "w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["OPIS Truckstop ID", "Truckstop Name", "Address", "City", "State",
                             "Rack ID", "Retail Price"])
            writer.writerow([1, "Cheap Stop", "I-80, Exit 1", "Omaha", "NE", 5, 3.10])
            writer.writerow([1, "Cheap Stop", "I-80, Exit 1", "Omaha", "NE", 6, 3.30])   # same stop, dearer
            writer.writerow([2, "Pricey Stop", "I-70, Exit 9", "Denver", "CO", 5, 4.20])
            writer.writerow([3, "Lost Stop", "?", "Nowhereville", "ZZ", 5, 3.00])        # unknown city
            writer.writerow([4, "No Price", "?", "Reno", "NV", 5, ""])                   # no price
        self.stations_file = Path(self.tmp.name) / "stations.csv"
        self.report = build_stations_file(raw, self.stations_file)

    def test_build_keeps_cheapest_price_and_reports_skips(self):
        self.assertEqual(self.report["rows"], 5)
        self.assertEqual(self.report["kept"], 2)
        self.assertEqual(self.report["no_location"], 1)
        self.assertEqual(self.report["no_price"], 1)
        with open(self.stations_file) as handle:
            rows = {r["name"]: r for r in csv.DictReader(handle)}
        self.assertEqual(float(rows["Cheap Stop"]["price"]), 3.10)

    def _write_line_of_stations(self):
        """Stations every 100 miles along the fake route, price cheaper in the middle."""
        start, finish = geo.resolve_place("New York, NY"), geo.resolve_place("Los Angeles, CA")
        route = straight_route(start, finish)
        rows = []
        for n in range(1, 28):
            lon, lat = route["coords"][int(n / 28 * 2999)]
            price = 4.00 - 0.50 * (1 - abs(n - 14) / 14)    # cheapest near the middle
            rows.append({"id": n, "name": f"Stop {n}", "address": "x", "city": "c", "state": "ST",
                         "price": round(price, 3), "lat": lat, "lon": lon})
        with open(self.stations_file, "w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=stations.STATION_FIELDS)
            writer.writeheader()
            writer.writerows(rows)

    def _call(self, method="get", **data):
        settings_patch = override_settings(
            FUEL_ROUTE={**settings.FUEL_ROUTE, "STATIONS_FILE": self.stations_file})
        with settings_patch, patch("routing.views.get_route",
                                   side_effect=lambda s, f: (straight_route(s, f), 1)):
            client = Client()
            if method == "post":
                return client.post("/api/route/", data, content_type="application/json")
            return client.get("/api/route/", data)

    def test_cross_country_trip_returns_stops_and_cost(self):
        self._write_line_of_stations()
        response = self._call("post", start="New York, NY", finish="Los Angeles, CA")
        self.assertEqual(response.status_code, 200)
        body = response.json()

        self.assertEqual(body["distance_miles"], 2800.0)
        self.assertGreaterEqual(len(body["fuel_stops"]), 5)       # 2800 miles needs several stops
        miles = [s["mile_marker"] for s in body["fuel_stops"]]
        self.assertEqual(miles, sorted(miles))
        # Range check: no gap between stops (or start, or end) is longer than 500 miles.
        marks = [0] + miles + [body["distance_miles"]]
        self.assertTrue(all(b - a <= 500.01 for a, b in zip(marks, marks[1:])))
        # Money check: cost equals gallons times price, summed over stops.
        spent = sum(s["gallons_bought"] * s["price_per_gallon"] for s in body["fuel_stops"])
        self.assertAlmostEqual(spent, body["total_fuel_cost"], delta=1.0)
        # Fuel check: the fuel bought plus the first full tank covers the whole drive at 10 mpg.
        self.assertGreaterEqual(body["total_gallons_bought"] + 50, body["gallons_used_on_trip"] - 0.1)
        self.assertEqual(body["gallons_used_on_trip"], 280.0)
        self.assertEqual(body["routing_api_calls"], 1)
        self.assertTrue(body["map_url"].startswith("/api/route/map/"))
        self.assertEqual(body["route_geojson"]["type"], "LineString")

    def test_get_works_and_short_trip_needs_no_stop(self):
        self._write_line_of_stations()
        with patch("routing.views.get_route", side_effect=lambda s, f: (straight_route(s, f, miles=300.0), 1)):
            with override_settings(FUEL_ROUTE={**settings.FUEL_ROUTE, "STATIONS_FILE": self.stations_file}):
                response = Client().get("/api/route/", {"start": "Omaha, NE", "finish": "Lincoln, NE"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["fuel_stops"], [])
        self.assertEqual(response.json()["total_fuel_cost"], 0)

    def test_bad_input(self):
        self._write_line_of_stations()
        self.assertEqual(self._call(start="Austin, TX").status_code, 400)
        self.assertEqual(self._call(start="Austin, TX", finish="Paris, France").status_code, 400)

    def test_non_text_input_is_a_400_not_a_crash(self):
        self._write_line_of_stations()
        for body in (
            {"start": 123, "finish": "Dallas, TX"},
            {"start": ["a", "b"], "finish": "Dallas, TX"},
            {"start": None, "finish": "Dallas, TX"},
        ):
            with patch("routing.views.get_route",
                       side_effect=lambda s, f: (straight_route(s, f), 1)):
                with override_settings(FUEL_ROUTE={**settings.FUEL_ROUTE,
                                                   "STATIONS_FILE": self.stations_file}):
                    response = Client().post("/api/route/", body, content_type="application/json")
            self.assertEqual(response.status_code, 400, msg=f"{body=}")

        # A JSON body that is not an object (for example a list) is also a clean 400.
        response = Client().post("/api/route/", "[1, 2, 3]", content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_routing_failure_is_a_502(self):
        self._write_line_of_stations()
        with patch("routing.views.get_route", side_effect=RoutingError("down")):
            with override_settings(FUEL_ROUTE={**settings.FUEL_ROUTE, "STATIONS_FILE": self.stations_file}):
                response = Client().get("/api/route/", {"start": "Austin, TX", "finish": "Dallas, TX"})
        self.assertEqual(response.status_code, 502)

    def test_map_page_renders(self):
        response = Client().get("/api/route/map/", {"start": "Austin, TX", "finish": "Dallas, TX"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "leaflet")
