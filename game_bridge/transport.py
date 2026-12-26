"""Mindustry process and JSON transports shared by both game protocols."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Protocol

ROOT = Path(__file__).resolve().parents[1]
GAME_VERSION = "160.8"


def java() -> str:
    jdk = Path(os.environ.get("JDK_HOME", ROOT / ".cache/jdk"))
    binary = jdk / "bin/java"
    if binary.is_file():
        return str(binary.resolve())
    result = shutil.which("java")
    if result is None:
        raise RuntimeError("JDK 17 is required. Run scripts/bootstrap.sh.")
    return result


def start_desktop(data: Path, ipc: Path, log_path: Path, *, campaign=False, campaign_seed=None):
    """Start the desktop game and return its process for FileTransport."""
    mods = data / "mods"
    mods.mkdir(parents=True, exist_ok=True)
    ipc.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "build/autocontrol.jar", mods)
    command = [
        java(), "-Xmx2g" if campaign else "-Xmx1g",
        "-XX:ActiveProcessorCount=6" if campaign else "-XX:ActiveProcessorCount=4",
        f"-Dmindustry.data.dir={data.resolve()}", f"-Dautocontrol.ipc={ipc.resolve()}",
    ]
    if campaign:
        command.append("-Dautocontrol.campaign=true")
        if campaign_seed is not None:
            command.append(f"-Dautocontrol.campaign.seed={campaign_seed}")
    with log_path.open("wb") as log:
        return subprocess.Popen(
            [*command, "-jar", str(ROOT / ".cache/Mindustry.jar")],
            cwd=ipc if campaign else data, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=not campaign,
        )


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
