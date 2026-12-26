"""Closed-loop construction, turret service and industrial accounting."""

import argparse
from collections import Counter
from contextlib import nullcontext
import json
from math import dist
from time import monotonic

from .grid import Grid, xy, tiles, build
from .mission import launch, LocalWorker
from .raid import cores
from . import trace
from .guard import perimeter, lanes
from .expansion import reopen, expand, backbone
from .army import Army, workshop


def cost(grid, orders):
    result = Counter()
    for a in orders:
        if a["kind"] == "BUILD":
            result.update(grid.blocks[a["block"]]["cost"])
    return result


def projects(g, o, p):
    if o["name"] not in ("planetaryTerminal", "fungalPass"):
        yield from perimeter(g, p)
        return
    if o["name"] == "fungalPass":
        g.free.difference_update(tiles((65, 27), 3) | tiles((68, 27), 3))
    for i in range(max(p["copper"], p["lead"])):
        if i < p["copper"]:
            yield g.mine("copper")
        if i < p["lead"]:
            yield g.mine("lead")
    if o["name"] == "fungalPass":
        g.free.update(tiles((65, 27), 3) | tiles((68, 27), 3))
        yield from workshop(g, p)
        return
    if p.get("titanium"):
        g.path_limit = 60
        yield g.refine("graphite")
        yield g.refine("graphite")
        builds, links = backbone(g, "titanium", 0, True)
        if builds:
            yield builds
            yield links
            for _ in range(p["titanium"]):
                yield g.mine("titanium", 64)
        for _ in range(p["early"]):
            yield g.refine("silicon", 15)
        for _ in range(p["press"]):
            yield g.refine("graphite", 70)
    else:
        yield from basic_refining(g, p)
    if o["name"] == "planetaryTerminal":
        yield from coastal_defense(g, p)
    for i in range(p["outer"]):
        for item in ("copper", "lead", "titanium", "coal"):
            yield g.mine(item, 45 + i * 18)


def basic_refining(g, p):
    for i in range(p["early"]):
        yield g.refine("silicon")
    for i in range(p["press"]):
        yield g.refine("graphite")
    for i in range(p["smelt"]):
        yield g.refine("silicon")


