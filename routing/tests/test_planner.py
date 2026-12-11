"""The planner is checked against a slow but exact search on many random trips."""
import random

from django.test import SimpleTestCase

from routing.services.planner import PlanError, Stop, plan_fuel_stops, total_cost

MPG = 10.0


def exact_cheapest(stations, total, max_range, initial):
    """Exact answer by dynamic programming. Whole miles only, so it is easy to trust.

    state = (station number, miles of fuel in the tank when we arrive).
    Cost is counted as price * miles of fuel bought (the 1/mpg factor is applied at the end).
    """
    pts = sorted(stations) + [(total, 0)]          # (mile, price); the destination costs 0
    INF = float("inf")
    best = [[INF] * (max_range + 1) for _ in pts]  # best[i][fuel]

    # Start: we are at mile 0 with `initial` fuel and cannot buy. Drive to the first stations.
    for j, (mile, _) in enumerate(pts):
        if mile <= initial:
            best[j][initial - mile] = 0

    for i, (mile_i, price_i) in enumerate(pts):
        for fuel in range(max_range + 1):
            here = best[i][fuel]
            if here == INF:
                continue
            if fuel < max_range:                    # buy one more mile of fuel here
                if here + price_i < best[i][fuel + 1]:
                    best[i][fuel + 1] = here + price_i
            for j in range(i + 1, len(pts)):        # drive to a later station
                gap = pts[j][0] - mile_i
                if gap <= fuel and here < best[j][fuel - gap]:
                    best[j][fuel - gap] = here
    return min(best[-1]) / MPG


class PlannerTests(SimpleTestCase):
    def test_no_stop_when_first_tank_is_enough(self):
        self.assertEqual(plan_fuel_stops([Stop(100, 3.0)], 400, 500, MPG), [])

    def test_buys_only_what_is_needed_before_a_cheaper_station(self):
        # Start tank is full (500). Stop a is at mile 400, so 100 miles are left there.
        # b is cheaper and 300 miles on, so at a we buy just 200 miles (20 gallons).
        # At b we need 200 more miles to reach the end, so we buy 20 gallons there.
        a, b = Stop(400, 4.00), Stop(700, 3.00)
        plan = plan_fuel_stops([a, b], 900, 500, MPG)
        self.assertEqual(plan, [a, b])
        self.assertAlmostEqual(a.gallons, 20.0)
        self.assertAlmostEqual(b.gallons, 20.0)
        self.assertAlmostEqual(total_cost(plan), 20 * 4.00 + 20 * 3.00)

    def test_fills_up_at_the_cheapest_stop_when_nothing_cheaper_is_ahead(self):
        # a (mile 300, $3.00) is cheapest in reach, so fill the tank there (buy 300 miles).
        # b (mile 600, $3.50): 400 miles remain to the end, 200 are in the tank, buy 200 miles.
        a, b = Stop(300, 3.00), Stop(600, 3.50)
        plan = plan_fuel_stops([a, b], 1000, 500, MPG)
        self.assertEqual(plan, [a, b])
        self.assertAlmostEqual(a.gallons, 30.0)
        self.assertAlmostEqual(b.gallons, 20.0)
        self.assertAlmostEqual(total_cost(plan), 30 * 3.00 + 20 * 3.50)

    def test_gap_longer_than_range_fails(self):
        with self.assertRaises(PlanError):
            plan_fuel_stops([Stop(100, 3.0)], 1200, 500, MPG)

    def test_matches_exact_search_on_random_trips(self):
        rng = random.Random(7)
        checked = 0
        for _ in range(400):
            max_range = rng.randint(8, 25)
            total = rng.randint(max_range + 1, max_range * 5)
            count = rng.randint(1, 9)
            stations = [(rng.randint(0, total), rng.randint(250, 450)) for _ in range(count)]
            initial = max_range
            expected = exact_cheapest(stations, total, max_range, initial)
            objs = [Stop(m, p / 100.0) for m, p in stations]
            try:
                plan = plan_fuel_stops(objs, total, max_range, MPG)
            except PlanError:
                self.assertEqual(expected, float("inf") / MPG)
                continue
            checked += 1
            got = total_cost(plan)
            self.assertAlmostEqual(got * 100, expected, places=6,
                                   msg=f"{stations=} {total=} {max_range=}")
        self.assertGreater(checked, 100)
