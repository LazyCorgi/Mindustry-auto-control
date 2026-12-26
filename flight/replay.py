"""Run the selected policy or a separate paired verification batch."""

import argparse
from contextlib import contextmanager, nullcontext
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from game_bridge.transport import FileTransport, start_desktop
from .settle import play
from .search import store

DEFAULT = Path(__file__).resolve().parents[1] / "exports/settle/policy.json"


@contextmanager
def desktop(directory, seed):
    directory.mkdir(parents=True)
    ipc = directory / "ipc"
    process = start_desktop(
        directory / "profile", ipc, directory / "game.log", campaign=True, campaign_seed=seed
    )
    try:
        yield FileTransport(ipc, process)
        # Leave the window open for inspection until the player closes it.
        process.wait()
    except BaseException:
        if process.poll() is None:
            process.terminate()
        process.wait()
        raise


def verify(folder, policies, seed, repeats, limit, difficulty):
    folder.mkdir(parents=True)
    with ThreadPoolExecutor(2) as pool:
        for sector, policy in policies.items():
            for i in range(repeats):
                jobs = [
                    pool.submit(play, sector, seed + i, p, limit, difficulty)
                    for p in [dict(policy, outer=0), policy]
                ]
                rows = [job.result() for job in jobs]
                store(
                    folder / f"{sector}-{i:04d}.json", dict(sector=sector, seed=seed + i, results=rows)
                )


def main():
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--sector")
    group.add_argument("--verify", type=Path)
    p.add_argument("--policy", type=Path, default=DEFAULT)
    p.add_argument("--limit", type=int, default=220000)
    p.add_argument("--after", type=int, default=0, help="Additional industrial ticks after capture")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--difficulty", choices=["normal", "hard", "eradication"], default="eradication")
    p.add_argument("--repeats", type=int, default=12)
    p.add_argument("--desktop", type=Path)
    p.add_argument("--trace", type=Path)
    args = p.parse_args()
    if args.after < 0 or args.after and args.verify:
        p.error("--after requires a single sector and nonnegative ticks")
    if min(args.limit, args.repeats) < 1:
        p.error("budgets must be positive")
    policies = json.loads(args.policy.read_text())
    if args.verify:
        if args.desktop or args.trace:
            p.error("--desktop and --trace require --sector")
        return verify(args.verify, policies, args.seed, args.repeats, args.limit, args.difficulty)
    if args.desktop and args.desktop.exists():
        p.error("--desktop requires a new directory")
    if args.desktop and not args.trace:
        args.trace = args.desktop / "trace.jsonl"
    with desktop(args.desktop, args.seed) if args.desktop else nullcontext() as transport:
        if args.trace:
            args.trace.parent.mkdir(parents=True, exist_ok=True)
        with args.trace.open("x") if args.trace else nullcontext() as log:
            result = play(
                args.sector,
                args.seed,
                policies.get(args.sector, {}),
                args.limit,
                args.difficulty,
                log,
                transport,
                after=args.after,
            )
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
