"""Gymnasium adapter for the fixed-step construction curriculum."""

import gymnasium as gym
from gymnasium import spaces
import numpy as np

from .env import Environment, LocalWorker, WAIT, legal_actions, place

CONSTRUCTION_SCENES = ("TransportTiny", "ProductionTiny", "SiliconTiny", "RepairTiny")
WIDTH, HEIGHT = 21, 16
TILE_KINDS = ".#CDEP+S>^<v"
ITEMS = ("copper", "coal", "sand")
CELL_ACTIONS = 6
ACTION_COUNT = 2 + WIDTH * HEIGHT * CELL_ACTIONS


class MindustryConstructionEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, scenario="ProductionTiny", ticks=30):
        if scenario not in CONSTRUCTION_SCENES:
            raise ValueError(f"Unsupported construction scenario: {scenario}")
        self.scenario = scenario
        self.ticks = ticks
        self.action_space = spaces.Discrete(ACTION_COUNT)
        self.observation_space = spaces.Dict({
            "tiles": spaces.Box(0, 1, (len(TILE_KINDS) + len(ITEMS), HEIGHT, WIDTH), np.uint8),
            "machines": spaces.Box(0, 1, (4, HEIGHT, WIDTH), np.float32),
            "scalars": spaces.Box(0, 1, (11,), np.float32),
            "action_mask": spaces.MultiBinary(ACTION_COUNT),
        })
        self._worker = None
        self._env = None
        self._raw = None

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        chosen = (options or {}).get("scenario", self.scenario)
        if chosen not in CONSTRUCTION_SCENES:
            raise ValueError(f"Unsupported construction scenario: {chosen}")
        if self._env is None:
            worker = LocalWorker().__enter__()
            try:
                self._env = Environment(worker, ticks=self.ticks)
            except BaseException:
                worker.__exit__(None, None, None)
                raise
            self._worker = worker

        game_seed = int(self.np_random.integers(0, 2**32)) if seed is None else int(seed)
        game_seed = (game_seed + 2**31) % 2**32 - 2**31
        self._raw, info = self._env.reset(seed=game_seed, options={"scenario": chosen})
        return self._encode(), info

    def step(self, action):
        if self._raw is None:
            raise gym.error.ResetNeeded("Call reset before step")
        if not self.action_space.contains(action):
            raise ValueError(f"Action index outside space: {action}")
        action = self._decode(int(action))
        self._raw, reward, terminated, truncated, info = self._env.step(action)
        return self._encode(), reward, terminated, truncated, info

    def close(self):
        if self._worker is not None:
            self._worker.__exit__(None, None, None)
            self._worker = self._env = self._raw = None

    def _decode(self, action):
        if action == 0:
            return WAIT
        if action == 1:
            return {"kind": "CANCEL_PLAN"}
        cell, kind = divmod(action - 2, CELL_ACTIONS)
        y, x = divmod(cell, WIDTH)
        if kind == 5:
            return {"kind": "REMOVE", "x": x, "y": y}
        if kind == 4:
            return place(x, y, 0, self._raw.get("factory", {}).get("block", ""))
        return place(x, y, kind)

    @staticmethod
    def _index(action):
        if action["kind"] == "WAIT":
            return 0
        if action["kind"] == "CANCEL_PLAN":
            return 1
        offset = (action["x"] + WIDTH * action["y"]) * CELL_ACTIONS
        if action["kind"] == "REMOVE":
            return 2 + offset + 5
        return 2 + offset + (action["rotation"] if action["block"] == "conveyor" else 4)

    def action_masks(self):
        if self._raw is None:
            raise gym.error.ResetNeeded("Call reset before requesting an action mask")
        mask = np.zeros(ACTION_COUNT, dtype=np.int8)
        for action in legal_actions(self._raw):
            mask[self._index(action)] = 1
        return mask

    def _encode(self):
        raw = self._raw
        tiles = np.zeros((len(TILE_KINDS) + len(ITEMS), HEIGHT, WIDTH), dtype=np.uint8)
        for y, row in enumerate(raw["grid"]):
            for x, symbol in enumerate(row):
                tiles[TILE_KINDS.index(symbol), y, x] = 1
        for source in raw["sources"]:
            tiles[len(TILE_KINDS) + ITEMS.index(source["item"]), source["y"], source["x"]] = 1

        machines = np.zeros((4, HEIGHT, WIDTH), dtype=np.float32)
        for machine in raw["machines"]:
            machines[:, machine["y"], machine["x"]] = (
                machine["coal"] / 32, machine["sand"] / 32, machine["product"] / 32, machine["power"],
            )
        scalars = np.asarray((
            raw["tick"] / raw["deadline"], raw["copper"] / 256, raw["lead"] / 256,
            raw["delivered"] / 256, raw["recent"] / 256, raw["previous_window"] / 256,
            raw["busy"], raw["fault_tick"] >= 0, raw["rebuild_tick"] >= 0,
            raw["goal"] / 256, raw["minimum_window"] / 256,
        ), dtype=np.float32)
        return {"tiles": tiles, "machines": machines, "scalars": scalars, "action_mask": self.action_masks()}
