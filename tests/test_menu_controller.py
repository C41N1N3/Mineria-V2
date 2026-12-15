"""Headless unit tests for UI-005 / PAUSE-001 (MenuController State Machine)."""

from pathlib import Path
import sys
import tempfile
import unittest

from mineria.audio import SoundEventBus
from mineria.core.config import ConfigManager
from mineria.persistence.world_save import WorldMetadata, WorldSaveManager
from mineria.ui import MenuController, MenuScreen


class TestMenuController(unittest.TestCase):
    def test_01_pause_and_inventory_gating_flags(self):
        mc = MenuController(initial_screen=MenuScreen.IN_GAME)
        snap = mc.poll_snapshot()
        self.assertIsNotNone(snap)
        self.assertEqual(snap.screen, MenuScreen.IN_GAME)
        self.assertFalse(snap.simulation_paused)
        self.assertTrue(snap.mouse_locked)

        # Idle frame -> None (zero UI rebuild work)
        self.assertIsNone(mc.poll_snapshot())

        # Escape -> PAUSE freezes simulation and unlocks mouse
        mc.handle_escape()
        pause_snap = mc.poll_snapshot()
        self.assertEqual(pause_snap.screen, MenuScreen.PAUSE)
        self.assertTrue(pause_snap.simulation_paused)
        self.assertFalse(pause_snap.mouse_locked)

        # Escape again -> resumes IN_GAME
        mc.handle_escape()
        self.assertEqual(mc.screen, MenuScreen.IN_GAME)
        self.assertTrue(mc.mouse_locked)

        # Inventory unlocks mouse without hard-pausing simulation
        self.assertTrue(mc.toggle_inventory())
        self.assertEqual(mc.screen, MenuScreen.INVENTORY)
        self.assertFalse(mc.simulation_paused)
        self.assertFalse(mc.mouse_locked)
        mc.handle_escape()
        self.assertEqual(mc.screen, MenuScreen.IN_GAME)

    def test_02_settings_back_stack_from_title_vs_pause(self):
        with tempfile.TemporaryDirectory() as tmp:
            cm = ConfigManager(Path(tmp) / "config.json")
            cm.load()

            # Opened from TITLE -> returns to TITLE
            mc_title = MenuController(cm, initial_screen=MenuScreen.TITLE)
            mc_title.open_settings()
            self.assertEqual(mc_title.screen, MenuScreen.SETTINGS)
            mc_title.go_back()
            self.assertEqual(mc_title.screen, MenuScreen.TITLE)

            # Opened from PAUSE -> returns to PAUSE (not TITLE or IN_GAME)
            mc_game = MenuController(cm, initial_screen=MenuScreen.IN_GAME)
            mc_game.handle_escape()
            mc_game.open_settings()
            self.assertEqual(mc_game.screen, MenuScreen.SETTINGS)
            mc_game.handle_escape()
            self.assertEqual(mc_game.screen, MenuScreen.PAUSE)

    def test_03_transactional_settings_apply_discard_reset_and_audio_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cm = ConfigManager(cfg_path)
            cm.load()
            bus = SoundEventBus()
            mc = MenuController(cm, initial_screen=MenuScreen.TITLE, audio_bus=bus)

            mc.open_settings()
            mc.set_setting("fov", 105.0)
            mc.set_setting("master_volume", 0.35)
            # Live config untouched before apply
            self.assertNotEqual(cm.config.fov, 105.0)
            self.assertTrue(mc.poll_snapshot().settings_dirty)

            # Discard reverts draft
            mc.discard_settings()
            self.assertFalse(mc.poll_snapshot().settings_dirty)
            self.assertEqual(mc.poll_snapshot(force=True).settings_draft["fov"], cm.config.fov)

            # Edit and apply persists to disk and syncs SoundEventBus
            mc.set_setting("fov", 100.0)
            mc.set_setting("master_volume", 0.4)
            changed = mc.apply_settings()
            self.assertIn("fov", changed)
            self.assertIn("master_volume", changed)
            self.assertEqual(cm.config.fov, 100.0)
            self.assertAlmostEqual(bus.master_volume, 0.4, places=4)
            self.assertTrue(cfg_path.exists())

            actions = mc.drain_actions()
            self.assertEqual(actions[-1].kind, "apply_config")

            # Reset to defaults restores baseline
            mc.reset_settings_to_defaults()
            self.assertEqual(cm.config.fov, 85.0)

    def test_04_world_discovery_selection_launch_and_safe_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            saves_root = Path(tmp) / "saves"
            w1 = WorldSaveManager(saves_root / "alpha")
            w1.save_metadata(WorldMetadata(world_name="Alpha", seed=101, updated_at=1000.0))
            w2 = WorldSaveManager(saves_root / "beta")
            w2.save_metadata(WorldMetadata(world_name="Beta", seed=202, updated_at=2000.0))

            mc = MenuController(initial_screen=MenuScreen.TITLE)
            mc.open_world_select(saves_root)
            snap = mc.poll_snapshot()
            # Sorted newest first: Beta (2000.0) before Alpha (1000.0)
            self.assertEqual([w.world_name for w in snap.worlds], ["Beta", "Alpha"])
            self.assertEqual(snap.selected_world_index, 0)

            # Select Alpha and launch
            mc.select_world(1)
            action = mc.launch_selected_world()
            self.assertIsNotNone(action)
            self.assertEqual(action.kind, "launch_world")
            self.assertEqual(action.payload["world_name"], "Alpha")
            self.assertEqual(action.payload["seed"], 101)
            self.assertEqual(mc.screen, MenuScreen.IN_GAME)

            # Return to title, reopen world select, and delete Beta (index 0)
            mc.save_and_quit_to_title()
            mc.open_world_select(saves_root)
            mc.select_world(0)
            self.assertTrue(mc.delete_selected_world(saves_root))
            self.assertFalse((saves_root / "beta").exists())
            self.assertEqual([w.world_name for w in mc.poll_snapshot().worlds], ["Alpha"])

    def test_05_world_create_validation_and_slug_sanitization(self):
        with tempfile.TemporaryDirectory() as tmp:
            saves_root = Path(tmp) / "saves"
            mc = MenuController(initial_screen=MenuScreen.TITLE)
            mc.open_world_create()

            # Empty name rejected
            self.assertIsNone(mc.create_world("   ", saves_root=saves_root))
            self.assertEqual(mc.screen, MenuScreen.WORLD_CREATE)

            # Valid name sanitizes slug and transitions to IN_GAME
            action = mc.create_world("My New World!", seed=999, difficulty="expert", saves_root=saves_root)
            self.assertIsNotNone(action)
            self.assertEqual(action.kind, "create_world")
            self.assertEqual(action.payload["seed"], 999)
            self.assertEqual(action.payload["difficulty"], "expert")
            self.assertTrue(action.payload["world_dir"].endswith("My_New_World"))
            self.assertEqual(mc.screen, MenuScreen.IN_GAME)

    def test_06_pause_actions_and_ui_click_sound_emission(self):
        bus = SoundEventBus()
        mc = MenuController(initial_screen=MenuScreen.IN_GAME, audio_bus=bus)
        mc.handle_escape()
        mc.quick_save()
        mc.save_and_quit_to_title()
        mc.quit_app()

        kinds = [a.kind for a in mc.drain_actions()]
        self.assertEqual(kinds, ["save_world", "save_and_quit_to_title", "quit_app"])
        self.assertEqual(mc.screen, MenuScreen.TITLE)
        # At least one ui.click emitted to audio bus
        dispatched = bus.flush()
        self.assertTrue(any(ev.sound_id == "ui.click" for ev in dispatched))

    def test_07_headless_import_without_graphics_context(self):
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


    def test_08_apply_settings_and_back_returns_to_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            cm = ConfigManager(Path(tmp) / "config.json")
            cm.load()
            mc = MenuController(cm, initial_screen=MenuScreen.TITLE)
            mc.open_settings()
            mc.set_setting("fov", 95.0)
            changed = mc.apply_settings_and_back()
            self.assertIn("fov", changed)
            self.assertEqual(mc.screen, MenuScreen.TITLE)
            self.assertEqual(cm.config.fov, 95.0)

            # Same from PAUSE returns to PAUSE
            mc_game = MenuController(cm, initial_screen=MenuScreen.IN_GAME)
            mc_game.handle_escape()
            mc_game.open_settings()
            mc_game.set_setting("difficulty", "peaceful")
            mc_game.apply_settings_and_back()
            self.assertEqual(mc_game.screen, MenuScreen.PAUSE)
            self.assertEqual(cm.config.difficulty, "peaceful")

    def test_09_play_default_or_new_creates_then_continues_saved_world(self):
        with tempfile.TemporaryDirectory() as tmp:
            saves_root = Path(tmp) / "saves"
            mc = MenuController(initial_screen=MenuScreen.TITLE)
            self.assertFalse(mc.world_active)

            # Empty saves folder -> emits create_world
            act1 = mc.play_default_or_new(saves_root, fallback_seed=4242)
            self.assertEqual(act1.kind, "create_world")
            self.assertEqual(act1.payload["seed"], 4242)
            self.assertTrue(mc.world_active)
            self.assertEqual(mc.screen, MenuScreen.IN_GAME)

            # Persist a world, return to title, and click Play again -> emits launch_world
            wdir = saves_root / "Default_World"
            WorldSaveManager(wdir).save_metadata(WorldMetadata(world_name="Default World", seed=4242, updated_at=5000.0))
            sqt = mc.save_and_quit_to_title()
            self.assertTrue(sqt.payload["save"])
            self.assertFalse(mc.world_active)

            act2 = mc.play_default_or_new(saves_root, fallback_seed=9999)
            self.assertEqual(act2.kind, "launch_world")
            self.assertEqual(act2.payload["seed"], 4242)
            self.assertTrue(mc.world_active)

    def test_10_quit_app_save_flag_respects_world_active(self):
        mc = MenuController(initial_screen=MenuScreen.TITLE)
        q_title = mc.quit_app()
        self.assertFalse(q_title.payload["save"])

        mc_game = MenuController(initial_screen=MenuScreen.IN_GAME)
        mc_game.handle_escape()
        q_pause = mc_game.quit_app()
        self.assertTrue(q_pause.payload["save"])

if __name__ == "__main__":
    unittest.main()