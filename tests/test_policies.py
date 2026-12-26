import json
import io
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from flight.replay import DEFAULT
from flight.sequence import initial, mutate
from flight.report import summarize
from flight.assault import assault


class PolicyTests(unittest.TestCase):
    def test_plan_covers_all_cores_without_changing_parent(self):
        parent = initial(dict(size=12, guns=3, bend=0.2), 3)
        rng = Random(127)
        original = json.dumps(parent)
        for _ in range(80):
            plan = mutate(rng, parent)["plan"]
            self.assertEqual(sorted(s["rank"] for s in plan), [0, 1, 2])
        self.assertEqual(json.dumps(parent), original)

    def test_published_counts_from_episodes(self):
        path = DEFAULT.parent / "assault01.jsonl"
        with TemporaryDirectory() as folder:
            for i, line in enumerate(path.read_text().splitlines()):
                (Path(folder) / f"{i}.json").write_text(line)
            actual = summarize(Path(folder))
        self.assertEqual(actual, json.loads((DEFAULT.parent / "assault01" / "report.json").read_text()))

    def test_pair_requires_matching_seed(self):
        with TemporaryDirectory() as folder:
            rows = [dict(seed=i, difficulty="eradication", error="failed") for i in range(2)]
            (Path(folder) / "0.json").write_text(
                json.dumps(dict(stage="test", sector="a", results=rows))
            )
            with self.assertRaises(ValueError):
                summarize(Path(folder))

    def test_fungal_pass_native_capture(self):
        policy = json.loads(DEFAULT.read_text())["fungalPass"]
        log = io.StringIO()
        result = assault("fungalPass", 950000, log=log, **policy)
        events = [json.loads(line) for line in log.getvalue().splitlines()]
        self.assertEqual(events[0]["event"], "launch")
        self.assertTrue(events[0]["rts"])
        self.assertEqual(events[-1]["tick"], result["tick"])
        self.assertTrue(any(row["event"] == "dispatch" for row in events))
        steps = [row for row in events if row["event"] == "step"]
        self.assertTrue(all(len(s["actions"]) == len(s["results"]) for s in steps))
        self.assertTrue(steps[-1]["captured"])
        self.assertTrue(result["captured"], result)
        self.assertEqual(result["cores"], 2)
        self.assertFalse(result["lost"])
        self.assertGreater(result["sent"], 0)

    def test_archived_final_pairs(self):
        import hashlib
        from flight.report import batches

        folder = DEFAULT.parent / "final01"
        archive = folder / "episodes.jsonl.gz"
        manifest = json.loads((folder / "manifest.json").read_text())
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), manifest["sha256"])
        self.assertEqual(summarize(archive), json.loads((folder / "report.json").read_text()))
        policies = json.loads(DEFAULT.read_text())
        pairs = set()
        for batch in batches(archive):
            key = batch["sector"], batch["seed"]
            self.assertNotIn(key, pairs)
            pairs.add(key)
            self.assertEqual(batch["policies"][1], policies[batch["sector"]])
            self.assertEqual(batch["level"], "eradication")
            self.assertEqual(len(batch["results"]), 2)
            for row in batch["results"]:
                self.assertNotIn("error", row)
                self.assertEqual(row["seed"], batch["seed"])
                self.assertLessEqual(row["tick"], 48000)
        self.assertEqual(len(pairs), 100)
