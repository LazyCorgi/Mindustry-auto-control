"""Apply one unmodified workshop policy across the six selected attack sectors."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import json

from .curriculum import evaluate
from .search import store

SECTORS = (
    "infestedCanyons",
    "navalFortress",
    "extractionOutpost",
    "fungalPass",
    "overgrowth",
    "perilousHarbor",
)
PORTABLE = dict(size=10, portable=True, reserve=6)


def run(folder, seed, repeats):
    folder.mkdir(exist_ok=True, parents=True)
    settings = dict(seed=seed, repeats=repeats, policy=PORTABLE, sectors=list(SECTORS))
    path = folder / "settings.json"
    if path.exists() and json.loads(path.read_text()) != settings:
        raise ValueError("settings changed since checkpoint")
    store(path, settings)
    with ThreadPoolExecutor(2) as pool:
        for i in range(repeats):
            jobs = {}
            for j, sector in enumerate(SECTORS):
                path = folder / f"{i * len(SECTORS) + j:06d}.json"
                if not path.exists():
                    jobs[path] = pool.submit(evaluate, sector, seed + i, "eradication", PORTABLE)
            for path, job in jobs.items():
                row = job.result()
                store(path, dict(stage="transfer", sector=row["sector"], results=[row]))
                print(path, row.get("captured"), row.get("error", ""), flush=True)
    store(folder / "done.json", dict(generations=len(SECTORS) * repeats))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--seed", type=int, default=9200000)
    p.add_argument("--repeats", type=int, default=12)
    run(**vars(p.parse_args()))
