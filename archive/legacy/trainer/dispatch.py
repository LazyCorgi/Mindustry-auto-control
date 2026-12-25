"""Dispatch production and ammunition requests to the shared construction executor."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import random

from .env import Environment, GAME_VERSION, LocalWorker, WAIT, place
from .planner import Planner, construction_plan, shortest_route


@dataclass(frozen=True)
class WorkOrder:
    demand: str
    plan: list
    copper: int
    lead: int


def defense_orders(observation):
    info = observation["defense"]
    source = info["source"]
    y = source["y"]
    masks = {(x, y): int(bits, 32) for x, bits in enumerate(observation["mask"][y]) if int(bits, 32) & 15}
    for turret in info["place_turret"]:
        destination = (turret["x"], turret["y"])
        route = shortest_route({(source["x"], y)}, {destination}, masks)
        if route is None:
            continue
        plan = [place(*destination, 0, "duo"), *(place(*cell) for cell in reversed(route))]
        yield WorkOrder("defense", plan, info["turret_cost"] + len(route), 0)


class Dispatcher:
    def __init__(self, observation, prioritize):
        production = construction_plan(observation)
        defense = min(defense_orders(observation), key=lambda order: order.copper, default=None)
        self.queue = []
        self.next_job = 0
        self.reason = ""
        self.order = ()
        if not production or defense is None:
            self.reason = "unreachable"
            return
        cost = observation["factory"]["cost"]
        factory = WorkOrder("production", production, cost["copper"] + len(production) - 1, cost["lead"])
        if factory.copper + defense.copper > observation["copper"] or factory.lead > observation["lead"]:
            self.reason = "insufficient-budget"
            return
        orders = (defense, factory) if prioritize(observation, factory, defense) else (factory, defense)
        self.order = tuple(order.demand for order in orders)
        self.queue = [Planner(observation, order.plan, repair=False) for order in orders]

    def choose(self, observation):
        if observation["busy"]:
            return WAIT
        while self.next_job < len(self.queue):
            active = self.queue[self.next_job]
            if active.next_index < len(active.plan):
                return active.choose(observation)
            self.next_job += 1
        return WAIT


def strategy(mode):
    if mode == "defense-first":
        return lambda obs, production, defense: True
    if mode == "production-first":
        return lambda obs, production, defense: False
    if mode == "urgency":
        return lambda obs, production, defense: (
            obs["defense"]["next_wave"] - obs["tick"] < 30 * (len(production.plan) + len(defense.plan))
        )
    raise ValueError(f"Unknown dispatch mode: {mode}")


SCHEMA = "dispatch-values-v1"


def urgency_class(observation, production, defense):
    return "near" if strategy("urgency")(observation, production, defense) else "later"


def load_policy(path):
    model = json.loads(Path(path).read_text(encoding="utf-8"))
    if model["schema"] != SCHEMA or model["game"] != GAME_VERSION:
        raise ValueError("Incompatible dispatch policy model")

    def prioritize(obs, production, defense):
        values = model["values"][urgency_class(obs, production, defense)]
        return values[1] > values[0]

    return lambda obs: Dispatcher(obs, prioritize).choose


def score(result):
    if not result["success"]:
        return -1
    return 5 - result["defense"]["production_ready_tick"] / 3600


def main():
    from .run import episode

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--training-maps", type=int, default=64)
    parser.add_argument("--output", type=Path, default=Path("runs/dispatch.json"))
    args = parser.parse_args()
    if not 2 <= args.training_maps <= 512:
        parser.error("--training-maps must be in 2–512")

    rng = random.Random(args.seed)
    values = {"near": [0, 0], "later": [0, 0]}
    counts = {"near": [0, 0], "later": [0, 0]}
    with LocalWorker() as worker:
        env = Environment(worker)
        for seed in rng.sample(range(6000, 6512), args.training_maps):
            for choice in (False, True):
                classes = []

                def select(obs, production, defense):
                    classes.append(urgency_class(obs, production, defense))
                    return choice

                row = episode(env, "DefenseTiny", seed, lambda obs: Dispatcher(obs, select).choose)
                if not classes:
                    continue
                category = classes[0]
                count = counts[category][choice] + 1
                counts[category][choice] = count
                values[category][choice] += (score(row) - values[category][choice]) / count
        if any(count == 0 for category in counts.values() for count in category):
            raise RuntimeError("Training requires observations in both urgency classes")

        args.output.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.output.with_suffix(".tmp")
        tmp.write_text(json.dumps({
            "schema": SCHEMA, "game": GAME_VERSION, "training_seed": args.seed, "training_maps": args.training_maps,
            "train_seeds": [6000, 6512], "values": values, "counts": counts,
        }, indent=2) + "\n", encoding="utf-8")
        tmp.replace(args.output)
        learned = load_policy(args.output)
        totals = {}
        for split, seeds in (("validation", range(6600, 6616)), ("test", range(7000, 7064))):
            totals[split] = {}
            with args.output.with_suffix(f".{split}.jsonl").open("w", encoding="utf-8") as log:
                for mode in ("learned", "urgency", "defense-first", "production-first"):
                    factory = learned if mode == "learned" else lambda obs: Dispatcher(obs, strategy(mode)).choose
                    rows = [episode(env, "DefenseTiny", seed, factory) for seed in seeds]
                    ready = [row["defense"]["production_ready_tick"] for row in rows if row["success"]]
                    for row in rows:
                        print(json.dumps({"mode": mode, **row}), file=log)
                    totals[split][mode] = {
                        "successes": len(ready), "episodes": len(rows),
                        "production_ready_mean_tick": round(sum(ready) / len(ready), 1) if ready else None,
                        "score": round(sum(map(score, rows)) / len(rows), 4),
                    }
    print(json.dumps({"checkpoint": str(args.output), **totals}))


if __name__ == "__main__":
    main()
