"""Produce a second squadron with player deliveries, leaving the core perimeter free."""

from .raid import xy


def facilities(core):
    x, y = xy(core)
    return [
        dict(kind="BUILD", block=block, x=x + i, y=y + j, rotation=0)
        for i, j, block in (
            (11, 6, "additive-reconstructor"),
            (8, 6, "air-factory"),
            (8, 10, "air-factory"),
            (12, 10, "power-node-large"),
        )
    ]


def restock(o, facilities):
    # Keep the main reconstructor supplied when refining cannot match consumption.
    if o["stock"]["silicon"] < 600:
        return []
    core = o["core"]
    plants = {xy(b) for b in facilities}
    actions = []
    for b in o["structures"]:
        if xy(b) not in plants or b["team"] != o["team"]:
            continue
        if b["block"] == "air-factory":
            if b["config"] != "0":
                actions.append(dict(kind="CONFIG", x=b["x"], y=b["y"], value="flare"))
                continue
            items = ["silicon"]
        elif b["block"] == "additive-reconstructor":
            items = ["graphite", "silicon"]
        else:
            continue
        item = min(items, key=lambda k: b["inventory"].get(k, 0))
        if b["inventory"].get(item, 0) < 45 and o["stock"][item] > 100:
            actions.append(
                dict(kind="HAUL", x=b["x"], y=b["y"], from_x=core["x"], from_y=core["y"], item=item)
            )
    return actions
