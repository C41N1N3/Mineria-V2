"""
Headless unit tests for BFS Voxel Sky & Block Lighting Engine
(LIGHT-002, LIGHT-003, LIGHT-004, LIGHT-005, LIGHT-006, LIGHT-007, LIGHT-008, LIGHT-009).
"""

import sys
import unittest

from mineria.world.chunk_storage import ChunkStore
from mineria.world.lighting import MAX_LIGHT, LightEngine


class TestVoxelLighting(unittest.TestCase):
    def _build_enclosed_room(self, store: ChunkStore) -> None:
        """Builds a solid stone ceiling at y=10 over (0..15, 0..15) so y=0..9 is dark."""
        for x in range(16):
            for z in range(16):
                store.set_block(x, 0, z, "stone")
                store.set_block(x, 10, z, "stone")

    def test_01_skylight_columns_and_enclosed_cave_shadow(self) -> None:
        store = ChunkStore()
        self._build_enclosed_room(store)
        engine = LightEngine(store)
        engine.initialize_chunk(0, 0)
        engine.flush()

        # Above stone roof (y=11) has full skylight 15
        self.assertEqual(engine.get_sky_light(8, 11, 8), MAX_LIGHT)
        # Inside solid roof block (y=10) is 0
        self.assertEqual(engine.get_sky_light(8, 10, 8), 0)
        # Under enclosed roof center (y=5) is darker than full sky
        self.assertLess(engine.get_sky_light(8, 5, 8), MAX_LIGHT)

    def test_02_torch_propagation_decay_and_clean_removal(self) -> None:
        store = ChunkStore()
        engine = LightEngine(store)

        # Place torch (emission 14) at (8, 5, 8)
        engine.add_block_light(8, 5, 8, 14)
        engine.flush()

        self.assertEqual(engine.get_block_light(8, 5, 8), 14)
        self.assertEqual(engine.get_block_light(9, 5, 8), 13)
        self.assertEqual(engine.get_block_light(11, 5, 8), 11)
        self.assertEqual(engine.get_block_light(8, 8, 8), 11)

        # Remove torch -> all light clears cleanly back to 0
        engine.remove_block_light(8, 5, 8)
        engine.flush()
        self.assertEqual(engine.get_block_light(8, 5, 8), 0)
        self.assertEqual(engine.get_block_light(9, 5, 8), 0)
        self.assertEqual(engine.get_block_light(11, 5, 8), 0)

    def test_03_overlapping_torches_refill_pocket_on_single_removal(self) -> None:
        store = ChunkStore()
        engine = LightEngine(store)

        # Two torches 4 blocks apart
        engine.add_block_light(4, 5, 4, 14)
        engine.add_block_light(8, 5, 4, 14)
        engine.flush()

        # Remove left torch; right torch must automatically re-illuminate (4, 5, 4) to 14 - 4 = 10
        engine.remove_block_light(4, 5, 4)
        engine.flush()
        self.assertEqual(engine.get_block_light(8, 5, 4), 14)
        self.assertEqual(engine.get_block_light(4, 5, 4), 10)

    def test_04_cross_chunk_propagation_and_touched_coords(self) -> None:
        store = ChunkStore()
        engine = LightEngine(store)

        # Place torch on chunk seam wx=15 (chunk 0, 0) -> bleeds into chunk (1, 0) at wx=16..28
        engine.add_block_light(15, 5, 8, 14)
        touched = engine.flush()

        self.assertIn((0, 0), touched)
        self.assertIn((1, 0), touched)
        self.assertEqual(engine.get_block_light(16, 5, 8), 13)
        self.assertEqual(engine.get_block_light(20, 5, 8), 9)

    def test_05_day_night_sync_dims_sky_but_preserves_torch_brightness(self) -> None:
        store = ChunkStore()
        engine = LightEngine(store)
        engine.initialize_chunk(0, 0)
        engine.flush()

        # Open sky voxel dims significantly at night
        day_b = engine.get_effective_light(4, 12, 4, sky_ambient=1.0)
        night_b = engine.get_effective_light(4, 12, 4, sky_ambient=0.25)
        self.assertGreater(day_b, 0.95)
        self.assertLess(night_b, 0.40)

        # Torch stays bright at night
        engine.add_block_light(4, 12, 4, 14)
        engine.flush()
        torch_night_b = engine.get_effective_light(4, 12, 4, sky_ambient=0.25)
        self.assertGreater(torch_night_b, 0.85)

    def test_06_time_sliced_node_budget_and_glowing_ores(self) -> None:
        store = ChunkStore()
        store.set_block(5, -6, 5, "diamond_ore")
        engine = LightEngine(store)
        engine.initialize_chunk(0, 0)

        # Glowing diamond ore emits level 4 into adjacent air
        done, _ = engine.step(max_nodes=50)
        self.assertLessEqual(done, 50)
        self.assertGreater(engine.pending_updates, 0)

        engine.flush()
        self.assertEqual(engine.pending_updates, 0)
        self.assertEqual(engine.get_block_light(5, -6, 5), 4)
        self.assertEqual(engine.get_block_light(6, -6, 5), 3)

    def test_07_headless_import_without_graphics_context(self) -> None:
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)

    def test_08_overhang_block_break_propagates_skylight_immediately(self) -> None:
        store = ChunkStore()
        # Solid ground across chunks (0,0) and (1,0) plus an overhang roof covering (4, 5, 4)
        for cx in range(3):
            for x in range(cx * 16, (cx + 1) * 16):
                for z in range(16):
                    store.set_block(x, 0, z, "stone")
                    store.set_block(x, 4, z, "dirt")
        # Build solid overhang slab at y=6 above (4, 5, 4) and fill (4, 5, 4) with dirt
        for x in range(3, 8):
            for z in range(3, 8):
                store.set_block(x, 6, z, "dirt")
        store.set_block(4, 5, 4, "dirt")
        store.set_block(3, 5, 4, "dirt")
        # Put a block of air at (2, 5, 4) directly exposed to sky (outside overhang)
        engine = LightEngine(store)
        for cx in range(3):
            engine.initialize_chunk(cx, 0)
        # Do NOT flush — simulate large backlog of initialized chunks during live play
        self.assertGreater(engine.pending_updates, 0)

        # Confirm (3, 5, 4) and (4, 5, 4) start dark beneath the overhang
        self.assertEqual(engine.get_sky_light(3, 5, 4), 0)
        self.assertEqual(engine.get_sky_light(4, 5, 4), 0)

        # Break the blocks at (3, 5, 4) and (4, 5, 4) under the overhang
        store.del_block(3, 5, 4)
        engine.on_block_changed(3, 5, 4, "dirt", None)
        engine.step(max_nodes=512)
        store.del_block(4, 5, 4)
        engine.on_block_changed(4, 5, 4, "dirt", None)
        engine.step(max_nodes=512)

        # Horizontal skylight must immediately flood from sunlit (2, 5, 4) under the overhang
        self.assertGreater(engine.get_sky_light(3, 5, 4), 0)
        self.assertGreater(engine.get_sky_light(4, 5, 4), 0)


if __name__ == "__main__":
    unittest.main()