"""Integration checks against the pinned Mindustry engine."""

import time
import unittest

from archive.legacy.trainer.env import Environment, LocalWorker, WAIT, legal_actions, place
from archive.legacy.trainer.run import episode, policy_for


class ClosedLoop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        worker = LocalWorker()
        cls.worker = worker.__enter__()
        cls.addClassCleanup(worker.__exit__, None, None, None)
        cls.env = Environment(cls.worker)

    def test_construction_requires_simulation_and_charges_real_cost(self):
        env = self.env
        obs, _ = env.reset(seed=42)
        press = next(action for action in legal_actions(obs) if action.get("block") == "graphite-press")
        before, _, _, _, info = env.step(press, ticks=1)
        self.assertEqual(info["action_result"], "ACCEPTED")
        self.assertEqual(info["actual_ticks"], 1)
        self.assertTrue(before["busy"])
        time.sleep(0.06)
        duplicate = self.worker.exchange({
            "version": 1, "request_id": env.request_id, "op": "step", "episode": env.episode,
            "action": press, "ticks": 60,
        })
        self.assertEqual(duplicate["error"], "duplicate-or-out-of-order-request")
        after, _, _, _, info = env.step(WAIT, ticks=60)
        self.assertEqual(info["start_tick"], 1)
        self.assertEqual(info["end_tick"], 61)
        self.assertEqual(after["construction"], "SUCCEEDED")
        self.assertEqual((obs["copper"] - after["copper"], obs["lead"] - after["lead"]), (75, 30))
        for y in range(press["y"], press["y"] + 2):
            self.assertEqual(after["grid"][y][press["x"]:press["x"] + 2], "PP")
        self.assertEqual(env.step(press)[4]["action_result"], "INSUFFICIENT_RESOURCES")

    def test_reset_isolation_and_old_episode(self):
        env = self.env
        initial, _ = env.reset(seed=7)
        for _ in range(100):
            action = next(action for action in legal_actions(initial) if action != WAIT)
            env.step(action, ticks=30)
            previous = env.episode
            reset, _ = env.reset(seed=7)
            self.assertEqual(reset, initial)
        with self.assertRaisesRegex(ValueError, "stale-episode"):
            env.request("step", episode=previous, action=WAIT, ticks=20)
        self.assertEqual(env.step(place(2, 5, 0))[4]["action_result"], "INVALID_PLACEMENT")

    def test_real_delivery_and_deterministic_trajectory(self):
        def run():
            trajectory = []
            result = episode(
                self.env, "ProductionTiny", 42, policy_for("planner", 42),
                lambda action, obs, info: trajectory.append((action, obs, info)),
            )
            self.assertTrue(result["success"])
            self.assertGreaterEqual(result["delivered"], 10)
            self.assertGreaterEqual(result["recent"], 3)
            self.assertGreaterEqual(result["previous_window"], 3)
            self.assertEqual(result["rejected"], 0)
            return trajectory

        self.assertEqual(run(), run())

    def test_wait_reaches_deadline_without_delivery(self):
        self.env.reset(seed=42, options={"scenario": "TransportTiny"})
        for _ in range(4):
            obs, _, done, truncated, _ = self.env.step(WAIT, ticks=360)
            self.assertFalse(done or truncated)
        obs, _, done, truncated, info = self.env.step(WAIT, ticks=360)
        self.assertFalse(done)
        self.assertTrue(truncated)
        self.assertEqual(obs["delivered"], 0)
        self.assertEqual(obs["tick"], obs["deadline"])
        self.assertEqual(info["actual_ticks"], 60)


if __name__ == "__main__":
    unittest.main()
