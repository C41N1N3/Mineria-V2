"""
Headless unit tests for mineria.physics.collision (PHYS-001).

Covers:
1. Flush wall contact with zero invisible gap (at both 60 FPS and 20 FPS, all 4 sides).
2. Diagonal wall sliding without sticking or clipping.
3. No auto-teleport onto 1-block ledges; normal jump clears and lands cleanly.
4. Ceiling collision stops upward jump cleanly.
5. Zombie ledge-drop regression: walking off a 1-block drop toward a lower player
   never snags on the ledge edge and reaches the lower floor smoothly.
6. Sneak ledge-guard prevents walking off edges while grounded.
7. Fall damage thresholds (safe <= 3 blocks, scaling > 3 blocks, 0 in water).
8. Fluid drag & swimming buoyancy when submerged.
9. Zero top-level ursina/panda3d imports.
"""

from __future__ import annotations

import ast
import math
import pathlib
import unittest

from mineria.physics.collision import (
    compute_fall_damage,
    has_ground_support,
    is_aabb_colliding,
    should_mob_jump_obstacle,
    step_voxel_body,
)
from mineria.world import ChunkStore


def _make_flat_floor(store: ChunkStore, x0: int, x1: int, z0: int, z1: int, y: int = 0) -> None:
    for x in range(x0, x1 + 1):
        for z in range(z0, z1 + 1):
            store.set_block(x, y, z, "stone")


