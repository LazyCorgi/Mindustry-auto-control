def production(core, sides=(0, 2)):
    builds, configs = [], {}

    def place(x, y, block, rotation=0, value=None):
        for _ in range(side):
            x, y = -y, x
        x, y = x + core["x"], y + core["y"]
        builds.append(dict(kind="BUILD", x=x, y=y, block=block, rotation=(rotation + side) % 4))
        if value:
            configs[x, y] = value

    for side in sides:
        place(1, 5, "additive-reconstructor")
        place(-2, 5, "air-factory", value="flare")
        place(-2, 3, "unloader", value="silicon")
        place(0, 3, "unloader", value="graphite")
        place(2, 3, "unloader", value="silicon")
        place(-5, 5, "power-node-large")
    return builds, configs


def configure(o, configs):
    actions = []
    for b in o["structures"]:
        point = b["x"], b["y"]
        if point in configs and "config" in b:
            value = configs[point]
            if b["config"] != ("0" if value == "flare" else value):
                actions.append(dict(kind="CONFIG", x=point[0], y=point[1], value=value))
    return actions


def heavy(core, refine=False):
    """T3 air line. Feed all three stages directly from the core perimeter."""
    builds, configs = [], {}

    def place(x, y, block, rotation=0, value=None):
        x, y = x + core["x"], y + core["y"]
        builds.append(dict(kind="BUILD", x=x, y=y, block=block, rotation=rotation, filter=value or ""))
        if value:
            configs[x, y] = value

    for sign in (1,) if refine else (-1, 1):
        place(3 * sign, -5, "cyclone")
        place(2 * sign, -3, "unloader", value="surge-alloy")
    for sign in (-1, 1):
        for y in ((0,) if refine else (-2, 0)) if sign < 0 else (-3, -1, 1):
            place(4 if sign > 0 else -5, y, "rtg-generator")
            place(sign * 3, max(-2, y), "unloader", value="thorium")
    if refine:
        place(0, -4, "vault")
        place(-4, -4, "silicon-crucible")
        place(-2, -3, "unloader", value="sand")
        place(-2, -4, "unloader", value="coal")
        place(-3, -2, "unloader", value="pyratite")
        place(-2, -5, "titanium-conveyor")
    shift = 3 if refine else 0
    place(0, -5 - shift, "overdrive-dome")
    place(-1, -3 - shift, "unloader", value="phase-fabric")
    place(1, -3 - shift, "unloader", value="silicon")
    place(5, -5, "power-node-large")
    place(2, 6, "multiplicative-reconstructor")
    place(-2, 5, "additive-reconstructor")
    place(-5, 5, "air-factory", value="flare")
    for i, item in enumerate(["graphite", "silicon", "silicon", "titanium", "metaglass"]):
        place(i - 2, 3, "unloader", value=item)
    place(-3, 2, "unloader", value="silicon")
    place(-4, 2, "titanium-conveyor", 1)
    place(-4, 3, "titanium-conveyor", 1)
    place(-7, 2, "power-node-large")
    place(7, 2, "micro-processor")
    return builds, configs


# The processor releases loaded units so the player can select them via RTS.
LOAD_PROGRAM = """ubind @zenith
sensor amount @unit @totalItems
jump 0 greaterThan amount 0
ulocate building core false @copper cx cy found home
jump 0 equal found 0
ucontrol approach cx cy 3 0 0
ucontrol itemTake home @blast-compound 100 0 0
sensor amount @unit @totalItems
jump 0 equal amount 0
ucontrol unbind 0 0 0 0 0
end"""


def footprint(b, size):
    x0 = b["x"] - (size - 1) // 2
    y0 = b["y"] - (size - 1) // 2
    return {(x0 + i, y0 + j) for i in range(size) for j in range(size)}


def exit_tile(action, size):
    dx, dy = ((1, 0), (0, 1), (-1, 0), (0, -1))[action["rotation"]]
    return action["x"] + dx * (size // 2 + 1), action["y"] + dy * (size // 2 + 1)


def prepare(frame, refine=False):
    """Fit the same blueprint in four rotations, minimizing dismantled buildings."""
    o = frame["observation"]
    core = o["core"]
    sizes = {k: b["size"] for k, b in frame["catalog"]["blocks"].items()}
    terrain = frame["map"]["terrain"]
    occupied = {}
    for b in o["structures"]:
        if abs(b["x"] - core["x"]) <= 16 and abs(b["y"] - core["y"]) <= 16:
            for point in footprint(b, b["size"]):
                occupied[point] = b
    builds, _ = heavy(core, refine)
    choices = []
    for turn in range(4):
        cells = set()
        for a in builds:
            square = footprint(a, sizes[a["block"]])
            if cells & square:
                raise ValueError(("blueprint overlaps", a))
            cells |= square
        output = next(a for a in builds if a["block"] == "multiplicative-reconstructor")
        port = exit_tile(output, sizes[output["block"]])
        if port in cells:
            raise ValueError("blocked aircraft exit")
        cells.add(port)
        blocked = {(b["x"], b["y"]): b for p in cells if (b := occupied.get(p))}
        if all(
            0 <= y < len(terrain) and 0 <= x < len(terrain[y]) and terrain[y][x] == "."
            for x, y in cells
        ) and all(
            b["team"] == o["team"] and not b["block"].startswith("core-") for b in blocked.values()
        ):
            clear = [dict(kind="BREAK", x=x, y=y) for x, y in sorted(blocked)]
            choices.append((len(clear), turn, clear, builds))
        # Even blocks are anchored at the lower left of their central four tiles.
        builds = [
            dict(
                a,
                x=core["x"] - (a["y"] - core["y"]) - int(sizes[a["block"]] % 2 == 0),
                y=core["y"] + a["x"] - core["x"],
                rotation=(a["rotation"] + 1) % 4,
            )
            for a in builds
        ]
    if not choices:
        raise ValueError("no valid orientation")
    _, _, clear, builds = min(choices)
    configs = {(a["x"], a["y"]): a["filter"] for a in builds if a["filter"]}
    return clear, builds, configs


def sand_supply(frame, builds):
    """Find a sand-only blast drill touching the crucible, excluding all occupied tiles."""
    c = next(b for b in builds if b["block"] == "silicon-crucible")
    occupied = set()
    for b in frame["observation"]["structures"]:
        if abs(b["x"] - c["x"]) < 12 and abs(b["y"] - c["y"]) < 12:
            occupied.update(footprint(b, b["size"]))
    for b in builds:
        occupied.update(footprint(b, frame["catalog"]["blocks"][b["block"]]["size"]))
    m = frame["map"]
    options = []
    for dx in range(-4, 4):
        for dy in range(-4, 4):
            x, y = c["x"] + dx, c["y"] + dy
            drill = dict(kind="BUILD", x=x, y=y, block="blast-drill")
            area = footprint(drill, 4)
            if area & occupied or not any(
                abs(i - x2) + abs(j - y2) == 1 for i, j in area for x2, y2 in footprint(c, 3)
            ):
                continue
            if not all(
                0 <= j < len(m["terrain"])
                and 0 <= i < len(m["terrain"][j])
                and m["terrain"][j][i] == "."
                for i, j in area
            ):
                continue
            ores = [m["ore_types"].get(m["ore"][j][i]) for i, j in area]
            if set(ores) <= {"sand", None} and "sand" in ores:
                options.append((ores.count("sand"), x, y, drill))
    return [max(options)[-1]] if options else []
