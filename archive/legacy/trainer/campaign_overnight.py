"""Run a wall-clock-budgeted, resumable search on native campaign checkpoints."""

import argparse
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict, replace
import fcntl
import hashlib
from itertools import count, product
import json
from pathlib import Path
import random
import shutil
import time

from game_bridge.campaign import CampaignClient
from game_bridge.transport import ROOT, LocalWorker

from .campaign import DefenseOptions
from .campaign_eval import CANDIDATES, replicate, report, scenario_spec


PHASES = ("search", "refine", "holdout")
CONTROLS = ("baseline", "supply", "feedback")
SPACE = {
    "copper_target": (0.8, 1.15, 1.45, 1.9, 2.4),
    "expansion_batch": (2, 3, 4, 5),
    "power_margin": (1.05, 1.15, 1.3, 1.45),
    "late_copper_reserve": (280, 420, 560, 720),
    "copper_drills": (6, 8, 10, 13),
    "shore_battery": (10, 14, 20, 26),
    "shore_duos": (24, 32, 42, 50),
    "shore_arcs": (6, 9, 13),
    "shore_walls": (18, 26, 34),
    "shore_generators": (3, 4, 5),
    "shore_scatter": (5, 7, 10, 13),
    "coastal_hails": (5, 8, 12, 16),
    "midgame_duos": (16, 22, 30, 38),
    "midgame_barriers": (8, 10, 14, 18),
    "shore_barriers": (12, 18, 24, 30),
}


def write_json(path, document):
    staging = path.with_suffix(".tmp")
    staging.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    staging.replace(path)


def copy_inputs(directory, split, configs):
    for index, (sector, source) in enumerate(configs):
        target = directory / "inputs" / split / f"{index:02d}-{source.parent.name}" / "config"
        shutil.copytree(source / "saves", target / "saves")
        for file in source.glob("settings*"):
            if file.is_file():
                shutil.copy2(file, target)
        with LocalWorker(target.parent, campaign=True) as worker:
            client = CampaignClient(worker)
            stage = next((s for s in client.request("describe")["sectors"] if s["name"] == sector), None)
            if not stage or not stage["saved"] or stage["captured"]:
                raise ValueError(f"{source.parent.name}: expected an uncaptured save for {sector}")
            opened = client.request("open", sector=sector)
        obs = opened["observation"]
        save = target / "saves" / f"sector-serpulo-{stage['id']}.msav"
        if obs["lost"] or not obs["core"] or obs["win_wave"] <= 0:
            raise ValueError(f"{source.parent.name}: expected a playable wave-defense checkpoint for {sector}")
        yield {
            "sector": sector, "profile": str(target.parent.relative_to(directory)),
            "sha256": hashlib.sha256(save.read_bytes()).hexdigest(), "initial_wave": obs["wave"],
            "budget": {item: obs["stock"][item] for item in ("copper", "lead", "graphite")},
            "map_size": [len(opened["map"]["terrain"][0]), len(opened["map"]["terrain"])],
        }


def prepare(args):
    directory = args.run.resolve()
    directory.mkdir(parents=True)
    training = list(copy_inputs(directory, "training", args.train))
    holdout = list(copy_inputs(directory, "holdout", args.validate))
    hashes = [s["sha256"] for s in training + holdout]
    if len(hashes) != len(set(hashes)):
        raise ValueError("Starting saves must be distinct across the training and holdout sets")
    code = directory / "code"
    for package in ("trainer", "game_bridge"):
        shutil.copytree(ROOT / package, code / package, ignore=shutil.ignore_patterns("__pycache__"))
    (code / "build").mkdir()
    (code / ".cache").mkdir()
    shutil.copy2(ROOT / "build/autocontrol.jar", code / "build")
    shutil.copy2(ROOT / ".cache/server-release.jar", code / ".cache")
    jdk = ROOT / ".cache/jdk"
    if jdk.is_dir():
        (code / ".cache/jdk").symlink_to(jdk.resolve(), target_is_directory=True)
    write_json(directory / "plan.json", {
        "hours": args.hours, "workers": args.workers, "ticks": args.ticks, "candidates": args.candidates,
        "phase_shares": [0.50, 0.2857142857, 0.2142857143],
        "training": training, "holdout": holdout, "sampling_seed": 874241,
        "engine_sha256": hashlib.sha256((code / ".cache/server-release.jar").read_bytes()).hexdigest(),
        "mod_sha256": hashlib.sha256((code / "build/autocontrol.jar").read_bytes()).hexdigest(),
    })
    print(directory, flush=True)


