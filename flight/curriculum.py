"""Search interpretable squad, approach and defense decisions on real maps."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from random import Random
from statistics import mean
from .assault import assault
from .search import store

MAPS = ("extractionOutpost", "perilousHarbor", "overgrowth", "fungalPass")
BASE = dict(size=14, guns=0, bend=0)


def reward(r):
    if "error" in r:
        return -1e6
    # Capture dominates, then destroyed cores, damage and the cost of the attack.
    return (
        10000 * r["captured"]
        + 1000 * r["cores"]
        + 100 * r["damage"]
        + min(400, r["kills"]) / 10
        - 50 * r["lost"]
        - r["tick"] / 3000
        + min(r["remaining"], 6000) / 3000
    )


def evaluate(sector, seed, difficulty, policy):
    try:
        return assault(sector, seed, difficulty=difficulty, **policy)
    except (RuntimeError, ValueError) as e:
        return dict(sector=sector, seed=seed, difficulty=difficulty, **policy, error=str(e)[:500])


def mutate(rng, leader):
    params = dict(size=range(5, 23), guns=range(5), bend=[i / 10 for i in range(-8, 9)])
    child = leader.copy()
    keys = list(params) if rng.random() < 0.35 else [rng.choice(list(params))]
    for key in keys:
        child[key] = rng.choice(params[key])
    return child


def generation(pool, folder, index, sector, seed, level, policies, stage):
    path = folder / f"{index:06d}.json"
    if path.exists():
        record = json.loads(path.read_text())
        if record["policies"] != policies or record["seed"] != seed or record["sector"] != sector:
            raise RuntimeError("incompatible run directory")
        return record["results"]
    tasks = [pool.submit(evaluate, sector, seed, level, p) for p in policies]
    results = [task.result() for task in tasks]
    store(
        path,
        dict(stage=stage, sector=sector, seed=seed, level=level, policies=policies, results=results),
    )
    print(index, stage, sector, [round(reward(r), 1) for r in results], flush=True)
    return results


def run(folder, rounds, repeats):
    folder.mkdir(exist_ok=True, parents=True)
    leaders = {s: [BASE] for s in MAPS}
    index = 0
    with ThreadPoolExecutor(4) as pool:
        for turn in range(rounds):
            for sector in MAPS:
                rng = Random(78000 + index)
                candidates = leaders[sector].copy()
                while len(candidates) < 4:
                    child = mutate(rng, rng.choice(leaders[sector]))
                    if child not in candidates:
                        candidates.append(child)
                level = ("normal", "hard", "eradication", "eradication")[turn % 4]
                results = generation(
                    pool, folder, index, sector, 78000 + index, level, candidates, "train"
                )
                order = sorted(range(4), key=lambda i: reward(results[i]), reverse=True)
                leaders[sector] = [candidates[i] for i in order[:2]]
                index += 1
                store(folder / "leaders.json", leaders)
        chosen = {}
        for sector in MAPS:
            options = [BASE, *leaders[sector]]
            scores = [[] for _ in options]
            for j in range(repeats):
                results = generation(
                    pool, folder, index, sector, 820000 + j, "eradication", options, "validation"
                )
                for i, r in enumerate(results):
                    scores[i].append(reward(r))
                index += 1
            chosen[sector] = options[max(range(len(options)), key=lambda i: mean(scores[i]))]
        store(folder / "policy.json", chosen)
        for j in range(2 * repeats):
            for sector in MAPS:
                generation(
                    pool,
                    folder,
                    index,
                    sector,
                    930000 + j,
                    "eradication",
                    [BASE, chosen[sector]],
                    "test",
                )
                index += 1
        store(folder / "done.json", dict(generations=index))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--rounds", type=int, default=32)
    p.add_argument("--repeats", type=int, default=6)
    run(**vars(p.parse_args()))
