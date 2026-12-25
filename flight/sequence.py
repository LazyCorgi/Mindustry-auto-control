"""Optimize per-objective dispatch on repeated seeds, retaining incumbent as a control."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from random import Random
from statistics import mean
from copy import deepcopy
import json
from .curriculum import generation, reward
from .search import store

TARGETS = {"perilousHarbor": 3, "extractionOutpost": 3, "overgrowth": 1}


def initial(policy, n):
    return dict(
        guns=policy["guns"],
        size=policy["size"],
        plan=[dict(rank=i, size=policy["size"], bend=policy["bend"]) for i in range(n)],
    )


def mutate(rng, policy):
    candidate = deepcopy(policy)
    plan = candidate["plan"]
    for _ in range(rng.choice([1, 1, 2, 4])):
        which = rng.choice(["size", "size", "bend", "bend", "order", "guns"])
        step = rng.choice(plan)
        if which == "order":
            rng.shuffle(plan)
        elif which == "guns":
            candidate["guns"] = rng.randrange(5)
        elif which == "size":
            step["size"] = rng.randint(4, 23)
        else:
            step["bend"] = rng.randint(-10, 10) / 10
    return candidate


def run(folder, rounds, baseline):
    folder.mkdir(parents=True, exist_ok=True)
    controls = json.loads(baseline.read_text())
    leaders = {s: [initial(controls[s], n)] for s, n in TARGETS.items()}
    index = 0
    with ThreadPoolExecutor(4) as pool:
        for turn in range(rounds):
            for sector in TARGETS:
                rng = Random(3000000 + index)
                policies = leaders[sector].copy()
                while len(policies) < 4:
                    child = mutate(rng, rng.choice(leaders[sector]))
                    if child not in policies:
                        policies.append(child)
                scores = [[] for _ in policies]
                for _ in range(2):
                    rows = generation(
                        pool, folder, index, sector, 3000000 + index, "eradication", policies, "train"
                    )
                    for i, r in enumerate(rows):
                        scores[i].append(reward(r))
                    index += 1
                order = sorted(range(4), key=lambda i: mean(scores[i]), reverse=True)
                leaders[sector] = [policies[i] for i in order[:2]]
                store(folder / "leaders.json", leaders)
        chosen = controls.copy()
        for sector in TARGETS:
            policies = [controls[sector], *leaders[sector]]
            scores = [[] for _ in policies]
            for j in range(10):
                rows = generation(
                    pool, folder, index, sector, 4000000 + j, "eradication", policies, "validation"
                )
                for i, r in enumerate(rows):
                    scores[i].append(reward(r))
                index += 1
            chosen[sector] = policies[max(range(3), key=lambda i: mean(scores[i]))]
        store(folder / "policy.json", chosen)
        for j in range(20):
            for sector in TARGETS:
                generation(
                    pool,
                    folder,
                    index,
                    sector,
                    5000000 + j,
                    "eradication",
                    [controls[sector], chosen[sector]],
                    "test",
                )
                index += 1
        store(folder / "done.json", dict(generations=index))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--rounds", type=int, default=32)
    run(**vars(parser.parse_args()))