def initial_policies(size, seed):
    policies = dict(CANDIDATES)
    rng = random.Random(seed)
    while len(policies) < size:
        candidate = replace(CANDIDATES["feedback"], **{name: rng.choice(values) for name, values in SPACE.items()})
        if candidate not in policies.values():
            policies[f"search-{len(policies):03d}"] = candidate
    return policies


def refine_policies(previous, ordered, seed):
    rng = random.Random(seed + 1)
    parents = [name for name in ordered if name not in CONTROLS][:8] or ["capacity", "steady"]
    policies = {name: previous[name] for name in (*CONTROLS, *parents)}
    for name in parents:
        parent = previous[name]
        for _ in range(3):
            edits = rng.sample(tuple(SPACE), 3)
            child = replace(parent, **{key: rng.choice(SPACE[key]) for key in edits})
            if child not in policies.values():
                policies[f"refine-{len(policies):03d}"] = child
    return policies


def job_key(row):
    return row["phase"], row["variant"], row["checkpoint"], row["seed"], row["all_tech"]


def job_stream(phase, policies, starts):
    seed_base = {"search": 100_000, "refine": 400_000, "holdout": 700_000}[phase]
    # A round pairs every candidate on the same checkpoint, RNG stream and tech regime.
    for seed in count(seed_base):
        for checkpoint, all_tech, variant in product(starts, (False, True), policies):
            yield {"phase": phase, "variant": variant, "checkpoint": checkpoint["profile"],
                   "seed": seed, "all_tech": all_tech}, checkpoint


def matched_report(phase, policies, journal):
    groups = defaultdict(dict)
    for row in journal:
        if row["phase"] == phase and row["variant"] in policies:
            groups[row["checkpoint"], row["seed"], row["all_tech"]][row["variant"]] = row
    complete = [group for group in groups.values() if group.keys() == policies.keys() and
                all("error" not in row for row in group.values())]
    by_variant = {name: [group[name] for group in complete] for name in policies}
    scores = {name: report(rows) for name, rows in by_variant.items() if rows}
    ranked = sorted(scores, key=lambda name: (scores[name]["capture"], scores[name]["score"]), reverse=True)
    breakdown = defaultdict(list)
    for name, rows in by_variant.items():
        for row in rows:
            breakdown[name, row["checkpoint"], row["scenario"], row["all_tech"]].append(row)
    return {"paired_conditions": len(complete), "ranking": ranked, "scores": scores,
            "by_checkpoint_and_technology": [
                {"variant": name, "checkpoint": checkpoint, "scenario": sector, "all_tech": tech, **report(rows)}
                for (name, checkpoint, sector, tech), rows in sorted(breakdown.items())
            ]}


def read_journal(path):
    if not path.exists():
        return {}
    rows = {}
    with path.open("r+b") as file:
        while line := file.readline():
            if not line.endswith(b"\n"):
                file.seek(-len(line), 1)
                file.truncate()
                break
            row = json.loads(line)
            rows[job_key(row)] = row
    return rows


def run_phase(pool, phase, policies, starts, end, directory, plan, rows, append, publish):
    pending = {}
    tasks = (job for job in job_stream(phase, policies, starts) if job_key(job[0]) not in rows)
    last_update = 0.0

    def submit(job, attempt):
        fields, start = job
        root = directory / start["profile"] / "config"
        future = pool.submit(replicate, root, start["sector"], fields["variant"], fields["seed"],
                             plan["ticks"], fields["all_tech"], policies[fields["variant"]])
        pending[future] = job, attempt, time.monotonic()

    while pending or time.time() < end:
        while len(pending) < plan["workers"] and time.time() < end:
            submit(next(tasks), 1)
        if not pending:
            break
        done, _ = wait(pending, timeout=10, return_when=FIRST_COMPLETED)
        for future in done:
            job, attempt, started = pending.pop(future)
            fields, start = job
            try:
                result = future.result()
                if result["save_sha256"] != start["sha256"]:
                    raise RuntimeError("Starting save changed")
            except Exception as error:
                if attempt < 2 and time.time() < end:
                    submit(job, attempt + 1)
                    continue
                result = {"scenario": start["sector"], "error": str(error)[-2000:]}
            row = {**result, **fields, "wall_seconds": round(time.monotonic() - started, 2)}
            rows[job_key(row)] = row
            print(json.dumps(row, ensure_ascii=False), file=append, flush=True)
        if time.monotonic() - last_update >= 60:
            publish(phase, policies, len(pending))
            last_update = time.monotonic()


