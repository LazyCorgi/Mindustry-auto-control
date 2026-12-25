"""Select a service-aware defense policy over original campaign maps."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from game_bridge.campaign import CampaignClient
from game_bridge.transport import LocalWorker

from .campaign import DefenseOptions, run_sector

DEFAULT = DefenseOptions()
CANDIDATES = {
    "baseline": replace(DEFAULT, feedback=False, routing_repair=False),
    "supply": replace(DEFAULT, routing_repair=False),
    "feedback": DEFAULT,
    "capacity": replace(DEFAULT, copper_target=1.45, expansion_batch=4, power_margin=1.3),
    "steady": replace(DEFAULT, copper_target=0.85, expansion_batch=2, power_margin=1.45, late_copper_reserve=560),
}


def replicate(source, sector, name, seed, ticks, all_tech=False, defense=None):
    with tempfile.TemporaryDirectory(prefix="serpulo-eval-") as folder:
        root = Path(folder)
        data = root / "config"
        shutil.copytree(source / "saves", data / "saves")
        for settings in source.glob("settings*"):
            if settings.is_file():
                shutil.copy2(settings, data)
        with LocalWorker(root, campaign=True, campaign_seed=seed) as worker:
            client = CampaignClient(worker, all_tech=all_tech)
            opened = client.request("open", sector=sector)
            initial = opened["observation"]
            if initial["captured"]:
                raise RuntimeError(f"Evaluation requires an uncaptured native save, {sector} is already captured")
            final, _ = run_sector(client, opened, ticks, lambda *_: None, defense=defense or CANDIDATES[name])
    native_file = source / "saves" / f"sector-serpulo-{initial['id']}.msav"
    return {
        "profile": source.parent.name, "scenario": sector, "variant": name, "seed": seed, "all_tech": all_tech,
        "save_sha256": hashlib.sha256(native_file.read_bytes()).hexdigest(),
        "initial_tick": initial["tick"],
        **{key: final[key] for key in ("captured", "lost", "wave", "win_wave", "tick", "core", "built", "skipped", "service")},
    }


def score(row):
    got = row["service"]
    inputs = got["core_input_per_second"]
    productive_input = (5 * min(inputs["copper"], 5) + 4 * min(inputs["lead"], 2)
                        + 10 * sum(min(inputs[item], .6) for item in ("graphite", "silicon", "titanium", "metaglass")))
    service = (productive_input - 8 * got["copper_deficit_fraction"]
               - 2.5 * min(got["blocked_drills"], 6) - 3 * min(got["blocked_factories"], 4)
               - 16 * got["dry_turret_fraction"] - 18 * got["power_shortfall_fraction"]
               - 9 * got["low_copper_fraction"])
    return 100 * row["captured"] + 46 * row["wave"] / max(1, row["win_wave"]) + service


def mean(scores):
    return sum(scores) / len(scores)


def report(rows):
    return {
        "capture": sum(row["captured"] for row in rows),
        "episodes": len(rows),
        "wave_fraction": round(mean([row["wave"] / max(1, row["win_wave"]) for row in rows]), 3),
        "score": round(mean(list(map(score, rows))), 3),
        **{field: round(mean([row["service"][field] for row in rows]), 3) for field in (
            "copper_per_second", "dry_turret_fraction", "power_shortfall_fraction", "low_copper_fraction",
            "blocked_drills", "blocked_factories", "copper_deficit_fraction",
        )},
        "core_input_per_second": {
            item: round(mean([row["service"]["core_input_per_second"][item] for row in rows]), 3)
            for item in rows[0]["service"]["core_input_per_second"]
        },
    }


def scenario_spec(text):
    sector, separator, directory = text.partition("=")
    source = Path(directory).resolve() / "config"
    if not separator or not sector or not (source / "saves").is_dir():
        raise argparse.ArgumentTypeError("supply sector=profile_path with native saves")
    return sector, source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=scenario_spec, action="append", required=True)
    parser.add_argument("--validate", type=scenario_spec, action="append", required=True)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--seeds", type=int, default=3, help="Independent random streams per scenario and variant")
    parser.add_argument("--ticks", type=int, default=310000)
    parser.add_argument("--output", type=Path, default=Path("runs/campaign-defense.json"))
    parser.add_argument("--all-tech", action="store_true", help="Unlock Serpulo technology in each cloned profile")
    args = parser.parse_args()
    if not 1 <= args.workers <= 12 or not 1 <= args.seeds <= 16:
        parser.error("workers must be in 1–12 and seeds in 1–16")
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def evaluate(pool, split, stages, names, seeds):
        groups = defaultdict(list)
        pending = [pool.submit(replicate, source, sector, name, seed, args.ticks, args.all_tech)
                   for name in names for sector, source in stages for seed in seeds]
        for future in pending:
            row = future.result()
            groups[row["variant"]].append(row)
            print(json.dumps({"split": split, **row}), file=trace, flush=True)
        return dict(groups)

    with ProcessPoolExecutor(max_workers=args.workers) as pool, args.output.with_suffix(".jsonl").open("w") as trace:
        training = evaluate(pool, "train", args.train, CANDIDATES, range(17, 17 + args.seeds))
        scores = {name: report(rows) for name, rows in training.items()}
        winner = max(scores, key=lambda name: scores[name]["score"])
        validation = evaluate(pool, "validation", args.validate, tuple(dict.fromkeys(("baseline", winner, "feedback"))),
                              range(101, 101 + args.seeds))

    model = {"variant": winner, "all_tech": args.all_tech, "parameters": asdict(CANDIDATES[winner]), "train": scores,
             "validation": {name: report(rows) for name, rows in validation.items()}}
    args.output.write_text(json.dumps(model, indent=2) + "\n")
    print(json.dumps(model), flush=True)


if __name__ == "__main__":
    main()
