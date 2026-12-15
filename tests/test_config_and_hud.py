"""
Headless unit tests for Config Management & Dirty-Flagged HUD/Inventory View-Model
(CORE-004, UI-001, UI-002, UI-003, UI-004, INV-006).
"""

from pathlib import Path
import sys
import tempfile
import unittest

from mineria.core.config import ConfigManager, GameConfig
from mineria.entities.gear import EquipmentLoadout
from mineria.inventory.inventory import DEFAULT_HOTBAR_SIZE, Inventory
from mineria.ui.hud_viewmodel import HudViewModel, build_health_view


class TestConfigAndHudViewModel(unittest.TestCase):
    def test_01_config_defaults_clamping_and_validation(self) -> None:
        cfg = GameConfig(
            render_distance=99,
            fov=10.0,
            mouse_sensitivity=-5.0,
            master_volume=2.5,
            difficulty="IMPOSSIBLE",
            keybinds={"jump": "  SPACE  ", "bad": ""},
        )
        self.assertEqual(cfg.render_distance, 12)
        self.assertEqual(cfg.fov, 60.0)
        self.assertEqual(cfg.mouse_sensitivity, 5.0)
        self.assertEqual(cfg.master_volume, 1.0)
        self.assertEqual(cfg.difficulty, "normal")
        self.assertEqual(cfg.keybinds["jump"], "space")
        self.assertEqual(cfg.keybinds["move_forward"], "w")
        self.assertNotIn("bad", cfg.keybinds)

    def test_02_config_manager_atomic_save_load_and_corrupt_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            mgr = ConfigManager(cfg_path)
            mgr.load()
            self.assertFalse(mgr.is_dirty)

            changed = mgr.update(render_distance=6, fov=95.0, difficulty="expert")
            self.assertEqual(changed, {"render_distance", "fov", "difficulty"})
            self.assertTrue(mgr.is_dirty)

            self.assertTrue(mgr.save())
            self.assertFalse(mgr.is_dirty)
            # Second save with no edits is a no-op
            self.assertFalse(mgr.save())

            # Reload into fresh manager
            mgr2 = ConfigManager(cfg_path)
            loaded = mgr2.load()
            self.assertEqual(loaded.render_distance, 6)
            self.assertEqual(loaded.fov, 95.0)
            self.assertEqual(loaded.difficulty, "expert")

            # Corrupt file falls back cleanly to defaults without raising
            cfg_path.write_text("{corrupt json", encoding="utf-8")
            mgr3 = ConfigManager(cfg_path)
            fallback = mgr3.load()
            self.assertEqual(fallback.render_distance, 4)
            self.assertEqual(fallback.difficulty, "normal")

    def test_03_hud_viewmodel_dirty_flag_zero_work_on_idle_frames(self) -> None:
        inv = Inventory()
        cfg = GameConfig(show_debug_hud=False)
        vm = HudViewModel(inv, config=cfg)

        snap1 = vm.sync()
        self.assertIsNotNone(snap1)
        self.assertEqual(snap1.revision, 1)

        # Idle frame: returns None (zero UI work)
        self.assertIsNone(vm.sync())

        # Sub-block jitter stays in same integer voxel -> still idle
        vm.update_position(0.2, 0.9, 0.4, "")
        self.assertIsNone(vm.sync())

        # Crossing integer block boundary or biome triggers coords-only update
        vm.update_position(1.1, 0.9, 0.4, "Oak Forest")
        snap2 = vm.sync()
        self.assertIsNotNone(snap2)
        self.assertEqual(snap2.changed_sections, ("coords",))
        self.assertEqual(snap2.coords_label, "X:1 Y:0 Z:0 (Oak Forest)")

    def test_04_health_hearts_and_equipment_defense_sync(self) -> None:
        h = build_health_view(hp=75, max_hp=100, defense=14, heart_count=10)
        self.assertEqual(h.full_hearts, 7)
        self.assertTrue(h.half_heart)
        self.assertEqual(h.empty_hearts, 2)
        self.assertEqual(h.label, "HP 75/100 | DEF 14")

        inv = Inventory()
        equip = EquipmentLoadout()
        vm = HudViewModel(inv, equipment=equip, hp=100, max_hp=100)
        snap1 = vm.sync()
        self.assertEqual(snap1.health.defense, 0)

        # Equipping iron armor automatically marks health dirty on next sync()
        equip.equip("iron_chestplate")
        snap2 = vm.sync()
        self.assertIsNotNone(snap2)
        self.assertIn("health", snap2.changed_sections)
        self.assertGreater(snap2.health.defense, 0)

    def test_05_hotbar_selection_and_inventory_sync(self) -> None:
        inv = Inventory()
        inv.add_item("wooden_pickaxe", 1)
        inv.add_item("dirt", 12)
        vm = HudViewModel(inv)

        snap1 = vm.sync()
        self.assertEqual(len(snap1.hotbar), DEFAULT_HOTBAR_SIZE)
        self.assertEqual(snap1.selected_slot, 0)
        self.assertEqual(snap1.hotbar[0].item_id, "wooden_pickaxe")
        self.assertTrue(snap1.hotbar[0].is_selected)
        self.assertEqual(snap1.selected_label, "WOODEN PICKAXE")

        inv.select_slot(1)
        snap2 = vm.sync()
        self.assertIsNotNone(snap2)
        self.assertIn("hotbar", snap2.changed_sections)
        self.assertEqual(snap2.selected_slot, 1)
        self.assertEqual(snap2.selected_label, "DIRT")

    def test_06_inventory_ui_click_split_merge_swap_and_close_refund(self) -> None:
        inv = Inventory()
        inv.add_item("dirt", 10)
        inv.add_item("stone", 4)
        vm = HudViewModel(inv)
        vm.sync()

        vm.toggle_inventory()
        snap_open = vm.sync()
        self.assertTrue(snap_open.inventory_open)
        self.assertEqual(len(snap_open.inventory_grid), inv.total_slots)

        # Right-click slot 0 (10 dirt) -> splits 5 onto cursor, 5 remain
        vm.click_slot(0, right_click=True)
        self.assertEqual(vm.cursor_stack.item_id, "dirt")
        self.assertEqual(vm.cursor_stack.count, 5)
        self.assertEqual(inv.get_slot(0).count, 5)

        # Right-click empty slot 5 -> places 1 dirt, 4 remain on cursor
        vm.click_slot(5, right_click=True)
        self.assertEqual(inv.get_slot(5).count, 1)
        self.assertEqual(vm.cursor_stack.count, 4)

        # Left-click slot 1 (4 stone) -> swaps 4 dirt into slot 1, 4 stone onto cursor
        vm.click_slot(1, right_click=False)
        self.assertEqual(inv.get_slot(1).item_id, "dirt")
        self.assertEqual(inv.get_slot(1).count, 4)
        self.assertEqual(vm.cursor_stack.item_id, "stone")
        self.assertEqual(vm.cursor_stack.count, 4)

        # Closing inventory refunds cursor_stack (4 stone) safely back to inventory
        vm.set_inventory_open(False)
        self.assertIsNone(vm.cursor_stack)
        self.assertEqual(inv.count_item("stone"), 4)
        self.assertEqual(inv.count_item("dirt"), 10)

    def test_07_headless_import_without_graphics_context(self) -> None:
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


if __name__ == "__main__":
    unittest.main()