def execute(directory):
    plan = json.loads((directory / "plan.json").read_text())
    clock = directory / "clock.json"
    if not clock.exists():
        write_json(clock, {"start": time.time()})
    start = json.loads(clock.read_text())["start"]
    budget_seconds = plan["hours"] * 3600
    path = directory / "episodes.jsonl"
    rows = read_journal(path)
    seed = plan["sampling_seed"]
    policies = initial_policies(plan["candidates"], seed)
    phases = {}
    current = None

    def publish(phase, options, active):
        progress = matched_report(phase, options, rows.values()) if phase else {}
        status = {
            "phase": phase or "complete", "start": start, "deadline": start + budget_seconds,
            "heartbeat": time.time(), "completed": sum("error" not in row for row in rows.values()),
            "failed": sum("error" in row for row in rows.values()), "active": active,
            "previous_phases": phases, "current_phase": progress,
        }
        write_json(directory / "status.json", status)

    with path.open("a", buffering=1) as append, ProcessPoolExecutor(max_workers=plan["workers"]) as pool:
        elapsed_share = 0
        for phase, share in zip(PHASES, plan["phase_shares"]):
            current = phase
            cohort = directory / f"{phase}-policies.json"
            if cohort.exists():
                policies = {name: DefenseOptions(**params) for name, params in json.loads(cohort.read_text()).items()}
            elif phase == "refine":
                policies = refine_policies(policies, phases["search"]["ranking"], seed)
            elif phase == "holdout":
                selected = [name for name in phases["refine"]["ranking"] if name not in CONTROLS][:3]
                if not selected:
                    selected = ["capacity"] if "capacity" in policies else [next(n for n in policies if n not in CONTROLS)]
                policies = {name: policies[name] for name in (*CONTROLS, *selected)}
            write_json(cohort, {name: asdict(options) for name, options in policies.items()})
            elapsed_share += share
            starts = plan["holdout"] if phase == "holdout" else plan["training"]
            end = start + budget_seconds * elapsed_share
            publish(current, policies, 0)
            run_phase(pool, phase, policies, starts, end, directory, plan, rows, append, publish)
            phases[phase] = matched_report(phase, policies, rows.values())
    validation = phases["holdout"]
    model = {"parameters": asdict(policies["feedback"]), "variant": "feedback", "promoted": False}
    if validation["ranking"]:
        winner = validation["ranking"][0]
        best = validation["scores"][winner]
        default = validation["scores"]["feedback"]
        if best["capture"] > default["capture"] and winner not in CONTROLS:
            model.update(parameters=asdict(policies[winner]), variant=winner, promoted=True)
    write_json(directory / "result.json", {**model, "phases": phases})
    publish(None, {}, 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("prepare")
    setup.add_argument("--run", type=Path, required=True)
    setup.add_argument("--train", type=scenario_spec, action="append", required=True)
    setup.add_argument("--validate", type=scenario_spec, action="append", required=True)
    setup.add_argument("--hours", type=float, default=14)
    setup.add_argument("--workers", type=int, default=12)
    setup.add_argument("--ticks", type=int, default=350_000)
    setup.add_argument("--candidates", type=int, default=53)
    run = commands.add_parser("run")
    run.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        if not 0 < args.hours <= 48 or not 1 <= args.workers <= 16 or not 5 <= args.candidates <= 100:
            parser.error("hours must be in (0, 48], workers in 1–16 and candidates in 5–100")
        prepare(args)
    else:
        directory = args.run.resolve()
        with (directory / ".run.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            execute(directory)


if __name__ == "__main__":
    main()
