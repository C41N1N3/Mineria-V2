"""
End-to-end headless integration tests for the unified GameSession facade
(wiring all 11 Milestone B subsystems without Ursina/Panda3D).
"""

from pathlib import Path
import random
import sys
import tempfile
import unittest

from mineria.core.config import GameConfig
from mineria.core.session import GameSession
from mineria.world.lifecycle import ChunkState


class TestGameSession(unittest.TestCase):
    def test_01_world_generation_meshing_and_hud_sync(self) -> None:
        cfg = GameConfig(render_distance=2, mesh_budget_ms=12.0)
        session = GameSession(world_name="Alpha", seed=4242, config=cfg)

        meshed = []
        for _ in range(15):
            res = session.tick(0.05, mesh_fn=lambda cx, cz: meshed.append((cx, cz)))
            if res.chunk_stats.remaining_gen_queue == 0 and res.chunk_stats.remaining_mesh_queue == 0:
                break

        self.assertGreaterEqual(len(meshed), 9)
        self.assertEqual(session.lifecycle.get_state((0, 0)), ChunkState.MESHED)
        self.assertIsNotNone(session.chunk_store.get_column(0, 0))

    def test_02_mining_crafting_and_block_placement_loop(self) -> None:
        cfg = GameConfig(render_distance=2, difficulty="peaceful")
        session = GameSession(seed=777, config=cfg)
        session.generator.generate_chunk(0, 0, session.chunk_store)
        session.lifecycle.mark_generated((0, 0))
        session.lifecycle.mark_meshed((0, 0))

        # Place a known wood block at (2, 20, 2) and mine it by hand
        session.chunk_store.set_block(2, 20, 2, "wood")
        session.inventory.clear_slot(0)
        session.inventory.select_slot(0)

        drop = None
        for _ in range(40):
            drop = session.mine_block(2, 20, 2, 0.2)
            if drop is not None:
                break
        self.assertEqual(drop, "wood")
        self.assertEqual(session.chunk_store.get_block_id(2, 20, 2), 0)
        self.assertGreaterEqual(session.inventory.count_item("wood"), 1)
        self.assertIn((0, 0), session.lifecycle.dirty_save_chunks())

        # Craft planks from wood via CraftingEngine
        craft_res = session.craft("planks_from_wood")
        self.assertTrue(craft_res.success)
        self.assertGreaterEqual(session.inventory.count_item("planks"), 4)

        # Select planks slot and place a block back at (2, 20, 2)
        for idx in range(session.inventory.hotbar_size):
            st = session.inventory.get_slot(idx)
            if st is not None and st.item_id == "planks":
                session.inventory.select_slot(idx)
                break
        self.assertTrue(session.place_block(2, 20, 2))
        self.assertEqual(session.chunk_store.get_block_name(2, 20, 2), "planks")

    def test_03_combat_loot_and_boss_encounter_progression(self) -> None:
        cfg = GameConfig(render_distance=2, difficulty="normal")
        session = GameSession(seed=101, config=cfg)
        session.day_cycle.set_time(0.65)  # Nighttime

        # Give player an iron sword and suspicious_lens
        session.inventory.clear_slot(0)
        session.inventory.add_item("iron_sword", 1)
        session.inventory.select_slot(0)

        # Spawn and defeat a green slime, verifying loot lands in inventory
        slime = session.spawn_mob("green_slime", 2.0, 4.0, 0.0)
        died = False
        for _ in range(10):
            session.attack_cooldown.tick(1.0)
            slime.hurt_iframes = 0.0
            _, died, drops = session.attack_mob(slime.entity_id, rng=random.Random(5))
            if died:
                break
        self.assertTrue(died)
        self.assertGreaterEqual(session.inventory.count_item("gel"), 1)

        # Summon and defeat Abyssal Watcher
        session.inventory.clear_slot(1)
        session.inventory.add_item("suspicious_lens", 1)
        session.inventory.select_slot(1)
        boss, _ = session.use_selected_summon_item()
        self.assertIsNotNone(boss)
        self.assertEqual(session.inventory.count_item("suspicious_lens"), 0)

        boss.apply_hit(2000)
        res = session.tick(0.05, step_chunks=False, rng=random.Random(99))
        self.assertIsNotNone(res.boss_result)
        self.assertTrue(res.boss_result.defeated)
        self.assertTrue(session.boss_manager.has_defeated("abyssal_watcher"))
        self.assertGreaterEqual(session.inventory.count_item("diamond"), 2)

    def test_04_full_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wdir = Path(tmp) / "world_1"
            cfg = GameConfig(render_distance=2, difficulty="normal")
            session = GameSession(world_name="PortfolioWorld", seed=9999, config=cfg)
            session.generator.generate_chunk(0, 0, session.chunk_store)
            session.lifecycle.mark_generated((0, 0))
            session.chunk_store.set_block(3, 18, 3, "diamond_ore")
            session.scheduler.notify_block_modified(3, 18, 3)

            session.set_player_position(3.5, 20.0, 3.5, rotation_y=90.0, camera_pitch=-10.0)
            session.equipment.equip("iron_chestplate")
            session.day_cycle.set_time(0.70, day_count=3)
            session.boss_manager.defeated_flags.add("defeated_gelatinous_monarch")

            saved_chunks = session.save(wdir)
            self.assertEqual(saved_chunks, 1)
            self.assertEqual(len(session.lifecycle.dirty_save_chunks()), 0)

            restored = GameSession.load(wdir, config=cfg)
            self.assertEqual(restored.world_name, "PortfolioWorld")
            self.assertEqual(restored.seed, 9999)
            self.assertEqual(restored.chunk_store.get_block_name(3, 18, 3), "diamond_ore")
            self.assertEqual(restored.day_cycle.day_count, 3)
            self.assertGreater(restored.equipment.total_defense(), 0)
            self.assertTrue(restored.boss_manager.has_defeated("gelatinous_monarch"))
            self.assertAlmostEqual(restored.player_pos[0], 3.5, places=3)

    def test_05_headless_import_without_graphics_context(self) -> None:
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


if __name__ == "__main__":
    unittest.main()