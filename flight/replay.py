"""Run the selected policy or a separate paired verification batch."""

import argparse
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from .curriculum import BASE, generation
from .assault import assault
from .search import store

DEFAULT = Path(__file__).resolve().parents[1] / "exports/flight/policy.json"


def verify(folder, policies, seed, repeats):
    folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(2) as pool:
        for i, sector in enumerate(policies):
            control = dict(BASE, portable=True) if policies[sector].get("portable") else BASE
            for k in range(repeats):
                generation(
                    pool,
                    folder,
                    i * repeats + k,
                    sector,
                    seed + k,
                    "eradication",
                    [control, policies[sector]],
                    "test",
                )
    store(folder / "done.json", dict(generations=len(policies) * repeats))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--policy", type=Path, default=DEFAULT)
    p.add_argument("--seed", type=int, default=950000)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--sector")
    group.add_argument("--verify", type=Path)
    p.add_argument("--repeats", type=int, default=12)
    p.add_argument("--trace", type=Path, help="New JSONL file for a single sector replay")
    args = p.parse_args()
    if args.verify and args.trace:
        p.error("--trace requires --sector")
    if args.repeats < 1:
        p.error("--repeats must be positive")
    policies = json.loads(args.policy.read_text())
    if args.verify:
        verify(args.verify, policies, args.seed, args.repeats)
    elif args.sector in policies:
        if args.trace:
            args.trace.parent.mkdir(parents=True, exist_ok=True)
        with args.trace.open("x") if args.trace else nullcontext() as stream:
            print(json.dumps(assault(args.sector, args.seed, log=stream, **policies[args.sector])))
    else:
        p.error("No trained policy for this sector")
