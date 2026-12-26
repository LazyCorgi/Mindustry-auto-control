"""Repeated native attacks. A destroyed objective never substitutes for capture."""

from contextlib import nullcontext
from math import dist
from .base import prepare, configure, LOAD_PROGRAM, sand_supply
from .escort import facilities, restock
from .defense import emplacements, service
from .mission import LocalWorker, launch
from .mining import outpost
from .portable import workshop, deliver
from .raid import xy, cores
from . import trace


def assault(
    sector,
    seed,
    size,
    difficulty="eradication",
    routes=None,
    limit=48000,
    report=None,
    refine=True,
    guns=0,
    bend=0,
    expand=False,
    mine=False,
    plan=None,
    escort=False,
    follow_route=None,
    reserve=0,
    portable=False,
    log=None,
    transport=None,
):
    if escort and not mine:
        raise ValueError("escorts require the terminal outpost")
    if mine and (not expand or sector != "planetaryTerminal"):
        raise ValueError("outpost requires the expanded terminal layout")
    with (
        nullcontext(transport)
        if transport is not None
        else LocalWorker(campaign=True, campaign_seed=seed)
    ) as worker:
        client, frame = launch(worker, difficulty, sector, refine, expand)
        o = frame["observation"]
        trace.start(
            log,
            o,
            seed,
            dict(
                size=size,
                guns=guns,
                reserve=reserve,
                bend=bend,
                plan=plan,
                portable=portable,
                difficulty=difficulty,
                limit=limit,
                refine=refine,
                expand=expand,
                mine=mine,
                escort=escort,
                routes=list((routes or {}).items()),
                follow_route=follow_route,
            ),
        )
        origin = xy(o["core"])
        initial = cores(o)
        ranked = sorted(initial, key=lambda p: dist(origin, p))
        if plan and sorted(step["rank"] for step in plan) != list(range(len(ranked))):
            raise ValueError("plan must cover each enemy core once")
        if portable and (mine or expand):
            raise ValueError("stand-alone workshop needs no mining attachments")
        clear, builds, configs = workshop(frame) if portable else prepare(frame, refine)
        deliveries = {xy(a) for a in builds} if portable else set()
        proc = builds[-1]
        if expand:
            builds.extend(sand_supply(frame, builds))
        extra, links = outpost(o["core"]) if mine else ([], [])
        hangars = facilities(o["core"]) if escort else []
        extra.extend(hangars)
        turrets = emplacements(frame, builds + extra, guns + reserve)
        opening = []
        reinforcements = []
        for i, gun in enumerate(turrets):
            queue = opening if i < guns else reinforcements
            queue.extend((gun, dict(kind="LOAD", x=gun["x"], y=gun["y"], item="surge-alloy")))
        builds = opening + builds
        actions = clear or builds
        clearing = bool(clear)
        programmed = False
        issued = set()
        waves = []
        last_target = None
        low = initial.copy()
        last_ready = 0
        peak = 0
        sand_rate = 0
        titanium_received = 0
        unloaded = False
        escorts = set()
        while o["tick"] < limit and not (o["lost"] or o["captured"]):
            r = client.request(
                "step",
                actions=actions,
                ticks=min(60 if portable else (180 if issued else 480), limit - o["tick"]),
            )
            trace.observe(log, r["observation"], actions, r["results"])
            invalid = [
                (a, v)
                for a, v in zip(actions, r["results"])
                if v not in ("queued", "configured", "commanded", "linked")
            ]
            if invalid:
                raise ValueError(invalid)
            o = r["observation"]
            titanium_received = max(titanium_received, o["received"].get("titanium", 0))
            targets = cores(o)
            low = {p: min(v, targets.get(p, 0)) for p, v in low.items()}
            if o["lost"] or o["captured"]:
                break
            if clearing:
                clearing = o["queue"] > 0
                actions = [] if clearing else builds
                continue
            actions = configure(o, configs)
            if not programmed and o["queue"] == 0:
                if o["skipped"]:
                    raise ValueError(("incomplete base", o["skipped"]))
                programmed = True
                actions.append(dict(kind="CONFIG", x=proc["x"], y=proc["y"], value=LOAD_PROGRAM))
                actions.extend(extra)
                actions.extend(reinforcements)
            elif programmed and links and not o["queue"]:
                actions.extend(links)
                links = []
            actions.extend(service(o, turrets))
            if portable and programmed and not o["queue"]:
                actions.extend(deliver(o, deliveries))
            if hangars and programmed and not o["queue"] and not links:
                actions.extend(restock(o, hangars))
            if mine and not unloaded and not o["stock"]["blast-compound"]:
                unloaded = True
                actions.append(dict(kind="CONFIG", x=proc["x"], y=proc["y"], value="end"))
            ready = {u["id"] for u in o["units"] if u["type"] == "zenith" and (u["cargo"] or unloaded)}
            active = ready & issued
            fresh = ready - issued
            if expand:
                if len(fresh) > peak:
                    peak = len(fresh)
                    last_ready = o["tick"]
                sand_rate = max(
                    [sand_rate]
                    + [
                        b["drill_rate"]
                        for b in o["structures"]
                        if b.get("ore") == "sand" and b["team"] == o["team"]
                    ]
                )
            if report:
                report(o)
            if not targets:
                continue
            target = min(targets, key=lambda p: dist(origin, p))
            if plan:
                choice = next((s for s in plan if ranked[s["rank"]] in targets), None)
                if choice is not None:
                    target = ranked[choice["rank"]]
                    size, bend = choice["size"], choice["bend"]
                if active and target != last_target:
                    actions.append(dict(kind="MOVE", ids=sorted(active), x=target[0], y=target[1]))
                    waves.append([o["tick"], target, len(active)])
                    last_target = target
            if (
                len(fresh) >= size
                or (expand and fresh and o["tick"] - last_ready > (4800 if mine else 2400))
                or (not mine and not portable and fresh and o["stock"]["silicon"] < 10)
                or (active and target != last_target)
            ):
                ids = sorted(fresh if plan else ready)
                path = (routes or {}).get(target, []) if target == last_target or not active else []
                if follow_route is not None and waves and target == last_target:
                    path = follow_route
                if escort:
                    support = {u["id"] for u in o["units"] if u["type"] in ("flare", "horizon")}
                    ids.extend(sorted(support - escorts))
                    escorts.update(support)
                if bend and not path and (plan or not active):
                    dx, dy = target[0] - origin[0], target[1] - origin[1]
                    mid = (
                        round(origin[0] + dx * 0.55 - dy * bend),
                        round(origin[1] + dy * 0.55 + dx * bend),
                    )
                    terrain = frame["map"]["terrain"]
                    path = [
                        (
                            max(1, min(mid[0], len(terrain[0]) - 2)),
                            max(1, min(mid[1], len(terrain) - 2)),
                        )
                    ]
                for i, (x, y) in enumerate([*path, target]):
                    actions.append(dict(kind="MOVE", ids=ids, x=x, y=y, append=i > 0))
                trace.write(
                    log,
                    "dispatch",
                    tick=o["tick"],
                    target=target,
                    threshold=size,
                    ready=len(fresh),
                    active=len(active),
                    ids=ids,
                    route=path,
                )
                peak = 0
                issued.update(ids)
                last_target = target
                waves.append([o["tick"], target, len(ids)])
            if (
                not refine
                and not ready
                and o["stock"]["silicon"] < 10
                and not active
                and issued
                and o["tick"] > waves[-1][0] + 4200
            ):
                break
        result = dict(
            sector=sector,
            seed=seed,
            difficulty=difficulty,
            size=size,
            waves=waves,
            plan=plan,
            captured=o["captured"],
            lost=o["lost"],
            tick=o["tick"],
            built=o["built"],
            titanium_received=titanium_received,
            mine=mine,
            peak_sand_rate=sand_rate,
            stock={
                k: o["stock"].get(k, 0)
                for k in ("sand", "silicon", "titanium", "coal", "blast-compound")
            },
            silicon_received=o["received"].get("silicon", 0),
            refine=refine,
            guns=guns,
            reserve=reserve,
            portable=portable,
            bend=bend,
            cleared=len(clear),
            kills=len(o["destroyed"]),
            cores=len(initial) - len(cores(o)),
            damage=sum(1 - low[p] / v for p, v in initial.items()),
            sent=len(issued - escorts),
            escorts=len(escorts),
            remaining=o["stock"].get("silicon", 0),
            deaths=len(o["casualties"]),
        )
        trace.write(log, "result", **result)
        return result


if __name__ == "__main__":
    import argparse
    import json

    p = argparse.ArgumentParser()
    p.add_argument("sector")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--size", type=int, default=10)
    p.add_argument("--guns", type=int, default=0)
    p.add_argument("--bend", type=float, default=0)
    p.add_argument("--portable", action="store_true")
    p.add_argument("--reserve", type=int, default=0)
    p.add_argument("--mine", action="store_true", help="Terminal outpost and southern approach")
    p.add_argument("--difficulty", choices=("normal", "hard", "eradication"), default="eradication")
    args = vars(p.parse_args())
    if args["mine"]:
        if args["sector"] != "planetaryTerminal":
            p.error("outpost requires planetaryTerminal")
        args.update(routes={(84, 160): [[150, 37]]}, limit=112000, expand=True)
    print(json.dumps(assault(**args)))
