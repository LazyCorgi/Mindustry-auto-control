"""Load and verify the portable CPU policy bundle."""

import argparse
import json
from pathlib import Path

from . import construction, dispatch, learn, tactics
from .env import Environment, GAME_VERSION, LocalWorker, SCENARIOS
from .planner import Planner


class CpuProfile:
    def __init__(self, directory):
        directory = Path(directory)
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        if (manifest["game"], manifest["observation_schema"], manifest["action_schema"]) != (
            GAME_VERSION, "tiny-v2", "tile-squad-v2",
        ):
            raise ValueError("Incompatible CPU policy bundle")
        self.directory = directory
        self.transport = learn.load_policy(directory / "transport.json")
        self.construction = construction.load_policy(directory / "construction.json")
        self.defense = dispatch.load_policy(directory / "dispatch.json")
        self.squad = tactics.load_policy(directory / "squad.json")

    def choose_for(self, observation):
        scenario = observation["scenario"]
        if scenario == "ProductionTiny":
            return Planner(observation).choose
        if scenario == "TransportTiny":
            return self.transport(observation)
        if scenario in construction.SCENARIOS:
            return self.construction(observation)
        if scenario == "DefenseTiny":
            return self.defense(observation)
        if scenario == "TacticsTiny":
            return self.squad(observation)
        if scenario == "JointTiny":
            return tactics.joint_policy(observation, self.defense, self.squad)
        raise ValueError(f"Unsupported profile scenario: {scenario}")


def commands(env, profile, scenario, seed, count):
    obs, _ = env.reset(seed=seed, options={"scenario": scenario})
    policy = profile.choose_for(obs)
    trace = []
    for _ in range(count):
        action = policy(obs)
        obs, _, done, truncated, info = env.step(action)
        trace.append({"action": action, "result": info["action_result"]})
        if done or truncated:
            break
    return trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path, nargs="?", default=Path("exports/cpu"))
    args = parser.parse_args()
    profile = CpuProfile(args.profile)
    fixtures = json.loads((profile.directory / "golden.json").read_text(encoding="utf-8"))
    if {fixture["scenario"] for fixture in fixtures} != set(SCENARIOS):
        raise ValueError("Golden cases must cover every scenario")
    with LocalWorker() as worker:
        env = Environment(worker, ticks=30)
        for fixture in fixtures:
            expected = fixture["trace"]
            result = commands(env, profile, fixture["scenario"], fixture["seed"], len(expected))
            if result != expected:
                raise SystemExit(f"Golden trace mismatch for {fixture['scenario']}")
    print(f"{len(fixtures)} CPU golden traces match the fixed-step game")


if __name__ == "__main__":
    main()
