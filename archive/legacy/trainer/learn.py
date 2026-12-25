"""CPU tabular Monte Carlo control for the TransportTiny construction curriculum."""

import argparse
import json
from pathlib import Path
import random
import time

from .env import Environment, LocalWorker, WAIT, place
from .planner import adjacent, cells
from .run import episode, policy_for

SCENARIO = "TransportTiny"
ROTATIONS = ">^<v"
MODEL_SCHEMA = "transport-frontier-v1"
TRAIN_SEEDS = range(0, 256)
VALIDATION_SEEDS = range(1000, 1032)
TEST_SEEDS = range(2000, 2064)


def frontier(observation):
    """Follow the built belt from the source, then mask extensions into dead tiles."""
    grid = observation["grid"]
    masks = observation["mask"]
    source = next(iter(cells(grid, "S")))
    sink = cells(grid, "D")
    cell = source[0] + 1, source[1]
    visited = {source}
    while cell not in visited:
        x, y = cell
        symbol = grid[y][x]
        if symbol == ".":
            outgoing = []
            mask = int(masks[y][x], 32)
            for rotation, neighbor in enumerate(adjacent(cell)):
                nx, ny = neighbor
                if mask & (1 << rotation) and (
                    neighbor in sink or (0 <= ny < len(masks) and 0 <= nx < len(masks[ny])
                                        and int(masks[ny][nx], 32) & 15)
                ):
                    outgoing.append(rotation)
            target = min(sink)
            state = (target[0] - x, target[1] - y, sum(1 << r for r in outgoing))
            return state, cell, outgoing
        if symbol not in ROTATIONS:
            break
        visited.add(cell)
        cell = tuple(adjacent(cell))[ROTATIONS.index(symbol)]
    return None, None, []


class QPolicy:
    def __init__(self, values, rng=None, epsilon=0):
        self.values = values
        self.rng = rng
        self.epsilon = epsilon
        self.history = []
        self.last_choice = None

    def choose(self, observation):
        self.last_choice = None
        if observation["busy"]:
            return WAIT
        state, cell, choices = frontier(observation)
        if not choices:
            return WAIT
        if self.rng is not None and self.rng.random() < self.epsilon:
            rotation = self.rng.choice(choices)
        else:
            rotation = max(choices, key=lambda r: self.values.get((*state, r), 0))
        self.last_choice = (*state, rotation)
        return place(*cell, rotation)


def train_episode(env, seed, values, rng, epsilon):
    obs, _ = env.reset(seed=seed, options={"scenario": SCENARIO})
    policy = QPolicy(values, rng, epsilon)
    trajectory = []
    while True:
        action = policy.choose(obs)
        # Once the path reaches the sink or a dead end, only the game can settle the outcome.
        ticks = env.ticks if action != WAIT or obs["busy"] else 360
        obs, reward, done, truncated, info = env.step(action, ticks=ticks)
        trajectory.append((policy.last_choice, reward, info["actual_ticks"]))
        if done or truncated:
            break

    # Episodic return update under the exploratory policy. Each state advances one tile, and all
    # intervening WAIT rewards come from the full game simulation.
    future = 0.0
    for key, reward, ticks in reversed(trajectory):
        future = reward + (0.995 ** (ticks / 30)) * future
        if key is not None:
            old = values.get(key, 0.0)
            values[key] = old + 0.16 * (future - old)
    return done


def load_policy(path):
    model = json.loads(Path(path).read_text(encoding="utf-8"))
    if model.get("schema") != MODEL_SCHEMA:
        raise ValueError("Incompatible transport policy schema")
    values = {tuple(row[:4]): row[4] for row in model["values"]}
    return lambda _: QPolicy(values).choose


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episodes", type=int, default=1200)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--output", type=Path, default=Path("runs/transport-q.json"))
    args = parser.parse_args()
    if args.episodes < 1:
        parser.error("--episodes must be positive")

    rng = random.Random(args.seed)
    started = time.monotonic()
    values = {}
    successes = 0
    with LocalWorker() as worker:
        env = Environment(worker)
        for index in range(args.episodes):
            epsilon = max(0.10, 0.85 * (1 - index / args.episodes))
            successes += train_episode(env, rng.choice(TRAIN_SEEDS), values, rng, epsilon)
        seconds = time.monotonic() - started
        args.output.parent.mkdir(parents=True, exist_ok=True)
        model = {
            "schema": MODEL_SCHEMA, "game": env.description["game"], "scenario": SCENARIO,
            "training_seed": args.seed, "train_seeds": [TRAIN_SEEDS.start, TRAIN_SEEDS.stop],
            "episodes": args.episodes, "training_successes": successes,
            "training_seconds": round(seconds, 3),
            "values": [[*key, score] for key, score in sorted(values.items())],
        }
        temporary = args.output.with_suffix(".tmp")
        temporary.write_text(json.dumps(model, indent=2) + "\n", encoding="utf-8")
        temporary.replace(args.output)
        learned = load_policy(args.output)
        report = {}
        for split, seeds in [("validation", VALIDATION_SEEDS), ("test", TEST_SEEDS)]:
            totals = dict.fromkeys(("q", "frontier_random", "random", "wait", "planner"), 0)
            details = []
            for seed in seeds:
                factories = {
                    "q": learned,
                    "frontier_random": lambda _, s=seed: QPolicy({}, random.Random(s), 1).choose,
                    **{name: policy_for(name, seed) for name in ("random", "wait", "planner")},
                }
                for name, factory in factories.items():
                    row = episode(env, SCENARIO, seed, factory)
                    totals[name] += int(row["success"])
                    details.append({"policy": name, **row})
            report[split] = {"episodes_per_policy": len(seeds), "successes": totals}
            report_file = args.output.with_suffix(f".{split}.jsonl")
            report_file.write_text("".join(json.dumps(row) + "\n" for row in details), encoding="utf-8")
    print(json.dumps({"model": str(args.output), "training_seconds": round(seconds, 2), **report}))


if __name__ == "__main__":
    main()
