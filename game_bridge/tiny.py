"""Typed entry points for the isolated exercise protocol."""

from .transport import GAME_VERSION, Transport

WAIT = {"kind": "WAIT"}
SCENARIOS = ("TransportTiny", "ProductionTiny", "SiliconTiny", "RepairTiny", "DefenseTiny", "TacticsTiny", "JointTiny")


class Environment:
    def __init__(self, transport: Transport, ticks=30):
        if not 1 <= ticks <= 360:
            raise ValueError("ticks must be within 1–360")
        self.transport = transport
        self.ticks = ticks
        self.request_id = 0
        self.episode = 0
        self.description = self.request("describe")
        if self.description["game"] != GAME_VERSION:
            raise RuntimeError(f"Expected Mindustry {GAME_VERSION}, received {self.description['game']}")

    def request(self, operation, **fields):
        self.request_id += 1
        frame = {"version": 1, "request_id": self.request_id, "op": operation, **fields}
        response = self.transport.exchange(frame)
        if response.get("version") != 1 or response.get("request_id") != self.request_id:
            raise RuntimeError("Mindustry protocol response does not match the request")
        if "error" in response:
            raise ValueError(f"{operation}: {response['error']}")
        return response

    def reset(self, *, seed=0, options=None):
        scenario = (options or {}).get("scenario", "ProductionTiny")
        response = self.request("reset", scenario=scenario, seed=seed)
        self.episode = response["episode"]
        return response["observation"], {"episode": self.episode}

    def step(self, action, *, ticks=None):
        response = self.request(
            "step", episode=self.episode, action=action, ticks=self.ticks if ticks is None else ticks
        )
        if response["episode"] != self.episode:
            raise RuntimeError("Mindustry replied for the wrong episode")
        return (
            response["observation"], response["reward"], response["terminated"], response["truncated"],
            {key: response[key] for key in ("start_tick", "end_tick", "actual_ticks", "action_result")},
        )


def place(x, y, rotation, block="conveyor"):
    return {"kind": "PLACE", "block": block, "x": x, "y": y, "rotation": rotation}


def legal_actions(observation):
    yield WAIT
    for y, row in enumerate(observation["mask"]):
        for x, encoded in enumerate(row):
            mask = int(encoded, 32)
            for rotation in range(4):
                if mask & (1 << rotation):
                    yield place(x, y, rotation)
            if mask & 16:
                yield place(x, y, 0, observation["factory"]["block"])
    for tile in observation.get("defense", {}).get("place_turret", ()):
        yield place(tile["x"], tile["y"], 0, "duo")
    for tile in observation.get("remove", ()):
        yield {"kind": "REMOVE", **tile}
    if observation["cancel"]:
        yield {"kind": "CANCEL_PLAN"}
    tactics = observation.get("tactics")
    if tactics is not None and tactics["friendly"]:
        yield {"kind": "HOLD"}
        yield {"kind": "RETREAT"}
        for target in tactics["hostile"]:
            yield {"kind": "ATTACK", "target": target["id"]}
        for y, row in enumerate(observation["grid"][2:-2], start=2):
            for x, tile in enumerate(row[2:-2], start=2):
                if tile in ".>^<v":
                    yield {"kind": "MOVE", "x": x, "y": y}
