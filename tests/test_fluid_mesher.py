"""
Headless unit tests for Transparent Water/Fluid Mesh Pass (MESH-011).
"""

import sys
import unittest

from mineria.rendering.fluid_mesher import (
    build_fluid_chunk_mesh,
    fluid_surface_height,
    sort_transparent_indices,
)
from mineria.world.chunk_storage import ChunkStore
from mineria.world.fluids import FluidEngine, FluidKind
from mineria.world.lighting import LightEngine


class TestFluidMesher(unittest.TestCase):
    def test_01_empty_chunk_returns_empty_packed_mesh(self) -> None:
        store = ChunkStore()
        fluids = FluidEngine(store)
        mesh = build_fluid_chunk_mesh(0, 0, fluids, store)
        self.assertTrue(mesh.is_empty)
        self.assertEqual(mesh.visible_face_count, 0)
        self.assertEqual(mesh.vertex_stride, 9)

    def test_02_internal_same_fluid_and_solid_adjacent_faces_are_culled(self) -> None:
        store = ChunkStore()
        for x in range(4):
            for z in range(4):
                store.set_block(x, 0, z, "stone")
        fluids = FluidEngine(store)
        # 2 adjacent water sources resting on stone floor
        fluids.place_source(1, 1, 1, FluidKind.WATER)
        fluids.place_source(2, 1, 1, FluidKind.WATER)

        mesh = build_fluid_chunk_mesh(0, 0, fluids, store, include_underside=False)
        # Each cell has 1 top + 3 exposed sides (bottom hidden by stone, shared seam culled) = 8 faces total
        self.assertEqual(mesh.source_block_count, 2)
        self.assertEqual(mesh.visible_face_count, 8)
        self.assertEqual(mesh.vertex_count, 32)
        self.assertEqual(len(mesh.indices), 8 * 6)

    def test_03_cross_chunk_seam_culls_shared_fluid_face(self) -> None:
        store = ChunkStore()
        store.set_block(15, 0, 4, "stone")
        store.set_block(16, 0, 4, "stone")
        fluids = FluidEngine(store)
        fluids.place_source(15, 1, 4, FluidKind.WATER)
        fluids.place_source(16, 1, 4, FluidKind.WATER)

        m0 = build_fluid_chunk_mesh(0, 0, fluids, store, include_underside=False)
        m1 = build_fluid_chunk_mesh(1, 0, fluids, store, include_underside=False)
        # Each single cell has 1 top + 3 sides (east/west seam culled across chunk boundary) = 4 faces
        self.assertEqual(m0.visible_face_count, 4)
        self.assertEqual(m1.visible_face_count, 4)

    def test_04_surface_height_recess_and_submerged_waterfall(self) -> None:
        self.assertAlmostEqual(fluid_surface_height(8, submerged=False), 0.88)
        self.assertAlmostEqual(fluid_surface_height(8, submerged=True), 1.0)
        self.assertLess(fluid_surface_height(3), fluid_surface_height(7))

        store = ChunkStore()
        fluids = FluidEngine(store)
        fluids.place_source(4, 2, 4, FluidKind.WATER)
        fluids.place_source(4, 3, 4, FluidKind.WATER)
        mesh = build_fluid_chunk_mesh(0, 0, fluids, store, include_underside=False)
        # Top of (4, 3, 4) should be at y = 3.88; (4, 2, 4) is submerged so its top face is culled
        ys = [mesh.vertex_buffer[i * 9 + 1] for i in range(mesh.vertex_count)]
        self.assertAlmostEqual(max(ys), 3.88, places=3)

    def test_05_lava_self_lit_vs_water_light_engine_and_back_to_front_sort(self) -> None:
        store = ChunkStore()
        lights = LightEngine(store)
        fluids = FluidEngine(store)
        fluids.place_source(2, 2, 2, FluidKind.WATER)
        fluids.place_source(10, 2, 2, FluidKind.LAVA)

        mesh = build_fluid_chunk_mesh(
            0, 0, fluids, store, light_engine=lights, sky_ambient=0.25, include_underside=False
        )
        self.assertGreater(mesh.visible_face_count, 0)

        # Camera near x=0: lava quads at x=10 are farther and must sort BEFORE water quads at x=2
        sorted_idx = sort_transparent_indices(mesh, camera_pos=(0.0, 4.0, 2.0))
        self.assertEqual(len(sorted_idx), mesh.visible_face_count * 6)
        first_v = sorted_idx[0]
        last_v = sorted_idx[-1]
        first_x = mesh.vertex_buffer[first_v * 9]
        last_x = mesh.vertex_buffer[last_v * 9]
        self.assertGreater(first_x, last_x)

    def test_06_headless_import_without_graphics_context(self) -> None:
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


if __name__ == "__main__":
    unittest.main()