def coastal_defense(g, p):
    for pos in [(335, 98), (339, 101), (321, 105), (330, 106), (340, 105), (344, 112), (313, 84)]:
        yield [g.nearby(pos, "power-node")]
    for i in range(p["repair"]):
        yield [g.nearby((336 + i, 98), "mender")]
    x, y = 343 + p["dx"], 109 + p["dy"]
    for i in range(p["walls"]):
        yield [g.nearby((346 - i % 8 * 2, 117 - 2 * (i // 8)), "copper-wall-large", 5)]
    for i in range(max(p["arc"], p["hail"], p["scatter"], p["duo"], p["mender"])):
        for block, point in [
            ("arc", (x - i % 4, y + 4)),
            ("duo", (x + 2 - i % 5, y + 2)),
            ("mender", (x - i % 3 * 4, y + 3)),
            ("scatter", [(327, 105), (341, 105), (317, 94), (335, 105)][i % 4]),
            ("hail", (x - i % 5 * 2, y - 3)),
        ]:
            if i < p[block]:
                yield [g.nearby(point, block)]
    if p.get("flight"):
        yield [g.nearby((341, 98), "power-node")]
        yield [g.nearby((344, 98), "air-factory")]
    for i in range(p.get("lancer", 0)):
        yield [g.nearby((x - i * 4, y), "lancer")]
    for i in range(p.get("ripple", 0)):
        yield [g.nearby((x - i * 4, y - 3), "ripple")]


DEFAULT = dict(
    power=3,
    battery=4,
    line=12,
    unit="dagger",
    squad=18,
    command="ATTACK",
    guards=4,
    early=0,
    repair=2,
    walls=6,
    duo=5,
    mender=3,
    copper=7,
    lead=6,
    press=2,
    smelt=2,
    arc=5,
    hail=4,
    scatter=2,
    dx=0,
    dy=0,
    outer=4,
    ammo="graphite",
)


def service(o, p):
    actions = []
    available = Counter(o["stock"])
    for b in o["structures"]:
        if b["team"] != o["team"] or "ammo_capacity" not in b or b["ammo"] > b["ammo_capacity"] * 0.35:
            continue
        ammo = {
            "scatter": "lead",
            "duo": "copper",
            "hail": "graphite",
            "ripple": "graphite",
            "salvo": p["ammo"],
        }.get(b["block"])
        if ammo == "graphite" and b["block"] == "salvo" and o["stock"][ammo] < 15:
            ammo = "copper"
        if b["block"] == "duo" and available["graphite"] > 50:
            ammo = "graphite"
        if ammo and available[ammo] >= 8:
            available[ammo] -= max(1, b["ammo_capacity"] // 2)
            actions.append(dict(kind="LOAD", x=b["x"], y=b["y"], item=ammo))
    if p.get("rear") and any(u["flying"] for u in o["enemies"]):
        actions.sort(key=lambda a: a["item"] != "lead")
    return actions


class Builder:
    def __init__(self, f, p):
        self.g = Grid(f)
        self.g.lanes = lanes(f)
        self.hangar = []
        if p.get("automate") and f["observation"]["name"] == "planetaryTerminal":
            x, y = self.g.center
            self.hangar = [
                build("air-factory", (x, y - 5)),
                dict(build("unloader", (x, y - 3)), filter="silicon"),
                build("power-node", (x - 2, y - 5)),
                build("power-node", (x - 3, y - 1)),
            ]
            if all(tiles(xy(a), self.g.blocks[a["block"]]["size"]) <= self.g.free for a in self.hangar):
                self.g.claim(self.hangar)
            else:
                self.hangar = []
        self.policy = p
        self.plan = projects(self.g, f["observation"], p)
        self.pending = []
        self.done = False
        self.outer = False
        self.outer_tick = None
        self.timeout = 0
        self.gatherers = {k: self.g.gather(k, 1) for k in ["copper", "lead"]}
        self.sent = {}
        self.rebuild = 0
        self.failed = Counter()
        self.time = 0

    def act(self, o):
        if o["queue"]:
            return []
        stock = Counter(o["stock"])
        if self.hangar and not cost(self.g, self.hangar) - stock:
            actions, self.hangar = self.hangar, []
            self.sent.update({xy(a): a for a in actions})
            return actions
        if (
            not o["attack"]
            and o["tick"] > (5000 if self.policy.get("rear") else 20000)
            and stock["copper"] < self.policy.get("reserve", 35)
            and o["tick"] >= self.time
            and not any(dist(xy(u), self.g.center) < 30 for u in o["enemies"])
        ):
            a = self.g.gather("copper", self.policy.get("batch", 110))
            if a:
                self.time = o["tick"] + 900
                return [a]
        if o["tick"] >= self.time:
            self.time = o["tick"] + self.policy.get("service", 480)
            actions = service(o, self.policy)
            if actions:
                return actions[:16]
        if o["tick"] > 10500 and o["tick"] >= self.rebuild:
            self.rebuild = o["tick"] + self.policy.get("rebuild", 720)
            live = {xy(b) for b in o["structures"] if b["team"] == o["team"]}
            repairs = []
            for pos, a in self.sent.items():
                if (
                    self.policy.get("rear")
                    and a["block"] == "copper-wall-large"
                    and stock["copper"] < 120
                ):
                    continue
                if pos not in live and not cost(self.g, [a]) - stock:
                    repairs.append(a)
                    stock.subtract(cost(self.g, [a]))
                    if len(repairs) >= 10:
                        break
            if repairs:
                return repairs
        occupied = {
            p for b in o["structures"] if b["team"] == o["team"] for p in tiles(xy(b), b["size"])
        }
        for _ in range(50):
            if not self.pending:
                chunk = next(self.plan, None)
                if chunk == "outer":
                    self.outer = True
                    continue
                if chunk is None:
                    self.done = True
                    return []
                self.pending = [a for a in chunk if a]
                self.timeout = o["tick"] + (
                    18000
                    if o["name"] == "fungalPass"
                    and any(
                        a.get("block", "").endswith(("factory", "reconstructor")) for a in self.pending
                    )
                    else 2100
                )
                if not self.pending:
                    continue
            orders = self.pending[:90]
            if self.outer and not o["captured"]:
                # Keep the pilot near home during emergencies. Wait for the whole line's
                # budget before sending the first construction order to a far deposit.
                reserve = cost(self.g, self.pending)
                reserve.update(copper=self.policy["reserve"], lead=100, graphite=40)
                if (
                    reserve - stock
                    or o["wave_timer"] < 1200
                    or any(dist(xy(u), self.g.center) < 55 for u in o["enemies"])
                ):
                    return []
                if self.outer_tick is None:
                    self.outer_tick = o["tick"]
            deficit = cost(self.g, orders) - stock
            if not deficit:
                self.pending = self.pending[len(orders) :]
                for a in orders:
                    if a["kind"] == "BUILD" and (
                        a["block"] not in ("mechanical-drill", "conveyor", "pneumatic-drill")
                        or (not o["attack"] and dist(xy(a), self.g.center) < 45)
                    ):
                        self.sent[xy(a)] = a
                return orders
            for item, n in deficit.items():
                if item not in self.gatherers:
                    continue
                a = self.gatherers[item]
                if not a or xy(a) in occupied:
                    a = self.g.gather(item, 1)
                    self.gatherers[item] = a
                if a and (n > 18 or not o["received"].get(item)):
                    return [dict(a, count=min(220, n + 65))]
            if o["tick"] < self.timeout:
                return []
            self.failed.update(deficit.keys())
            self.pending = []
        return []


def play(
    sector,
    seed,
    policy=None,
    limit=48000,
    difficulty="eradication",
    log=None,
    transport=None,
    debug=False,
    after=0,
    expand_after=True,
):
    start = monotonic()
    p = {**DEFAULT, **(policy or {})}
    with nullcontext(transport) if transport else LocalWorker(campaign=True, campaign_seed=seed) as w:
        c, f = launch(w, difficulty, sector)
        o = f["observation"]
        trace.start(log, o, seed, p)
        bot = Builder(f, p)
        army = Army(p, log)
        initial = {(xy(b), b["block"]) for b in o["structures"] if b["team"] == o["team"]}
        original = cores(o)
        least = dict(original)
        peak = Counter()
        received = {}
        high = 0
        score = 0
        invalid = Counter()
        remote = set()
        samples = []
        last = -3000
        shots = {}
        capture_tick = None
        before = None
        activity = Counter()
        sampled_ticks = 0
        while not o["lost"] and (o["tick"] < limit or (o["captured"] and capture_tick is None)):
            if o["captured"] and capture_tick is None:
                capture_tick = o["tick"]
                if not after:
                    break
                before = dict(built=o["built"], received=received, radius=round(high, 1), active=score)
                limit = capture_tick + after
                bot.g = reopen(c.request("observe"), bot.g)
                bot.plan = expand(bot.g) if expand_after else iter(())
                bot.pending = []
                bot.done = False
                trace.write(log, "expansion", enabled=expand_after, tick=capture_tick, **before)
            actions = bot.act(o)
            if not o["captured"]:
                actions += army.act(o, not actions and not o["queue"])
            prior = o["tick"]
            r = c.request(
                "step",
                actions=actions,
                ticks=min(
                    180 if not bot.done or o["enemies"] or army.max_squad else 360, limit - o["tick"]
                ),
            )
            o = r["observation"]
            trace.observe(log, o, actions, r["results"])
            invalid.update(
                v for v in r["results"] if v not in {"queued", "commanded", "configured", "linked"}
            )
            if o["lost"]:
                break
            if original:
                remaining = cores(o)
                for pos in original:
                    least[pos] = min(least[pos], remaining.get(pos, 0))
            received = o["received"]
            own = [b for b in o["structures"] if b["team"] == o["team"]]
            for b in own:
                if "shots" in b:
                    shots[xy(b)] = b["shots"]
            new = [b for b in own if (xy(b), b["block"]) not in initial]
            producing = [
                b
                for b in new
                if b.get("drill_rate", 0) > 0
                and not b["output_blocked"]
                or b.get("outputs")
                and b.get("efficiency", 0) > 0
            ]
            if capture_tick is not None:
                sampled_ticks += o["tick"] - prior
                for b in producing:
                    activity[xy(b)] += o["tick"] - prior
            radius = max((dist(xy(b), bot.g.center) for b in producing), default=0)
            high = max(high, radius)
            remote.update(xy(b) for b in producing if dist(xy(b), bot.g.center) >= 40)
            if not samples or o["tick"] - samples[-1][0] >= 3600:
                samples.append((o["tick"], received))
            peak |= Counter(b["block"] for b in new)
            score = max(score, len(producing))
            if debug and o["tick"] > 31000 and o["tick"] % 540 == 0:
                print(
                    "incoming",
                    [
                        (u["type"], round(u["x"]), round(u["y"]))
                        for u in o["enemies"]
                        if dist(xy(u), bot.g.center) < 50
                    ][:15],
                    flush=True,
                )
            if debug and o["tick"] >= last + 3000:
                last = o["tick"]
                if sector == "fungalPass":
                    print(
                        "army",
                        len(o["units"]),
                        cores(o),
                        [
                            (b["block"], xy(b), b["power"], b.get("inventory"), b.get("config"))
                            for b in own
                            if b["block"].endswith("factory") or b["block"] == "additive-reconstructor"
                        ],
                    )
                print(
                    o["tick"],
                    o["wave"],
                    o["core"]["health"],
                    o["last"],
                    o["built"],
                    o["skipped"],
                    {k: v for k, v in o["stock"].items() if v},
                    received,
                    len(producing),
                    round(radius),
                    sum(shots.values()),
                    Counter(b["type"] for b in o["enemies"] if dist(xy(b), bot.g.center) < 48),
                    flush=True,
                )
        return dict(
            sector=sector,
            seed=seed,
            difficulty=difficulty,
            policy=p,
            seconds=round(monotonic() - start, 2),
            tick=o["tick"],
            wave=o["wave"],
            win_wave=o["win_wave"],
            lost=o["lost"],
            captured=o["captured"],
            capture_tick=capture_tick or (o["tick"] if o["captured"] else None),
            before_expansion=before,
            expand_after=expand_after if after else None,
            sustained_radius=round(
                max(
                    (
                        dist(pos, bot.g.center)
                        for pos, n in activity.items()
                        if n >= sampled_ticks * 0.5
                    ),
                    default=0,
                ),
                1,
            ),
            outer_tick=bot.outer_tick,
            sustained_count=sum(n >= sampled_ticks * 0.5 for n in activity.values()),
            cores=len(original) - len(cores(o)),
            damage=sum(original[k] - v for k, v in least.items()),
            kills=len(o["destroyed"]),
            built=o["built"],
            skipped=o["skipped"],
            peak=peak,
            received=received,
            radius=round(high, 1),
            remote=len(remote),
            flow={
                k: round(60 * (v - samples[-3][1].get(k, 0)) / (o["tick"] - samples[-3][0]), 3)
                for k, v in received.items()
            }
            if len(samples) >= 3
            else {},
            active=score,
            shots=sum(shots.values()),
            sent=army.total,
            squad=army.max_squad,
            dispatches=army.dispatches,
            invalid=invalid,
            shortages=bot.failed,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sector")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--limit", type=int, default=48000)
    parser.add_argument("--policy", type=json.loads, default={})
    args = parser.parse_args()
    print(json.dumps(play(**vars(args), debug=True)))
