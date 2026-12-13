"""Check measurement and scheduling inputs independently of cosmetic map changes."""

import unittest
from unittest.mock import Mock

from trainer.campaign import SectorBoard
from trainer.campaign_service import CampaignMonitor


def state(tick, stock, delivered, guns=(), networks=()):
    return {
        "tick": tick, "team": 1, "lost": False, "wave_timer": 2400,
        "stock": {"copper": stock}, "received": {"copper": delivered},
        "structures": list(guns), "networks": list(networks),
    }


class CampaignService(unittest.TestCase):
    def test_power_repair_routes_relays_between_separated_networks(self):
        board = Mock()
        board.denied = set()
        board.constructible.side_effect = lambda cell, _: cell[1] == 0 and cell[0] not in (0, 20)
        self.assertTrue(SectorBoard.join_power(board, [(0, 0)], [(20, 0)]))
        actions = board.reserve.call_args.args[0]
        positions = [0, *(action["x"] for action in actions), 20]
        self.assertEqual(len(actions), 3)
        self.assertTrue(all(0 < right - left <= 5 for left, right in zip(positions, positions[1:])))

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