class TestVoxelCollisionPhysics(unittest.TestCase):
    def test_01_flush_wall_contact_all_four_directions_no_gap(self) -> None:
        store = ChunkStore()
        _make_flat_floor(store, -5, 5, -5, 5, y=0)
        # Walls at x=+2, x=-2, z=+2, z=-2 (height 2)
        for y in (1, 2):
            for k in range(-2, 3):
                store.set_block(2, y, k, "stone")
                store.set_block(-2, y, k, "stone")
                store.set_block(k, y, 2, "stone")
                store.set_block(k, y, -2, "stone")

        radius = 0.28
        height = 1.75

        # Test both 60 FPS (dt=1/60) and low FPS (dt=0.05) to verify exact face snapping
        for dt in (1.0 / 60.0, 0.05):
            # Walk +X into wall at bx=2 (west face at 1.5 -> max center x = 1.5 - radius)
            x, y, z, vy, grounded = 0.0, 0.5, 0.0, 0.0, True
            hit_x = False
            for _ in range(40):
                res = step_voxel_body(
                    store, x=x, foot_y=y, z=z, vx=5.2, vy=vy, vz=0.0,
                    dt=dt, radius=radius, height=height, grounded=grounded,
                )
                x, y, z, vy, grounded, hit_x = res.x, res.foot_y, res.z, res.vy, res.grounded, res.hit_x
            expected_max_x = 1.5 - radius
            self.assertTrue(hit_x)
            self.assertAlmostEqual(x, expected_max_x, delta=1e-3)
            self.assertAlmostEqual(y, 0.5, delta=1e-4)  # Did NOT teleport up!
            self.assertFalse(is_aabb_colliding(store, x, y, z, radius, height))

            # Walk -X into wall at bx=-2 (east face at -1.5 -> min center x = -1.5 + radius)
            x, y, z, vy, grounded = 0.0, 0.5, 0.0, 0.0, True
            for _ in range(40):
                res = step_voxel_body(
                    store, x=x, foot_y=y, z=z, vx=-5.2, vy=vy, vz=0.0,
                    dt=dt, radius=radius, height=height, grounded=grounded,
                )
                x, y, z, vy, grounded = res.x, res.foot_y, res.z, res.vy, res.grounded
            self.assertAlmostEqual(x, -1.5 + radius, delta=1e-3)

            # Walk +Z into wall at bz=2 (north face at 1.5 -> max center z = 1.5 - radius)
            x, y, z, vy, grounded = 0.0, 0.5, 0.0, 0.0, True
            for _ in range(40):
                res = step_voxel_body(
                    store, x=x, foot_y=y, z=z, vx=0.0, vy=vy, vz=5.2,
                    dt=dt, radius=radius, height=height, grounded=grounded,
                )
                x, y, z, vy, grounded = res.x, res.foot_y, res.z, res.vy, res.grounded
            self.assertAlmostEqual(z, 1.5 - radius, delta=1e-3)

            # Walk -Z into wall at bz=-2 (south face at -1.5 -> min center z = -1.5 + radius)
            x, y, z, vy, grounded = 0.0, 0.5, 0.0, 0.0, True
            for _ in range(40):
                res = step_voxel_body(
                    store, x=x, foot_y=y, z=z, vx=0.0, vy=vy, vz=-5.2,
                    dt=dt, radius=radius, height=height, grounded=grounded,
                )
                x, y, z, vy, grounded = res.x, res.foot_y, res.z, res.vy, res.grounded
            self.assertAlmostEqual(z, -1.5 + radius, delta=1e-3)

    def test_02_diagonal_wall_sliding_moves_smoothly_along_free_axis(self) -> None:
        store = ChunkStore()
        _make_flat_floor(store, -3, 5, -3, 10, y=0)
        for z in range(-2, 10):
            store.set_block(2, 1, z, "stone")
            store.set_block(2, 2, z, "stone")

        radius, height = 0.28, 1.75
        x, y, z, vy, grounded = 1.15, 0.5, 0.0, 0.0, True
        for _ in range(60):
            res = step_voxel_body(
                store, x=x, foot_y=y, z=z, vx=3.6, vy=vy, vz=3.6,
                dt=1.0 / 60.0, radius=radius, height=height, grounded=grounded,
            )
            x, y, z, vy, grounded = res.x, res.foot_y, res.z, res.vy, res.grounded
            self.assertFalse(res.hit_z)
        self.assertAlmostEqual(x, 1.5 - radius, delta=1e-3)
        self.assertGreater(z, 3.0)

    def test_03_no_auto_teleport_on_1_block_step_and_clean_jump_onto_ledge(self) -> None:
        store = ChunkStore()
        _make_flat_floor(store, -2, 6, -2, 2, y=0)
        # 1-block high step at x >= 2
        for x in range(2, 6):
            for z in range(-2, 3):
                store.set_block(x, 1, z, "grass")

        radius, height = 0.28, 1.75
        x, y, z, vy, grounded = 0.5, 0.5, 0.0, 0.0, True

        # Walking into the 1-block step must NOT teleport player up to y=1.5
        for _ in range(30):
            res = step_voxel_body(
                store, x=x, foot_y=y, z=z, vx=5.2, vy=vy, vz=0.0,
                dt=1.0 / 60.0, radius=radius, height=height, grounded=grounded,
            )
            x, y, z, vy, grounded = res.x, res.foot_y, res.z, res.vy, res.grounded
        self.assertAlmostEqual(y, 0.5, delta=1e-4)
        self.assertAlmostEqual(x, 1.5 - radius, delta=1e-3)

        # Now jump (vy = 8.2) while holding +X -> must clear and land on y=1.5
        vy = 8.2
        grounded = False
        for _ in range(50):
            res = step_voxel_body(
                store, x=x, foot_y=y, z=z, vx=5.2, vy=vy, vz=0.0,
                dt=1.0 / 60.0, radius=radius, height=height, grounded=grounded,
            )
            x, y, z, vy, grounded = res.x, res.foot_y, res.z, res.vy, res.grounded
        self.assertTrue(grounded)
        self.assertAlmostEqual(y, 1.5, delta=1e-4)
        self.assertGreater(x, 2.0)

    def test_04_ceiling_collision_stops_upward_jump(self) -> None:
        store = ChunkStore()
        _make_flat_floor(store, -2, 2, -2, 2, y=0)
        # Low ceiling at y=3 (bottom face at 2.5); player stands at 0.5 with height 1.75 (head at 2.25)
        store.set_block(0, 3, 0, "stone")

        x, y, z, vy, grounded = 0.0, 0.5, 0.0, 8.2, False
        hit_ceil = False
        for _ in range(15):
            res = step_voxel_body(
                store, x=x, foot_y=y, z=z, vx=0.0, vy=vy, vz=0.0,
                dt=1.0 / 60.0, radius=0.28, height=1.75, grounded=grounded,
            )
            x, y, z, vy, grounded = res.x, res.foot_y, res.z, res.vy, res.grounded
            if res.hit_ceiling:
                hit_ceil = True
                self.assertEqual(vy, 0.0)
                self.assertLessEqual(y + 1.75, 2.5 + 1e-4)
                break
        self.assertTrue(hit_ceil)

    def test_05_zombie_follows_player_down_1_block_drop_without_edge_snag(self) -> None:
        """
        Regression test for the exact Zombie bug:
        Upper platform at y=1 for x <= 0, lower floor at y=0 for x >= 1.
        Player stands at x=3.0, y=0.5. Zombie starts at x=-1.0, y=1.5 and walks +X.
        Must smoothly drop off the ledge without getting stuck on the edge!
        """
        store = ChunkStore()
        _make_flat_floor(store, -3, 6, -3, 3, y=0)
        for x in range(-3, 1):
            for z in range(-3, 4):
                store.set_block(x, 1, z, "grass")

        radius = 0.32
        height = 1.6
        x, y, z = -1.0, 1.5, 0.0
        vy = 0.0
        grounded = True
        player_x = 3.0

        stuck_frames = 0
        for _ in range(180):  # 3 seconds at 60 FPS
            prev_x, prev_y = x, y
            dir_x = 1.0 if player_x > x else -1.0
            vx = dir_x * 2.3
            res = step_voxel_body(
                store, x=x, foot_y=y, z=z, vx=vx, vy=vy, vz=0.0,
                dt=1.0 / 60.0, radius=radius, height=height, grounded=grounded,
                gravity=18.0,
            )
            x, y, z, vy, grounded = res.x, res.foot_y, res.z, res.vy, res.grounded
            if abs(x - prev_x) < 1e-5 and abs(y - prev_y) < 1e-5 and abs(player_x - x) > 0.5:
                stuck_frames += 1

        self.assertEqual(stuck_frames, 0, "Zombie snagged on ledge edge!")
        self.assertTrue(grounded)
        self.assertAlmostEqual(y, 0.5, delta=1e-4)
        self.assertGreaterEqual(x, 2.5)

    def test_06_mob_jump_helper_triggers_only_when_headroom_is_clear(self) -> None:
        store = ChunkStore()
        _make_flat_floor(store, -2, 4, -2, 2, y=0)
        store.set_block(1, 1, 0, "stone")

        # Clear headroom above 1-block obstacle -> should jump
        self.assertTrue(
            should_mob_jump_obstacle(
                store, 0.17, 0.5, 0.0, 1.0, 0.0, 0.32, 1.6,
                grounded=True, hit_horizontal=True,
            )
        )
        # Add wall block at y=2 (2 blocks tall) -> should NOT jump pointlessly into wall
        store.set_block(1, 2, 0, "stone")
        self.assertFalse(
            should_mob_jump_obstacle(
                store, 0.17, 0.5, 0.0, 1.0, 0.0, 0.32, 1.6,
                grounded=True, hit_horizontal=True,
            )
        )

    def test_07_sneak_ledge_guard_prevents_falling_off_cliff(self) -> None:
        store = ChunkStore()
        # Single block platform at (0, 0, 0)
        store.set_block(0, 0, 0, "stone")

        x, y, z, vy, grounded = 0.0, 0.5, 0.0, 0.0, True
        for _ in range(60):
            res = step_voxel_body(
                store, x=x, foot_y=y, z=z, vx=3.0, vy=vy, vz=0.0,
                dt=1.0 / 60.0, radius=0.28, height=1.75, grounded=grounded,
                prevent_ledge_fall=True,
            )
            x, y, z, vy, grounded = res.x, res.foot_y, res.z, res.vy, res.grounded

        self.assertTrue(grounded)
        self.assertAlmostEqual(y, 0.5, delta=1e-4)
        self.assertTrue(has_ground_support(store, x, y, z, 0.28))

    def test_08_fall_damage_and_water_cushioning(self) -> None:
        store = ChunkStore()
        _make_flat_floor(store, -2, 2, -2, 2, y=0)

        # Safe drop of 2.5 blocks -> 0 damage
        self.assertEqual(compute_fall_damage(2.5), 0)
        # Drop of 7.0 blocks -> 4 damage
        self.assertEqual(compute_fall_damage(7.0), 4)
        # Landing in water -> 0 damage regardless of height
        self.assertEqual(compute_fall_damage(20.0, in_fluid=True), 0)

        # Simulate actual 8-block fall onto stone floor
        x, y, z, vy, grounded = 0.0, 8.5, 0.0, 0.0, False
        fall_start = y
        landed_dmg = 0
        for _ in range(120):
            res = step_voxel_body(
                store, x=x, foot_y=y, z=z, vx=0.0, vy=vy, vz=0.0,
                dt=1.0 / 60.0, radius=0.28, height=1.75, grounded=grounded,
                fall_start_y=fall_start,
            )
            x, y, z, vy, grounded = res.x, res.foot_y, res.z, res.vy, res.grounded
            if grounded:
                landed_dmg = res.fall_damage
                break
        self.assertTrue(grounded)
        self.assertEqual(landed_dmg, 5)  # 8.5 - 0.5 = 8.0 blocks -> 8 - 3 = 5

    def test_09_fluid_drag_and_swimming_buoyancy(self) -> None:
        store = ChunkStore()
        # Open air/water column above floor
        _make_flat_floor(store, -2, 2, -2, 2, y=0)

        # Swimming up in fluid must lift the player
        res_swim = step_voxel_body(
            store, x=0.0, foot_y=3.0, z=0.0, vx=5.0, vy=-1.0, vz=0.0,
            dt=0.05, radius=0.28, height=1.75, grounded=False,
            in_fluid=True, fluid_drag=0.45, swim_up=True,
        )
        self.assertLess(res_swim.vx, 3.0)  # Horizontal slowed by water drag
        self.assertGreater(res_swim.vy, -1.0)  # Upward swim acceleration applied

    def test_10_zero_top_level_graphics_imports(self) -> None:
        mod_path = pathlib.Path(__file__).resolve().parents[1] / "mineria" / "physics" / "collision.py"
        tree = ast.parse(mod_path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], {"ursina", "panda3d", "direct"})
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], {"ursina", "panda3d", "direct"})


if __name__ == "__main__":
    unittest.main()