"""Feedback for production, ammunition and power service levels in the campaign."""

from collections import deque

AMMO = {"duo": "copper", "scatter": "lead", "hail": "graphite", "salvo": "graphite", "scorch": "coal"}
WINDOW_TICKS = 2400
CORE_MATERIALS = ("copper", "lead", "graphite", "silicon", "titanium", "metaglass")


class CampaignMonitor:
    def __init__(self, observation, copper_target=0.8):
        self.start = observation
        self.previous = observation
        self.samples = deque()
        self.copper_target = copper_target
        self.rate = 0.0
        self.wanted_rate = copper_target
        self.ammo_total = self.ammo_dry = 0
        self.power_time = self.power_short = 0
        self.low_stock_ticks = 0
        self.low_fuel_ticks = 0
        self.isolated_ticks = 0
        self.blocked_drill_ticks = self.blocked_factory_ticks = 0
        self.copper_deficit_ticks = 0
        self.core_input = observation["received"].copy()
        self.observe(observation)

    def observe(self, obs):
        tick = obs["tick"]
        contributed = obs["received"].get("copper", 0)
        stock = obs["stock"].get("copper", 0)
        elapsed = max(0, tick - self.previous["tick"])
        old = self.previous
        turrets = [b for b in old["structures"] if b["team"] == old["team"] and "ammo_capacity" in b]
        self.ammo_total += elapsed * len(turrets)
        self.ammo_dry += elapsed * sum(gun["ammo"] == 0 for gun in turrets)
        networks = [n for n in old.get("networks", ()) if n["needed"] > 0.05 and n["consumers"] > 0]
        self.power_time += elapsed * len(networks)
        short = [n for n in networks if n["minimum"] < 0.85]
        self.power_short += elapsed * len(short)
        self.low_fuel_ticks += elapsed * sum(n.get("generation", 0) < 0.05 and n.get("capacity", 0) > 0.05 for n in short)
        self.isolated_ticks += elapsed * sum(n.get("capacity", 0) <= 0.05 for n in short)
        self.low_stock_ticks += elapsed * (old["stock"].get("copper", 0) < 80)
        self.copper_deficit_ticks += elapsed * (old["stock"].get("copper", 0) < 360 and self.rate < self.wanted_rate)
        for producer in old["structures"]:
            if producer["team"] != old["team"] or not producer.get("output_blocked"):
                continue
            if "ore" in producer:
                self.blocked_drill_ticks += elapsed
            elif producer.get("outputs"):
                self.blocked_factory_ticks += elapsed
        if not obs["lost"]:
            self.core_input = obs["received"].copy()
        self.previous = obs

        self.samples.append((tick, contributed, stock))
        while len(self.samples) > 2 and tick - self.samples[1][0] >= WINDOW_TICKS:
            self.samples.popleft()
        first_tick, initial_input, initial_stock = self.samples[0]
        seconds = (tick - first_tick) / 60
        if seconds >= 8 and not obs["lost"]:
            self.rate = max(0.0, (contributed - initial_input) / seconds)
            spent_per_second = max(0.0, (initial_stock + contributed - initial_input - stock) / seconds)
            deficit = max(0, 470 - stock)
            runway = max(90, obs["wave_timer"] / 60 + 45)
            self.wanted_rate = min(4.8, max(self.copper_target, 1.15 * spent_per_second, deficit / runway))

    def summary(self):
        elapsed = max(1, self.previous["tick"] - self.start["tick"])
        inputs = {item: round(max(0, self.core_input.get(item, 0) - self.start["received"].get(item, 0)) * 60 / elapsed, 3)
                  for item in CORE_MATERIALS}
        return {
            "copper_per_second": inputs["copper"],
            "core_input_per_second": inputs,
            "blocked_drills": round(self.blocked_drill_ticks / elapsed, 3),
            "blocked_factories": round(self.blocked_factory_ticks / elapsed, 3),
            "copper_deficit_fraction": round(self.copper_deficit_ticks / elapsed, 4),
            "dry_turret_fraction": round(self.ammo_dry / max(1, self.ammo_total), 4),
            "power_shortfall_fraction": round(self.power_short / max(1, self.power_time), 4),
            "power_active_ticks": self.power_time,
            "power_without_fuel_fraction": round(self.low_fuel_ticks / max(1, self.power_time), 4),
            "power_isolated_fraction": round(self.isolated_ticks / max(1, self.power_time), 4),
            "low_copper_fraction": round(self.low_stock_ticks / elapsed, 4),
        }


def risk_near_core(board):
    core = board.core
    return any(abs(enemy["x"] - core[0]) + abs(enemy["y"] - core[1]) < 30
               for enemy in board.observation["enemies"])


def supply_priorities(board, monitor):
    obs = board.observation
    if obs["captured"]:
        return False
    if obs["name"] == "groundZero" and obs["received"].get("lead", 0) < 25:
        return False
    if obs["name"] == "frozenForest" and not obs["wave_timer_enabled"]:
        return False

    dry = [gun for gun in board.own if "ammo_capacity" in gun and gun["ammo"] == 0]
    dangerous = risk_near_core(board)
    if dry and board.resupply(0):
        return True
    if not dangerous and obs["win_wave"] >= 25:
        # Lead feeds anti-air ammunition, power repairs and further construction.
        if obs["stock"]["lead"] < 175:
            lead_mines = sum(b.get("ore") == "lead" for b in board.own)
            for _ in range(min(2, board.defense.expansion_batch)):
                target = min(18, lead_mines + 2)
                if not (board.economy("lead", target, separate=True) or board.economy("lead", target)):
                    break
            if board.actions:
                return True
            if obs["stock"]["lead"] < 45 and board.gather("lead", 140):
                return True
        if (obs["wave"] >= 5 and obs["wave_timer"] > 1800 and board.structures("hail")
                and obs["stock"]["graphite"] < 70
                and board.recover_industry((), {"graphite": 110})):
            return True
    if board.repair_power(dangerous):
        return True
    if not dangerous and board.defense.routing_repair and board.repair_output():
        return True

    if obs["stock"]["copper"] < 360 and monitor.rate < monitor.wanted_rate:
        existing = [b for b in board.own if b.get("ore") == "copper"]
        if not dangerous and len(existing) < 27:
            for _ in range(board.defense.expansion_batch):
                target = len(existing) + board.defense.expansion_batch
                if not (board.economy("copper", target, separate=True) or board.economy("copper", target)):
                    break
            if board.actions:
                return True
        if not dangerous and obs["stock"]["copper"] < 28:
            return board.gather("copper", 115)
    return False
