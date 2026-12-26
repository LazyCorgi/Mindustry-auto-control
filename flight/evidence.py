"""Preserve complete generations, including unsuccessful candidates and timeouts."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
from statistics import mean, median

from .report import batches
from .search import store


def summarize(rows):
    ok = [r for r in rows if "error" not in r]
    wins = [r for r in ok if r["captured"]]

    def avg(key):
        return round(mean(r[key] for r in ok), 2) if ok else None

    return dict(
        episodes=len(rows),
        errors=len(rows) - len(ok),
        captures=len(wins),
        losses=sum(r["lost"] for r in ok),
        median_capture_tick=median(r.get("capture_tick") or r["tick"] for r in wins) if wins else None,
        mean_tick=avg("tick"),
        mean_peak_active=avg("active"),
        mean_radius=avg("radius"),
        best_wave=max((r["wave"] for r in ok), default=None),
        mean_received={
            k: round(mean(r["received"].get(k, 0) for r in ok), 2)
            for k in ("copper", "lead", "graphite", "silicon", "titanium")
        }
        if ok
        else {},
    )


def select(rows, minimum=8):
    groups = defaultdict(list)
    for row in rows:
        if "error" not in row:
            groups[json.dumps(row["policy"], sort_keys=True)].append(row)
    candidates = []
    for key, samples in groups.items():
        if len(samples) < minimum:
            continue
        stats = summarize(samples)
        score = (
            stats["captures"] / len(samples),
            -(stats["median_capture_tick"] or 0) if stats["captures"] else stats["mean_tick"],
            stats["mean_peak_active"],
        )
        candidates.append((score, key, stats))
    if not candidates:
        raise ValueError("no policy with enough repeats")
    _, key, stats = max(candidates)
    return dict(policy=json.loads(key), training=stats)


def export(run, out):
    state = json.loads((run / "data/state.json").read_text())
    if state["last"] < state["end"]:
        raise ValueError("run still active")
    files = sorted((run / "data").glob("[0-9]*.json"))
    if len(files) != state["generation"]:
        raise ValueError("missing generations")
    rows = []
    records = []
    cfg = state["config"]
    for i, path in enumerate(files):
        batch = json.loads(path.read_text())
        if batch["generation"] != i or len(batch["results"]) != cfg["workers"]:
            raise ValueError(path)
        for r in batch["results"]:
            if (
                r["seed"] != cfg["seed"] + i
                or r["sector"] != cfg["sector"]
                or r["difficulty"] != cfg["difficulty"]
            ):
                raise ValueError(path)
            rows.append(r)
        records.append(json.dumps(batch, separators=(",", ":")))
    candidate = select(rows)
    out.mkdir(parents=True)
    data = out / "episodes.jsonl.gz"
    data.write_bytes(gzip.compress(("\n".join(records) + "\n").encode(), mtime=0))
    manifest = dict(
        config=cfg,
        generations=len(files),
        start=datetime.fromtimestamp(state["start"], timezone.utc).isoformat(),
        elapsed=round(state["last"] - state["start"], 2),
        sha256=hashlib.sha256(data.read_bytes()).hexdigest(),
        summary=summarize(rows),
        candidate=candidate,
    )
    store(out / "manifest.json", manifest)
    (out / "sha256sum").write_bytes((run / "sha256sum").read_bytes())
    return manifest


def pairs(folder):
    result = defaultdict(lambda: [[], []])
    seen = set()
    for path in sorted(folder.glob("*.json")):
        batch = json.loads(path.read_text())
        k = batch["sector"], batch["seed"]
        if k in seen or len(batch["results"]) != 2:
            raise ValueError(path)
        seen.add(k)
        a, b = batch["results"]
        if a["policy"] != dict(b["policy"], outer=0) or a["difficulty"] != b["difficulty"]:
            raise ValueError(path)
        for i, r in enumerate((a, b)):
            if (r["sector"], r["seed"]) != k:
                raise ValueError(path)
            result[k[0]][i].append(r)
    return {k: dict(no_outer=summarize(a), deployed=summarize(b)) for k, (a, b) in result.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--export", type=Path)
    parser.add_argument("--pairs", action="store_true")
    args = parser.parse_args()
    if args.export:
        out = export(args.run, args.export)
    elif args.pairs:
        out = pairs(args.run)
    else:
        out = summarize([r for b in batches(args.run) for r in b["results"]])
    print(json.dumps(out, indent=2))
