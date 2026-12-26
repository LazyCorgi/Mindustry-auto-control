"""Plan overlapping defenses from observed approaches and air spawn bearings."""

from math import dist
from .grid import xy


def lanes(frame):
    o, m = frame["observation"], frame["map"]
    center = xy(o["core"])
    sources = [xy(b) for b in m["spawns"]] + [
        xy(b) for b in o["structures"] if b["team"] != o["team"] and b["block"].startswith("core-")
    ]
    ground = [xy(b) for b in m["approaches"]] or sources

    def bearings(points):
        result = []
        for p in points:
            d = dist(p, center)
            if d == 0:
                continue
            direction = ((p[0] - center[0]) / d, (p[1] - center[1]) / d)
            if all(dist(direction, v) > 0.6 for v in result):
                result.append(direction)
        return result or [(0, 1)]

    return bearings(ground), bearings(sources)


def perimeter(g, p):
    ground, air = g.lanes
    x, y = g.center

    def place(block, index, range_, directions):
        u, v = directions[index % len(directions)]
        row = index // len(directions)
        if block == "duo" and p.get("depth"):
            range_ -= row % p["depth"]
            row //= p["depth"]
        offset = ((row + 1) // 2) * (1 if row % 2 else -1) * 2
        return g.nearby((round(x + range_ * u - offset * v), round(y + range_ * v + offset * u)), block)

    for i in range(2):
        yield g.mine("copper")
        yield g.mine("lead")
    for i in range(p["duo"]):
        if i < p["copper"] - 2:
            yield g.mine("copper")
        if i < p["lead"] - 2:
            yield g.mine("lead")
        yield [place("duo", i, p["line"], ground)]
        if 0 <= i - p.get("delay", 0) < p.get("rear", 0):
            u, v = ground[0]
            k = i - p.get("delay", 0)
            offset = (1 if k % 2 else -1) * (3 + 3 * (k // 2))
            back = p["back"] + (i % 3) * 2
            yield [
                g.nearby(
                    (round(x - back * u - offset * v), round(y - back * v + offset * u)), "scatter"
                )
            ]
        if i >= 8 and i - 8 < p.get("artillery", 0):
            yield [place("hail", i - 8, -3, ground)]
        if i < p["scatter"]:
            yield [place("scatter", i, p["line"] - 3, air)]
        if i < p["press"]:
            yield g.refine("graphite")
        if i == p.get("fortify_at", -1):
            for n in range(p["walls"]):
                yield [place("copper-wall-large", n, p["line"] + 2, ground)]
    u, v = ground[0]
    yield from power(g, p, (round(x + p["line"] * u), round(y + p["line"] * v)))
    for i in range(p["walls"] if p.get("fortify_at", 100) >= p["duo"] else 0):
        yield [place("copper-wall-large", i, p["line"] + 3, ground)]
    for i in range(p["hail"]):
        yield [place("hail", i, p["line"] - 5, ground)]
    for i in range(p["smelt"]):
        yield g.refine("silicon")
    if p.get("adaptive") and p["outer"]:
        yield "outer"
    for i in range(p["outer"]):
        for item in ("copper", "lead", "coal", "titanium"):
            if g.sites[item]:
                yield g.mine(item, 50 + i * 20)
        yield g.refine("graphite", 60 + i * 20)
        if "sand" in g.ore.values():
            yield g.refine("silicon", 60 + i * 20)


def power(g, p, front):
    from .grid import tiles, edge, build

    generators = []
    for d, q, n in g.sites["coal"]:
        if len(generators) >= p["power"]:
            break
        area = tiles(q)
        if not area <= g.free:
            continue
        choices = edge(area) & g.free
        if not choices:
            continue
        gen = min(choices, key=lambda t: (dist(t, front), t))
        actions = [build("mechanical-drill", q), build("combustion-generator", gen)]
        g.claim(actions)
        generators.append(gen)
        yield actions
    if not generators:
        return
    nodes = []
    for target in [*generators, front, g.center]:
        start = min(nodes, key=lambda a: dist(a, target)) if nodes else target
        line = []
        for _ in range(30):
            if nodes and dist(start, target) < 4:
                break
            x, y = start
            available = [
                (x + i, y + j)
                for i in range(-6, 7)
                for j in range(-6, 7)
                if i * i + j * j <= 36 and (x + i, y + j) in g.free
            ]
            if not available:
                break
            q = min(available, key=lambda a: (dist(a, target), a))
            if nodes and dist(q, target) >= dist(start, target):
                break
            node = build("power-node", q)
            line.append(node)
            g.claim([node])
            nodes.append(q)
            start = q
        yield line
    yield [g.nearby(generators[0], "battery") for _ in range(p["battery"])]
    yield [g.nearby(g.center, "mender") for _ in range(p["repair"])]
    for _ in range(p["arc"]):
        yield [g.nearby(front, "arc")]
