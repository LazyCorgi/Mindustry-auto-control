"""Multi-sortie search initialized from two exploratory approaches to the first core."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from math import dist
from pathlib import Path
from random import Random
from statistics import mean
from time import time

from .assault import assault
from .search import geometry, propose, store

SOUTH = [[146, 26]]
NORTH = [[279, 173], [148, 227], [137, 223]]
DIRECT = dict(route=[], size=22, guns=0)


def trial(layout, policy, seed, level, limit=72000):
    target = tuple(layout[1])
    nearest = {}

    def track(o):
        for u in o["units"] + o["casualties"]:
            if u["id"] in nearest or u.get("type") == "zenith":
                nearest[u["id"]] = min(nearest.get(u["id"], 1e6), dist((u["x"], u["y"]), target))

    try:
        row = assault(
            "planetaryTerminal",
            seed,
            policy["size"],
            level,
            routes={target: policy["route"]},
            limit=limit,
            report=track,
            expand=True,
            guns=policy["guns"],
        )
    except (ValueError, RuntimeError) as e:
        return dict(error=str(e)[:500], score=-1e6, seed=seed, difficulty=level, **policy)
    distances = sorted(nearest.values())
    closest = min(distances, default=dist(layout[0], target))
    approach = mean(distances[:6]) if distances else closest
    score = (
        100000 * row["captured"]
        + 10000 * row["cores"]
        + 2000 * row["damage"]
        - closest
        - approach
        + min(row["kills"], 400) * 0.10
        - 10 * row["lost"]
    )
    row.update(
        score=round(score, 3),
        closest=round(closest, 2),
        approach=round(approach, 2),
        route=policy["route"],
    )
    return row


def sample(rng, leaders, layout):
    child = rng.choice(leaders).copy()
    choice = rng.random()
    if choice < 0.25:
        child["size"] = rng.randint(12, 24)
    elif choice < 0.4:
        child["guns"] = rng.randint(0, 3)
    else:
        child["route"] = propose(rng, [child["route"]], layout)
    return child


def run(folder, hours, workers):
    folder.mkdir(parents=True, exist_ok=True)
    checkpoint = folder / "state.json"
    if checkpoint.exists():
        state = json.loads(checkpoint.read_text())
        if workers != state["workers"]:
            raise ValueError("population changed")
    else:
        now = time()
        state = dict(
            start=now,
            end=now + hours * 3600,
            generation=0,
            layout=geometry(0),
            workers=workers,
            leaders=[dict(route=r, size=22, guns=0) for r in (SOUTH, NORTH)],
        )
        store(checkpoint, state)
    with ThreadPoolExecutor(workers) as pool:
        while time() < state["end"]:
            g = state["generation"]
            test = time() > state["start"] + 0.85 * (state["end"] - state["start"])
            if test:
                if not (folder / "policy.json").exists():
                    store(folder / "policy.json", state["leaders"][0])
                candidates = [DIRECT, state["leaders"][0]] * (workers // 2)
                level = "eradication"
            else:
                rng = Random(520000 + g)
                candidates = state["leaders"].copy()
                while len(candidates) < workers:
                    p = sample(rng, state["leaders"], state["layout"])
                    if p not in candidates:
                        candidates.append(p)
                level = ("normal", "hard", "eradication", "eradication", "eradication")[g % 5]
            tasks = [
                pool.submit(
                    trial,
                    state["layout"],
                    p,
                    6200000 + g * workers + i // 2 if test else 520000 + g,
                    level,
                )
                for i, p in enumerate(candidates)
            ]
            results = [task.result() for task in tasks]
            ranked = sorted(range(workers), key=lambda i: results[i]["score"], reverse=True)
            if not test:
                state["leaders"] = [candidates[i] for i in ranked[:2]]
            store(
                folder / f"{g:06d}.json",
                dict(
                    stage="test" if test else "train",
                    sector="planetaryTerminal",
                    policies=candidates,
                    results=results,
                ),
            )
            state["generation"] += 1
            store(checkpoint, state)
            print(g, level, results[ranked[0]]["score"], state["leaders"][0], flush=True)
    store(folder / "done.json", dict(finished=time(), generations=state["generation"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--hours", type=float, default=13)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    if args.workers < 4 or args.workers % 2 or args.hours <= 0:
        p.error("use an even population >=4 and positive hours")
    run(**vars(args))
