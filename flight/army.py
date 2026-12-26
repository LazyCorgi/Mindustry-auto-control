"""Use local resources to manufacture squads. All deliveries use the player's cargo hold."""

from math import dist
from .grid import xy, build, tiles
from .raid import cores
from .trace import write


def workshop(g, p):
    kind = "ground-factory" if p["unit"] in ("dagger", "mace") else "air-factory"
    yield [g.nearby((59, 30), "power-node"), g.nearby((65, 30), "power-node")]
    yield [g.nearby((65, 27), kind)]
    if p["unit"] in ("horizon", "mace"):
        yield [g.nearby((68, 27), "additive-reconstructor")]
    for i in range(p["guards"]):
        yield [g.nearby((73 - i, 34), "duo")]
    for mine, press in [((61, 12), (63, 13)), ((61, 10), (63, 11)), ((58, 14), (59, 12))][: p["press"]]:
        if (tiles(mine) | tiles(press)) <= g.free:
            yield g.connect(
                [(0, [build("mechanical-drill", mine), build("graphite-press", press)], press)], 0.25
            )

    for i in range(p["outer"]):
        yield g.refine("silicon", 52)
        yield g.refine("graphite", 52)
        yield g.mine("lead", 44)
        yield g.mine("copper", 48)


class Army:
    def __init__(self, policy, log):
        self.p = policy
        self.log = log
        self.sent = set()
        self.last = None
        self.dispatches = 0
        self.total = 0
        self.max_squad = 0

    def act(self, o, idle):
        actions = []
        upgraded = any(
            b["block"] == "additive-reconstructor" and b["team"] == o["team"] for b in o["structures"]
        )
        if self.p["unit"] in ("mace", "horizon") and not upgraded:
            return []
        for b in o["structures"]:
            if b["team"] != o["team"]:
                continue
            block = b["block"]
            if block not in ("air-factory", "ground-factory", "additive-reconstructor"):
                continue
            x, y = xy(b)
            if block.endswith("factory") and b["config"] != "0":
                actions.append(
                    dict(kind="CONFIG", x=x, y=y, value="flare" if block == "air-factory" else "dagger")
                )
                continue
            if not idle:
                continue
            need = {
                "air-factory": {"silicon": 15},
                "ground-factory": {"silicon": 10, "lead": 10},
                "additive-reconstructor": {"silicon": 40, "graphite": 40},
            }[block]
            for item, n in need.items():
                if o["stock"][item] > 0 and b["inventory"].get(item, 0) < n:
                    actions.append(
                        dict(
                            kind="HAUL",
                            x=x,
                            y=y,
                            from_x=o["core"]["x"],
                            from_y=o["core"]["y"],
                            item=item,
                        )
                    )
                    break
        targets = cores(o)
        if not targets:
            return actions
        target = min(targets, key=lambda p: dist(xy(o["core"]), p))
        units = {u["id"] for u in o["units"] if u["type"] == self.p["unit"]}
        self.max_squad = max(self.max_squad, len(units))
        fresh = units - self.sent
        if len(fresh) >= self.p["squad"] or (self.last and target != self.last and units):
            self.sent.update(units)
            self.last = target
            self.dispatches += 1
            self.total += len(fresh)
            write(self.log, "dispatch", tick=o["tick"], target=target, count=len(units))
            via = self.p.get("route", []) if target[1] > 150 else []
            for i, (x, y) in enumerate([*via, target]):
                actions.append(
                    dict(
                        kind="MOVE" if i < len(via) else self.p["command"],
                        ids=sorted(units),
                        x=x,
                        y=y,
                        append=i > 0,
                    )
                )
        return actions
