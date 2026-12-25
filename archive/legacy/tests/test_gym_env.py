"""Run the optional Gymnasium checks with the pinned requirements-gym dependencies."""

import importlib.util
import unittest

from archive.legacy.trainer.env import legal_actions

HAS_GYMNASIUM = importlib.util.find_spec("gymnasium") is not None


@unittest.skipUnless(HAS_GYMNASIUM, "optional Gymnasium dependencies")
class GymEnvironment(unittest.TestCase):
    def test_checker_and_discrete_action_roundtrip(self):
        from gymnasium.utils.env_checker import check_env
        from archive.legacy.trainer.gym_env import CONSTRUCTION_SCENES, MindustryConstructionEnv

        env = MindustryConstructionEnv("RepairTiny")
        self.addCleanup(env.close)
        check_env(env, skip_render_check=True)
        for scenario in CONSTRUCTION_SCENES:
            with self.subTest(scenario=scenario):
                obs, _ = env.reset(seed=42, options={"scenario": scenario})
                self.assertTrue(env.observation_space.contains(obs))
                for action in legal_actions(env._raw):
                    index = env._index(action)
                    self.assertEqual(action, env._decode(index))
                    self.assertEqual(obs["action_mask"][index], 1)
