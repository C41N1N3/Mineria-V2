"""Headless unit tests for Batch 3 Gameplay Feedback, Inventory Projection, Boss Sync & Live Shader Ambient."""

from __future__ import annotations

import ast
import pathlib
import unittest

from mineria.audio.events import BUILTIN_SOUNDS
from mineria.crafting import CraftingEngine
from mineria.entities.boss import BossEncounterManager
from mineria.inventory import create_starter_inventory
from mineria.rendering.atlas_shader import VOXEL_TILING_FRAG_GLSL
from mineria.ui.gameplay_feedback import (
    block_break_sound_id,
    build_boss_render_state,
    build_inventory_panel_rows,
    compute_atmosphere_tint,
    compute_block_break_visual,
)
from mineria.ui.hud_viewmodel import HudViewModel
from mineria.world.weather import WeatherKind, WeatherSystem


class TestGameplayFeedback(unittest.TestCase):
    def test_01_block_break_visual_stages_and_outline(self) -> None:
        # No target -> hidden
        none_v = compute_block_break_visual(None, mining_active=False, progress=0.0)
        self.assertFalse(none_v.show_outline)
        self.assertFalse(none_v.show_crack)

        # Looking at block without mining -> outline only
        aim_v = compute_block_break_visual((3, 5, -2), mining_active=False, progress=0.0)
        self.assertTrue(aim_v.show_outline)
        self.assertFalse(aim_v.show_crack)
        self.assertEqual(aim_v.crack_stage, 0)

        # Actively mining -> 10 crack stages (0..9) and rising alpha
        v_early = compute_block_break_visual((3, 5, -2), mining_active=True, progress=0.15)
        v_late = compute_block_break_visual((3, 5, -2), mining_active=True, progress=0.92)
        self.assertTrue(v_early.show_crack)
        self.assertEqual(v_early.crack_stage, 1)
        self.assertEqual(v_late.crack_stage, 9)
        self.assertGreater(v_late.overlay_rgba[3], v_early.overlay_rgba[3])

    def test_02_block_break_sound_ids_exist_in_builtin_catalog(self) -> None:
        for block_name, expected in (
            ("grass", "block.break.dirt"),
            ("dirt", "block.break.dirt"),
            ("wood", "block.break.wood"),
            ("leaves", "block.break.wood"),
            ("stone", "block.break.stone"),
            ("iron_ore", "block.break.stone"),
            (None, "block.break.stone"),
        ):
            sid = block_break_sound_id(block_name)
            self.assertEqual(sid, expected)
            self.assertIn(sid, BUILTIN_SOUNDS)

    def test_03_atmosphere_tint_darkens_in_storm_and_flashes_on_lightning(self) -> None:
        ws = WeatherSystem(seed=7)
        clear_snap = ws.set_weather(WeatherKind.CLEAR, duration_s=60.0, instant=True)
        clear_tint = compute_atmosphere_tint((135, 206, 235), clear_snap, sky_ambient=1.0)
        self.assertEqual(clear_tint.sky_rgb, (135, 206, 235))
        self.assertEqual(clear_tint.fog_density, (45.0, 85.0))
        self.assertAlmostEqual(clear_tint.shader_ambient, 1.0, places=3)

        storm_snap = ws.set_weather(WeatherKind.STORM, duration_s=60.0, instant=True)
        storm_tint = compute_atmosphere_tint((135, 206, 235), storm_snap, sky_ambient=0.8)
        self.assertLess(storm_tint.sky_rgb[0], clear_tint.sky_rgb[0])
        self.assertLess(storm_tint.fog_density[1], clear_tint.fog_density[1])
        self.assertLess(storm_tint.shader_ambient, clear_tint.shader_ambient)
        self.assertGreaterEqual(storm_tint.shader_ambient, 0.22)

    def test_04_inventory_panel_rows_and_crafting_strip_projection(self) -> None:
        inv = create_starter_inventory()
        inv.add_item("wood", 8)
        vm = HudViewModel(inv)
        vm.toggle_inventory()
        snap = vm.sync()
        self.assertIsNotNone(snap)

        craftable = CraftingEngine.list_craftable(inv, station="hand")
        cells, crafts = build_inventory_panel_rows(snap, craftable)
        self.assertEqual(len(cells), 36)
        self.assertEqual(sum(1 for c in cells if c.is_hotbar), 9)
        self.assertEqual(sum(1 for c in cells if c.is_selected), 1)
        self.assertGreaterEqual(len(crafts), 1)
        self.assertTrue(crafts[0].label.startswith("Craft "))

    def test_05_boss_render_state_tracks_summon_enrage_and_defeat(self) -> None:
        bm = BossEncounterManager()
        idle = build_boss_render_state(bm)
        self.assertFalse(idle.active)

        boss, _banner = bm.summon("abyssal_watcher", (10.0, 12.0, 10.0), is_night=True)
        self.assertIsNotNone(boss)
        live = build_boss_render_state(bm)
        self.assertTrue(live.active)
        self.assertEqual(live.boss_id, "abyssal_watcher")
        self.assertFalse(live.is_enraged)
        self.assertAlmostEqual(live.hp_ratio, 1.0, places=3)

        # Drop below phase-2 threshold -> enraged color switches
        boss.apply_hit(int(boss.spec.max_hp * 0.6))
        bm.step((10.0, 12.0, 10.0), 0.05, is_night=True)
        enraged = build_boss_render_state(bm)
        self.assertTrue(enraged.is_enraged)
        self.assertNotEqual(enraged.color_rgb, live.color_rgb)

    def test_06_voxel_tiling_shader_has_safe_sky_ambient_fallback(self) -> None:
        self.assertIn("uniform float u_sky_ambient;", VOXEL_TILING_FRAG_GLSL)
        self.assertIn("u_sky_ambient > 0.001", VOXEL_TILING_FRAG_GLSL)

    def test_07_zero_top_level_graphics_imports(self) -> None:
        mod_path = pathlib.Path(__file__).resolve().parents[1] / "mineria" / "ui" / "gameplay_feedback.py"
        tree = ast.parse(mod_path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], {"ursina", "panda3d", "direct"})
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], {"ursina", "panda3d", "direct"})


if __name__ == "__main__":
    unittest.main()