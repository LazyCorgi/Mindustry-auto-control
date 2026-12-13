"""Measure complete ProductionTiny episodes across isolated headless workers."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import statistics
import time
from pathlib import Path

from .env import Environment, LocalWorker
from .run import episode, policy_for


def play_batch(start, count):
    with LocalWorker() as worker:
        env = Environment(worker)
        episodes = [episode(env, "ProductionTiny", seed, policy_for("planner", seed))
                    for seed in range(start, start + count)]
        status = Path(f"/proc/{worker.process.pid}/status").read_text()
        peak_kib = int(next(line for line in status.splitlines() if line.startswith("VmHWM:")).split()[1])
        return episodes, peak_kib


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", nargs="+", type=int, default=[1, 2, 4])
    parser.add_argument("--episodes", type=int, default=128)
    args = parser.parse_args()
    for workers in args.workers:
        if not 1 <= workers <= args.episodes:
            parser.error("each worker count must be positive and at most the episode count")
        started = time.perf_counter()
        batch_size, remainder = divmod(args.episodes, workers)
        batches = []
        start = 2000
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for worker in range(workers):
                count = batch_size + (worker < remainder)
                batches.append(pool.submit(play_batch, start, count))
                start += count
            results = [batch.result() for batch in batches]
        elapsed = time.perf_counter() - started
        episodes = [row for group, _ in results for row in group]
        print(json.dumps({
            "workers": workers, "episodes": len(episodes), "wall_seconds": round(elapsed, 3),
            "successes": sum(row["success"] for row in episodes),
            "ticks_per_second": round(sum(row["tick"] for row in episodes) / elapsed),
            "decisions_per_second": round(sum(row["steps"] for row in episodes) / elapsed),
            "peak_java_mib": [round(kib / 1024, 1) for _, kib in results],
            "median_reset_ms": round(statistics.median(row["reset_ms"] for row in episodes), 3),
            "median_planning_ms": round(statistics.median(row["setup_ms"] for row in episodes), 3),
        }), flush=True)


if __name__ == "__main__":
    main()
