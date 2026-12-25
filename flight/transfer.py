"""Reuse routes discovered with a cheaper unit type in multi-wave assaults."""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from statistics import mean
from math import dist
import argparse
import json
from .assault import assault
from .search import store


def evaluate(target, route, size, seed, level, limit):
    distances = {}
    kills = set()

    def observe(o):
        for u in o["units"] + o["casualties"]:
            point = (u["x"], u["y"])
            distances[u["id"]] = min(distances.get(u["id"], 1e6), dist(point, target))
        for b in o["destroyed"]:
            kills.add(b["block"])

    result = assault("planetaryTerminal", seed, size, level, {target: route}, limit, observe)
    near = sorted(distances.values())[:size]
    result.update(
        route=route,
        closest=min(near, default=None),
        mean_best=mean(near) if near else None,
        destroyed_types=sorted(kills),
    )
    return result


def run(folder, workers):
    source = json.loads((folder / "source.json").read_text())
    target = tuple(source["layout"][0][1])
    routes = [
        [],
        source["parents"][0][0],
        [[279, 173], [148, 227], [137, 223]],
        [[207, 217], [115, 247], [19, 218], [15, 155]],
    ]
    with ThreadPoolExecutor(workers) as pool:
        for level, seed in [("eradication", 450001), ("normal", 450002)]:
            for size in (22, 16):
                tasks = {}
                for i, route in enumerate(routes):
                    path = folder / f"{seed}-{size}-{i}.json"
                    if not path.exists():
                        tasks[path] = pool.submit(evaluate, target, route, size, seed, level, 62000)
                for path, task in tasks.items():
                    store(path, task.result())
                    print(path, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--workers", type=int, default=2)
    run(**vars(p.parse_args()))
