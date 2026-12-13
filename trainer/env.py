"""Local transport and a shared game environment for training and desktop use."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Protocol

ROOT = Path(__file__).resolve().parents[1]
WAIT = {"kind": "WAIT"}
GAME_VERSION = "160.8"
SCENARIOS = ("TransportTiny", "ProductionTiny", "SiliconTiny", "RepairTiny", "DefenseTiny", "TacticsTiny", "JointTiny")


def java() -> str:
    jdk = Path(os.environ.get("JDK_HOME", ROOT / ".cache/jdk"))
    binary = jdk / "bin/java"
    if binary.is_file():
        return str(binary.resolve())
    result = shutil.which("java")
    if result is None:
        raise RuntimeError("JDK 17 is required. Run scripts/bootstrap.sh.")
    return result


class Transport(Protocol):
    def exchange(self, frame: dict) -> dict: ...


class LocalWorker:
    def __init__(self, workdir=None, campaign=False, campaign_seed=None):
        self.workdir = workdir
        self.campaign = campaign
        self.campaign_seed = campaign_seed

    def __enter__(self):
        self.directory = tempfile.TemporaryDirectory(prefix="mindustry-worker-") if self.workdir is None else None
        cwd = self.directory.name if self.directory is not None else self.workdir
        Path(cwd).mkdir(parents=True, exist_ok=True)
        self.log = tempfile.TemporaryFile(mode="w+b")
        try:
            classpath = os.pathsep.join(str(ROOT / path) for path in (
                "build/autocontrol.jar", ".cache/server-release.jar"
            ))
            command = [java(), "-XX:-UsePerfData", "-Xlog:all=warning:stderr", "-XX:ActiveProcessorCount=2",
                       "-Xmx768m" if self.campaign else "-Xmx384m"]
            if self.campaign_seed is not None:
                command.append(f"-Dautocontrol.campaign.seed={self.campaign_seed}")
            command.extend(["-cp", classpath, "autocontrol.Worker"])
            if self.campaign:
                command.append("--campaign")
            self.process = subprocess.Popen(
                command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
            )
        except BaseException:
            self.log.close()
            if self.directory is not None:
                self.directory.cleanup()
            raise
        self.frames = bytearray()
        return self

    def __exit__(self, *_):
        if self.process.poll() is None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()
        self.log.close()
        if self.directory is not None:
            self.directory.cleanup()

    def exchange(self, frame):
        import select

        try:
            self.process.stdin.write((json.dumps(frame) + "\n").encode())
            self.process.stdin.flush()
        except BrokenPipeError:
            self.fail("Mindustry worker stopped")

        deadline = time.monotonic() + 15
        stdout = self.process.stdout.fileno()
        while b"\n" not in self.frames:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([stdout], [], [], remaining)[0]:
                self.fail("Mindustry worker timed out")
            chunk = os.read(stdout, 8192)
            if not chunk:
                self.fail("Mindustry worker closed its response stream")
            self.frames.extend(chunk)
        line, _, self.frames = self.frames.partition(b"\n")
        try:
            return json.loads(line)
        except (json.JSONDecodeError, UnicodeError):
            self.fail(f"Invalid Mindustry response: {line[:180]!r}")

    def fail(self, message):
        self.log.seek(0, os.SEEK_END)
        self.log.seek(max(0, self.log.tell() - 8000))
        raise RuntimeError(f"{message}\n{self.log.read().decode(errors='replace')}")


class FileTransport:
    def __init__(self, directory, process):
        self.directory = directory
        self.process = process

    def exchange(self, frame):
        request = self.directory / "request.json"
        response = self.directory / "response.json"
        temporary = request.with_suffix(".tmp")
        temporary.write_text(json.dumps(frame), encoding="utf-8")
        temporary.replace(request)
        deadline = time.monotonic() + 90
        while not response.exists():
            if self.process.poll() is not None:
                raise RuntimeError(f"Mindustry exited with status {self.process.returncode}")
            if time.monotonic() > deadline:
                raise TimeoutError("Mindustry desktop did not respond")
            time.sleep(0.025)
        data = json.loads(response.read_text(encoding="utf-8"))
        response.unlink()
        return data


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
