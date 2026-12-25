import unittest
from random import Random

from flight.base import prepare, footprint, exit_tile
from flight.defense import emplacements
from flight.raid import cores
from flight.mission import LocalWorker, launch
from flight.search import propose
from flight.curriculum import reward


class FlightTests(unittest.TestCase):
    def test_candidate_bounds_and_parent_immutability(self):
        rng = Random(3)
        parents = [[[7, 8], [28, 30]]]
        for i in range(500):
            route = propose(rng, parents, ((10, 10), (40, 30), (50, 36)))
            self.assertTrue(all(2 <= x < 48 and 2 <= y < 34 for x, y in route))
        self.assertEqual(parents, [[[7, 8], [28, 30]]])

    def test_capture_priority(self):
        row = dict(captured=False, cores=3, damage=3, kills=500, lost=False, tick=100, remaining=6000)
        self.assertGreater(reward(dict(row, captured=True, tick=48000)), reward(row))
        self.assertLess(reward({"error": "timeout"}), reward(dict(row, lost=True)))

    def test_overgrowth_exit(self):
        with LocalWorker(campaign=True, campaign_seed=1) as worker:
            _, frame = launch(worker, sector="overgrowth", refine=True)
            _, builds, _ = prepare(frame, True)
            producer = next(a for a in builds if a["block"] == "multiplicative-reconstructor")
            port = exit_tile(producer, 5)
            guns = emplacements(frame, builds, 4)
            self.assertEqual(len(guns), 4)
            for gun in guns:
                self.assertNotIn(port, footprint(gun, 3))

    def test_native_launch(self):
        with LocalWorker(campaign=True, campaign_seed=24) as worker:
            client, frame = launch(worker, refine=True)
            o = frame["observation"]
            self.assertEqual((o["rts"], o["enemy_health"], o["enemy_build"]), (True, 1.5, 2))
            self.assertEqual(len(cores(o)), 2)
            self.assertEqual(o["stock"]["sand"], 6500)
            clear, builds, _ = prepare(frame, True)
            self.assertEqual(clear, [])
            seen = footprint(o["core"], o["core"]["size"])
            for action in builds:
                tiles = footprint(action, frame["catalog"]["blocks"][action["block"]]["size"])
                self.assertFalse(tiles & seen)
                seen |= tiles
            with self.assertRaisesRegex(RuntimeError, "fresh-headless-worker-required"):
                client.request("exercise", sector="fungalPass")
            self.assertEqual(
                client.request(
                    "step", ticks=1, actions=[dict(kind="BREAK", x=o["core"]["x"], y=o["core"]["y"])]
                )["results"],
                ["invalid-break"],
            )
