"""Play native Serpulo sectors in an isolated, persistent Mindustry campaign."""

import argparse
import fcntl
from collections import deque
from dataclasses import dataclass
import json
import math
from pathlib import Path
import time

from .env import GAME_VERSION, ROOT, LocalWorker
from .campaign_service import AMMO, CampaignMonitor, supply_priorities
from .planner import adjacent


class CampaignClient:
    def __init__(self, worker, all_tech=False):
        self.worker = worker
        self.request_id = 0
        version = self.request("describe")
        if version["game"] != GAME_VERSION or version["schema"] != "serpulo-v1":
            raise RuntimeError("Incompatible Mindustry campaign worker")
        self.unlocked_tech = self.request("unlock_tech")["unlocked"] if all_tech else []

    def request(self, op, **fields):
        self.request_id += 1
        result = self.worker.exchange({
            "version": 1, "request_id": self.request_id, "op": op, **fields,
        })
        if result.get("request_id") != self.request_id or result.get("version") != 1:
            raise RuntimeError("Unexpected campaign response")
        if "error" in result:
            raise RuntimeError(f"{op}: {result['error']}")
        return result


def anchor(build):
    return build["x"], build["y"]


def footprint(position, size):
    x, y = position
    offset = (size - 1) // 2
    return {(x - offset + dx, y - offset + dy) for dx in range(size) for dy in range(size)}


