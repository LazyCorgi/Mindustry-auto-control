"""Train a CPU policy to rank shared factory, logistics and repair plans."""

import argparse
import json
from pathlib import Path
import random

from .env import Environment, GAME_VERSION, LocalWorker
from .planner import Planner, adjacent, construction_candidates
from .run import episode

SCENARIOS = ("SiliconTiny", "RepairTiny")
SCHEMA = "construction-linear-v2"


def features(observation, plan):
    factory, *belts = plan
    footprint = {(factory["x"] + x, factory["y"] + y) for x in range(2) for y in range(2)}
    positions = {(action["x"], action["y"]): action["rotation"] for action in belts}
    incoming = {}
    turns = 0
    for cell, direction in positions.items():
        target = tuple(adjacent(cell))[direction]
        incoming[target] = incoming.get(target, 0) + 1
        turns += target in positions and positions[target] != direction

    input_lengths = []
    for source in observation["sources"]:
        cell = source["x"] + 1, source["y"]
        seen = set()
        while cell in positions and cell not in seen:
            seen.add(cell)
            cell = tuple(adjacent(cell))[positions[cell]]
        input_lengths.append(len(seen))
    output_length = len(belts) - sum(input_lengths)
    # Features carry no absolute seed, future fault position or reference solution.
    return (
        1.0, len(belts) / 24, turns / 12, output_length / 18, max(input_lengths) / 18,
        abs(input_lengths[0] - input_lengths[1]) / 12,
        sum((x, y) in incoming for x, y in footprint) / 4,
        (factory["x"] - 3) / 10, (factory["y"] - 3) / 8,
    )


def ranked_plans(observation):
    return [(plan, features(observation, plan)) for plan in construction_candidates(observation)]


def predict(weights, values):
    return sum(weight * value for weight, value in zip(weights, values, strict=True))


def make_ranked_policy(weights):
    def create(observation):
        candidates = ranked_plans(observation)
        if not candidates:
            return Planner(observation).choose
        plan, _ = max(candidates, key=lambda pair: predict(weights, pair[1]))
        return Planner(observation, plan).choose
    return create


def load_policy(path):
    model = json.loads(Path(path).read_text(encoding="utf-8"))
    if model["schema"] != SCHEMA or model["game"] != GAME_VERSION or len(model["weights"]) != 9:
        raise ValueError("Incompatible construction policy model")
    return make_ranked_policy(model["weights"])


def optimize(rows, rng):
    # Small linear least-squares fit using simulated episodic returns as targets.
    weights = [0.0] * len(rows[0][0])
    order = list(range(len(rows)))
    for _ in range(70):
        rng.shuffle(order)
        for index in order:
            values, target = rows[index]
            difference = target - predict(weights, values)
            for i, value in enumerate(values):
                weights[i] += 0.035 * (difference * value - 0.00015 * weights[i])
    return weights


def train(env, training_seed, rollouts):
    rng = random.Random(training_seed)
    rows = []
    for index in range(rollouts):
        scenario = SCENARIOS[index % len(SCENARIOS)]
        choice = []

        def select(obs):
            plan, values = rng.choice(ranked_plans(obs))
            choice.append(values)
            return Planner(obs, plan).choose

        result = episode(env, scenario, rng.randrange(3000, 3512), select)
        # Normalize separate episode horizons so that both curricula inform the same weights.
        score = (1.0 - result["tick"] / (3600 if scenario == "SiliconTiny" else 4800)
                 - (result["spent"] - 55) / 100) if result["success"] else -1.0
        rows.append((choice[0], score))
    return optimize(rows, rng)


def evaluate(env, model, name, seeds):
    totals = {}
    records = []
    learned = load_policy(model)
    for scenario in SCENARIOS:
        for policy in ("learned", "random_plan", "shortest", "no_repair"):
            key = f"{scenario}/{policy}"
            totals[key] = {"successes": 0, "episodes": 0, "mean_tick": 0.0}
            for seed in seeds:
                def random_plan(obs):
                    candidates = list(construction_candidates(obs))
                    return Planner(obs, random.Random(seed).choice(candidates)).choose

                factory = {
                    "learned": learned, "random_plan": random_plan,
                    "shortest": lambda obs: Planner(obs).choose,
                    "no_repair": lambda obs: Planner(obs, repair=False).choose,
                }[policy]
                row = episode(env, scenario, seed, factory)
                row["policy"] = policy
                records.append(row)
                totals[key]["successes"] += int(row["success"])
                totals[key]["episodes"] += 1
                totals[key]["mean_tick"] += row["tick"] / len(seeds)
            totals[key]["mean_tick"] = round(totals[key]["mean_tick"], 1)
    model.with_suffix(f".{name}.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in records), encoding="utf-8"
    )
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--rollouts", type=int, default=384)
    parser.add_argument("--output", type=Path, default=Path("runs/construction.json"))
    args = parser.parse_args()
    if args.rollouts < 2:
        parser.error("--rollouts must be at least two")

    with LocalWorker() as worker:
        env = Environment(worker)
        weights = train(env, args.seed, args.rollouts)
        checkpoint = {
            "schema": SCHEMA, "game": env.description["game"], "training_seed": args.seed,
            "train_seeds": [3000, 3512], "rollouts": args.rollouts, "weights": weights,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(".tmp")
        temporary.write_text(json.dumps(checkpoint, indent=2) + "\n", encoding="utf-8")
        temporary.replace(args.output)
        validation = evaluate(env, args.output, "validation", range(4000, 4016))
        test = evaluate(env, args.output, "test", range(5000, 5032))
    print(json.dumps({"checkpoint": str(args.output), "validation": validation, "test": test}))


if __name__ == "__main__":
    main()
