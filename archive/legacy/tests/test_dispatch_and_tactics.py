"""Verify scheduling, real attacks and squad actions against the fixed-step engine."""

import unittest

from archive.legacy.trainer.dispatch import Dispatcher, strategy
from archive.legacy.trainer.env import Environment, LocalWorker, WAIT
from archive.legacy.trainer.run import episode, policy_for


class Combat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        worker = LocalWorker()
        cls.worker = worker.__enter__()
        cls.addClassCleanup(worker.__exit__, None, None, None)
        cls.env = Environment(cls.worker)

    def test_schedule_responds_to_first_raid(self):
        def run(seed, mode):
            return episode(self.env, "DefenseTiny", seed,
                           lambda obs: Dispatcher(obs, strategy(mode)).choose)

        early = run(6001, "urgency")
        late = run(6000, "urgency")
        standard = run(6000, "defense-first")
        failed = run(6001, "production-first")
        self.assertTrue(early["success"])
        self.assertTrue(late["success"])
        self.assertEqual(early["defense"]["defeated"], 2)
        self.assertGreater(early["defense"]["turrets"][0]["shots"], 0)
        self.assertLess(late["defense"]["production_ready_tick"], standard["defense"]["production_ready_tick"])
        self.assertEqual(failed["terminal_reason"], "breach")

    def test_tactical_validation_and_engine_state(self):
        env = self.env
        obs, _ = env.reset(seed=8001, options={"scenario": "TacticsTiny"})
        self.assertEqual(env.step({"kind": "ATTACK", "target": 100})[4]["action_result"], "INVALID_TARGET")
        self.assertEqual(env.step({"kind": "MOVE", "x": 0, "y": 0})[4]["action_result"], "INVALID_DESTINATION")
        self.assertEqual(env.step({"kind": "HOLD"})[4]["action_result"], "ACCEPTED")
        obs, _, _, _, info = env.step({"kind": "RETREAT"})
        self.assertEqual(info["action_result"], "ACCEPTED")
        self.assertEqual(obs["tactics"]["order"], "RETREAT")
        self.assertEqual(len(obs["tactics"]["friendly"]), 2)

    def test_independent_tactical_outcome_and_reproducibility(self):
        def run():
            frames = []
            result = episode(self.env, "TacticsTiny", 8001, policy_for("planner", 8001),
                             lambda action, obs, info: frames.append((action, obs, info)))
            self.assertTrue(result["success"])
            self.assertEqual(result["tactics"]["losses"], 0)
            self.assertFalse(result["tactics"]["hostile"])
            return frames
        self.assertEqual(run(), run())

    def test_joint_task_requires_both_branches(self):
        joint = episode(self.env, "JointTiny", 8001, policy_for("planner", 8001))
        self.assertTrue(joint["success"])
        self.assertGreaterEqual(joint["delivered"], 10)
        self.assertEqual(joint["defense"]["defeated"], 2)
        self.assertGreaterEqual(joint["tactics"]["defeated"], 2)
        self.assertEqual(joint["rejected"], 0)
        self.assertFalse(episode(self.env, "JointTiny", 8001, lambda _: lambda _: WAIT)["success"])
