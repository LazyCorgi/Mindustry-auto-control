import argparse
import json
import random
import statistics
import time

from .env import SCENARIOS, Environment, LocalWorker, WAIT, legal_actions
from .planner import Planner


def episode(env, scenario, seed, make_policy, report=None):
    started = time.perf_counter()
    obs, _ = env.reset(seed=seed, options={"scenario": scenario})
    reset_finished = time.perf_counter()
    policy = make_policy(obs)
    policy_ready = time.perf_counter()
    result = transition_count = rejected = 0
    policy_times = []
    decision_times = []
    while True:
        before = time.perf_counter()
        action = policy(obs)
        policy_times.append(time.perf_counter() - before)
        obs, reward, done, truncated, info = env.step(action)
        decision_times.append(time.perf_counter() - before)
        if action != WAIT and info["action_result"] != "ACCEPTED":
            rejected += 1
        if report is not None:
            report(action, obs, info)
        result += reward
        transition_count += 1
        if done or truncated:
            return {
                "scenario": scenario, "seed": seed, "success": obs["success"], "tick": obs["tick"],
                "delivered": obs["delivered"], "recent": obs["recent"],
                "previous_window": obs["previous_window"], "spent": obs["spent"],
                "rejected": rejected, "return": round(result, 4), "steps": transition_count,
                "fault_tick": obs["fault_tick"], "recovery_tick": obs["recovery_tick"],
                "rebuild_ticks": obs["rebuild_tick"] - obs["fault_tick"] if obs["rebuild_tick"] >= 0 else None,
                "recovery_ticks": obs["recovery_tick"] - obs["fault_tick"] if obs["recovery_tick"] >= 0 else None,
                "post_fault_delivered": obs["post_fault_delivered"],
                "terminal_reason": obs["terminal_reason"],
                **({"defense": obs["defense"]} if "defense" in obs else {}),
                **({"tactics": obs["tactics"]} if "tactics" in obs else {}),
                "seconds": round(time.perf_counter() - started, 4),
                "reset_ms": round((reset_finished - started) * 1000, 3),
                "setup_ms": round((policy_ready - reset_finished) * 1000, 3),
                "policy_median_us": round(statistics.median(policy_times) * 1e6, 2),
                "policy_max_us": round(max(policy_times) * 1e6, 2),
                "decision_p95_ms": round(sorted(decision_times)[int(0.95 * (len(decision_times) - 1))] * 1000, 3),
            }


def policy_for(name, seed):
    rng = random.Random(seed)
    if name == "planner":
        def create(obs):
            if "tactics" in obs:
                from .tactics import SquadPolicy, joint_policy
                return joint_policy(obs) if "defense" in obs else SquadPolicy().choose
            if "defense" in obs:
                from .dispatch import Dispatcher, strategy
                return Dispatcher(obs, strategy("urgency")).choose
            return Planner(obs).choose
        return create
    if name == "random":
        return lambda _: lambda obs: rng.choice(list(legal_actions(obs)))
    return lambda _: lambda obs: WAIT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default="ProductionTiny", choices=SCENARIOS)
    parser.add_argument("--policy", default="planner", choices=["planner", "random", "wait", "q", "learned", "dispatch"])
    models = parser.add_mutually_exclusive_group()
    models.add_argument("--model")
    models.add_argument("--profile", help="Directory containing the CPU policy bundle")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--episodes", type=int, default=1)
    args = parser.parse_args()
    if args.episodes < 1:
        parser.error("--episodes must be positive")
    if args.profile and args.policy != "planner":
        parser.error("--profile selects the policy and cannot be combined with --policy")
    if args.profile:
        from .deploy import CpuProfile
        make_policy = CpuProfile(args.profile).choose_for
    if args.policy == "q":
        if not args.model or args.scenario != "TransportTiny":
            parser.error("q takes --model and requires --scenario TransportTiny")
        from .learn import load_policy
        make_policy = load_policy(args.model)
    if args.policy == "learned":
        from .construction import SCENARIOS as CONSTRUCTION_SCENARIOS, load_policy
        if not args.model or args.scenario not in CONSTRUCTION_SCENARIOS:
            parser.error("learned takes --model and requires SiliconTiny or RepairTiny")
        make_policy = load_policy(args.model)
    if args.policy == "dispatch":
        from .dispatch import load_policy
        if not args.model or args.scenario not in ("DefenseTiny", "JointTiny"):
            parser.error("dispatch takes --model and requires DefenseTiny or JointTiny")
        dispatch_policy = load_policy(args.model)
        if args.scenario == "JointTiny":
            from .tactics import joint_policy
            make_policy = lambda obs: joint_policy(obs, dispatch_policy)
        else:
            make_policy = dispatch_policy
    with LocalWorker() as worker:
        env = Environment(worker)
        for seed in range(args.seed, args.seed + args.episodes):
            factory = (make_policy if args.profile or args.policy in ("q", "learned", "dispatch")
                       else policy_for(args.policy, seed))
            print(json.dumps(episode(env, args.scenario, seed, factory)), flush=True)


if __name__ == "__main__":
    main()
