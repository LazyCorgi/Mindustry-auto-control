import io
import json
import unittest
from random import Random
from game_bridge.campaign import CampaignClient
from flight.mission import LocalWorker, launch
from flight.grid import Grid, xy, tiles, DIR
from flight.evolve import mutate, fitness, PASS, PASS_SPACE
from flight.settle import play


class FlightTests(unittest.TestCase):
    def test_mutation(self):
        parent = dict(PASS)
        rng = Random(9)
        for _ in range(100):
            child = mutate(rng, parent, PASS_SPACE)
            self.assertTrue(8 <= child["squad"] <= 24)
        self.assertEqual(parent, PASS)
        self.assertLess(fitness({"error": "timeout"}), 0)

    def test_constraints(self):
        with LocalWorker(campaign=True, campaign_seed=24) as worker:
            client = CampaignClient(worker, True)
            with self.assertRaisesRegex(RuntimeError, "empty-launch-required"):
                client.request("exercise", sector="fungalPass", supplies={"copper": 1})
        with LocalWorker(campaign=True, campaign_seed=24) as worker:
            client, frame = launch(worker)
            o = frame["observation"]
            self.assertFalse(any(o["stock"].values()))
            self.assertEqual((o["rts"], o["enemy_health"], o["enemy_build"]), (True, 1.5, 2))
            self.assertEqual(
                client.request(
                    "step", ticks=1, actions=[dict(kind="BUILD", block="landing-pad", x=336, y=90)]
                )["results"],
                ["unsupported-block"],
            )
            g = Grid(frame)
            occupied = set(g.taken)
            for item in ["copper", "lead"] * 5:
                for a in g.mine(item):
                    footprint = tiles(xy(a), g.blocks[a["block"]]["size"])
                    self.assertFalse(footprint & occupied)
                    occupied.update(footprint)
                    if a["block"] == "conveyor":
                        dx, dy = DIR[a["rotation"]]
                        self.assertEqual(g.tree[xy(a)], (a["x"] + dx, a["y"] + dy))
            self.assertTrue(g.tree)
            for start in g.tree:
                pos = start
                for _ in range(len(g.tree) + 1):
                    if pos in g.core:
                        break
                    self.assertLessEqual(g.load[pos], 3.6)
                    pos = g.tree[pos]
                self.assertIn(pos, g.core)

    def test_empty_native_campaign(self):
        log = io.StringIO()
        result = play("fungalPass", 1, PASS, limit=220000, log=log, after=36000)
        events = [json.loads(line) for line in log.getvalue().splitlines()]
        self.assertFalse(any(events[0]["stock"].values()))
        self.assertTrue(any(e["event"] == "dispatch" for e in events))
        self.assertTrue(events[-1]["captured"], result)
        self.assertEqual(result["cores"], 2)
        self.assertGreater(result["remote"], 0)
        self.assertEqual(result["tick"] - result["capture_tick"], 36000)
        self.assertGreater(result["radius"], 150)
        self.assertGreater(
            result["received"]["graphite"], result["before_expansion"]["received"]["graphite"]
        )
        self.assertGreater(result["peak"]["bridge-conveyor"], 30)
        self.assertTrue(any("linked" in e.get("results", []) for e in events))
        for item in ("graphite", "silicon", "copper", "lead"):
            self.assertGreater(result["received"][item], 100)
        self.assertEqual(result["invalid"], {})
