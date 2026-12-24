import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src.game_launch import find_launcher, is_launcher, show_running_launcher


class GameLaunchTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.game = self.root / "游戏" / "InfinityNikki" / "X6Game" / "Binaries" / "Win64" / "X6Game-Win64-Shipping.exe"
        self.launcher = self.root / "游戏" / "launcher.exe"
        self.registry = self.enterContext(patch("src.game_launch.registered_paths", return_value=[]))
        self.common = self.enterContext(patch("src.game_launch.common_paths", return_value=[]))
        self.metadata = self.enterContext(patch("src.game_launch.win32api.GetFileVersionInfo"))
        self.metadata.side_effect = lambda path, key: (
            [(2052, 1200)] if key.endswith("Translation") else "InfinityNikki Launcher")

    @staticmethod
    def create(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        return path

    def test_previous_game_exe_locates_parent_launcher(self):
        self.create(self.launcher)
        self.assertEqual(find_launcher(self.game), str(self.launcher))

    def test_manual_choice_wins(self):
        self.create(self.launcher)
        manual = self.create(self.root / "手选" / "launcher.exe")
        self.assertEqual(find_launcher(self.game, manual), str(manual))
        self.registry.assert_not_called()

    def test_stale_choice_and_old_install_fall_back_to_registry(self):
        self.create(self.launcher)
        self.registry.return_value = [self.root / "old" / "uninstall.exe", self.launcher]
        self.assertEqual(find_launcher(None, self.root / "missing" / "launcher.exe"), str(self.launcher))

    def test_clean_install_uses_common_paths(self):
        self.create(self.launcher)
        self.common.return_value = [self.launcher.parent]
        self.assertEqual(find_launcher(), str(self.launcher))

    def test_never_start_shipping_or_unrelated_launcher(self):
        self.create(self.game)
        self.assertFalse(is_launcher(self.game))
        self.create(self.launcher)
        self.metadata.side_effect = [[(1033, 1200)], "Another Launcher"]
        self.assertIsNone(find_launcher(self.game))

    def test_missing_or_unreadable_launcher(self):
        self.assertIsNone(find_launcher(self.game))
        self.create(self.launcher)
        self.metadata.side_effect = OSError
        self.assertFalse(is_launcher(self.launcher))

    def test_existing_launcher_reused_even_when_foreground_denied(self):
        with (patch("src.game_launch.win32gui") as gui,
              patch("src.game_launch.win32process.GetWindowThreadProcessId", return_value=(1, 2)),
              patch("src.game_launch.psutil.Process") as process):
            process.return_value.exe.return_value = str(self.launcher.parent / "1.3.4" / "xstarter.exe")
            gui.IsWindowVisible.return_value = True
            gui.SetForegroundWindow.side_effect = OSError
            self.assertTrue(show_running_launcher(self.launcher))
            gui.ShowWindow.assert_called_once()
            self.assertFalse(show_running_launcher(self.root / "other" / "launcher.exe"))
            gui.ShowWindow.assert_called_once()
