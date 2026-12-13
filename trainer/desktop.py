"""Run the controller in a visible, isolated Mindustry desktop instance."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from .env import SCENARIOS, Environment, FileTransport, ROOT, WAIT, java
from .run import episode, policy_for


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--scenario", default="ProductionTiny", choices=SCENARIOS)
    models = parser.add_mutually_exclusive_group()
    models.add_argument("--model", help="Load the trained model for the selected curriculum")
    models.add_argument("--profile", help="Directory containing the CPU policy bundle")
    args = parser.parse_args()
    make_policy = policy_for("planner", args.seed)
    if args.profile:
        from .deploy import CpuProfile
        make_policy = CpuProfile(args.profile).choose_for
    if args.model:
        if args.scenario == "TransportTiny":
            from .learn import load_policy
        elif args.scenario in ("SiliconTiny", "RepairTiny"):
            from .construction import load_policy
        elif args.scenario in ("DefenseTiny", "JointTiny"):
            from .dispatch import load_policy
        else:
            parser.error("--model requires TransportTiny, SiliconTiny, RepairTiny, DefenseTiny or JointTiny")
        model_policy = load_policy(args.model)
        if args.scenario == "JointTiny":
            from .tactics import joint_policy
            make_policy = lambda obs: joint_policy(obs, model_policy)
        else:
            make_policy = model_policy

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
            print(f"tick {obs['tick']}: {action} {info['action_result']}", flush=True)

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
