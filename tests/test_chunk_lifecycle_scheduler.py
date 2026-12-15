"""
Headless unit tests for Explicit Chunk Lifecycle, Dirty Tracking & Time-Sliced Mesh Scheduler
(WORLD-003, WORLD-005, WORLD-006, MESH-014, MESH-015).
"""

import sys
import unittest

from mineria.rendering.mesh_builder import build_chunk_mesh_greedy
from mineria.rendering.mesh_scheduler import ChunkMeshScheduler, MeshPriority
from mineria.world.chunk_storage import ChunkStore
from mineria.world.generator import WorldGenerator
from mineria.world.lifecycle import ChunkLifecycleManager, ChunkState


class _FakeClock:
    """Deterministic monotonic clock for verifying time-sliced frame budgets."""

    def __init__(self, step_ms: float = 0.0) -> None:
        self.now_s = 0.0
        self.step_s = step_ms / 1000.0

    def __call__(self) -> float:
        return self.now_s

    def advance_ms(self, ms: float) -> None:
        self.now_s += ms / 1000.0


class TestChunkLifecycleAndScheduler(unittest.TestCase):
    def test_01_explicit_lifecycle_transitions_and_idempotency(self) -> None:
        lm = ChunkLifecycleManager()
        c = (2, -3)

        self.assertEqual(lm.get_state(c), ChunkState.UNLOADED)
        lm.request_chunk(c, tick=1)
        self.assertEqual(lm.get_state(c), ChunkState.QUEUED)

        # Requesting again does not regress state
        lm.mark_generated(c, tick=2)
        self.assertEqual(lm.get_state(c), ChunkState.GENERATED)
        self.assertIn(c, lm.dirty_mesh_chunks())
        self.assertNotIn(c, lm.dirty_save_chunks())

        lm.request_chunk(c, tick=3)
        self.assertEqual(lm.get_state(c), ChunkState.GENERATED)

        lm.mark_meshed(c, tick=4)
        self.assertEqual(lm.get_state(c), ChunkState.MESHED)
        self.assertEqual(lm.get_record(c).mesh_version, 1)
        self.assertNotIn(c, lm.dirty_mesh_chunks())

        self.assertTrue(lm.unload_chunk(c))
        self.assertFalse(lm.unload_chunk(c))
        self.assertEqual(lm.get_state(c), ChunkState.UNLOADED)

    def test_02_block_edit_dirty_tracking_and_seam_neighbors(self) -> None:
        lm = ChunkLifecycleManager()
        # Pre-load a 3x3 chunk neighborhood around (0, 0) and (-1, -1)
        for cx in range(-2, 2):
            for cz in range(-2, 2):
                lm.mark_generated((cx, cz))
                lm.mark_meshed((cx, cz))

        # Interior block: dirties only (0, 0)
        d_interior = lm.mark_block_modified(5, 4, 5, tick=10)
        self.assertEqual(d_interior, ((0, 0),))
        self.assertEqual(lm.get_state((0, 0)), ChunkState.DIRTY)
        self.assertIn((0, 0), lm.dirty_save_chunks())

        # Edge block at lx=0, lz=5 -> dirties (0, 0) and west neighbor (-1, 0)
        d_edge = lm.mark_block_modified(0, 4, 5, tick=11)
        self.assertEqual(d_edge, ((0, 0), (-1, 0)))
        self.assertEqual(lm.get_state((-1, 0)), ChunkState.DIRTY)
        # Seam neighbor must be mesh_dirty ONLY, never save_dirty
        self.assertIn((-1, 0), lm.dirty_mesh_chunks())
        self.assertNotIn((-1, 0), lm.dirty_save_chunks())

        # Corner block in negative chunk (-1, -1): wx=-1 (lx=15), wz=-16 (lz=0)
        # -> dirties (-1, -1), east neighbor (0, -1), and north neighbor (-1, -2)
        d_corner = lm.mark_block_modified(-1, 2, -16, tick=12)
        self.assertEqual(d_corner, ((-1, -1), (0, -1), (-1, -2)))
        self.assertIn((-1, -1), lm.dirty_save_chunks())
        self.assertNotIn((0, -1), lm.dirty_save_chunks())
        self.assertNotIn((-1, -2), lm.dirty_save_chunks())

        lm.clear_save_dirty([(-1, -1)])
        self.assertNotIn((-1, -1), lm.dirty_save_chunks())
        self.assertIn((0, 0), lm.dirty_save_chunks())

    def test_03_priority_ordering_immediate_edits_beat_horizon_streaming(self) -> None:
        lm = ChunkLifecycleManager()
        sched = ChunkMeshScheduler(lm, render_distance=3)
        for cx in range(-3, 4):
            for cz in range(-3, 4):
                lm.mark_generated((cx, cz))
                lm.mark_meshed((cx, cz))

        # Queue distant horizon streaming meshes first
        sched.enqueue_mesh((3, 3), MeshPriority.STREAM)
        sched.enqueue_mesh((2, 0), MeshPriority.STREAM)
        sched.enqueue_mesh((1, 0), MeshPriority.NEAR)
        # Then trigger a player block edit at (0, 0) interior -> IMMEDIATE
        sched.notify_block_modified(4, 2, 4)

        meshed_order = []
        clock = _FakeClock()
        stats = sched.step(
            0,
            0,
            generate_fn=lambda cx, cz: None,
            mesh_fn=lambda cx, cz: meshed_order.append((cx, cz)),
            budget_ms=10.0,
            max_gen=0,
            max_mesh=4,
            now_fn=clock,
        )

        self.assertEqual(stats.meshed, 4)
        self.assertEqual(meshed_order, [(0, 0), (1, 0), (2, 0), (3, 3)])

    def test_04_time_sliced_budget_and_item_caps_enforcement(self) -> None:
        lm = ChunkLifecycleManager()
        sched = ChunkMeshScheduler(lm, render_distance=2)
        sched.update_window(0, 0)

        clock = _FakeClock()
        generated = []
        meshed = []

        def fake_gen(cx: int, cz: int) -> None:
            generated.append((cx, cz))
            clock.advance_ms(2.5)

        def fake_mesh(cx: int, cz: int) -> None:
            meshed.append((cx, cz))
            clock.advance_ms(2.0)

        # Frame 1: 4.0ms budget -> fits 2 gens (5.0ms total exceeds 4.0ms after 2nd)
        s1 = sched.step(
            0,
            0,
            generate_fn=fake_gen,
            mesh_fn=fake_mesh,
            budget_ms=4.0,
            max_gen=5,
            max_mesh=5,
            now_fn=clock,
        )
        self.assertEqual(s1.generated, 2)
        self.assertEqual(s1.meshed, 0)
        self.assertGreater(s1.remaining_gen_queue, 0)
        self.assertEqual(s1.remaining_mesh_queue, 2)

        # Frame 2: meshes the 2 generated chunks first (2 * 2.0ms = 4.0ms -> stops before gen)
        s2 = sched.step(
            0,
            0,
            generate_fn=fake_gen,
            mesh_fn=fake_mesh,
            budget_ms=4.0,
            max_gen=5,
            max_mesh=5,
            now_fn=clock,
        )
        self.assertEqual(s2.meshed, 2)
        self.assertEqual(s2.generated, 0)
        self.assertEqual(meshed[0], (0, 0))  # Closest chunk first

    def test_05_hysteresis_eviction_and_save_dirty_preservation(self) -> None:
        lm = ChunkLifecycleManager()
        sched = ChunkMeshScheduler(lm, render_distance=1, unload_radius=2)
        sched.update_window(0, 0)

        clock = _FakeClock()
        # Drain initial 3x3 window
        for _ in range(10):
            sched.step(
                0,
                0,
                generate_fn=lambda cx, cz: None,
                mesh_fn=lambda cx, cz: None,
                budget_ms=50.0,
                max_gen=10,
                max_mesh=10,
                now_fn=clock,
            )
        self.assertEqual(len(lm.loaded_coords()), 9)

        # Move player 1 chunk east to (1, 0): old west edge (-1, *) is distance 2 == unload_radius (NOT evicted yet)
        sched.update_window(1, 0)
        unloaded = []
        sched.step(
            1,
            0,
            generate_fn=lambda cx, cz: None,
            mesh_fn=lambda cx, cz: None,
            unload_fn=lambda cx, cz: unloaded.append((cx, cz)),
            budget_ms=50.0,
            max_gen=0,
            max_mesh=0,
            max_evict=10,
            now_fn=clock,
        )
        self.assertEqual(unloaded, [])

        # Move far east to (5, 0): all old chunks outside radius 2 are evicted
        sched.update_window(5, 0)
        s = sched.step(
            5,
            0,
            generate_fn=lambda cx, cz: None,
            mesh_fn=lambda cx, cz: None,
            unload_fn=lambda cx, cz: unloaded.append((cx, cz)),
            budget_ms=50.0,
            max_gen=0,
            max_mesh=0,
            max_evict=20,
            now_fn=clock,
        )
        self.assertEqual(s.evicted, 9)
        self.assertEqual(len(unloaded), 9)
        self.assertEqual(lm.get_state((0, 0)), ChunkState.UNLOADED)

    def test_06_integration_with_world_generator_and_greedy_mesher(self) -> None:
        store = ChunkStore()
        gen = WorldGenerator(seed=2026)
        lm = ChunkLifecycleManager()
        sched = ChunkMeshScheduler(lm, render_distance=1)
        meshes = {}

        sched.update_window(0, 0)
        for _ in range(15):
            stats = sched.step(
                0,
                0,
                generate_fn=lambda cx, cz: gen.generate_chunk(cx, cz, store),
                mesh_fn=lambda cx, cz: meshes.__setitem__(
                    (cx, cz), build_chunk_mesh_greedy(cx, cz, store)
                ),
                budget_ms=100.0,
                max_gen=4,
                max_mesh=4,
            )
            if stats.remaining_gen_queue == 0 and stats.remaining_mesh_queue == 0:
                break

        self.assertEqual(len(meshes), 9)
        for coord in meshes:
            self.assertEqual(lm.get_state(coord), ChunkState.MESHED)

        # Simulate breaking a surface block on the chunk seam (wx=0, wz=4)
        sy = gen.get_height(0, 4)
        store.del_block(0, sy, 4)
        dirtied = sched.notify_block_modified(0, sy, 4)
        self.assertIn((0, 0), dirtied)
        self.assertIn((-1, 0), dirtied)

        v0_before = lm.get_record((0, 0)).mesh_version
        v1_before = lm.get_record((-1, 0)).mesh_version
        s = sched.step(
            0,
            0,
            generate_fn=lambda cx, cz: gen.generate_chunk(cx, cz, store),
            mesh_fn=lambda cx, cz: meshes.__setitem__(
                (cx, cz), build_chunk_mesh_greedy(cx, cz, store)
            ),
            budget_ms=100.0,
            max_gen=2,
            max_mesh=4,
        )
        self.assertGreaterEqual(s.meshed, 2)
        self.assertEqual(lm.get_record((0, 0)).mesh_version, v0_before + 1)
        self.assertEqual(lm.get_record((-1, 0)).mesh_version, v1_before + 1)

    def test_07_headless_import_without_graphics_context(self) -> None:
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


if __name__ == "__main__":
    unittest.main()