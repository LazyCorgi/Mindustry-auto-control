import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from flight.report import batches
from flight.evidence import pairs, select, summarize


class EvidenceTests(unittest.TestCase):
    def test_published_training(self):
        for manifest in Path("exports/settle").glob("*/manifest.json"):
            m = json.loads(manifest.read_text())
            source = manifest.with_name("source.tar.gz")
            self.assertEqual(m["source_sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
            archive = manifest.with_name("episodes.jsonl.gz")
            self.assertEqual(m["sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())
            data = list(batches(archive))
            self.assertEqual([b["generation"] for b in data], list(range(m["generations"])))
            rows = [r for b in data for r in b["results"]]
            self.assertEqual(m["summary"], summarize(rows))
            self.assertEqual(m["candidate"], select(rows))

    def test_bad_pair(self):
        with TemporaryDirectory() as folder:
            d = Path(folder)
            a = dict(policy=dict(outer=0), sector="a", seed=1, difficulty="hard")
            b = dict(a, seed=2, policy=dict(outer=3))
            (d / "bad.json").write_text(json.dumps(dict(sector="a", seed=1, results=[a, b])))
            with self.assertRaises(ValueError):
                pairs(d)

    def test_paired_holdouts(self):
        root = Path("exports/settle")
        actual = pairs(root / "pairs")
        self.assertEqual(actual, json.loads((root / "comparison.json").read_text()))
        policies = json.loads((root / "policy.json").read_text())
        for path in (root / "pairs").glob("*.json"):
            row = json.loads(path.read_text())
            policy = row["results"][1]["policy"]
            for k, v in policies[row["sector"]].items():
                self.assertEqual(policy[k], v)

    def test_fixed_transfer(self):
        root = Path("exports/settle")
        records = [b["results"][0] for b in batches(root / "transfer.jsonl.gz")]
        self.assertEqual(len(records), 72)
        self.assertEqual(len({(r["sector"], r["seed"], r["difficulty"]) for r in records}), 72)
        self.assertEqual(len({json.dumps(r["policy"], sort_keys=True) for r in records}), 1)

    def test_equal_industrial_time(self):
        paths = sorted(Path("exports/settle/industry").glob("*.json"))
        self.assertEqual(len(paths), 12)
        for path in paths:
            batch = json.loads(path.read_text())
            left, right = batch["results"]
            self.assertEqual(left["policy"], right["policy"])
            for enabled, row in enumerate((left, right)):
                self.assertTrue(row["captured"])
                self.assertEqual(row["seed"], batch["seed"])
                self.assertEqual(row["expand_after"], bool(enabled))
                self.assertEqual(row["tick"] - row["capture_tick"], batch["after"])
                self.assertLessEqual(row["sustained_radius"], row["radius"])
            self.assertGreater(right["sustained_radius"], left["sustained_radius"])
