"""Compare equal post-capture time with and without extending the network."""

import argparse
import json
from pathlib import Path
from .replay import DEFAULT
from .search import store
from .settle import play


def run(out, sector, seed, repeats, after):
    out.mkdir(parents=True)
    policy = json.loads(DEFAULT.read_text())[sector]
    for i in range(repeats):
        rows = [
            play(sector, seed + i, policy, limit=220000, after=after, expand_after=enabled)
            for enabled in (False, True)
        ]
        store(out / f"{i:04}.json", dict(seed=seed + i, sector=sector, after=after, results=rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--sector", default="fungalPass")
    parser.add_argument("--seed", type=int, default=4600000)
    parser.add_argument("--repeats", type=int, default=12)
    parser.add_argument("--after", type=int, default=40000)
    args = parser.parse_args()
    if min(args.after, args.repeats) < 1:
        parser.error("budgets must be positive")
    run(**vars(args))
