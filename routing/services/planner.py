"""Choose where to buy fuel so the total money spent is as low as possible.

The problem
-----------
The vehicle can drive `max_range` miles on a full tank. Stations along the route have
different prices. We can buy any amount at a station. Find the stops and the amounts that
cost the least. The trip starts with a full tank. That first fuel is not counted as money
spent, because it was in the tank before the trip.

The method (greedy, and it is exactly optimal for this problem)
---------------------------------------------------------------
Stand at a station with some fuel left. Look at every station you can reach on a full tank.

1. If there is a CHEAPER station in reach, go to the nearest one. Buy only the fuel needed
   to get there. (Buying more here would just be paying more than needed.)
2. If there is NO cheaper station in reach, this one is the best place around. Fill the
   tank, then drive to the cheapest station in reach.

The destination counts as a station with price 0, so near the end we buy only what we need.
The tests check this method against a slow exact search on many random cases.
"""
from dataclasses import dataclass


class PlanError(RuntimeError):
    """No valid plan exists (for example a gap longer than the vehicle range)."""


@dataclass
class Stop:
    mile: float           # distance from the start along the route
    price: float          # dollars per gallon
    ref: object = None    # the original station record, passed through untouched
    gallons: float = 0.0  # gallons bought here (filled in by the planner)
    cost: float = 0.0     # dollars paid here (filled in by the planner)


def plan_fuel_stops(stations, total_miles, max_range, mpg, initial_fuel_miles=None):
    """Return the list of Stop objects where fuel is bought, in route order.

    stations: list of Stop, any order (mile and price set).
    total_miles: route length.
    max_range: miles on a full tank.
    mpg: miles per gallon.
    initial_fuel_miles: range already in the tank at the start. Default is a full tank.
    """
    fuel = max_range if initial_fuel_miles is None else min(initial_fuel_miles, max_range)
    stations = sorted((s for s in stations if 0 <= s.mile <= total_miles), key=lambda s: s.mile)

    # If the destination is reachable on the first tank, no stop is needed.
    if total_miles <= fuel:
        return []

    destination = Stop(mile=total_miles, price=0.0)
    points = stations + [destination]

    chosen = []               # stations we stopped at (some may end up buying nothing)
    position = 0.0            # miles from the start
    current = None            # the Stop we are standing at (None means the start)
    next_index = 0            # points before this index are behind us

    while True:
        # Stations we can reach from here on the fuel we could have after buying.
        reach = []
        for k in range(next_index, len(points)):
            gap = points[k].mile - position
            if gap > max_range:
                break
            reach.append(k)
        if not reach:
            raise PlanError(
                f"No fuel station within {max_range:.0f} miles after mile {position:.0f}."
            )

        if current is None:
            # At the start we cannot buy. We can only use the fuel already in the tank.
            reach = [k for k in reach if points[k].mile - position <= fuel]
            if not reach:
                raise PlanError("No fuel station within reach of the first tank.")
            if points[reach[-1]] is destination:
                return _only_buyers(chosen)
            target = _cheapest(points, reach)
        else:
            cheaper = [k for k in reach if points[k].price < current.price]
            if cheaper:
                target = cheaper[0]              # nearest cheaper station
                need = points[target].mile - position
                buy_miles = max(0.0, need - fuel)
            else:
                target = _cheapest(points, reach)
                buy_miles = max_range - fuel     # fill the tank
            _buy(current, buy_miles, mpg)
            fuel += buy_miles
            if not any(c is current for c in chosen):
                chosen.append(current)

        fuel -= points[target].mile - position
        position = points[target].mile
        if points[target] is destination:
            return _only_buyers(chosen)
        current = points[target]
        next_index = target + 1


def _only_buyers(chosen):
    """Keep the stops where fuel was really bought."""
    return [s for s in chosen if s.gallons > 1e-9]


def _cheapest(points, indexes):
    """Cheapest price wins. If tied, take the farthest one (more progress)."""
    best = indexes[0]
    for k in indexes:
        if points[k].price < points[best].price or (
            points[k].price == points[best].price and points[k].mile > points[best].mile
        ):
            best = k
    return best


def _buy(stop, miles, mpg):
    gallons = miles / mpg
    stop.gallons += gallons
    stop.cost += gallons * stop.price


def total_cost(stops):
    return sum(s.cost for s in stops)
