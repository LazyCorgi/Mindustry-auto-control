"""Check measurement and scheduling inputs independently of cosmetic map changes."""

import unittest
from unittest.mock import Mock

from archive.legacy.trainer.campaign import SectorBoard
from archive.legacy.trainer.campaign_eval import score
from archive.legacy.trainer.campaign_service import CampaignMonitor


def state(tick, stock, delivered, guns=(), networks=()):
    return {
        "tick": tick, "team": 1, "lost": False, "wave_timer": 2400,
        "stock": {"copper": stock}, "received": {"copper": delivered},
        "structures": list(guns), "networks": list(networks),
    }


class CampaignService(unittest.TestCase):
    def test_scoring_rewards_running_production_over_idle_mines(self):
        drill = {"team": 1, "ore": "copper", "output_blocked": True}
        factory = {"team": 1, "outputs": ["graphite"], "output_blocked": True}

        def outcome(producers, incoming):
            monitor = CampaignMonitor(state(0, 100, 0, producers))
            after = state(600, 100, incoming, producers)
            after["received"]["lead"] = incoming // 2
            monitor.observe(after)
            return {"captured": False, "wave": 1, "win_wave": 20, "service": monitor.summary()}

        idle = outcome((), 0)
        blocked = outcome((drill, factory), 40)
        working = outcome((), 40)
        self.assertEqual(blocked["service"]["blocked_drills"], 1)
        self.assertEqual(blocked["service"]["blocked_factories"], 1)
        self.assertEqual(blocked["service"]["core_input_per_second"]["lead"], 2)
        self.assertGreater(score(working), score(blocked))
        self.assertGreater(score(blocked), score(idle))

    def test_output_repair_preserves_a_dedicated_ammunition_line(self):
        board = Mock()
        drill = {"block": "mechanical-drill", "x": 3, "y": 3, "size": 2, "ore": "copper", "output_blocked": True}
        turret = {"block": "duo", "x": 7, "y": 3, "size": 1}
        board.own = [drill, turret]
        board.stock = {"copper": 120}
        board.core_footprint = {(0, 0)}
        board.core_receivers.return_value = {(0, 0), (1, 0)}
        board.reachable_receivers.return_value = {(5, 3), (6, 3), (7, 3)}
        self.assertFalse(SectorBoard.repair_output(board))
        board.reconnect.assert_not_called()

        board.reachable_receivers.return_value = {(0, 0), (7, 3)}
        self.assertTrue(SectorBoard.repair_output(board))
        board.reconnect.assert_called_once_with(drill, board.core_receivers.return_value)

    def test_power_repair_routes_relays_between_separated_networks(self):
        board = Mock()
        board.denied = set()
        board.constructible.side_effect = lambda cell, _: cell[1] == 0 and cell[0] not in (0, 20)
        self.assertTrue(SectorBoard.join_power(board, [(0, 0)], [(20, 0)]))
        actions = board.reserve.call_args.args[0]
        positions = [0, *(action["x"] for action in actions), 20]
        self.assertEqual(len(actions), 3)
        self.assertTrue(all(0 < right - left <= 5 for left, right in zip(positions, positions[1:])))

    def test_power_repair_can_restart_a_grid_that_lost_its_generator(self):
        board = Mock()
        node = {"x": 12, "y": 9, "graph": 4}
        board.own = [node]
        board.structures.side_effect = lambda block: [node] if block == "power-node" else []
        board.observation = {"networks": [{
            "id": 4, "forecast": 0.9, "capacity": 0, "generation": 0, "needed": 0.9, "minimum": 0,
        }]}
        board.defense.power_margin = 1.15
        board.defense.shore_generators = 3
        board.stock = {"copper": 200, "coal": 30}
        board.join_power.return_value = False
        board.powered_plant.return_value = True
        self.assertTrue(SectorBoard.repair_power(board, dangerous=False))
        board.powered_plant.assert_called_once_with("combustion-generator", ["coal"], near=[(12, 9)])

    def test_short_copper_changes_scale_target(self):
        monitor = CampaignMonitor(state(0, 120, 0))
        monitor.observe(state(1200, 20, 10))
        self.assertEqual(monitor.rate, 0.5)
        self.assertGreater(monitor.wanted_rate, 4)

    def test_zero_ammo_and_actual_demand_have_time_denominators(self):
        dry = {"team": 1, "ammo_capacity": 30, "ammo": 0}
        fed = {"team": 1, "ammo_capacity": 30, "ammo": 18}
        idle = {"forecast": 3.3, "needed": 0, "consumers": 1, "minimum": 0}
        starved = {"forecast": 3.3, "needed": 3.3, "consumers": 1, "minimum": 0.3}
        monitor = CampaignMonitor(state(0, 100, 0, (dry, fed), (idle, starved)))
        monitor.observe(state(600, 100, 12))
        summary = monitor.summary()
        self.assertEqual(summary["dry_turret_fraction"], 0.5)
        self.assertEqual(summary["power_shortfall_fraction"], 1.0)
        self.assertEqual(summary["power_active_ticks"], 600)
        self.assertEqual(summary["copper_per_second"], 1.2)
