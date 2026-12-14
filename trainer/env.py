"""Compatibility imports for the original trainer entry points."""

from game_bridge.tiny import SCENARIOS, WAIT, Environment, legal_actions, place
from game_bridge.transport import GAME_VERSION, ROOT, FileTransport, LocalWorker, Transport, java

__all__ = [
    "GAME_VERSION", "ROOT", "SCENARIOS", "WAIT", "Environment", "FileTransport",
    "LocalWorker", "Transport", "java", "legal_actions", "place",
]
