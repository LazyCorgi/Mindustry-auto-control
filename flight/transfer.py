"""Apply a fixed learned perimeter unchanged to other wave maps and difficulties."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from .evolve import evaluate
from .search import store
from .replay import DEFAULT


def run(folder, policy, sectors, repeats, seed, workers, limit):
    folder.mkdir(parents=True)
    jobs = [
        dict(sector=s, seed=seed + i, policy=policy, limit=limit, difficulty=d)
        for i in range(repeats)
        for d in ("eradication", "hard", "normal")
        for s in sectors
    ]
    with ThreadPoolExecutor(workers) as pool:
        for i, r in enumerate(pool.map(evaluate, jobs)):
            store(folder / f"{i:06d}.json", dict(results=[r]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("sectors", nargs="+")
    parser.add_argument("--policy", type=Path, default=DEFAULT)
    parser.add_argument("--seed", type=int, default=4400000)
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--limit", type=int, default=175000)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if min(args.limit, args.repeats, args.workers) < 1:
        parser.error("positive budgets required")
    args.policy = json.loads(args.policy.read_text())["frozenForest"]
    run(**vars(args))
