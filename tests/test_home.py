import unittest
from importlib import import_module
from unittest.mock import Mock

from src.config import config


class PublicBuildTests(unittest.TestCase):
    def test_release_entry_points(self):
        self.assertFalse(config["debug"])
        self.assertFalse(config["custom_tasks"])
        self.assertEqual(config["links"]["default"]["github"], "https://github.com/Aliga21/ok-IN")
        self.assertEqual({name for _, name in config["onetime_tasks"]},
                         {"PlayMusicTask", "MiraCrownTask", "DailyWishesTask", "FlashTask"})
        self.assertEqual({name for _, name in config["trigger_tasks"]},
                         {"LoginTask", "SkipTask", "FishingTask"})

    def test_start_respects_saved_switches(self):
        for module, name in config["trigger_tasks"]:
            with self.subTest(name=name):
                task = getattr(import_module(module), name)(executor=Mock(), app=None)
                task.config = {**task.default_config, "_enabled": False}
                task.on_create()
                self.assertFalse(task.enabled)
                self.assertFalse(task.enable_after_start)
                task.enable()
                self.assertTrue(task.enable_after_start)
                self.assertTrue(task.config["_enabled"])
                task.disable()
                self.assertFalse(task.enable_after_start)
                self.assertFalse(task.config["_enabled"])
