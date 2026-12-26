"""Aggregate complete generations only, keeping paired holdout results separate."""

from collections import defaultdict
from statistics import mean
from pathlib import Path
import gzip
import json
import sys


def batches(folder):
    if folder.is_dir():
        for file in sorted(folder.glob("[0-9]*.json")):
            yield json.loads(file.read_text())
    else:
        opener = gzip.open if folder.suffix == ".gz" else open
        with opener(folder, "rt") as stream:
            for line in stream:
                yield json.loads(line)


def summarize(folder):
    groups = defaultdict(list)
    pairs = defaultdict(list)
    for batch in batches(folder):
        rows = batch["results"]
        stage = batch.get("stage", "test" if batch.get("test") else "train")
        name = batch.get("sector", str(batch.get("target_index")))
        key = f"{stage}/{name}"
        groups[key].extend(rows)
        if stage == "test":
            if len(rows) % 2:
                raise ValueError(f"invalid pair in {folder}")
            for a, b in zip(rows[::2], rows[1::2]):
                if a["seed"] != b["seed"] or a["difficulty"] != b["difficulty"]:
                    raise ValueError(f"invalid pair in {folder}")
                pairs[name].append((a, b))
    summary = {}
    for key, rows in sorted(groups.items()):
        good = [r for r in rows if "error" not in r]
        summary[key] = dict(
            episodes=len(rows),
            errors=len(rows) - len(good),
            captured=sum(r["captured"] for r in good),
            cores=sum(r["cores"] for r in good),
            damaged=sum(r["damage"] > 0 for r in good),
            max_kills=max((r["kills"] for r in good), default=0),
        )
        if good and "mean" in good[0]:
            summary[key]["best_mean_distance"] = min(r["mean"] for r in good)
    for name, group in pairs.items():
        good = [(a, b) for a, b in group if "error" not in a and "error" not in b]
        row = dict(
            complete=len(good),
            incomplete=len(group) - len(good),
            baseline=sum(a["captured"] for a, b in good),
            selected=sum(b["captured"] for a, b in good),
            gains=sum(b["captured"] and not a["captured"] for a, b in good),
            losses=sum(a["captured"] and not b["captured"] for a, b in good),
        )
        if good and "mean" in good[0][0]:
            row.update(
                baseline_distance=mean(a["mean"] for a, b in good),
                selected_distance=mean(b["mean"] for a, b in good),
            )
        if good and "approach" in good[0][0]:
            for label, i in [("baseline", 0), ("selected", 1)]:
                row[label + "_approach"] = mean(pair[i]["approach"] for pair in good)
                row[label + "_kills"] = mean(pair[i]["kills"] for pair in good)
        summary["paired/" + name] = row
    return summary


if __name__ == "__main__":
    print(json.dumps(summarize(Path(sys.argv[1])), indent=2))
