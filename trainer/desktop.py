"""Run the controller in a visible, isolated Mindustry desktop instance."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from .env import Environment, FileTransport, ROOT, WAIT, java
from .planner import Planner
from .run import episode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scenario", default="ProductionTiny", choices=["ProductionTiny", "TransportTiny"])
    parser.add_argument("--model", help="Use a trained Q policy for TransportTiny")
    args = parser.parse_args()
    if args.model and args.scenario != "TransportTiny":
        parser.error("--model requires --scenario TransportTiny")
    make_policy = lambda obs: Planner(obs).choose
    if args.model:
        from .learn import load_policy
        make_policy = load_policy(args.model)

    runtime = ROOT / "runtime"
    runtime.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="desktop-", dir=runtime))
    mods = directory / "mods"
    mods.mkdir()
    ipc = directory / "ipc"
    ipc.mkdir()
    shutil.copy2(ROOT / "build/autocontrol.jar", mods)
    with (directory / "game.log").open("wb") as log:
        process = subprocess.Popen(
            [java(), "-Xmx1g", "-XX:ActiveProcessorCount=4", f"-Dmindustry.data.dir={directory}",
             f"-Dautocontrol.ipc={ipc}", "-jar", str(ROOT / ".cache/Mindustry.jar")],
            cwd=directory, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    print(f"Mindustry PID {process.pid}, log {directory / 'game.log'}", flush=True)

    def report(action, obs, info):
        if action != WAIT:
            print(f"tick {obs['tick']}: {action['block']} ({action['x']}, {action['y']}) "
                  f"rotation {action['rotation']} {info['action_result']}", flush=True)

    env = Environment(FileTransport(ipc, process), ticks=24)
    result = episode(env, args.scenario, args.seed, make_policy, report)
    (directory / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result), flush=True)
    env.request("close")
    try:
        process.wait()
    except KeyboardInterrupt:
        process.terminate()
        process.wait()
    return 0 if result["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
