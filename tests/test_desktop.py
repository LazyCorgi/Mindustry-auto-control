import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from flight.replay import desktop


class DesktopTests(unittest.TestCase):
    @patch("flight.replay.start_desktop")
    def test_close_and_no_overwrite(self, start):
        with TemporaryDirectory() as root:
            path = Path(root) / "game"
            with desktop(path, 7):
                start.return_value.wait.assert_not_called()
            start.return_value.wait.assert_called_once()
            self.assertEqual(start.call_args.kwargs, dict(campaign=True, campaign_seed=7))
            with self.assertRaises(FileExistsError), desktop(path, 8):
                pass
            start.assert_called_once()

    @patch("flight.replay.start_desktop")
    def test_interrupt_during_inspection(self, start):
        process = start.return_value
        process.poll.return_value = None
        process.wait.side_effect = [KeyboardInterrupt, 0]
        with TemporaryDirectory() as root:
            with self.assertRaises(KeyboardInterrupt), desktop(Path(root) / "game", 0):
                pass
        process.terminate.assert_called_once()


class DesktopIntegrationTests(unittest.TestCase):
    @unittest.skipUnless(
        os.environ.get("MINDUSTRY_DESKTOP_TEST") == "1", "requires an isolated graphical display"
    )
    def test_real_desktop_build(self):
        from flight.settle import play
        from flight.evolve import PASS
        import json

        with TemporaryDirectory() as root:
            directory = Path(root) / "replay"
            with desktop(directory, 1) as transport:
                try:
                    with (directory / "trace.jsonl").open("x") as stream:
                        result = play(
                            "fungalPass", 1, PASS, limit=3600, log=stream, transport=transport
                        )
                    events = [
                        json.loads(s) for s in (directory / "trace.jsonl").read_text().splitlines()
                    ]
                    self.assertFalse(any(events[0]["stock"].values()))
                    self.assertGreater(result["built"], 0, result)
                    self.assertTrue(
                        any(a["kind"] == "GATHER" for e in events for a in e.get("actions", []))
                    )
                    self.assertEqual(events[-1]["tick"], result["tick"])
                except Exception:
                    print((directory / "game.log").read_text(errors="replace")[-1400:])
                    raise
                finally:
                    if transport.process.poll() is None:
                        transport.process.terminate()
