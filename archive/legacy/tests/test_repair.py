"""Check multi-input production, deconstruction and real recovery."""

import unittest

from archive.legacy.trainer.env import Environment, LocalWorker, WAIT, place
from archive.legacy.trainer.planner import Planner
from archive.legacy.trainer.run import episode


class Repair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        worker = LocalWorker()
        cls.worker = worker.__enter__()
        cls.addClassCleanup(worker.__exit__, None, None, None)
        cls.env = Environment(cls.worker)

    def test_cancel_protect_and_remove(self):
        env = self.env
        obs, _ = env.reset(seed=42, options={"scenario": "SiliconTiny"})
        plan = Planner(obs).plan
        factory, belt = plan[:2]
        obs, *_ = env.step(factory, ticks=1)
        self.assertTrue(obs["cancel"])
        obs, _, _, _, info = env.step({"kind": "CANCEL_PLAN"})
        self.assertEqual(info["action_result"], "ACCEPTED")
        self.assertEqual(obs["construction"], "CANCELLED")
        self.assertFalse(obs["busy"])
        self.assertEqual(obs["grid"][factory["y"]][factory["x"]], ".")
        source = obs["sources"][0]
        obs, _, _, _, info = env.step({"kind": "REMOVE", "x": source["x"], "y": source["y"]})
        self.assertEqual(info["action_result"], "INVALID_REMOVAL")
        obs, *_ = env.step(belt)
        self.assertEqual(obs["construction"], "SUCCEEDED")
        obs, _, _, _, info = env.step({"kind": "REMOVE", "x": belt["x"], "y": belt["y"]})
        self.assertEqual(info["action_result"], "ACCEPTED")
        self.assertEqual(obs["construction"], "SUCCEEDED")
        self.assertEqual(obs["grid"][belt["y"]][belt["x"]], ".")

    def test_power_and_recovery_require_new_material(self):
        def solve(repair):
            return episode(self.env, "RepairTiny", 42, lambda obs: Planner(obs, repair=repair).choose)
        restored = solve(True)
        ignored = solve(False)
        self.assertTrue(restored["success"])
        self.assertFalse(ignored["success"])
        self.assertEqual(ignored["fault_tick"], restored["fault_tick"])
        self.assertIsNotNone(restored["rebuild_ticks"])
        self.assertGreaterEqual(restored["post_fault_delivered"], 18)
        self.assertEqual(restored["spent"], ignored["spent"] + 1)

    def test_one_missing_input_prevents_production(self):
        env = self.env
        obs, _ = env.reset(seed=42, options={"scenario": "SiliconTiny"})
        sand = obs["sources"][1]
        for action in Planner(obs).plan:
            if (action["x"], action["y"]) != (sand["x"] + 1, sand["y"]):
                obs, *_ = env.step(action)
        obs, *_ = env.step(WAIT, ticks=360)
        self.assertEqual(obs["delivered"], 0)
        self.assertEqual(obs["machines"][0]["power"], 1)
        self.assertGreater(obs["machines"][0]["coal"], 0)
        self.assertEqual(obs["machines"][0]["sand"], 0)
