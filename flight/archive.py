"""Freeze ordered batches, hashes and results after a run completes."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
from .report import summarize
from .search import store


def export(run, output, expected=None):
    data = run / "data"
    files = sorted(data.glob("[0-9]*.json"))
    done = data / "done.json"
    if done.exists():
        expected = json.loads(done.read_text())["generations"]
    if not expected or [p.name for p in files] != [f"{i:06d}.json" for i in range(expected)]:
        raise ValueError("missing or incomplete generations")
    output.mkdir(parents=True, exist_ok=True)
    path = output / "episodes.jsonl.gz"
    temp = path.with_suffix(".tmp")
    with temp.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as stream:
        for p in files:
            stream.write((json.dumps(json.loads(p.read_text()), separators=(",", ":")) + "\n").encode())
    temp.replace(path)
    summary = summarize(data)
    if summarize(path) != summary:
        raise ValueError("archive mismatch")
    store(output / "report.json", summary)
    for name in ("policy.json", "state.json", "done.json", "baseline.json", "candidate.json"):
        source = (data / name) if (data / name).is_file() else run / name
        if source.is_file():
            store(output / name, json.loads(source.read_text()))
    store(
        output / "manifest.json",
        dict(
            generations=expected,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            sources=(run / "sha256sum").read_text().splitlines(),
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--expected", type=int)
    export(**vars(parser.parse_args()))
