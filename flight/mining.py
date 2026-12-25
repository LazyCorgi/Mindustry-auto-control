"""Experimental terminal titanium outpost. Offsets use the landing core as origin."""


def outpost(core):
    x, y = core["x"], core["y"]

    def build(dx, dy, block):
        return dict(kind="BUILD", x=x + dx, y=y + dy, block=block)

    def link(dx, dy, tx, ty):
        return dict(kind="LINK", x=x + dx, y=y + dy, to_x=x + tx, to_y=y + ty)

    builds = [
        build(0, -6, "phase-conveyor"),
        build(-11, -6, "phase-conveyor"),
        build(-13, -6, "mass-driver"),
        build(-15, -12, "power-node-large"),
        build(-24, -23, "power-node-large"),
        build(-37, -23, "power-node-large"),
        build(-46, -33, "power-node-large"),
        build(-50, -41, "mass-driver"),
        build(-50, -38, "blast-drill"),
        build(-54, -42, "blast-drill"),
        build(-53, -39, "water-extractor"),
        build(-56, -39, "water-extractor"),
    ]
    links = [link(-11, -6, 0, -6), link(-50, -41, -13, -6)]
    builds.append(build(-12, -2, "blast-drill"))
    builds.extend(build(dx, -3, "titanium-conveyor") for dx in range(-9, -5))
    for dx in (8, 10, 12):
        for dy in (-5, -3):
            builds.append(build(dx, dy, "rtg-generator"))
            links.append(dict(kind="HAUL", x=x + dx, y=y + dy, from_x=x, from_y=y, item="phase-fabric"))
    builds.append(build(10, -1, "power-node-large"))
    return builds, links
