"""A stand-alone T3 workshop for coastal cores without a buildable perimeter."""

from math import dist
from .base import footprint, exit_tile
from .raid import xy

# One line with local power. All inputs are delivered by the core aircraft.
LAYOUT = [
    (-4, 0, "air-factory"),
    (-1, 0, "additive-reconstructor"),
    (3, 0, "multiplicative-reconstructor"),
    (-4, -3, "overdrive-dome"),
    (-1, -4, "power-node-large"),
    *((x, 3, "rtg-generator") for x in range(-5, 6, 2)),
    *((x, -4, "rtg-generator") for x in (1, 3, 5)),
    (-1, -2, "micro-processor"),
]


def workshop(frame):
    o = frame["observation"]
    origin = xy(o["core"])
    terrain = frame["map"]["terrain"]
    size = {k: v["size"] for k, v in frame["catalog"]["blocks"].items()}
    blocked = set()
    for b in o["structures"]:
        if dist(xy(b), origin) < 34:
            blocked.update(footprint(b, b["size"]))
    candidates = []
    for turn in range(4):
        occupied = set()
        actions = []
        for dx, dy, name in LAYOUT:
            n = size[name]
            for _ in range(turn):
                dx, dy = -dy - int(n % 2 == 0), dx
            action = dict(kind="BUILD", block=name, x=dx, y=dy, rotation=turn)
            cells = footprint(action, n)
            if occupied & cells:
                raise ValueError("overlapping workshop")
            occupied.update(cells)
            actions.append(action)
        port = exit_tile(actions[2], size["multiplicative-reconstructor"])
        if port in occupied:
            raise ValueError("blocked workshop exit")
        occupied.add(port)
        for dx in range(-17, 18):
            for dy in range(-17, 18):
                x, y = origin[0] + dx, origin[1] + dy
                if dx * dx + dy * dy > 17**2:
                    continue
                if all(
                    0 <= y + j < len(terrain)
                    and 0 <= x + i < len(terrain[y + j])
                    and terrain[y + j][x + i] == "."
                    and (x + i, y + j) not in blocked
                    for i, j in occupied
                ):
                    cost = dx * dx + dy * dy + 0.2 * ((dx + port[0]) ** 2 + (dy + port[1]) ** 2)
                    candidates.append((cost, turn, x, y, actions))
    if not candidates:
        raise ValueError("no workshop fits in transfer range")
    _, _, x, y, actions = min(candidates)
    actions = [dict(a, x=x + a["x"], y=y + a["y"]) for a in actions]
    # Place a pair of refineries touching the core so output needs no haul order.
    for a in actions:
        blocked.update(footprint(a, size[a["block"]]))
    blocked.add(exit_tile(actions[2], size["multiplicative-reconstructor"]))
    node = xy(actions[4])
    sites = []
    for axis in (0, 1):
        for d in (-4, 4):
            for t in range(-3, 4):
                dx, dy = (t, d) if axis else (d, t)
                pos = origin[0] + dx, origin[1] + dy
                b = dict(kind="BUILD", x=pos[0], y=pos[1], block="silicon-crucible")
                cells = footprint(b, 3)
                if not blocked & cells and all(
                    0 <= j < len(terrain) and 0 <= i < len(terrain[j]) and terrain[j][i] == "."
                    for i, j in cells
                ):
                    sites.append((dist(node, pos), pos, b, cells))
    placed = 0
    for distance, _, b, cells in sorted(sites):
        if distance > 15 or cells & blocked:
            continue
        actions.insert(-1, b)
        blocked.update(cells)
        placed += 1
        if placed == 2:
            break
    return [], actions, {xy(actions[0]): "flare"}


def deliver(o, targets):
    actions = []
    for b in o["structures"]:
        if xy(b) not in targets or b["team"] != o["team"]:
            continue
        required = {
            "rtg-generator": {"thorium": 4},
            "air-factory": {"silicon": 30},
            "additive-reconstructor": {"silicon": 50, "graphite": 50},
            "multiplicative-reconstructor": {"silicon": 170, "titanium": 110, "metaglass": 60},
            "overdrive-dome": {"silicon": 4, "phase-fabric": 4},
        }.get(b["block"], {})
        if b["block"] == "silicon-crucible":
            # Inventory expressed in batches avoids starving the slower reagent.
            recipes = {"sand": 6, "coal": 4, "pyratite": 1}
            k = min(
                recipes, key=lambda s: b["inventory"].get(s, 0) / recipes[s] if o["stock"][s] else 1e6
            )
            required = {k: 24}
        for item, n in required.items():
            if b["inventory"].get(item, 0) < n and o["stock"][item] > 0:
                actions.append(
                    dict(
                        kind="HAUL",
                        item=item,
                        from_x=o["core"]["x"],
                        from_y=o["core"]["y"],
                        x=b["x"],
                        y=b["y"],
                    )
                )
                break
    return actions
