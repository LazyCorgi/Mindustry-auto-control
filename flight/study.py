"""Re-run a paired or multi-arm experiment using its saved game inputs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
from statistics import mean

from .evidence import summarize
from .report import batches
from .search import store
from .settle import play


def report(data):
    first = data[0]
    arms = first["arms"]
    seen = set()
    for b in data:
        if b["arms"] != arms or b["seed"] in seen or len(b["results"]) != len(arms):
            raise ValueError("inconsistent batch")
        seen.add(b["seed"])
        for r, ref in zip(b["results"], first["results"]):
            if r["seed"] != b["seed"] or any(
                r[k] != ref[k] for k in ("difficulty", "policy", "sector")
            ):
                raise ValueError("unpaired run or changing policy")
    results = {}
    for key, rows in zip(arms, zip(*(b["results"] for b in data))):
        stats = summarize(rows)
        stats.update(
            mean_sent=round(mean(r["sent"] for r in rows), 2),
            dispatched=sum(bool(r["sent"]) for r in rows),
            outer_started=sum(r.get("outer_tick") is not None for r in rows),
        )
        if all("damage" in r for r in rows):
            stats["max_core_damage"] = max(r["damage"] for r in rows)
        results[key] = stats
    return results


def archive(folder, out, arms, limit, count):
    data = [
        dict(json.loads(p.read_text()), arms=arms, limit=limit) for p in sorted(folder.glob("*.json"))
    ]
    if len(data) != count:
        raise ValueError("incomplete experiment")
    summary = report(data)
    out.mkdir(parents=True)
    lines = "".join(json.dumps(b, separators=(",", ":")) + "\n" for b in data)
    (out / "episodes.jsonl.gz").write_bytes(gzip.compress(lines.encode(), mtime=0))
    store(out / "summary.json", summary)


def replay(source, out, workers):
    data = list(batches(source / "episodes.jsonl.gz"))
    report(data)
    out.mkdir(parents=True)
    with ThreadPoolExecutor(workers) as pool:
        for i, b in enumerate(data):
            jobs = [
                pool.submit(play, r["sector"], r["seed"], r["policy"], b["limit"], r["difficulty"])
                for r in b["results"]
            ]
            store(out / f"{i:04}.json", dict(b, results=[j.result() for j in jobs]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    replay(**vars(args))
