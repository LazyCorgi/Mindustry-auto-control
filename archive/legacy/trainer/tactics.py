"""Train and deploy a small squad controller on the skirmish curriculum."""

import argparse
import json
from pathlib import Path
import random

from .dispatch import Dispatcher, strategy
from .env import Environment, GAME_VERSION, LocalWorker, WAIT

SCHEMA = "squad-values-v1"
PLANS = ("front", "weak", "screen")


class SquadPolicy:
    def __init__(self, approach="front"):
        self.approach = approach
        self.retreating = False

    def choose(self, observation):
        state = observation["tactics"]
        friendly, hostile = state["friendly"], state["hostile"]
        if not friendly or not hostile or self.retreating:
            return WAIT
        if min(unit["health"] / unit["max_health"] for unit in friendly) < 0.23:
            self.retreating = True
            return {"kind": "RETREAT"}
        if self.approach == "screen" and state["commands"] == 0:
            y = round(hostile[0]["y"])
            x = state["gate_x"] - 7
            if observation["grid"][y][x] == ".":
                return {"kind": "MOVE", "x": x, "y": y}
        if self.approach == "screen" and state["order"] == "MOVE" and observation["tick"] < 90:
            return WAIT
        if self.approach == "weak":
            target = min(hostile, key=lambda unit: (unit["health"], -unit["x"]))["id"]
        else:
            target = max(hostile, key=lambda unit: (unit["x"], -unit["id"]))["id"]
        if state["order"] != "ATTACK" or state["target"] != target:
            return {"kind": "ATTACK", "target": target}
        return WAIT


def joint_policy(observation, dispatch_policy=None, squad_policy=None):
    construction = (Dispatcher(observation, strategy("urgency")).choose
                    if dispatch_policy is None else dispatch_policy(observation))
    squad = SquadPolicy().choose if squad_policy is None else squad_policy(observation)

    def choose(obs):
        order = squad(obs)
        return construction(obs) if order == WAIT else order

    return choose


def sector(observation):
    enemies = observation["tactics"]["hostile"]
    return ("north" if enemies[0]["y"] >= 7 else "south") + f"/{len(enemies)}"


def load_policy(path):
    model = json.loads(Path(path).read_text(encoding="utf-8"))
    if model["schema"] != SCHEMA or model["game"] != GAME_VERSION:
        raise ValueError("Incompatible squad policy model")

    def create(obs):
        values = model["values"][sector(obs)]
        return SquadPolicy(max(PLANS, key=values.__getitem__)).choose

    return create


def score(result):
    if not result["success"]:
        return -1
    return 5 - result["tick"] / 600 - result["tactics"]["damage_taken"] / 700


def main():
    from .run import episode

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--training-maps", type=int, default=96)
    parser.add_argument("--output", type=Path, default=Path("runs/squad.json"))
    args = parser.parse_args()
    if not 4 <= args.training_maps <= 512:
        parser.error("--training-maps must be in 4–512")

    rng = random.Random(args.seed)
    values, counts = {}, {}
    with LocalWorker() as worker:
        env = Environment(worker)
        for seed in rng.sample(range(8100, 8612), args.training_maps):
            for approach in PLANS:
                labels = []

                def select(obs):
                    labels.append(sector(obs))
                    return SquadPolicy(approach).choose

                result = episode(env, "TacticsTiny", seed, select)
                category = labels[0]
                category_values = values.setdefault(category, dict.fromkeys(PLANS, 0.0))
                category_counts = counts.setdefault(category, dict.fromkeys(PLANS, 0))
                count = category_counts[approach] + 1
                category_counts[approach] = count
                category_values[approach] += (score(result) - category_values[approach]) / count
        if len(values) != 4:
            raise RuntimeError("Training requires observations in all four raid sectors and squad sizes")

        args.output.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.output.with_suffix(".tmp")
        tmp.write_text(json.dumps({
            "schema": SCHEMA, "game": GAME_VERSION, "training_seed": args.seed, "training_maps": args.training_maps,
            "train_seeds": [8100, 8612], "values": values, "counts": counts,
        }, indent=2) + "\n", encoding="utf-8")
        tmp.replace(args.output)
        learned = load_policy(args.output)
        summary = {}
        for split, seeds in (("validation", range(8700, 8716)), ("test", range(9000, 9064))):
            summary[split] = {}
            with args.output.with_suffix(f".{split}.jsonl").open("w", encoding="utf-8") as log:
                for mode in ("learned", "hold", *PLANS):
                    if mode == "learned":
                        policy = learned
                    elif mode == "hold":
                        policy = lambda _: lambda obs: WAIT
                    else:
                        policy = lambda _: SquadPolicy(mode).choose
                    rows = [episode(env, "TacticsTiny", seed, policy) for seed in seeds]
                    won = [row for row in rows if row["success"]]
                    for row in rows:
                        print(json.dumps({"mode": mode, **row}), file=log)
                    summary[split][mode] = {
                        "successes": len(won), "episodes": len(rows),
                        "mean_tick": round(sum(row["tick"] for row in won) / len(won), 1) if won else None,
                        "mean_damage": round(sum(row["tactics"]["damage_taken"] for row in won) / len(won), 1) if won else None,
                        "score": round(sum(map(score, rows)) / len(rows), 4),
                    }
    print(json.dumps({"checkpoint": str(args.output), **summary}))


if __name__ == "__main__":
    main()
