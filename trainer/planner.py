"""Search production sites and disjoint input/output routes from the observed map."""

from collections import deque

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


def construction_plan(observation):
    grid = observation["grid"]
    source, sink = cells(grid, "S"), cells(grid, "D")
    masks = {
        (x, y): int(value, 32)
        for y, row in enumerate(observation["mask"])
        for x, value in enumerate(row)
        if value != "0"
    }
    if observation["product"] == "copper":
        route = shortest_route(source, sink, masks)
        return None if route is None else [place(*cell) for cell in route]

    best = None
    for (x, y), mask in masks.items():
        if not mask & 16:
            continue
        press = {(x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)}
        for reverse in (False, True):
            first = (press, sink) if reverse else (source, press)
            second = (source, press) if reverse else (press, sink)
            route = shortest_route(*first, masks, blocked=press)
            if route is None:
                continue
            occupied = press | {(bx, by) for bx, by, _ in route}
            other = shortest_route(*second, masks, blocked=occupied)
            if other is None:
                continue
            inputs, outputs = (other, route) if reverse else (route, other)
            if len(inputs) + len(outputs) > observation["copper"] - 75:
                continue
            actions = [place(x, y, 0, "graphite-press")]
            actions.extend(place(*cell) for cell in reversed(outputs))
            actions.extend(place(*cell) for cell in reversed(inputs))
            if best is None or len(actions) < len(best):
                best = actions
    return best


class Planner:
    def __init__(self, observation):
        plan = construction_plan(observation)
        if plan is None:
            raise RuntimeError("No production or transport layout found for this map")
        self.actions = iter(plan)

    def choose(self, observation):
        if observation["busy"]:
            return WAIT
        return next(self.actions, WAIT)
