"""
Headless unit tests for Voxel Water, Lava & Time-Sliced Fluid Propagation
(FLUID-001, FLUID-002, FLUID-003, FLUID-004, FLUID-005, FLUID-006, FLUID-007).
"""

import sys
import unittest

from mineria.world.chunk_storage import ChunkStore
from mineria.world.fluids import (
    SOURCE_LEVEL,
    FluidEngine,
    FluidKind,
)


def _build_flat_floor(store: ChunkStore, x0: int, x1: int, z0: int, z1: int, y: int = 0) -> None:
    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            store.set_block(x, y, z, "stone")


class TestVoxelFluids(unittest.TestCase):
    def test_01_water_horizontal_spread_and_level_decay(self) -> None:
        store = ChunkStore()
        _build_flat_floor(store, -2, 18, -2, 18, y=0)
        fluids = FluidEngine(store)

        self.assertTrue(fluids.place_source(8, 1, 8, FluidKind.WATER))
        fluids.flush()

        self.assertEqual(fluids.get_fluid(8, 1, 8), (FluidKind.WATER, SOURCE_LEVEL))
        self.assertEqual(fluids.get_fluid(9, 1, 8), (FluidKind.WATER, 7))
        self.assertEqual(fluids.get_fluid(15, 1, 8), (FluidKind.WATER, 1))
        # Beyond 7-block reach stays dry
        self.assertEqual(fluids.get_fluid(16, 1, 8), (FluidKind.NONE, 0))

    def test_02_source_removal_drains_dependent_flowing_water(self) -> None:
        store = ChunkStore()
        _build_flat_floor(store, 0, 15, 0, 15, y=0)
        fluids = FluidEngine(store)

        fluids.place_source(8, 1, 8, FluidKind.WATER)
        fluids.flush()
        self.assertEqual(fluids.get_fluid(11, 1, 8), (FluidKind.WATER, 5))

        # Remove source -> puddle drains cleanly to 0
        self.assertTrue(fluids.remove_fluid(8, 1, 8))
        fluids.flush()
        self.assertEqual(fluids.get_fluid(8, 1, 8), (FluidKind.NONE, 0))
        self.assertEqual(fluids.get_fluid(9, 1, 8), (FluidKind.NONE, 0))
        self.assertEqual(fluids.get_fluid(11, 1, 8), (FluidKind.NONE, 0))

    def test_03_infinite_water_source_formation_and_gravity_waterfall(self) -> None:
        store = ChunkStore()
        _build_flat_floor(store, 0, 12, 0, 12, y=0)
        # Cut a drop shaft at (10, 0, 4) so water falls down
        store.del_block(10, 0, 4)
        fluids = FluidEngine(store)

        # Two water sources separated by 1 cell -> middle cell (5, 1, 5) becomes a source
        fluids.place_source(4, 1, 5, FluidKind.WATER)
        fluids.place_source(6, 1, 5, FluidKind.WATER)
        fluids.flush()
        self.assertEqual(fluids.get_fluid(5, 1, 5), (FluidKind.WATER, SOURCE_LEVEL))

        # Waterfall flows straight down through the hole at (10, 0, 4)
        fluids.place_source(10, 1, 4, FluidKind.WATER)
        fluids.flush()
        self.assertEqual(fluids.get_fluid(10, -2, 4), (FluidKind.WATER, 7))

    def test_04_lava_shorter_reach_slower_viscosity_and_water_reaction(self) -> None:
        store = ChunkStore()
        _build_flat_floor(store, 0, 15, 0, 15, y=0)
        fluids = FluidEngine(store)

        fluids.place_source(4, 1, 4, FluidKind.LAVA)
        # Water tick (0.2s) does not advance slower lava (0.6s)
        done_fast, _ = fluids.step(0.2)
        self.assertEqual(done_fast, 0)

        fluids.flush()
        # Lava decays by 2 per block: 8 -> 6 -> 4 -> 2 (3-block reach)
        self.assertEqual(fluids.get_fluid(5, 1, 4), (FluidKind.LAVA, 6))
        self.assertEqual(fluids.get_fluid(7, 1, 4), (FluidKind.LAVA, 2))
        self.assertEqual(fluids.get_fluid(8, 1, 4), (FluidKind.NONE, 0))

        # Water flowing into lava creates cobblestone/stone in ChunkStore
        fluids.place_source(9, 1, 4, FluidKind.WATER)
        fluids.flush()
        solidified = [
            store.get_block_name(x, 1, 4)
            for x in range(4, 10)
            if store.get_block_name(x, 1, 4) in ("stone", "cobblestone")
        ]
        self.assertGreaterEqual(len(solidified), 1)

    def test_05_cross_chunk_propagation_and_physics_sampling(self) -> None:
        store = ChunkStore()
        _build_flat_floor(store, 12, 22, 4, 12, y=0)
        fluids = FluidEngine(store)

        # Source at chunk seam wx=15 -> spreads into chunk (1, 0)
        fluids.place_source(15, 1, 8, FluidKind.WATER)
        touched = fluids.flush()
        self.assertIn((0, 0), touched)
        self.assertIn((1, 0), touched)
        self.assertEqual(fluids.get_fluid(17, 1, 8), (FluidKind.WATER, 6))

        # Physics sampling (FLUID-006)
        wet = fluids.sample_physics(15.5, 1.2, 8.5)
        self.assertTrue(wet.in_fluid)
        self.assertEqual(wet.kind, FluidKind.WATER)
        self.assertGreater(wet.buoyancy, 0.0)
        self.assertEqual(wet.contact_dps, 0.0)

        dry = fluids.sample_physics(15.5, 5.0, 8.5)
        self.assertFalse(dry.in_fluid)

    def test_06_time_sliced_budget_cap_enforced(self) -> None:
        store = ChunkStore()
        _build_flat_floor(store, 0, 15, 0, 15, y=0)
        fluids = FluidEngine(store)
        fluids.place_source(8, 1, 8, FluidKind.WATER)

        done, _ = fluids.step(0.25, max_updates=2)
        self.assertLessEqual(done, 2)
        self.assertGreater(fluids.pending_updates, 0)

    def test_07_headless_import_without_graphics_context(self) -> None:
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


if __name__ == "__main__":
    unittest.main()