"""Compile deposits into arrays and directional transport trees from a real sector scan."""

from collections import defaultdict, deque
from math import dist

DIR = ((1, 0), (0, 1), (-1, 0), (0, -1))


def xy(b):
    return b["x"], b["y"]


def around(p):
    x, y = p
    for dx, dy in DIR:
        yield x + dx, y + dy


def tiles(p, n=2):
    x, y = p
    d = (n - 1) // 2
    return {(x + i - d, y + j - d) for i in range(n) for j in range(n)}


def edge(area):
    return {q for p in area for q in around(p)} - area


def build(block, p, rotation=0):
    return dict(kind="BUILD", block=block, x=p[0], y=p[1], rotation=rotation)


def belts(path):
    for (x, y), (a, b) in zip(path, path[1:]):
        yield build("conveyor", (x, y), DIR.index((a - x, b - y)))


class Grid:
    def __init__(self, f):
        o, m = f["observation"], f["map"]
        self.blocks = f["catalog"]["blocks"]
        self.center = xy(o["core"])
        self.core = tiles(self.center, o["core"]["size"])
        self.taken = set()
        self.sites = defaultdict(list)
        self.tree = {}
        self.load = defaultdict(float)
        self.ore = {}
        self.free = set()
        for b in o["structures"]:
            self.taken.update(tiles(xy(b), b["size"]))
        self.inputs = set()
        self.path_limit = 180
        self.forbidden = {
            xy(b) for b in o["structures"] if b["team"] != o["team"] and b["block"].startswith("core-")
        }
        surface = m.get("ground", m["terrain"])
        for y, row in enumerate(m["terrain"]):
            for x, t in enumerate(row):
                if (
                    t not in ".~"
                    or surface[y][x] != "."
                    or (x, y) in self.taken
                    or any(dist((x, y), q) <= o["exclusion"] + 1 for q in self.forbidden)
                ):
                    continue
                self.free.add((x, y))
                item = m["ore_types"].get(m["ore"][y][x])
                if item:
                    self.ore[x, y] = item
        for p, item in self.ore.items():
            if item in ("copper", "lead", "coal", "titanium"):
                for a in tiles((p[0] - 1, p[1] - 1)):
                    if a == p or self.ore.get(a) != item:
                        area = tiles(a)
                        if not area <= self.free:
                            continue
                        count = sum(self.ore.get(q) == item for q in area)
                        if count >= 3:
                            self.sites[item].append((dist(a, self.center), a, count))
        for item, sites in self.sites.items():
            self.sites[item] = sorted(set(sites))

    def claim(self, actions):
        for a in actions:
            if a["kind"] == "BUILD":
                area = tiles(xy(a), self.blocks[a["block"]]["size"])
                self.free.difference_update(area)
                self.taken.update(area)

    def gather(self, item, n):
        p = min(
            (p for p, i in self.ore.items() if i == item and p in self.free),
            key=lambda p: (dist(p, self.center), p),
            default=None,
        )
        if p:
            return dict(kind="GATHER", x=p[0], y=p[1], count=min(400, n))

    def path(self, source, blocked, sinks, limit=130):
        # Search from the producer, never through its own reserved footprint.
        frontier = deque(sorted(edge(source) & self.free - blocked))
        prev = dict.fromkeys(frontier)
        for _ in range(limit):
            if not frontier:
                return
            for _ in range(len(frontier)):
                p = frontier.popleft()
                for q in around(p):
                    if q in sinks:
                        path = [q]
                        while p is not None:
                            path.append(p)
                            p = prev[p]
                        return path[::-1]
                    if q in self.free and q not in blocked and q not in prev:
                        prev[q] = p
                        frontier.append(q)

    def connect(self, choices, rate):
        # Reserve downstream capacity as well as the branch where a new mine joins.
        sinks = set(self.core)
        for p in self.tree:
            if self.tree[p] in sinks and self.load[p] + rate <= 3.6:
                sinks.add(p)
        best = None
        for cost, actions, output in choices:
            if best and cost >= best[0]:
                break
            reserved = set().union(*(tiles(xy(a), self.blocks[a["block"]]["size"]) for a in actions))
            reserved.update(self.inputs)
            for a in actions:
                if a["block"].endswith("-drill") and xy(a) != output:
                    reserved.update(edge(tiles(xy(a))))
            path = self.path(
                tiles(output),
                reserved,
                sinks,
                limit=min(self.path_limit, int(best[0] - cost) + 1) if best else self.path_limit,
            )
            if not path:
                continue
            value = cost + len(path)
            if not best or value < best[0]:
                best = value, actions, path
        if not best:
            return []
        _, actions, path = best
        for a in actions:
            if a["block"].endswith("-drill") and len(actions) > 1:
                self.inputs.update(edge(tiles(xy(a))))
        # Insert downstream first so later branches can check the entire path in one pass.
        for p, q in zip(reversed(path[:-1]), reversed(path[1:])):
            self.tree[p] = q
        p = path[0]
        while p in self.tree:
            self.load[p] += rate
            p = self.tree[p]
        actions = actions + list(belts(path))
        self.claim(actions)
        return actions

    def mine(self, item, radius=0):
        drill = "pneumatic-drill" if item == "titanium" else "mechanical-drill"
        choices = sorted(
            (abs(d - radius) * 0.65 + (4 - n) * 8, p)
            for d, p, n in self.sites[item]
            if tiles(p) <= self.free
        )
        return self.connect(
            ((v, [build(drill, p)], p) for v, p in choices[:12]), 0.55 if item == "titanium" else 0.4
        )

    def nearby(self, point, block, limit=14):
        n = self.blocks[block]["size"]
        x, y = point
        for r in range(limit + 1):
            for i in range(-r, r + 1):
                for j in range(-r, r + 1):
                    if max(abs(i), abs(j)) != r:
                        continue
                    p = x + i, y + j
                    if tiles(p, n) <= self.free:
                        a = build(block, p)
                        self.claim([a])
                        return a

    def refine(self, product, radius=0):
        # A press/smelter touches the coal source. Keep raw inputs off the output belt.
        choices = []
        for d, p, n in sorted(self.sites["coal"], key=lambda s: abs(s[0] - radius)):
            coal = tiles(p)
            if not coal <= self.free:
                continue
            for q in adjacent(p):
                plant = tiles(q)
                if not plant <= self.free:
                    continue
                actions = [build("mechanical-drill", p)]
                cost = abs(d - radius) * 0.5 + 6 * (4 - n)
                if product == "graphite":
                    actions.append(build("graphite-press", q))
                else:
                    options = [
                        a
                        for a in adjacent(q)
                        if tiles(a) <= self.free
                        and not tiles(a) & coal
                        and all(self.ore.get(b) == "sand" for b in tiles(a))
                    ]
                    if not options:
                        continue
                    generators = edge(plant) & edge(coal) & self.free
                    if not generators:
                        continue
                    gen = min(generators)
                    options = [a for a in options if gen not in tiles(a)]
                    if not options:
                        continue
                    actions.extend(
                        [
                            build("mechanical-drill", options[0]),
                            build("combustion-generator", gen),
                            build("silicon-smelter", q),
                        ]
                    )
                choices.append((cost, actions, q))
            if len(choices) >= 40:
                break
        return self.connect(sorted(choices, key=lambda c: c[0]), 0.3)


def adjacent(p):
    x, y = p
    for dx, dy in DIR:
        for k in (0, 1, -1):
            yield x + 2 * dx + k * dy, y + 2 * dy + k * dx
