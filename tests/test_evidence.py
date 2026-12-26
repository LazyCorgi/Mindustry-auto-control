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

    def test_secondary_comparisons(self):
        from flight.study import report

        root = Path("exports/settle")
        for path in (root / "checks").glob("*/episodes.jsonl.gz"):
            data = list(batches(path))
            self.assertEqual(report(data), json.loads(path.with_name("summary.json").read_text()))
            if path.parent.name == "siegecheck":
                policy = json.loads((root / "policy.json").read_text())["planetaryTerminal"]
                for k, v in policy.items():
                    self.assertEqual(data[0]["results"][1]["policy"][k], v)

    def test_release_traces(self):
        import gzip

        root = Path("exports/settle")
        for sector, policy in json.loads((root / "policy.json").read_text()).items():
            results = json.loads((root / "traces" / f"{sector}.json").read_text())
            with gzip.open(root / "traces" / f"{sector}.jsonl.gz", "rt") as f:
                events = [json.loads(line) for line in f]
            self.assertFalse(any(events[0]["stock"].values()))
            self.assertTrue(events[0]["rts_enabled"])
            for key, value in policy.items():
                self.assertEqual(events[0]["policy"][key], value)
            self.assertEqual(events[-1]["tick"], results["tick"])
            self.assertEqual(events[-1]["captured"], results["captured"])
            steps = [e for e in events if e["event"] == "step"]
            self.assertTrue(all(len(e["actions"]) == len(e["results"]) for e in steps))
            self.assertFalse(any(a.get("block") == "landing-pad" for e in steps for a in e["actions"]))
            self.assertTrue(any(a["kind"] == "GATHER" for e in steps for a in e["actions"]))
