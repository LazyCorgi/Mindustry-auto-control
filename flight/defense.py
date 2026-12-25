"""Place independent guns on the approach to the enemy base and service them."""

from math import dist
from .base import footprint, exit_tile
from .raid import xy, cores


def emplacements(frame, builds, count):
    o = frame["observation"]
    origin = xy(o["core"])
    terrain = frame["map"]["terrain"]
    occupied = set()
    for b in o["structures"]:
        if dist(xy(b), origin) < 22:
            occupied.update(footprint(b, b["size"]))
    for a in builds:
        size = frame["catalog"]["blocks"][a["block"]]["size"]
        occupied.update(footprint(a, size))
        if a["block"] == "multiplicative-reconstructor":
            occupied.add(exit_tile(a, size))
    result = []
    for i in range(count):
        targets = sorted(cores(o), key=lambda p: dist(p, origin))
        target = targets[i % len(targets)]
        ideal = [a + 11 * (b - a) / dist(origin, target) for a, b in zip(origin, target)]
        options = []
        for dx in range(-14, 15):
            for dy in range(-14, 15):
                p = origin[0] + dx, origin[1] + dy
                if not 8 <= dist(origin, p) <= 15:
                    continue
                area = footprint(dict(x=p[0], y=p[1]), 3)
                if not area & occupied and all(
                    0 <= y < len(terrain) and 0 <= x < len(terrain[y]) and terrain[y][x] == "."
                    for x, y in area
                ):
                    options.append((dist(p, ideal), p, area))
        if not options:
            break
        _, (x, y), area = min(options)
        occupied.update(area)
        result.append(dict(kind="BUILD", x=x, y=y, block="cyclone"))
    return result


def service(o, guns):
    if o["queue"]:
        return []
    ammo = {
        xy(b): b["ammo"] for b in o["structures"] if b["team"] == o["team"] and b["block"] == "cyclone"
    }
    return [
        dict(kind="LOAD", x=g["x"], y=g["y"], item="surge-alloy")
        for g in guns
        if ammo.get(xy(g), 100) < 9
    ]
