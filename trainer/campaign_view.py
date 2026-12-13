"""Play a native campaign sector in a visible Mindustry client."""

import argparse
import fcntl
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from .campaign import CampaignClient, DefenseOptions, LAUNCH_SUPPLIES, run_sector
from .env import FileTransport, ROOT, java


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True, type=Path, help="Campaign profile directory from trainer.campaign")
    parser.add_argument("--origin", required=True)
    parser.add_argument("--sector", required=True)
    parser.add_argument("--ticks", type=int, default=300_000)
    parser.add_argument("--defense-model", type=Path, help="Service-aware parameters selected by campaign_eval")
    parser.add_argument("--all-tech", action="store_true", help="Unlock Serpulo technology in this profile")
    parser.add_argument("--launch-copper", default=LAUNCH_SUPPLIES["copper"], type=int)
    parser.add_argument("--launch-lead", default=LAUNCH_SUPPLIES["lead"], type=int)
    parser.add_argument("--launch-graphite", default=0, type=int)
    args = parser.parse_args()
    profile = args.profile.resolve()
    data = profile / "config"
    if not (data / "saves").is_dir():
        parser.error("the profile does not have any native campaign saves")
    with (profile / ".worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("stop the other campaign worker before using the profile in the desktop client")
        return run(data, args)


def run(data, args):
    mods = data / "mods"
    mods.mkdir(exist_ok=True)
    shutil.copy2(ROOT / "build/autocontrol.jar", mods)
    directory = Path(tempfile.mkdtemp(prefix="campaign-desktop-", dir=ROOT / "runtime"))
    print(f"Desktop campaign log: {directory}", flush=True)
    with (directory / "game.log").open("wb") as log:
        process = subprocess.Popen(
            [java(), "-Xmx2g", "-XX:ActiveProcessorCount=6", f"-Dmindustry.data.dir={data}",
             f"-Dautocontrol.ipc={directory}", "-Dautocontrol.campaign=true",
             "-jar", str(ROOT / ".cache/Mindustry.jar")],
            cwd=directory, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        )

    def trace(observation, actions, results):
        row = {key: observation[key] for key in (
            "name", "tick", "wave", "win_wave", "captured", "lost", "core", "built", "skipped", "queue", "last", "service_live", "networks",
        )}
        if actions:
            row.update(actions=actions, results=results)
        print(json.dumps(row), file=trace_file, flush=True)
        if actions or observation["captured"] or observation["lost"]:
            print(json.dumps(row), flush=True)

    try:
        client = CampaignClient(FileTransport(directory, process), all_tech=args.all_tech)
        if args.all_tech:
            print(json.dumps({"unlocked_technology": client.unlocked_tech}), flush=True)
        client.request("open", sector=args.origin)
        supplies = {"copper": args.launch_copper, "lead": args.launch_lead, "graphite": args.launch_graphite}
        opened = client.request("open", sector=args.sector, supplies=supplies)
        with (directory / "trace.jsonl").open("w") as trace_file:
            parameters = json.loads(args.defense_model.read_text())["parameters"] if args.defense_model else {}
            final, ready = run_sector(client, opened, args.ticks, trace, defense=DefenseOptions(**parameters))
        (directory / "result.json").write_text(json.dumps(final, ensure_ascii=False, indent=2))
        print(json.dumps({"sector": args.sector, "captured": final["captured"], "lost": final["lost"]}), flush=True)
        process.wait()
        return 0 if ready else 1
    except RuntimeError:
        if process.poll() == 0:
            print("Mindustry window closed.", flush=True)
            return 0
        raise
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
