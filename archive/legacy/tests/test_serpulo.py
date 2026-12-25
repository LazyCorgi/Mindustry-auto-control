"""Exercise the campaign bridge on the original Ground Zero map."""

from pathlib import Path
import tempfile
import unittest

from archive.legacy.trainer.campaign import CampaignClient, SectorBoard, build
from archive.legacy.trainer.env import LocalWorker


class SerpuloCampaign(unittest.TestCase):
    def test_all_tech_unlocks_serpulo_equipment_without_unlocking_sectors(self):
        with tempfile.TemporaryDirectory() as directory:
            with LocalWorker(directory, campaign=True) as worker:
                client = CampaignClient(worker, all_tech=True)
                self.assertIn("salvo", client.unlocked_tech)
                self.assertIn("dagger", client.unlocked_tech)
                self.assertNotIn("frozenForest", client.unlocked_tech)
                self.assertNotIn("breach", client.unlocked_tech)
                self.assertEqual(client.request("unlock_tech")["unlocked"], [])
                with self.assertRaisesRegex(RuntimeError, "sector-locked"):
                    client.request("open", sector="frozenForest")
                opened = client.request("open", sector="groundZero")
                self.assertTrue(opened["catalog"]["blocks"]["salvo"]["unlocked"])
                self.assertEqual(opened["observation"]["stock"]["copper"], 0)
                self.assertFalse(opened["observation"]["captured"])
                client.request("save")

            with LocalWorker(directory, campaign=True) as worker:
                restored = CampaignClient(worker).request("open", sector="groundZero")
                self.assertTrue(restored["catalog"]["blocks"]["salvo"]["unlocked"])

    def test_opening_mines_and_transports_real_ore(self):
        with tempfile.TemporaryDirectory() as directory:
            with LocalWorker(directory, campaign=True) as worker:
                client = CampaignClient(worker)
                with self.assertRaisesRegex(RuntimeError, "sector-locked"):
                    client.request("open", sector="frozenForest")
                opened = client.request("open", sector="groundZero")
                obs = opened["observation"]
                self.assertEqual((len(opened["map"]["terrain"]), len(opened["map"]["terrain"][0])), (256, 256))
                self.assertEqual(obs["win_wave"], 10)
                self.assertEqual(obs["stock"]["copper"], 0)
                self.assertFalse(obs["wave_timer_enabled"])
                self.assertFalse(any(building["block"] == "item-source" for building in obs["structures"]))

                board = SectorBoard(opened["map"], obs, opened["catalog"])
                self.assertTrue(board.gather("copper", 50))
                first = client.request("step", ticks=600, actions=board.actions)
                self.assertEqual(first["results"], ["queued"])
                for _ in range(3):
                    if first["observation"]["queue"] == 0:
                        break
                    first = client.request("step", ticks=600, actions=[])
                self.assertGreaterEqual(first["observation"]["stock"]["copper"], 50)
                self.assertEqual(first["observation"]["received"].get("copper", 0), 0)

                result = client.request("step", ticks=1, catalog=True, actions=[
                    {"kind": "RESEARCH", "name": "mechanical-drill"},
                    {"kind": "RESEARCH", "name": "conveyor"},
                ])
                self.assertEqual(result["results"], ["researched", "researched"])
                board = SectorBoard(opened["map"], result["observation"], result["catalog"])
                self.assertTrue(board.economy("copper", 1))
                output = client.request("step", ticks=600, actions=board.actions)
                self.assertTrue(all(status == "queued" for status in output["results"]))
                for _ in range(5):
                    output = client.request("step", ticks=600, actions=[])
                obs = output["observation"]
                self.assertGreaterEqual(obs["received"]["copper"], 5)
                self.assertGreaterEqual(obs["stock"]["copper"], 20)
                self.assertEqual(obs["skipped"], 0)
                client.request("save")

            self.assertTrue(list((Path(directory) / "config" / "saves").glob("sector-serpulo-*.msav")))
            with LocalWorker(directory, campaign=True) as worker:
                restored = CampaignClient(worker).request("open", sector="groundZero")
                self.assertEqual(restored["observation"]["stock"]["copper"], obs["stock"]["copper"])
                self.assertTrue(restored["catalog"]["blocks"]["mechanical-drill"]["unlocked"])


    def test_ammunition_can_depend_on_queued_construction(self):
        with LocalWorker(campaign=True) as worker:
            client = CampaignClient(worker)
            opened = client.request("open", sector="groundZero")
            board = SectorBoard(opened["map"], opened["observation"], opened["catalog"])
            self.assertTrue(board.gather("copper", 125))
            response = client.request("step", ticks=600, actions=board.actions)
            for _ in range(6):
                if response["observation"]["queue"] == 0:
                    break
                response = client.request("step", ticks=600, actions=[])
            cell = (board.core[0], board.core[1] + 5)
            order = [
                {"kind": "RESEARCH", "name": "duo"},
                build("duo", cell),
                {"kind": "LOAD", "item": "copper", "x": cell[0], "y": cell[1]},
            ]
            outcome = client.request("step", ticks=600, actions=order)
            self.assertEqual(outcome["results"], ["researched", "queued", "queued"])
            turret = next(b for b in outcome["observation"]["structures"] if b["block"] == "duo" and b["team"] == 1)
            self.assertEqual(turret["ammo"], turret["ammo_capacity"])
            self.assertEqual(outcome["observation"]["stock"]["copper"], 25)
