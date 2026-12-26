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
    if "reserve" in policy:
        candidate["guns"] = 0
        if rng.random() < 0.3:
            candidate["reserve"] = rng.choice([5, 6, 8, 10, 12, 14])
    return candidate


def run(folder, rounds, baseline, fortify=False):
    folder.mkdir(parents=True, exist_ok=True)
    controls = json.loads(baseline.read_text())
    targets = {"perilousHarbor": 3} if fortify else TARGETS
    offset = 10000000 if fortify else 0
    leaders = {s: [initial(controls[s], n)] for s, n in targets.items()}
    if fortify:
        for key, group in leaders.items():
            group[0].update(guns=0, reserve=8)
            other = deepcopy(group[0])
            for step, n, bend in zip(other["plan"], [8, 14, 15], [0, -0.7, 0.4]):
                step.update(size=n, bend=bend)
            group.append(other)
    index = 0
    with ThreadPoolExecutor(4) as pool:
        for turn in range(rounds):
            for sector in targets:
                rng = Random(offset + 3000000 + index)
                policies = leaders[sector].copy()
                while len(policies) < 4:
                    child = mutate(rng, rng.choice(leaders[sector]))
                    if child not in policies:
                        policies.append(child)
                scores = [[] for _ in policies]
                for _ in range(2):
                    rows = generation(
                        pool,
                        folder,
                        index,
                        sector,
                        offset + 3000000 + index,
                        "eradication",
                        policies,
                        "train",
                    )
                    for i, r in enumerate(rows):
                        scores[i].append(reward(r))
                    index += 1
                order = sorted(range(4), key=lambda i: mean(scores[i]), reverse=True)
                leaders[sector] = [policies[i] for i in order[:2]]
                store(folder / "leaders.json", leaders)
        chosen = controls.copy()
        for sector in targets:
            policies = [controls[sector], *leaders[sector]]
            scores = [[] for _ in policies]
            for j in range(10):
                rows = generation(
                    pool,
                    folder,
                    index,
                    sector,
                    offset + 4000000 + j,
                    "eradication",
                    policies,
                    "validation",
                )
                for i, r in enumerate(rows):
                    scores[i].append(reward(r))
                index += 1
            chosen[sector] = policies[max(range(3), key=lambda i: mean(scores[i]))]
        store(folder / "policy.json", chosen)
        for j in range(20):
            for sector in targets:
                generation(
                    pool,
                    folder,
                    index,
                    sector,
                    offset + 5000000 + j,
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
    parser.add_argument("--fortify", action="store_true")
    run(**vars(parser.parse_args()))
