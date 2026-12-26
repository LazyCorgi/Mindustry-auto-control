"""Seed-paired selection with immutable per-generation evidence and restartable state."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from random import Random
from time import time
from .settle import play, DEFAULT
from .search import store

SPACE = dict(
    copper=(6, 14),
    lead=(4, 11),
    press=(1, 6),
    smelt=(0, 3),
    early=(0, 2),
    repair=(0, 5),
    arc=(0, 12),
    hail=(1, 14),
    scatter=(1, 7),
    dx=(-10, 6),
    dy=(-6, 5),
    outer=(1, 5),
    walls=(0, 16),
    duo=(1, 22),
    mender=(0, 6),
    ammo=["graphite", "copper"],
)


PASS = dict(unit="horizon", squad=14, command="ATTACK", guards=2, copper=7, lead=6, press=3, outer=3)
PASS_SPACE = dict(
    squad=(8, 24),
    guards=(0, 5),
    copper=(3, 8),
    lead=(2, 7),
    press=(1, 3),
    outer=(1, 4),
    route=[[], [[138, 150]], [[110, 164]], [[88, 161], [111, 178]]],
    command=["ATTACK", "MOVE"],
)


GUARD = dict(
    line=7,
    duo=16,
    scatter=3,
    press=3,
    hail=9,
    arc=4,
    power=3,
    battery=6,
    repair=3,
    copper=9,
    lead=7,
    outer=3,
    walls=10,
)
GUARD_SPACE = dict(
    line=(4, 17),
    duo=(6, 25),
    scatter=(1, 6),
    press=(1, 5),
    hail=(2, 14),
    arc=(1, 9),
    power=(1, 5),
    battery=(1, 10),
    repair=(1, 6),
    copper=(5, 12),
    lead=(3, 10),
    outer=(1, 5),
    walls=(0, 18),
)


COAST = dict(
    copper=10,
    lead=7,
    press=2,
    early=3,
    titanium=4,
    duo=6,
    scatter=4,
    hail=3,
    arc=1,
    repair=4,
    mender=2,
    lancer=3,
    ripple=1,
    outer=2,
    dx=0,
    dy=-5,
    ammo="copper",
    walls=6,
    flight=0,
    unit="flare",
    squad=8,
)
COAST_SPACE = {
    **SPACE,
    "titanium": (2, 6),
    "lancer": (1, 5),
    "ripple": (0, 2),
    "early": (1, 4),
    "press": (0, 3),
    "dx": (-8, 5),
    "dy": (-10, 2),
    "flight": (0, 1),
    "squad": (3, 10),
}
del COAST_SPACE["smelt"]


FORT = dict(
    GUARD,
    depth=3,
    fortify_at=6,
    repair=2,
    line=8,
    duo=22,
    walls=6,
    battery=3,
    arc=3,
    scatter=2,
    service=240,
    rebuild=360,
    reserve=100,
    batch=85,
)
FORT_SPACE = {
    **GUARD_SPACE,
    "duo": (10, 36),
    "line": (5, 14),
    "depth": (1, 5),
    "fortify_at": (3, 15),
    "service": [180, 240, 360, 480],
    "rebuild": [180, 360, 540, 720],
    "reserve": (35, 150),
    "batch": (45, 150),
}


REAR = dict(
    FORT,
    rear=4,
    back=6,
    delay=12,
    artillery=0,
    line=5,
    depth=4,
    walls=12,
    duo=27,
    copper=11,
    lead=7,
    service=460,
    reserve=170,
    batch=150,
    press=2,
    scatter=2,
)
REAR_SPACE = dict(
    FORT_SPACE,
    rear=(2, 9),
    back=(3, 11),
    delay=(2, 15),
    artillery=(0, 5),
    line=(4, 9),
    duo=(16, 34),
    scatter=(1, 4),
    depth=(2, 5),
    reserve=(90, 225),
    batch=(85, 190),
    service=[240, 360, 480, 600],
)


SIEGE = dict(
    COAST,
    flight=0,
    automate=True,
    early=3,
    press=0,
    titanium=3,
    duo=9,
    scatter=5,
    lancer=0,
    ripple=0,
    dy=-7,
    dx=-2,
    squad=4,
    unit="flare",
    command="ATTACK",
    outer=2,
)
SIEGE_SPACE = dict(
    copper=(8, 13),
    lead=(5, 10),
    early=(2, 5),
    titanium=(1, 5),
    duo=(5, 16),
    scatter=(2, 8),
    walls=(2, 10),
    repair=(1, 5),
    dx=(-6, 3),
    dy=(-9, -3),
    squad=(2, 8),
    command=["ATTACK", "MOVE"],
    route=[[], [[291, 155]], [[181, 57]], [[202, 219]]],
)


def mutate(rng, parent, space):
    p = dict(parent)
    for key in rng.sample(list(space), rng.randint(1, min(6, len(space)))):
        bounds = space[key]
        if isinstance(bounds, list):
            p[key] = rng.choice(bounds)
        else:
            p[key] = rng.randint(*bounds)
    return p


def fitness(r):
    if "error" in r:
        return -1e9
    if r.get("win_wave", 0) > 0 and not r["captured"]:
        return (
            10000 * r["wave"]
            + 0.35 * r["tick"]
            + 30 * r["active"]
            + 10 * r["radius"]
            - 20 * sum(r["invalid"].values())
        )
    production = sum(min(v, 3000) for v in r["received"].values())
    return (
        1e7 * r["captured"]
        + 1e6 * r["cores"]
        + (100 if r["captured"] else 1000) * r["kills"]
        + (-r["tick"] if r["captured"] else r["tick"])
        + (r.get("damage", 0) * 30 + r["sent"] * 950 if r["policy"].get("automate") else 0)
        + 0.4 * production
        + 10 * r["radius"]
        + 45 * r["active"]
        - 10 * sum(r["invalid"].values())
    )


def evaluate(args):
    try:
        return play(**args)
    except Exception as e:
        return {**args, "error": repr(e)}


def run(folder, hours, workers, seed, sector, limit, difficulty, advanced=False, siege=False):
    base, space = (PASS, PASS_SPACE) if sector == "fungalPass" else (DEFAULT, SPACE)
    if sector not in ("planetaryTerminal", "fungalPass"):
        base, space = GUARD, GUARD_SPACE
        if sector in ("crateredBattleground", "biomassFacility"):
            base, space = FORT, FORT_SPACE
    if advanced:
        if sector == "planetaryTerminal":
            base, space = COAST, COAST_SPACE
        elif sector in ("crateredBattleground", "biomassFacility"):
            base, space = REAR, REAR_SPACE
        else:
            raise ValueError("no advanced policy for sector")
    if siege:
        if sector != "planetaryTerminal" or advanced:
            raise ValueError("siege requires terminal only")
        base, space = SIEGE, SIEGE_SPACE
    folder.mkdir(parents=True, exist_ok=True)
    cfg = dict(workers=workers, seed=seed, sector=sector, limit=limit, difficulty=difficulty)
    if advanced:
        cfg["advanced"] = True
    if siege:
        cfg["siege"] = True
    path = folder / "state.json"
    if path.exists():
        state = json.loads(path.read_text())
        if state["config"] != cfg:
            raise ValueError("resume configuration mismatch")
    else:
        start = time()
        state = dict(config=cfg, start=start, end=start + 3600 * hours, generation=0, parents=[base])
        store(path, state)
    with ThreadPoolExecutor(workers) as pool:
        while time() < state["end"]:
            i = state["generation"]
            rng = Random(seed + i)
            parents = state["parents"]
            population = parents[: max(1, workers // 3)]
            while len(population) < workers:
                p = mutate(rng, rng.choice(parents if rng.random() < 0.9 else [base]), space)
                if p not in population:
                    population.append(p)
            results = list(
                pool.map(
                    evaluate,
                    [
                        dict(seed=seed + i, sector=sector, limit=limit, policy=p, difficulty=difficulty)
                        for p in population
                    ],
                )
            )
            ranked = sorted((r for r in results if "error" not in r), key=fitness, reverse=True)
            if not ranked:
                raise RuntimeError(results[0])
            store(folder / f"{i:06}.json", dict(generation=i, finished=time(), results=results))
            state.update(
                generation=i + 1,
                parents=[r["policy"] for r in ranked[: max(1, workers // 3)]],
                last=time(),
            )
            store(path, state)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--siege", action="store_true")
    parser.add_argument("--advanced", action="store_true")
    parser.add_argument("--hours", type=float, default=16)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--seed", type=int, default=2600000)
    parser.add_argument("--sector", default="planetaryTerminal")
    parser.add_argument("--limit", type=int, default=90000)
    parser.add_argument("--difficulty", default="eradication")
    args = parser.parse_args()
    if args.workers < 2 or min(args.hours, args.limit) <= 0:
        parser.error("need at least two workers and positive budgets")
    run(**vars(args))
