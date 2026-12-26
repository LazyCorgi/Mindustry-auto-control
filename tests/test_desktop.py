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
