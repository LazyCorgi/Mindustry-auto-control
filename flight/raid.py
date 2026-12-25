"""Fly a squadron through a list of tile waypoints, score native outcomes."""

from math import dist
from time import monotonic
from .mission import LocalWorker, launch
from .base import production, configure


def xy(point):
    return point["x"], point["y"]


def cores(o):
    return {
        xy(b): b["health"]
        for b in o["structures"]
        if b["team"] != o["team"] and b["block"].startswith("core-")
    }


def episode(seed, route, difficulty="eradication", target_index=0, size=24, sector="planetaryTerminal"):
    start = monotonic()
    with LocalWorker(campaign=True, campaign_seed=seed) as worker:
        client, frame = launch(worker, difficulty, sector)
        o = frame["observation"]
        origin = xy(o["core"])
        initial = cores(o)
        target = sorted(initial, key=lambda p: dist(origin, p))[target_index]
        actions, configs = production(o["core"])
        sent = set()
        closest = {}
        departure = None
        low = initial[target]
        limit = 21000
        while o["tick"] < limit and not (o["lost"] or o["captured"]):
            r = client.request("step", actions=actions, ticks=120 if sent else 600)
            if any(v not in ("queued", "configured", "commanded") for v in r["results"]):
                raise RuntimeError((actions, r["results"]))
            o = r["observation"]
            low = min(low, cores(o).get(target, 0))
            alive = {u["id"] for u in o["units"] if u["type"] == "horizon"}
            if sent:
                for u in o["units"] + o["casualties"]:
                    if u["id"] in sent:
                        closest[u["id"]] = min(closest[u["id"]], dist(xy(u), target))
                if not sent & alive or target not in cores(o):
                    break
                actions = []
            elif len(alive) >= size:
                sent = alive
                departure = o["tick"]
                closest = dict.fromkeys(sent, dist(origin, target))
                actions = [
                    dict(kind="MOVE", x=x, y=y, ids=sorted(sent), append=i > 0)
                    for i, (x, y) in enumerate([*route, target])
                ]
                limit = departure + 6200
            else:
                actions = configure(o, configs)
        if not sent:
            raise RuntimeError(("production stalled", o["tick"], o["last"], len(alive)))
        damage = 1 - low / initial[target]
        distances = sorted(closest.values())
        mean = sum(distances) / len(sent)
        kills = len(o["destroyed"])
        taken = len(initial) - len(cores(o))
        score = (
            10000 * int(o["captured"])
            + 2000 * taken
            + 1000 * damage
            - mean
            - distances[len(sent) // 3]
            + min(kills, 100) * 0.25
        )
        return dict(
            seed=seed,
            route=route,
            difficulty=difficulty,
            target=target,
            sector=sector,
            size=size,
            score=round(score, 3),
            damage=damage,
            cores=taken,
            captured=o["captured"],
            lost=o["lost"],
            kills=kills,
            closest=round(distances[0], 2),
            mean=round(mean, 2),
            departure=departure,
            tick=o["tick"],
            seconds=round(monotonic() - start, 2),
            deaths=[[round(u["x"]), round(u["y"])] for u in o["casualties"] if u["id"] in sent],
            silicon_used=frame["observation"]["stock"]["silicon"] - o["stock"]["silicon"],
        )
