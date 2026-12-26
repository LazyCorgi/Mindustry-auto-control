"""Re-scan liberated ground and extend only surviving transport trees."""

from .grid import Grid, DIR, xy


def reopen(frame, old):
    grid = Grid(frame)
    o = frame["observation"]
    belts = {
        xy(b): DIR[b["rotation"]]
        for b in o["structures"]
        if b["team"] == o["team"] and b["block"] == "conveyor"
    }
    for p, q in old.tree.items():
        if q not in grid.core and q not in grid.tree:
            continue
        if belts.get(p) == (q[0] - p[0], q[1] - p[1]):
            grid.tree[p] = q
            grid.load[p] = old.load[p]
    grid.inputs.update(old.inputs)
    return grid


def expand(grid):
    reach = max((d for sites in grid.sites.values() for d, _, _ in sites), default=0)
    actions, links = backbone(grid)
    if actions:
        yield actions
        yield links
    for portion in (1, 0.9, 0.7, 0.5):
        for product in ("graphite", "silicon", "copper", "lead", "graphite", "silicon"):
            if product in ("graphite", "silicon"):
                yield grid.refine(product, reach * portion)
            else:
                yield grid.mine(product, reach * portion)


def backbone(grid, item="coal", minimum=80, nearest=False):
    """Find a minimum-bridge-count route from a chosen resource patch to the core."""
    from collections import deque
    from .grid import edge, build, around

    goals = edge(grid.core) & grid.free
    if not goals:
        return [], []
    free = grid.free - grid.inputs
    queue = deque(sorted(goals))
    parent = dict.fromkeys(queue)
    while queue:
        x, y = queue.popleft()
        for dx, dy in DIR:
            for d in range(4, 0, -1):
                q = x + d * dx, y + d * dy
                if q in parent or q not in free:
                    continue
                parent[q] = (x, y)
                queue.append(q)
    for radius, (x, y), _ in sorted(grid.sites[item], reverse=not nearest):
        if radius < minimum:
            continue
        for p in [(x + 4, y), (x - 4, y), (x, y - 4), (x, y + 4)]:
            if p not in parent:
                continue
            chain = []
            while p is not None:
                chain.append(p)
                p = parent[p]
            if len(chain) < 2 or set(around(chain[-2])) & grid.core:
                continue
            actions = [build("bridge-conveyor", pos) for pos in reversed(chain)]
            grid.claim(actions)
            # Only the terminal dumps. Its incoming side must face away from the core.
            grid.tree[chain[-1]] = min(set(around(chain[-1])) & grid.core)
            links = []
            for a, b in zip(chain[-2::-1], chain[:0:-1]):
                grid.tree[a] = b
                links.append(dict(kind="LINK", x=a[0], y=a[1], to_x=b[0], to_y=b[1]))
            return actions, links
    return [], []
