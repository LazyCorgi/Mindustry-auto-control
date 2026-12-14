"""Send a single batch of actions to an isolated Mindustry worker."""

import argparse
from contextlib import nullcontext
import fcntl
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .campaign import CampaignClient
from .tiny import SCENARIOS, WAIT, Environment
from .transport import LocalWorker


def json_action(value):
    try:
        action = json.loads(value)
    except json.JSONDecodeError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    if not isinstance(action, dict) or not isinstance(action.get("kind"), str):
        raise argparse.ArgumentTypeError("expected a JSON object with a string kind")
    return action


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_subparsers(dest="mode", required=True)
    tiny = mode.add_parser("tiny", help="Reset and advance an exercise")
    tiny.add_argument("--scenario", choices=SCENARIOS, default="TransportTiny")
    tiny.add_argument("--seed", type=int, default=0)
    tiny.add_argument("--ticks", type=int, choices=range(1, 361), default=30, metavar="1–360")
    tiny.add_argument("--action", type=json_action, default=WAIT)
    campaign = mode.add_parser("campaign", help="Open and advance a native Serpulo sector")
    campaign.add_argument("--sector", default="groundZero")
    campaign.add_argument("--profile", type=Path, help="Campaign profile directory, defaults to a temporary profile")
    campaign.add_argument("--seed", type=int)
    campaign.add_argument("--ticks", type=int, choices=range(1, 601), default=120, metavar="1–600")
    campaign.add_argument("--action", action="append", type=json_action, default=[])
    campaign.add_argument("--save", action="store_true", help="Save after stepping an explicit profile")
    args = parser.parse_args()

    if args.mode == "tiny":
        with LocalWorker() as worker:
            env = Environment(worker, ticks=args.ticks)
            env.reset(seed=args.seed, options={"scenario": args.scenario})
            _, reward, terminated, truncated, info = env.step(args.action)
        result = {"scenario": args.scenario, "reward": reward, "terminated": terminated, "truncated": truncated, **info}
    else:
        if args.save and args.profile is None:
            parser.error("--save requires --profile")
        folder = nullcontext(args.profile) if args.profile else TemporaryDirectory(prefix="mindustry-bridge-")
        with folder as directory:
            profile = Path(directory).resolve()
            profile.mkdir(parents=True, exist_ok=True)
            with (profile / ".worker.lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    parser.error("this campaign profile already has a running controller")
                with LocalWorker(profile, campaign=True, campaign_seed=args.seed) as worker:
                    client = CampaignClient(worker)
                    client.request("open", sector=args.sector)
                    reply = client.request("step", ticks=args.ticks, actions=args.action)
                    if args.save:
                        client.request("save")
        observation = reply["observation"]
        result = {key: observation[key] for key in ("name", "tick", "wave", "core", "queue", "captured", "lost", "last")}
        result["results"] = reply["results"]
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
