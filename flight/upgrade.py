"""Fourth-tier production with directly adjacent coolant plants and pilot deliveries."""


def upgrade(core):
    x, y = core["x"], core["y"]

    def build(dx, dy, block):
        return dict(kind="BUILD", x=x + dx, y=y + dy, block=block)

    builds = [build(8, 6, "exponential-reconstructor")]
    for dx, dy, wx, wy in [(i, 10, i, 12) for i in (5, 7, 9, 11)] + [
        (12, 3, 14, 3),
        (12, 8, 14, 8),
        (6, 1, 6, -1),
        (8, 1, 8, -1),
    ]:
        builds.extend([build(dx, dy, "cryofluid-mixer"), build(wx, wy, "water-extractor")])
    builds.append(build(15, 6, "power-node-large"))
    return builds


def resupply(o):
    core = o["core"]
    actions = []
    for b in o["structures"]:
        if b["team"] != o["team"]:
            continue
        if b["block"] == "cryofluid-mixer":
            requirements = {"titanium": 10}
        elif b["block"] == "exponential-reconstructor":
            requirements = {"silicon": 850, "titanium": 750, "plastanium": 650}
        else:
            continue
        for name, n in requirements.items():
            if b["inventory"].get(name, 0) < n and o["stock"][name]:
                actions.append(
                    dict(kind="HAUL", x=b["x"], y=b["y"], from_x=core["x"], from_y=core["y"], item=name)
                )
                break
    return actions


def expedition(seed, route, difficulty="eradication", threshold=4, limit=70000, report=None):
    """Operate a mine first, then the T4 line. Rally mixed air groups at the nearest core."""
    from math import dist
    from .mission import launch, LocalWorker
    from .raid import cores, xy
    from .base import prepare, sand_supply, configure, LOAD_PROGRAM
    from .mining import outpost

    with LocalWorker(campaign=True, campaign_seed=seed) as worker:
        client, frame = launch(worker, difficulty, "planetaryTerminal", True, True)
        o = frame["observation"]
        core = o["core"]
        enemy = cores(o)
        target = min(enemy, key=lambda p: dist(xy(core), p))
        clear, base, configs = prepare(frame, True)
        if clear:
            raise ValueError("terminal landing site changed")
        processor = base.pop()
        processor.update(x=core["x"] + 13, y=core["y"])
        base.extend(sand_supply(frame, base))
        mining, links = outpost(core)
        # Launch the drills with the initial power network; supply the generators
        # before queuing the expensive fourth-tier building.
        actions = base[:12] + mining
        stages = [
            links + base[12:] + [processor] + upgrade(core),
            [
                dict(
                    kind="CONFIG",
                    x=processor["x"],
                    y=processor["y"],
                    value=LOAD_PROGRAM.replace("@zenith", "@antumbra").replace("100 0 0", "200 0 0"),
                )
            ],
        ]
        sent = set()
        sorties = []
        peak = 0
        last = 0
        total = 0
        closest = dist(xy(core), target)
        low = enemy.copy()
        while o["tick"] < limit:
            ticks = 240 if stages else 60
            r = client.request("step", actions=actions, ticks=min(ticks, limit - o["tick"]))
            invalid = [
                (a, v)
                for a, v in zip(actions, r["results"])
                if v not in ("queued", "linked", "configured", "commanded")
            ]
            if invalid:
                raise ValueError(invalid)
            o = r["observation"]
            total = max(total, o["received"].get("titanium", 0))
            targets = cores(o)
            low = {p: min(h, targets.get(p, 0)) for p, h in low.items()}
            for u in o["units"] + o["casualties"]:
                if u["id"] in sent:
                    closest = min(closest, dist(xy(u), target))
            if report:
                report(o)
            if o["lost"] or o["captured"]:
                break
            actions = configure(o, configs)
            if not o["queue"]:
                if stages:
                    if o["skipped"]:
                        raise ValueError(("skipped", o["skipped"], o["last"]))
                    actions.extend(stages.pop(0))
                else:
                    actions.extend(resupply(o))
            available = [
                u for u in o["units"] if u["type"] in ("zenith", "antumbra") and u["id"] not in sent
            ]
            heavy = [u for u in available if u["type"] == "antumbra" and u["cargo"]]
            if len(heavy) > peak:
                peak = len(heavy)
                last = o["tick"]
            if targets and (len(heavy) >= threshold or (heavy and o["tick"] - last > 8500)):
                ids = [u["id"] for u in available]
                sent.update(ids)
                dest = min(targets, key=lambda p: dist(xy(core), p))
                waypoints = route if dest == target else []
                for i, (x, y) in enumerate([*waypoints, dest]):
                    actions.append(dict(kind="MOVE", x=x, y=y, ids=ids, append=i > 0))
                sorties.append([o["tick"], len(heavy), len(ids), dest])
                peak = 0
        return dict(
            seed=seed,
            difficulty=difficulty,
            route=route,
            threshold=threshold,
            sorties=sorties,
            built=o["built"],
            tick=o["tick"],
            received=total,
            captured=o["captured"],
            lost=o["lost"],
            closest=round(closest, 2),
            damage=sum(1 - low[p] / h for p, h in enemy.items()),
            cores=len(enemy) - len(cores(o)),
            kills=len(o["destroyed"]),
        )


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=115)
    parser.add_argument("--threshold", type=int, choices=range(1, 8), default=5)
    parser.add_argument(
        "--difficulty", choices=("normal", "hard", "eradication"), default="eradication"
    )
    print(json.dumps(expedition(route=[[146, 26]], **vars(parser.parse_args()))))