def distance(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def build(block, cell, rotation=0):
    return {"kind": "BUILD", "block": block, "x": cell[0], "y": cell[1], "rotation": rotation}


@dataclass
class Route:
    source: tuple
    ore_tiles: int
    conveyors: list


@dataclass(frozen=True)
class DefenseOptions:
    shore_battery: int = 14
    shore_duos: int = 28
    shore_arcs: int = 9
    shore_walls: int = 26
    shore_generators: int = 3
    copper_drills: int = 8
    late_copper_reserve: int = 420
    shore_scatter: int = 7
    feedback: bool = True
    copper_target: float = 1.0
    expansion_batch: int = 3
    power_margin: float = 1.15
    routing_repair: bool = True
    coastal_hails: int = 8
    midgame_duos: int = 20
    midgame_barriers: int = 10
    shore_barriers: int = 18


class SectorBoard:
    def __init__(self, map_data, observation, catalog, denied=(), defense=DefenseOptions()):
        self.map = map_data
        self.observation = observation
        self.catalog = catalog
        self.core = anchor(observation["core"])
        self.core_footprint = footprint(self.core, observation["core"]["size"])
        self.stock = observation["stock"].copy()
        self.reserve_copper = (defense.late_copper_reserve if observation["win_wave"] >= 25
                               and observation["wave"] >= 25 and not observation["captured"] else 0)
        self.own = [b for b in observation["structures"] if b["team"] == observation["team"]]
        self.occupied = set().union(*(footprint(anchor(b), b["size"]) for b in observation["structures"]))
        self.spawns = [anchor(b) for b in map_data["spawns"]]
        self.axes = self.approach_directions()
        self.actions = []
        self.researching = set()
        self.denied = denied
        self.defense = defense

    def approach_directions(self):
        count = {}
        points = self.map.get("approaches") or self.map["spawns"]
        incoming = [enemy for enemy in self.observation["enemies"] if not enemy["flying"]
                    and 4 <= distance(anchor(enemy), self.core) <= 40]
        for target, weight in [(point, 2) for point in points] + [(point, 3) for point in incoming]:
            dx = target["x"] - self.core[0]
            dy = target["y"] - self.core[1]
            if dx == dy == 0:
                continue
            angle = round(math.atan2(dy, dx) / (math.pi / 4))
            count[angle % 8] = count.get(angle % 8, 0) + weight
        return [i for i, _ in sorted(count.items(), key=lambda row: (-row[1], row[0]))] or [2]

    def frontage(self, forward, side, axis=None):
        theta = (self.axes[0] if axis is None else axis) * math.pi / 4
        ux, uy = math.cos(theta), math.sin(theta)
        return (round(self.core[0] + forward * ux - side * uy),
                round(self.core[1] + forward * uy + side * ux))

    def blocked(self, cell):
        x, y = cell
        rows = self.map["terrain"]
        return not (0 <= y < len(rows) and 0 <= x < len(rows[y]) and rows[y][x] == ".") or cell in self.occupied

    def constructible(self, cell, size):
        return all(not self.blocked(tile) and all(math.dist(tile, spawn) >= self.observation["spawn_radius"] + 1
            for spawn in self.spawns) for tile in footprint(cell, size))

    def ore(self, cell):
        x, y = cell
        return self.map["ore_types"].get(self.map["ore"][y][x], "")

    def structures(self, *blocks):
        return [b for b in self.own if b["block"] in blocks]

    def charge(self, costs):
        if any(self.stock.get(item, 0) < amount + (self.reserve_copper if item == "copper" else 0)
               for item, amount in costs.items()):
            return False
        for item, amount in costs.items():
            self.stock[item] -= amount
        return True

    def reserve(self, commands):
        if len(self.actions) + len(commands) > 90:
            return False
        costs = {}
        for command in commands:
            if (command["block"], command["x"], command["y"]) in self.denied:
                return False
            item = self.catalog["blocks"][command["block"]]
            if not item["unlocked"]:
                return False
            for name, amount in item["cost"].items():
                costs[name] = costs.get(name, 0) + amount
        if not self.charge(costs):
            return False
        for command in commands:
            block = self.catalog["blocks"][command["block"]]
            self.occupied.update(footprint(anchor(command), block["size"]))
        self.actions.extend(commands)
        return True

    def research(self, name):
        node = self.catalog["research"].get(name)
        if node and not node["unlocked"] and node["available"] and name not in self.researching and self.charge(node["cost"]):
            self.actions.append({"kind": "RESEARCH", "name": name})
            self.researching.add(name)

    def research_chain(self, names):
        for name in names:
            seen = set()
            while name and name not in seen:
                seen.add(name)
                node = self.catalog["research"].get(name)
                if node is None or node["unlocked"]:
                    break
                if node["available"]:
                    self.research(name)
                    break
                name = node["parent"]

    def gather(self, resource, count):
        deposits = []
        for y, row in enumerate(self.map["ore"]):
            for x, code in enumerate(row):
                cell = x, y
                if self.map["ore_types"].get(code) == resource and not self.blocked(cell):
                    deposits.append(cell)
        if not deposits:
            return False
        origin = self.core if self.observation["pilot"] is None else anchor(self.observation["pilot"])
        position = min(deposits, key=lambda p: distance(p, self.core) + 0.35 * distance(p, origin))
        self.actions.append({"kind": "GATHER", "x": position[0], "y": position[1], "count": count})
        return True

    def nearby_drills(self, resource, center, radius, drill="mechanical-drill"):
        ores = self.map["ore"]
        x0, y0 = center
        size = self.catalog["blocks"][drill]["size"]
        tier = ("copper", "lead", "coal", "sand", "scrap", "titanium") if drill == "pneumatic-drill" else (
            "copper", "lead", "coal", "sand", "scrap"
        )
        for y in range(max(0, y0 - radius), min(len(ores), y0 + radius + 1)):
            for x in range(max(0, x0 - radius), min(len(ores[y]), x0 + radius + 1)):
                pos = x, y
                if self.ore(pos) != resource or not self.constructible(pos, size):
                    continue
                materials = [self.ore(tile) for tile in footprint(pos, size)]
                count = materials.count(resource)
                if any(material in tier and material != resource for material in materials):
                    continue
                yield pos, count

    def routes_to(self, destination, radius):
        available = {}
        queue = deque()
        for target in sorted(destination):
            for rx, pos in enumerate(adjacent(target)):
                if pos not in destination and not self.blocked(pos):
                    available[pos] = (target, (rx + 2) % 4, 1)
                    queue.append(pos)
        while queue:
            pos = queue.popleft()
            length = available[pos][2]
            if length >= radius:
                continue
            for rx, other in enumerate(adjacent(pos)):
                if other not in available and other not in destination and not self.blocked(other):
                    available[other] = (pos, (rx + 2) % 4, length + 1)
                    queue.append(other)
        return available

    def drill_route(self, position, count, destinations, paths, size=2):
        occupied = footprint(position, size)
        starts = {near for tile in occupied for near in adjacent(tile) if near not in occupied}
        if starts & destinations:
            return Route(position, count, [])
        for start in sorted(starts & paths.keys(), key=lambda cell: (paths[cell][2], cell)):
            result, pos = [], start
            while pos not in occupied and pos not in destinations and pos in paths:
                following, rotation, _ = paths[pos]
                result.append(build("conveyor", pos, rotation))
                pos = following
            if pos in destinations:
                return Route(position, count, result)
        return None

    def reachable_receivers(self, targets, include_routers=False):
        predecessors = {}
        for belt in self.structures("conveyor", "titanium-conveyor"):
            pos = anchor(belt)
            target = tuple(adjacent(pos))[belt["rotation"]]
            predecessors.setdefault(target, []).append(pos)
        if include_routers:
            for router in self.structures("router"):
                pos = anchor(router)
                for target in adjacent(pos):
                    predecessors.setdefault(target, []).append(pos)
        connected = set(targets)
        wave = deque(connected)
        while wave:
            for source in predecessors.get(wave.popleft(), ()):
                if source not in connected:
                    connected.add(source)
                    wave.append(source)
        return connected

    def core_receivers(self):
        return self.reachable_receivers(self.core_footprint)

    def economy(self, resource, amount, separate=False):
        connected = self.core_receivers()
        receivers = self.core_footprint if separate else connected
        existing = sum(
            b.get("ore") == resource and any(near in connected for cell in footprint(anchor(b), b["size"])
                for near in adjacent(cell)) for b in self.structures("mechanical-drill", "pneumatic-drill")
        )
        if existing >= amount or not self.catalog["blocks"]["mechanical-drill"]["unlocked"]:
            return False
        paths = self.routes_to(receivers, 39)
        choices = []
        drills = ["mechanical-drill"]
        upgraded = self.catalog["blocks"].get("pneumatic-drill", {})
        if self.defense.feedback and upgraded.get("unlocked") and self.stock["graphite"] >= 24:
            drills.append("pneumatic-drill")
        for drill in drills:
            for position, count in self.nearby_drills(resource, self.core, 36, drill):
                route = self.drill_route(position, count, receivers, paths)
                if route is not None:
                    benefit = count * (1.45 if drill == "pneumatic-drill" else 1)
                    choices.append((len(route.conveyors) - 4 * benefit, drill, route))
        choices.sort(key=lambda choice: (choice[0], distance(choice[2].source, self.core), choice[2].source))
        return any(self.reserve([build(drill, route.source), *reversed(route.conveyors)])
                   for _, drill, route in choices)

    def powered_plant(self, block, resources, product=None, near=()):
        info = self.catalog["blocks"].get(block)
        if not info or not info["unlocked"] or any(self.stock.get(k, 0) < v for k, v in info["cost"].items()):
            return False
        core_x, core_y = self.core
        drill_sets = {resource: list(self.nearby_drills(resource, self.core, 43)) for resource in resources}
        if any(not value for value in drill_sets.values()):
            return False
        receivers = self.core_receivers()
        core_paths = self.routes_to(receivers, 36)
        candidates = []
        for dy in (0, -4, 4, -8, 8, -12, 12, -16, 16):
            for dx in (0, -4, 4, -8, 8, -12, 12, -16, 16, 20):
                pos = core_x + dx, core_y + dy
                if (near and all(math.dist(pos, node) > 5.6 for node in near)) or not self.constructible(pos, info["size"]):
                    continue
                destination = footprint(pos, info["size"])
                trial = []
                occupied = self.occupied.copy()
                if product:
                    output = self.drill_route(pos, 0, receivers, core_paths)
                    if output is None:
                        continue
                    trial.extend(reversed(output.conveyors))
                    self.occupied.update(anchor(action) for action in trial)
                self.occupied.update(destination)
                for resource in resources:
                    paths = self.routes_to(destination, 35)
                    viable = []
                    for drill, count in drill_sets[resource]:
                        if not self.constructible(drill, 2):
                            continue
                        route = self.drill_route(drill, count, destination, paths)
                        if route:
                            viable.append(route)
                    route = min(viable, key=lambda r: (len(r.conveyors) - r.ore_tiles * 2, r.source), default=None)
                    if route is None:
                        break
                    trial.append(build("mechanical-drill", route.source))
                    trial.extend(reversed(route.conveyors))
                    self.occupied.update(footprint(route.source, 2))
                    self.occupied.update(anchor(action) for action in route.conveyors)
                else:
                    copper = info["cost"].get("copper", 0) + len(trial) + 11 * len(resources)
                    if copper <= self.stock["copper"]:
                        candidates.append((len(trial) + distance(pos, self.core) * .25, pos, trial))
                self.occupied = occupied
        for _, pos, trial in sorted(candidates):
            if self.reserve([build(block, pos), *trial]):
                return True
        return False

    def utility(self, block, center=None, radius=8, anchor_near=None, link_nodes=()):
        info = self.catalog["blocks"].get(block)
        if not info or not info["unlocked"]:
            return False
        center = self.core if center is None else center
        origin = center if anchor_near is None else anchor_near
        positions = [(x, y) for x in range(center[0] - radius, center[0] + radius + 1)
                     for y in range(center[1] - radius, center[1] + radius + 1)]
        positions.sort(key=lambda pos: (math.dist(pos, origin), distance(pos, self.core), pos))
        return any(self.constructible(pos, info["size"]) and
                   (not link_nodes or any(math.dist(pos, node) <= 5.6 for node in link_nodes))
                   and self.reserve([build(block, pos)]) for pos in positions)

    def tutorial_power(self):
        obs = self.observation
        if obs["name"] != "frozenForest" or obs["wave_timer_enabled"] or obs["captured"]:
            return False

        if not self.structures("graphite-press"):
            if not self.catalog["research"].get("coal", {}).get("unlocked") and self.economy("coal", 1):
                return True
            self.research("graphite-press")
            return bool(self.actions) or self.powered_plant("graphite-press", ["coal"], "graphite")
        if self.stock["graphite"] < 5:
            return False
        self.research_chain(("combustion-generator", "power-node", "battery", "arc"))
        if self.actions:
            return True
        if not self.structures("combustion-generator"):
            return self.powered_plant("combustion-generator", ["coal"])
        generator = anchor(self.structures("combustion-generator")[0])
        if not self.structures("power-node"):
            return self.utility("power-node", generator, 4, self.core)
        node = anchor(self.structures("power-node")[0])
        if not self.structures("battery"):
            return self.utility("battery", node, 4)
        if not self.structures("arc"):
            self.research_chain(("copper-wall", "scatter"))
            if self.actions:
                return True
            if self.battery("duo", 14) or self.battery("scatter", 6) or self.resupply():
                return True
            if self.stock["copper"] < 650 or len(self.structures("duo")) < 7:
                return False
            self.walls(10)
            if self.actions:
                return True
            return self.utility("arc", node, 4, self.core)
        return False

    def turret(self, block, resource, offset=9):
        info = self.catalog["blocks"].get(block)
        if not info or not info["unlocked"] or any(self.stock.get(k, 0) < v for k, v in info["cost"].items()):
            return False
        nearest = min(self.spawns, key=lambda p: distance(self.core, p), default=(self.core[0], self.core[1] + 1))
        vx, vy = nearest[0] - self.core[0], nearest[1] - self.core[1]
        length = max(math.hypot(vx, vy), 1)
        ux, uy = vx / length, vy / length
        existing = [anchor(b) for b in self.structures(block)]
        proposals = set()
        for forward in (offset, offset - 3, offset + 3, 3, -2, 0):
            for sideways in (0, -4, 4, -8, 8, -13, 13, -17, 17):
                proposals.add((round(self.core[0] + forward * ux - sideways * uy),
                               round(self.core[1] + forward * uy + sideways * ux)))
        drills = list(self.nearby_drills(resource, self.core, 33))
        choices = []
        for turret in proposals:
            if not self.constructible(turret, info["size"]):
                continue
            separation = min((distance(turret, pos) for pos in existing), default=7)
            if separation < 3:
                continue
            target = footprint(turret, info["size"])
            front = (turret[0] - self.core[0]) * ux + (turret[1] - self.core[1]) * uy
            lateral = abs((turret[0] - self.core[0]) * uy - (turret[1] - self.core[1]) * ux)
            paths = self.routes_to(target, 40)
            for drill, count in drills:
                if target & footprint(drill, 2):
                    continue
                route = self.drill_route(drill, count, target, paths)
                if route is None:
                    continue
                cost = info["cost"].get("copper", 0) + 12 + len(route.conveyors)
                if cost > self.stock["copper"]:
                    continue
                score = 2.2 * front - 0.7 * lateral + 2 * count - len(route.conveyors) * .55 + min(separation, 9)
                choices.append((score, turret, route))
        for _, turret, route in sorted(choices, key=lambda row: (-row[0], row[1], row[2].source)):
            if self.reserve([build(block, turret), build("mechanical-drill", route.source), *reversed(route.conveyors)]):
                return True
        return False

    def haul(self, source, destination, item):
        self.actions.append({"kind": "HAUL", "item": item, "from_x": source[0], "from_y": source[1],
                             "x": destination[0], "y": destination[1]})
        return True

    def reconnect(self, source, destinations):
        position = anchor(source)
        paths = self.routes_to(destinations, 55)
        route = self.drill_route(position, 0, destinations, paths, source["size"])
        return bool(route and route.conveyors and self.reserve(list(reversed(route.conveyors))))

    def repair_output(self):
        blocked = [b for b in self.own if b.get("output_blocked")]
        if not blocked:
            return False
        uses = {
            "combustion-generator": ("coal",), "graphite-press": ("coal",),
            "kiln": ("lead", "sand"), "silicon-smelter": ("coal", "sand"),
        }
        for source in blocked:
            outputs = source.get("outputs") or (source.get("ore"),)
            for item in outputs:
                target = {"copper": 360, "lead": 200, "graphite": 110, "silicon": 100, "metaglass": 60}.get(item, 0)
                if self.stock.get(item, 0) >= target:
                    continue
                sinks = set(self.core_footprint)
                for building in self.own:
                    block = building["block"]
                    if AMMO.get(block) == item or item in uses.get(block, ()):
                        sinks.update(footprint(anchor(building), building["size"]))
                connected = self.reachable_receivers(sinks, include_routers=True)
                tiles = footprint(anchor(source), source["size"])
                if any(cell in connected for tile in tiles for cell in adjacent(tile) if cell not in tiles):
                    continue
                if self.reconnect(source, self.core_receivers()):
                    return True
        return False

    def recover_industry(self, research, launch_stock=None):
        needed = dict(launch_stock or {})
        remaining = list(research)
        seen = set()
        while remaining:
            name = remaining.pop()
            node = self.catalog["research"].get(name)
            if not node or node["unlocked"] or name in seen:
                continue
            seen.add(name)
            for item, count in node["cost"].items():
                needed[item] = max(needed.get(item, 0), count)
            if node.get("parent"):
                remaining.append(node["parent"])

        graphite_short = self.stock.get("graphite", 0) < needed.get("graphite", 0)
        glass_short = self.stock.get("metaglass", 0) < needed.get("metaglass", 0)
        silicon_short = self.stock.get("silicon", 0) < needed.get("silicon", 0)
        graphite = self.structures("graphite-press")
        generators = self.structures("combustion-generator")
        if graphite_short and graphite:
            for press in graphite:
                items = press.get("items", {})
                if items.get("graphite", 0) >= 7:
                    if self.reconnect(press, self.core_receivers()):
                        return True
                    return self.haul(anchor(press), self.core, "graphite")
                if items.get("coal", 0) <= 2:
                    if self.defense.feedback and self.attach_mine(press, "coal", 1.34):
                        return True
                    if self.stock.get("coal", 0) >= 4:
                        return self.haul(self.core, anchor(press), "coal")
        elif graphite_short and self.powered_plant("graphite-press", ["coal"], "graphite"):
            return True
        if graphite_short and self.stock["coal"] < 20 and self.economy("coal", 3):
            return True
        if not glass_short and not silicon_short:
            return False

        if self.stock["coal"] < 20 and self.economy("coal", 3):
            return True
        if not generators and self.powered_plant("combustion-generator", ["coal"]):
            return True
        if generators:
            generator = generators[0]
            if generator.get("items", {}).get("coal", 0) <= 2:
                if self.stock["coal"] >= 2:
                    return self.haul(self.core, anchor(generator), "coal")
                for drill in self.structures("mechanical-drill", "pneumatic-drill"):
                    if drill.get("ore") == "coal" and self.reconnect(drill, {anchor(generator)}):
                        return True

        if self.defense.feedback and self.repair_power(False):
            return True
        if not generators:
            return False
        block, product, inputs = ("kiln", "metaglass", ("lead", "sand")) if glass_short else (
            "silicon-smelter", "silicon", ("coal", "sand")
        )
        if not self.catalog["blocks"].get(block, {}).get("unlocked"):
            return False
        producers = self.structures(block)
        if not producers:
            power = self.structures("power-node") or generators
            positions = [anchor(node) for node in power]
            if self.powered_plant(block, inputs, product, near=positions):
                return True
            node = min(positions, key=lambda p: distance(p, self.core))
            return self.utility(block, node, 4, self.core, positions)

        crafter = producers[0]
        cargo = crafter.get("items", {})
        if cargo.get(product, 0) >= 6:
            if self.reconnect(crafter, self.core_receivers()):
                return True
            return self.haul(anchor(crafter), self.core, product)
        for material in inputs:
            if cargo.get(material, 0) >= 6:
                continue
            if self.stock[material] >= 6:
                return self.haul(self.core, anchor(crafter), material)
            if self.economy(material, 4):
                return True
            if material in ("copper", "lead", "sand"):
                return self.gather(material, 210)
        return False

    def coastal_artillery(self, goal=8):
        info = self.catalog["blocks"]["hail"]
        active = [anchor(b) for b in self.structures("hail")]
        if not info["unlocked"] or len(active) >= goal or self.stock["graphite"] < 17:
            return False
        x, y = self.core
        candidates = []
        rows = self.map["terrain"]
        water = [(tx, ty) for tx in range(max(0, x - 23), min(len(rows[0]), x + 24))
                 for ty in range(max(0, y - 23), min(len(rows), y + 24)) if rows[ty][tx] == "~"]
        if not water:
            return False
        nearest = min(water, key=lambda p: math.dist(p, self.core))
        dx, dy = nearest[0] - x, nearest[1] - y
        axis = round(math.atan2(dy, dx) / (math.pi / 4)) % 8
        for depth in (6, 8, 4, 10, 3, 12):
            for side in (0, -2, 2, -4, 4, -6, 6):
                cell = self.frontage(depth, side, axis)
                if self.constructible(cell, 1) and all(distance(cell, gun) >= 2 for gun in active):
                    candidates.append(cell)
        return any(self.armed_build("hail", p) for p in candidates)

    def ammo_battery(self, desired):
        """Create split supply along a compact line of turrets on a ground approach."""
        if not self.catalog["blocks"].get("router", {}).get("unlocked") or len(self.structures("duo")) >= desired:
            return False
        if self.stock["copper"] < 145:
            return False
        drills = list(self.nearby_drills("copper", self.core, 34))
        # The spine uses belt–router pairs so adjacent routers do not shuttle ammunition.
        for depth in (8, 11, 14, 6, 17):
            for axis in self.axes + [(self.axes[0] + 2) % 8, (self.axes[0] - 2) % 8]:
                cardinal = 2 * round(axis / 2) % 8
                dx, dy = ((1, 0), (0, 1), (-1, 0), (0, -1))[cardinal // 2]
                for shift in (0, -6, 6, -10, 10):
                    ox, oy = self.frontage(depth, shift, cardinal)
                    for sign in (1, -1):
                        tx, ty = -dy * sign, dx * sign
                        first = ox - dx, oy - dy
                        router_cells = [(first[0] + k * 2 * tx, first[1] + k * 2 * ty) for k in range(3)]
                        turrets = [(x + dx, y + dy) for x, y in router_cells]
                        belts = [(x + tx, y + ty) for x, y in router_cells[:-1]]
                        occupied = set(router_cells + turrets + belts)
                        if not all(self.constructible(pos, 1) for pos in occupied):
                            continue
                        if any((name, x, y) in self.denied
                               for name, positions in (("router", router_cells), ("duo", turrets), ("conveyor", belts))
                               for x, y in positions):
                            continue
                        old = self.occupied
                        self.occupied = old | occupied
                        paths = self.routes_to({first}, 30)
                        routes = [self.drill_route(p, count, {first}, paths) for p, count in drills
                                  if not (footprint(p, 2) & occupied)]
                        self.occupied = old
                        routes = [r for r in routes if r is not None]
                        if not routes:
                            continue
                        route = min(routes, key=lambda r: (len(r.conveyors) - 2.3 * r.ore_tiles, r.source))
                        rot = ((1, 0), (0, 1), (-1, 0), (0, -1)).index((tx, ty))
                        plan = [build("duo", cell) for cell in turrets]
                        plan += [build("router", cell) for cell in router_cells]
                        plan += [build("conveyor", cell, rot) for cell in belts]
                        plan += [build("mechanical-drill", route.source), *reversed(route.conveyors)]
                        if self.reserve(plan):
                            return True
        return False

    def advanced_defense(self):
        obs = self.observation
        core = self.core
        if obs["name"] in ("groundZero",) or obs["captured"]:
            return False
        plants = self.structures("combustion-generator")
        if not plants and self.powered_plant("combustion-generator", ["coal"]):
            return True
        if not plants:
            return False
        if obs["win_wave"] >= 25 and len(plants) < self.defense.shore_generators and self.stock["copper"] >= 180:
            if self.powered_plant("combustion-generator", ["coal"]):
                return True
        for generator in plants:
            if generator.get("items", {}).get("coal", 0) <= 1 and self.stock["coal"] >= 8:
                return self.haul(self.core, anchor(generator), "coal")
        plant = min((anchor(b) for b in plants), key=lambda p: distance(p, core))
        nodes = [anchor(b) for b in self.structures("power-node")]
        connected = {plant}
        while True:
            new = {node for node in nodes if any(math.dist(node, other) <= 5.7 for other in connected)}
            if new <= connected:
                break
            connected |= new
        closest = min(connected, key=lambda p: (distance(p, core), p))
        if not nodes or distance(closest, core) > 5:
            options = sorted(
                ((closest[0] + x, closest[1] + y) for x in range(-5, 6) for y in range(-5, 6)
                 if 0 < math.hypot(x, y) <= 5.4),
                key=lambda p: (distance(p, core), p),
            )
            if any(distance(pos, core) < distance(closest, core) and self.constructible(pos, 1)
                   and self.reserve([build("power-node", pos)]) for pos in options):
                return True
        if self.catalog["blocks"]["battery"]["unlocked"] and len(self.structures("battery")) < (5 if obs["win_wave"] >= 25 else 2):
            if self.utility("battery", closest, 3, core):
                return True
        graph_id = next((b.get("graph") for b in plants if anchor(b) == plant), None)
        state = next((graph for graph in obs.get("networks", ()) if graph["id"] == graph_id), None)

        def can_power(block):
            if not self.defense.feedback:
                return True
            if state is None or state["generation"] <= 0.01:
                return False
            usage = self.catalog["blocks"][block].get("power_usage", 0)
            if block == "arc":
                usage *= 0.6
            return state["generation"] >= self.defense.power_margin * (usage + state["forecast"])

        if (self.catalog["blocks"]["mender"]["unlocked"] and can_power("mender")
                and len(self.structures("mender")) < (5 if obs["win_wave"] >= 25 else 3)):
            if self.utility("mender", core, 3, closest, connected if self.defense.feedback else ()):
                return True
        if (self.catalog["blocks"]["arc"]["unlocked"] and can_power("arc")
                and len(self.structures("arc")) < (self.defense.shore_arcs if obs["win_wave"] >= 25 else 5)):
            arcs = [anchor(b) for b in self.structures("arc")]
            positions = [self.frontage(depth, side, axis) for depth, side in
                         ((7, 0), (7, 3), (7, -3), (4, 2), (4, -2), (10, 1), (10, -1), (4, 0))
                         for axis in self.axes + [(self.axes[0] + 2) % 8, (self.axes[0] - 2) % 8]]
            for goal in positions:
                if any(distance(goal, arc) < 3 for arc in arcs) or not self.constructible(goal, 1):
                    continue
                if any(math.dist(goal, node) <= 5.7 for node in connected) and self.reserve([build("arc", goal)]):
                    return True
                if obs["win_wave"] >= 25 and len(nodes) < 17:
                    options = sorted(
                        (cell for cell in adjacent(goal) if self.constructible(cell, 1)
                         and any(math.dist(cell, node) <= 5.7 for node in connected)),
                        key=lambda cell: distance(cell, core),
                    )
                    if options and self.reserve([build("power-node", options[0]), build("arc", goal)]):
                        return True
        return False

    def attach_mine(self, target, resource, desired_per_second):
        destination = footprint(anchor(target), target["size"])
        receivers = self.reachable_receivers(destination)
        live_sources = [drill for drill in self.structures("mechanical-drill", "pneumatic-drill")
                        if drill.get("ore") == resource]
        connected = [drill for drill in live_sources if any(
            near in receivers for cell in footprint(anchor(drill), drill["size"]) for near in adjacent(cell))]
        available = sum(drill.get("drill_capacity", drill.get("ore_tiles", 1) * 0.075) for drill in connected)
        if available >= desired_per_second:
            return False
        for source in sorted(live_sources, key=lambda drill: -drill.get("buffered", 0)):
            if source not in connected and source.get("buffered", 0) >= 3 and self.reconnect(source, receivers):
                return True
        paths = self.routes_to(receivers, 33)
        candidates = []
        for drill, count in self.nearby_drills(resource, anchor(target), 29):
            route = self.drill_route(drill, count, receivers, paths)
            if route:
                candidates.append(route)
        candidates.sort(key=lambda route: (len(route.conveyors) - 4 * route.ore_tiles, route.source))
        return any(self.reserve([build("mechanical-drill", route.source), *reversed(route.conveyors)])
                   for route in candidates)

    def repair_power(self, dangerous):
        networks = [n for n in self.observation.get("networks", ()) if n["forecast"] > 0.05]
        disconnected = [n for n in networks if n["capacity"] < 0.05]
        power_nodes = self.structures("power-node")
        energized_nodes = [b for b in power_nodes if any(
            n["id"] == b.get("graph") and n["capacity"] > 0 for n in self.observation.get("networks", ()))]
        for n in disconnected:
            unpowered = [b for b in self.own if b.get("graph") == n["id"]]
            for a in unpowered:
                for b in energized_nodes:
                    if math.dist(anchor(a), anchor(b)) > 11.2:
                        continue
                    x, y = anchor(a)
                    pos = sorted(((x + dx, y + dy) for dx in range(-5, 6) for dy in range(-5, 6)),
                                 key=lambda cell: math.dist(cell, anchor(b)))
                    if any(self.constructible(cell, 1) and math.dist(cell, anchor(b)) <= 5.6
                           and math.dist(cell, (x, y)) <= 5.6 and self.reserve([build("power-node", cell)])
                           for cell in pos):
                        return True

        plants = self.structures("combustion-generator")
        for generator in plants:
            if generator.get("items", {}).get("coal", 0) > 1:
                continue
            if self.stock["coal"] >= 5:
                return self.haul(self.core, anchor(generator), "coal")
            if (not dangerous and self.stock["copper"] >= 90 and
                    self.attach_mine(generator, "coal", 1.12 * generator.get("fuel_per_second", 0.5))):
                return True
        shortage = max(networks, key=lambda n: n["forecast"] - n["generation"], default=None)
        if shortage is None or dangerous:
            return False
        need = shortage["forecast"] * self.defense.power_margin
        if shortage["generation"] >= need or (shortage["needed"] > 0 and shortage["minimum"] >= 0.95
                                                and shortage["stored"] > 0.5 * shortage["storage"]):
            return False
        surplus_ids = {n["id"] for n in self.observation["networks"]
                       if n["generation"] > n["forecast"] * self.defense.power_margin + 0.05}
        loaded = [anchor(b) for b in self.own if b.get("graph") == shortage["id"]]
        surplus = [anchor(b) for b in self.own if b.get("graph") in surplus_ids
                   and b.get("graph") != shortage["id"]]
        if self.join_power(loaded, surplus):
            return True
        if self.stock["copper"] < 100:
            return False
        if self.stock["coal"] < 25 and self.economy("coal", 5):
            return True
        if shortage["capacity"] < need and len(plants) < max(5, self.defense.shore_generators):
            nodes = [anchor(b) for b in power_nodes if b.get("graph") == shortage["id"]]
            if nodes and self.powered_plant("combustion-generator", ["coal"], near=nodes):
                return True
        return False

    def join_power(self, loaded, surplus):
        if not loaded or not surplus:
            return False
        offsets = [(dx, dy) for dy in range(-5, 6) for dx in range(-5, 6) if 0 < math.hypot(dx, dy) <= 5.6]
        queue = deque((pos, ()) for pos in loaded)
        seen = set(loaded)
        while queue:
            pos, path = queue.popleft()
            gap = min(math.dist(pos, target) for target in surplus)
            if path and gap <= 5.6:
                if self.reserve([build("power-node", cell) for cell in path]):
                    return True
                continue
            if len(path) >= 5 or gap > (6 - len(path)) * 5.6:
                continue
            for dx, dy in offsets:
                cell = pos[0] + dx, pos[1] + dy
                if cell in seen:
                    continue
                seen.add(cell)
                if ("power-node", *cell) not in self.denied and self.constructible(cell, 1):
                    queue.append((cell, (*path, cell)))
        return False

    def armed_build(self, block, position):
        item = AMMO.get(block)
        if not self.defense.feedback or item is None:
            return self.reserve([build(block, position)])
        cost = self.catalog["blocks"][block]["cost"]
        if self.stock.get(item, 0) < cost.get(item, 0) + 10 or len(self.actions) >= 88:
            return False
        if not self.reserve([build(block, position)]):
            return False
        self.stock[item] -= 10
        self.actions.append({"kind": "LOAD", "item": item, "x": position[0], "y": position[1]})
        return True

    def resupply(self, threshold=8):
        for turret in sorted(self.structures("duo", "scatter", "hail", "salvo", "scorch"), key=lambda b: b.get("ammo", 0)):
            ammo = AMMO[turret["block"]]
            if (turret["block"] == "duo" and not self.structures("hail") and
                    self.stock.get("graphite", 0) >= (3 if self.observation["wave"] >= 25 else 10)):
                ammo = "graphite"
            if turret.get("ammo", 0) <= threshold and self.stock.get(ammo, 0) >= (3 if threshold > 8 else 12):
                self.actions.append({"kind": "LOAD", "item": ammo, "x": turret["x"], "y": turret["y"]})
                return True
        return False

    def battery(self, block, target):
        info = self.catalog["blocks"][block]
        neighbors = [anchor(b) for b in self.structures(block)]
        if len(neighbors) >= target or not info["unlocked"]:
            return False
        ring = ((6, 0), (8, -3), (8, 3), (11, 0), (5, 6), (5, -6), (10, 5), (10, -5),
                (12, 0), (3, 8), (3, -8), (12, 6), (12, -6), (0, 10), (0, -10), (-3, 7), (-3, -7))
        axes = self.axes + [(self.axes[0] + adjustment) % 8 for adjustment in (2, -2, 4)]
        positions = [self.frontage(front, side, direction) for front, side in ring for direction in axes]
        return any(self.constructible(pos, info["size"]) and
                   all(distance(pos, other) >= info["size"] + 1 for other in neighbors) and
                   self.armed_build(block, pos) for pos in positions)

    def barriers(self, limit):
        block = "copper-wall-large"
        info = self.catalog["blocks"][block]
        if not info["unlocked"]:
            self.research(block)
            return bool(self.actions)
        alive = len(self.structures(block))
        if alive >= limit:
            return False
        for depth, side in ((9, -1), (9, 1), (9, -3), (9, 3), (9, -5), (9, 5),
                            (11, 0), (11, -2), (11, 2), (6, 4), (6, -4), (6, 0)):
            for axis in self.axes:
                pos = self.frontage(depth, side, axis)
                if self.constructible(pos, 2) and self.reserve([build(block, pos)]):
                    alive += 1
                    if alive >= limit or len(self.actions) >= 4:
                        return True
        return bool(self.actions)

    def walls(self, goal):
        matching = len(self.structures("copper-wall"))
        choices = [self.frontage(depth, side, axis) for depth in (8, 9, 12, 4)
                   for side in (0, -1, 1, -2, 2, -3, 3) for axis in self.axes[:3]]
        for cell in choices:
            if matching >= goal:
                break
            if self.constructible(cell, 1) and self.reserve([build("copper-wall", cell)]):
                matching += 1


def choose(board, research=(), stock_goal=None, monitor=None):
    obs = board.observation
    copper, lead = obs["stock"]["copper"], obs["stock"]["lead"]
    two = obs["name"] != "groundZero" or obs["received"].get("lead", 0) >= 25
    tech = board.catalog["blocks"]
    if copper < 35 and not board.structures("mechanical-drill") and board.gather("copper", 65):
        return board.actions

    for name in ("mechanical-drill", "conveyor", "duo"):
        board.research(name)
    if board.actions:
        return board.actions

    if not board.structures("mechanical-drill") and board.economy("copper", 1):
        return board.actions
    if obs["queue"]:
        return []

    if obs["captured"] and research:
        board.research_chain(research)
        if board.actions:
            return board.actions
        if copper < (stock_goal or {}).get("copper", 200) and board.economy("copper", 8):
            return board.actions
        if lead < (stock_goal or {}).get("lead", 200) and board.economy("lead", 6):
            return board.actions
        if board.recover_industry(research, stock_goal):
            return board.actions

    if not obs["captured"] and obs["win_wave"] >= 25 and obs["wave"] >= 24:
        inbound = any(distance(anchor(enemy), board.core) < 34 for enemy in obs["enemies"])
        approaching = obs["wave_timer"] < 1500 or bool(obs["enemies"])
        if approaching and board.resupply(22 if not inbound else 12):
            return board.actions
        if inbound:
            return []
    if board.defense.feedback and monitor is not None and supply_priorities(board, monitor):
        return board.actions
    tutorial_power = obs["name"] == "frozenForest" and not obs["wave_timer_enabled"] and not obs["captured"]
    if two and not tutorial_power and len(board.structures("duo")) < 2 and copper >= 50 and board.turret("duo", "copper"):
        return board.actions

    for resource, amount in (("copper", board.defense.copper_drills if obs["win_wave"] >= 18 else 6 if obs["captured"] else 4),
                             ("lead", 5 if obs["captured"] or obs["win_wave"] >= 18 else 3)):
        if copper >= 16 and board.economy(resource, amount):
            return board.actions

    if tutorial_power:
        board.tutorial_power()
        if not board.actions and not any(b.get("ore") == "copper" for b in board.own) and copper < 350:
            board.gather("copper", 100)
        return board.actions

    if obs["captured"] and stock_goal:
        for resource, target in stock_goal.items():
            if resource in ("copper", "lead", "sand") and obs["stock"][resource] < target:
                if board.gather(resource, min(280, target - obs["stock"][resource])):
                    return board.actions

    if two:
        if not obs["captured"] and obs["win_wave"] >= 25 and obs["wave"] <= 24:
            if len(board.structures("duo")) >= 4 and board.coastal_artillery(board.defense.coastal_hails):
                return board.actions
        if not obs["captured"] and obs["win_wave"] >= 25 and board.ammo_battery(board.defense.shore_battery):
            return board.actions
        if not obs["captured"] and obs["wave"] > 3 and board.resupply():
            return board.actions
        if not obs["captured"] and obs["win_wave"] >= 18 and len(board.structures("duo")) >= 5:
            limit = board.defense.shore_barriers if obs["win_wave"] >= 25 else board.defense.midgame_barriers
            if copper > 170 and board.barriers(limit):
                return board.actions
        if not obs["captured"] and obs["win_wave"] >= 18 and len(board.structures("duo")) >= 4:
            if not board.structures("graphite-press") and board.powered_plant("graphite-press", ["coal"], "graphite"):
                return board.actions
            if board.advanced_defense():
                return board.actions
        board.research("copper-wall")
        if lead >= 100:
            board.research("scatter")
        if board.actions:
            return board.actions
        if tech["copper-wall"]["unlocked"]:
            board.walls(board.defense.shore_walls if obs["win_wave"] >= 25 else 10 if obs["win_wave"] >= 18 else 6)
        if len(board.structures("scatter")) < 1 and copper >= 85 and lead >= 80:
            board.turret("scatter", "lead")
        if not obs["captured"]:
            if obs["win_wave"] >= 25 and board.stock["graphite"] >= 60:
                board.research_chain(("scorch", "hail"))
                if board.actions or board.battery("scorch", 6) or board.battery("hail", 6):
                    return board.actions
            if board.resupply():
                return board.actions
            if len(board.structures("duo")) < 4 and board.turret("duo", "copper"):
                return board.actions
            if len(board.structures("scatter")) < 2 and board.turret("scatter", "lead"):
                return board.actions
            if obs["win_wave"] >= 25 and board.battery("scatter", board.defense.shore_scatter):
                return board.actions
            duo_goal = (board.defense.shore_duos if obs["win_wave"] >= 25
                        else board.defense.midgame_duos if obs["win_wave"] >= 18
                        else 16 if obs["win_wave"] >= 15 else 11)
            if board.battery("duo", duo_goal):
                return board.actions
            board.battery("scatter", 7 if obs["win_wave"] >= 15 else 5)
    return board.actions


def run_sector(client, opened, limit, trace, research=(), launch_stock=None, defense=DefenseOptions()):
    obs, map_data, catalog = (opened[key] for key in ("observation", "map", "catalog"))
    detailed_structures = [b for b in obs["structures"] if b["team"] != obs["team"]]
    blocked_area = obs["area"]
    start = obs["tick"]
    catalog_tick = start
    denied = set()
    monitor = CampaignMonitor(obs, defense.copper_target)
    saved_tick = None
    while not obs["lost"] and obs["tick"] - start < limit:
        ready = all(catalog["research"].get(name, {}).get("unlocked", False) for name in research)
        ready = ready and all(obs["stock"].get(item, 0) >= count for item, count in (launch_stock or {}).items())
        if obs["captured"] and saved_tick is None:
            client.request("save")
            saved_tick = obs["tick"]
        if obs["captured"] and ready:
            if saved_tick != obs["tick"]:
                client.request("save")
            return {**obs, "service": monitor.summary()}, True
        if obs["area"] != blocked_area:
            refreshed = client.request("observe")
            obs, map_data, catalog = (refreshed[key] for key in ("observation", "map", "catalog"))
            blocked_area = obs["area"]
            denied.clear()
            detailed_structures = [b for b in obs["structures"] if b["team"] != obs["team"]]
        state = {**obs, "structures": [b for b in obs["structures"] if b["team"] == obs["team"]] + detailed_structures}
        actions = choose(SectorBoard(map_data, state, catalog, denied, defense), research, launch_stock, monitor) if not obs["queue"] else []
        threatened = obs["core"] and any(distance(anchor(enemy), anchor(obs["core"])) < 42 for enemy in obs["enemies"])
        ticks = 120 if actions or obs["queue"] or threatened else 600
        refresh_catalog = bool(actions) or obs["tick"] - catalog_tick >= 900
        reply = client.request("step", actions=actions, ticks=ticks, catalog=refresh_catalog)
        obs = reply["observation"]
        denied.update((a["block"], a["x"], a["y"]) for a, why in zip(actions, reply["results"])
                      if a["kind"] == "BUILD" and why == "invalid-place")
        if refresh_catalog:
            catalog = reply["catalog"]
            catalog_tick = obs["tick"]
        monitor.observe(obs)
        obs["service_live"] = {
            "copper_per_second": round(monitor.rate, 3), "target_copper_per_second": round(monitor.wanted_rate, 3),
            "dry_turrets": sum(b.get("ammo") == 0 and "ammo_capacity" in b for b in obs["structures"]
                               if b["team"] == obs["team"]),
        }
        trace(obs, actions, reply["results"])
    if not obs["lost"]:
        client.request("save")
    return {**obs, "service": monitor.summary()}, False


MAIN_PATH = (
    ("groundZero", ()),
    ("frozenForest", ("junction", "router")),
    ("crateredBattleground", ("mender", "combustion-generator")),
    ("ruinousShores", ("graphite-press", "kiln", "mechanical-pump", "hail")),
    ("windsweptIslands", ("pneumatic-drill", "hail", "silicon-smelter", "steam-generator")),
)
LAUNCH_SUPPLIES = {"copper": 800, "lead": 450}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, default=ROOT / "runtime" / "serpulo")
    parser.add_argument("--sector", default="groundZero")
    parser.add_argument("--ticks", type=int, default=320000, help="Simulation budget per sector")
    parser.add_argument("--through", choices=[name for name, _ in MAIN_PATH], help="Follow the campaign through this sector")
    parser.add_argument("--prepare-next", action="store_true", help="Save the origin after research and supply, before the final launch")
    parser.add_argument("--launch-copper", type=int, default=LAUNCH_SUPPLIES["copper"])
    parser.add_argument("--launch-lead", type=int, default=LAUNCH_SUPPLIES["lead"])
    parser.add_argument("--launch-graphite", type=int, default=0)
    parser.add_argument("--defense-model", type=Path, help="Defense parameters selected by trainer.campaign_eval")
    parser.add_argument("--all-tech", action="store_true", help="Unlock Serpulo technology in this profile")
    parser.add_argument("--seed", type=int, help="Seed the game's native random stream in headless mode")
    args = parser.parse_args()
    args.profile.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    with (args.profile / ".worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("this campaign profile already has a running controller")
        return run(args, start)


def run(args, start):
    defense = DefenseOptions(**json.loads(args.defense_model.read_text())["parameters"]) if args.defense_model else DefenseOptions()
    supplies = {item: amount for item, amount in {
        "copper": args.launch_copper, "lead": args.launch_lead, "graphite": args.launch_graphite,
    }.items() if amount > 0}
    with LocalWorker(args.profile.resolve(), campaign=True, campaign_seed=args.seed) as worker, (args.profile / "trace.jsonl").open("a") as log:
        client = CampaignClient(worker, all_tech=args.all_tech)
        if args.all_tech:
            print(json.dumps({"unlocked_technology": client.unlocked_tech}), flush=True)
        opened = client.request("open", sector=args.sector)
        last = None

        def trace(obs, actions, results):
            nonlocal last
            summary = {key: obs[key] for key in (
                "name", "tick", "wave", "win_wave", "wave_timer_enabled", "flags", "captured", "lost",
                "core", "built", "skipped", "queue", "activity", "last", "received", "service_live", "networks",
            )}
            summary["stock"] = {k: v for k, v in obs["stock"].items() if v}
            if obs["enemies"]:
                summary["seen_enemies"] = obs["enemies"][:12]
            if actions:
                summary.update(actions=actions, results=results)
            print(json.dumps(summary), file=log, flush=True)
            key = obs["name"], obs["wave"], obs["captured"], obs["lost"]
            if key != last:
                print(json.dumps(summary), flush=True)
                last = key

        path = [name for name, _ in MAIN_PATH]
        if args.through is not None:
            if args.sector not in path or path.index(args.sector) > path.index(args.through):
                raise SystemExit("The requested start must precede the final sector on the campaign path")
            path = path[path.index(args.sector):path.index(args.through) + 1]
        else:
            path = [args.sector]
        for index, name in enumerate(path):
            next_name = path[index + 1] if index + 1 < len(path) else None
            research, stock = (), {}
            if next_name:
                sectors = client.request("describe")["sectors"]
                target = next(s for s in sectors if s["name"] == next_name)
                if not target["saved"]:
                    research = dict(MAIN_PATH)[next_name]
                    core_cost = opened["catalog"]["launch_core_cost"]
                    stock = {item: core_cost.get(item, 0) + amount for item, amount in supplies.items()}
            final, ready = run_sector(client, opened, args.ticks, trace, research, stock, defense)
            print(json.dumps({
                "sector": name, "captured": final["captured"], "lost": final["lost"], "wave": final["wave"],
                "built": final["built"], "ready_for_next_sector": ready, "service": final["service"],
                "wall_seconds": round(time.monotonic() - start, 2),
            }), flush=True)
            if not ready:
                return 1
            if next_name and args.prepare_next and index + 2 == len(path):
                break
            if next_name:
                opened = client.request("open", sector=next_name, supplies=supplies)
        client.request("close")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
