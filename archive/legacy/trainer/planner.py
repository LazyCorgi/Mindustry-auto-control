"""Search production sites and disjoint input/output routes from the observed map."""

from collections import deque
from itertools import permutations

from .env import WAIT, place

DIRECTIONS = ((1, 0), (0, 1), (-1, 0), (0, -1))


def adjacent(cell):
    x, y = cell
    for dx, dy in DIRECTIONS:
        yield x + dx, y + dy


def cells(grid, symbol):
    return {(x, y) for y, row in enumerate(grid) for x, value in enumerate(row) if value == symbol}


def shortest_route(origins, destinations, masks, blocked=()):
    """Find belt placements whose outputs lead from an item producer to a consumer."""
    queue = deque()
    previous = {}
    for origin in sorted(origins):
        for cell in adjacent(origin):
            if cell in destinations:
                return []
            if cell in masks and cell not in blocked and cell not in previous:
                previous[cell] = None
                queue.append(cell)

    while queue:
        cell = queue.popleft()
        for direction, neighbor in enumerate(adjacent(cell)):
            if not masks[cell] & (1 << direction):
                continue
            if neighbor in destinations:
                route = [(*cell, direction)]
                while previous[cell] is not None:
                    cell, rotation = previous[cell]
                    route.append((*cell, rotation))
                return route[::-1]
            if neighbor in masks and neighbor not in blocked and neighbor not in previous:
                previous[neighbor] = (cell, direction)
                queue.append(neighbor)
    return None


def construction_candidates(observation):
    """Enumerate feasible placement sequences from the current work area."""
    grid = observation["grid"]
    sources = [{(source["x"], source["y"])} for source in observation["sources"]]
    sink = cells(grid, "D")
    masks = {
        (x, y): int(value, 32)
        for y, row in enumerate(observation["mask"])
        for x, value in enumerate(row)
        if value != "0"
    }
    defense_y = observation.get("defense", {}).get("source", {}).get("y")
    belts = {cell: bits for cell, bits in masks.items() if bits & 15 and cell[1] != defense_y}
    if "factory" not in observation:
        route = shortest_route(sources[0], sink, belts)
        if route is not None:
            yield [place(*cell) for cell in route]
        return

    factory = observation["factory"]
    inlets = {(x + 1, y) for source in sources for x, y in source}
    budget = observation["copper"] - factory["cost"].get("copper", 0)
    for (x, y), mask in masks.items():
        if not mask & 16:
            continue
        footprint = {(x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)}
        connections = [(source, footprint) for source in sources] + [(footprint, sink)]
        best = None
        for order in permutations(range(len(connections))):
            occupied = footprint.copy()
            routes = [None] * len(connections)
            for index in order:
                origins, destinations = connections[index]
                unavailable = inlets - {(ox + 1, oy) for ox, oy in sources[index]} if index < len(sources) else inlets
                route = shortest_route(origins, destinations, belts, blocked=occupied | unavailable)
                if route is None:
                    break
                routes[index] = route
                occupied.update((bx, by) for bx, by, _ in route)
            else:
                count = sum(map(len, routes))
                if count <= budget and (best is None or count < best[0]):
                    best = count, routes
        if best is None:
            continue
        actions = [place(x, y, 0, factory["block"])]
        for route in reversed(best[1]):
            actions.extend(place(*cell) for cell in reversed(route))
        yield actions


def construction_plan(observation):
    return min(construction_candidates(observation), key=len, default=None)


def action_mask(action):
    return 1 << (action["rotation"] if action["block"] == "conveyor" else 4)


class Planner:
    def __init__(self, observation, plan=None, repair=True):
        if plan is None:
            plan = construction_plan(observation)
        if plan is None:
            raise RuntimeError("No production or transport layout found for this map")
        self.plan = plan
        self.next_index = 0
        self.repair = repair

    def choose(self, observation):
        if observation["busy"]:
            return WAIT
        if self.next_index < len(self.plan):
            action = self.plan[self.next_index]
            if self.is_available(observation, action):
                self.next_index += 1
                return action
            return WAIT
        if self.repair:
            for action in self.plan:
                if self.is_available(observation, action):
                    return action
        return WAIT

    @staticmethod
    def is_available(observation, action):
        x, y = action["x"], action["y"]
        if action["block"] == "duo":
            return {"x": x, "y": y} in observation["defense"]["place_turret"]
        return int(observation["mask"][y][x], 32) & action_mask(action)
