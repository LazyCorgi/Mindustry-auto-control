"""Run the selected policy or a separate paired verification batch."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from .curriculum import BASE, generation
from .assault import assault

DEFAULT = Path(__file__).resolve().parents[1] / "exports/flight/assault01/policy.json"


def verify(folder, policies, seed, repeats):
    folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(2) as pool:
        for i, sector in enumerate(policies):
            for k in range(repeats):
                generation(
                    pool,
                    folder,
                    i * repeats + k,
                    sector,
                    seed + k,
                    "eradication",
                    [BASE, policies[sector]],
                    "test",
                )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--policy", type=Path, default=DEFAULT)
    p.add_argument("--seed", type=int, default=950000)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--sector")
    group.add_argument("--verify", type=Path)
    p.add_argument("--repeats", type=int, default=12)
    args = p.parse_args()
    policies = json.loads(args.policy.read_text())
    if args.verify:
        verify(args.verify, policies, args.seed, args.repeats)
    elif args.sector in policies:
        print(json.dumps(assault(args.sector, args.seed, **policies[args.sector])))
    else:
        p.error("No trained policy for this sector")
