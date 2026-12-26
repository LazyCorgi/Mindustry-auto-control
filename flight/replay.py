"""Run the selected policy or a separate paired verification batch."""

import argparse
from contextlib import contextmanager, nullcontext
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from game_bridge.transport import FileTransport, start_desktop
from .curriculum import BASE, generation
from .assault import assault
from .search import store

DEFAULT = Path(__file__).resolve().parents[1] / "exports/flight/policy.json"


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


def verify(folder, policies, seed, repeats, limit=48000):
    folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(2) as pool:
        for i, sector in enumerate(policies):
            control = dict(BASE, limit=limit)
            if policies[sector].get("portable"):
                control["portable"] = True
            selected = dict(policies[sector], limit=limit)
            for k in range(repeats):
                generation(
                    pool,
                    folder,
                    i * repeats + k,
                    sector,
                    seed + k,
                    "eradication",
                    [control, selected],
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
    p.add_argument("--desktop", type=Path, help="New directory for a visible replay")
    p.add_argument("--limit", type=int, default=48000, help="Maximum simulated ticks per episode")
    args = p.parse_args()
    if args.limit < 1:
        p.error("--limit must be positive")
    if args.verify and args.trace:
        p.error("--trace requires --sector")
    if args.verify and args.desktop:
        p.error("--desktop requires --sector")
    if args.repeats < 1:
        p.error("--repeats must be positive")
    policies = json.loads(args.policy.read_text())
    if args.verify:
        verify(args.verify, policies, args.seed, args.repeats, args.limit)
    elif args.sector in policies:
        if args.desktop and args.desktop.exists():
            p.error("--desktop requires a new directory")
        if args.desktop and not args.trace:
            args.trace = args.desktop / "trace.jsonl"
        with desktop(args.desktop, args.seed) if args.desktop else nullcontext() as transport:
            if args.trace:
                args.trace.parent.mkdir(parents=True, exist_ok=True)
            with args.trace.open("x") if args.trace else nullcontext() as stream:
                print(
                    json.dumps(
                        assault(
                            args.sector,
                            args.seed,
                            log=stream,
                            transport=transport,
                            **dict(policies[args.sector], limit=args.limit),
                        )
                    ),
                    flush=True,
                )
    else:
        p.error("No trained policy for this sector")
