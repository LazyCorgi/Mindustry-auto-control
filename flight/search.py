"""Paired evolutionary search. Only training generations may update parents."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from math import atan2, cos, sin, dist
from pathlib import Path
from random import Random
from time import time

from .raid import episode, xy, cores
from .mission import launch, LocalWorker


def geometry(target_index):
    with LocalWorker(campaign=True, campaign_seed=0) as w:
        _, f = launch(w)
        o = f["observation"]
        origin = xy(o["core"])
        target = sorted(cores(o), key=lambda p: dist(origin, p))[target_index]
        terrain = f["map"]["terrain"]
        return origin, target, (len(terrain[0]), len(terrain))


def propose(rng, parents, layout):
    start, end, shape = layout

    def clip(p):
        return [max(2, min(n - 3, round(a))) for a, n in zip(p, shape)]

    if not parents or rng.random() < 0.24:
        theta = atan2(start[1] - end[1], start[0] - end[0]) + rng.uniform(-2.6, 2.6)
        radius = rng.uniform(85, 175)
        via = clip((end[0] + radius * cos(theta), end[1] + radius * sin(theta)))
        bend = clip([rng.uniform(min(a, b) - 95, max(a, b) + 95) for a, b in zip(start, via)])
        return [bend, via] if rng.random() < 0.75 else [via]
    route = list(rng.choice(parents))
    if not route:
        return propose(rng, [], layout)
    choice = rng.random()
    if choice < 0.15 and len(route) > 1:
        route.pop(rng.randrange(len(route)))
    elif choice < 0.4 and len(route) < 5:
        path = [start, *route, end]
        i = rng.randrange(len(path) - 1)
        route.insert(i, clip([rng.gauss((a + b) / 2, 28) for a, b in zip(path[i], path[i + 1])]))
    else:
        i = rng.randrange(len(route))
        sigma = rng.choice([3, 9, 25, 60])
        route[i] = clip([rng.gauss(a, sigma) for a in route[i]])
    return route


def store(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n")
    tmp.replace(path)


def run(folder, hours, workers, seed):
    folder.mkdir(parents=True, exist_ok=True)
    checkpoint = folder / "state.json"
    if checkpoint.exists():
        state = json.loads(checkpoint.read_text())
        if (workers, seed) != (state["workers"], state["seed"]):
            raise ValueError("resume requires the same seed and population")
    else:
        now = time()
        state = dict(
            start=now,
            end=now + hours * 3600,
            seed=seed,
            workers=workers,
            generation=0,
            parents=[[], []],
            layout=[geometry(i) for i in range(2)],
        )
        store(checkpoint, state)
    with ThreadPoolExecutor(workers) as pool:
        while time() < state["end"]:
            g = state["generation"]
            rng = Random(seed + g)
            target = g % 2
            parents = state["parents"][target]
            # Freeze both policies before the final 10 percent of wall time.
            test = time() >= state["end"] - (state["end"] - state["start"]) * 0.1
            if test and not state.get("frozen"):
                state["frozen"] = True
                store(
                    folder / "policy.json",
                    dict(layout=state["layout"], routes=[p[0] if p else [] for p in state["parents"]]),
                )
                store(checkpoint, state)
            if test:
                routes = [[], parents[0] if parents else []] * (workers // 2)
                level = "eradication"
            else:
                routes = [[], *parents]
                while len(routes) < workers:
                    candidate = propose(rng, parents, state["layout"][target])
                    if candidate not in routes:
                        routes.append(candidate)
                level = ("normal", "hard", "eradication", "eradication")[g // 2 % 4]
            tasks = [
                pool.submit(
                    episode,
                    (10000000 + g * workers + i // 2 if test else seed + g),
                    route,
                    level,
                    target,
                )
                for i, route in enumerate(routes)
            ]
            results = [task.result() for task in tasks]
            ranked = sorted(results, key=lambda row: row["score"], reverse=True)
            if not test:
                state["parents"][target] = [r["route"] for r in ranked[: min(3, workers // 2)]]
            store(
                folder / f"{g:06d}.json",
                dict(generation=g, test=test, target_index=target, results=results),
            )
            state["generation"] += 1
            store(checkpoint, state)
            print(g, level, target, ranked[0]["score"], ranked[0]["route"], flush=True)
    store(folder / "done.json", dict(finished=time(), generations=state["generation"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--hours", type=float, default=16)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--seed", type=int, default=41200)
    args = p.parse_args()
    if args.workers < 4 or args.workers % 2 or args.hours <= 0:
        p.error("use an even population >=4 and positive hours")
    run(**vars(args))
