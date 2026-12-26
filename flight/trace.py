"""Compact, append-only evidence from the same worker that executes a replay."""

import json
from game_bridge.transport import GAME_VERSION


def write(stream, kind, **fields):
    if stream is not None:
        stream.write(json.dumps(dict(event=kind, **fields), separators=(",", ":")) + "\n")
        stream.flush()


def observe(stream, o, actions, results):
    if stream is None:
        return
    write(
        stream,
        "step",
        tick=o["tick"],
        actions=actions,
        results=results,
        activity=o["activity"],
        last=o["last"],
        queue=o["queue"],
        built=o["built"],
        skipped=o["skipped"],
        stock={name: n for name, n in o["stock"].items() if n},
        received=o["received"],
        core=o["core"],
        enemies=len(o["enemies"]),
        destroyed=len(o["destroyed"]),
        hostile_cores=[
            {k: b[k] for k in ("x", "y", "health")}
            for b in o["structures"]
            if b["team"] != o["team"] and b["block"].startswith("core-")
        ],
        squad=o["units"],
        minimum_power=min((n["minimum"] for n in o["networks"]), default=None),
        captured=o["captured"],
        lost=o["lost"],
    )


def start(stream, o, seed, policy):
    write(
        stream,
        "launch",
        game=GAME_VERSION,
        seed=seed,
        sector=o["name"],
        rts=o["rts"],
        enemy_health=o["enemy_health"],
        enemy_build=o["enemy_build"],
        stock=o["stock"],
        core=o["core"],
        rts_enabled=o["rts_enabled"],
        all_tech=True,
        skip_prerequisites=True,
        policy=policy,
    )
