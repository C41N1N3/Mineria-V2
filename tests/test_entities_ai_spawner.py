"""
Headless unit tests for Day/Night Cycle, Terraria Mob AI & Spawn Director
(EVENT-001, EVENT-002, AI-003, AI-004, AI-005, ENT-006).
"""

import math
import random
import sys
import unittest

from mineria.entities.ai import MOB_SPECS, MobState, get_mob_spec, step_mob_ai
from mineria.entities.spawner import SpawnDirector
from mineria.loot.tables import mob_loot_table_id
from mineria.world.time_cycle import DayNightCycle


def _flat_ground(ix: int, iy: int, iz: int) -> bool:
    return iy <= 0


class TestEntitiesAiAndSpawner(unittest.TestCase):
    def test_01_day_night_cycle_periods_wrap_and_serialization(self) -> None:
        cycle = DayNightCycle(time_of_day=0.25, day_count=1, cycle_speed=0.1)
        s_day = cycle.snapshot()
        self.assertEqual(s_day.period, "Day")
        self.assertFalse(s_day.is_night)
        self.assertEqual(s_day.day_count, 1)

        # Advance into Night (0.25 + 4.0 * 0.1 = 0.65)
        s_night = cycle.advance(4.0)
        self.assertEqual(s_night.period, "Night")
        self.assertTrue(s_night.is_night)
        self.assertLess(s_night.ambient_light, 0.5)

        # Wrap past midnight into Day 2 (0.65 + 6.0 * 0.1 = 1.25 -> 0.25, day 2)
        s_day2 = cycle.advance(6.0)
        self.assertEqual(s_day2.day_count, 2)
        self.assertEqual(s_day2.period, "Day")
        self.assertAlmostEqual(s_day2.time_of_day, 0.25, places=5)

        # Persistence round-trip
        restored = DayNightCycle.from_dict(cycle.to_dict())
        self.assertEqual(restored.day_count, 2)
        self.assertAlmostEqual(restored.time_of_day, 0.25, places=5)

    def test_02_slime_ai_hops_toward_target_and_uses_terraria_combat(self) -> None:
        spec = get_mob_spec("blue_slime")
        # Loot table linkage sanity check
        self.assertIsNotNone(mob_loot_table_id(spec.net_id))

        slime = MobState(1, spec, x=0.0, y=1.55, z=0.0)
        slime.hop_cooldown = 0.0
        rng = random.Random(42)

        # Step toward player at x=8.0
        for _ in range(15):
            step_mob_ai(slime, 8.0, 1.5, 0.0, 0.05, is_night=False, solid_fn=_flat_ground, rng=rng)
        self.assertGreater(slime.x, 1.0)

        # Terraria combat hit: raw 10 vs defense 2 -> ceil(10 - 2*0.5) = 9
        dmg, died = slime.apply_hit(10, dir_x=-1.0, dir_z=0.0, knockback_strength=5.0)
        self.assertEqual(dmg, 9)
        self.assertFalse(died)
        self.assertEqual(slime.hp, spec.max_hp - 9)

        # Immediate second hit blocked by i-frames
        dmg2, _ = slime.apply_hit(10)
        self.assertEqual(dmg2, 0)

    def test_03_demon_eye_swoops_at_night_and_flees_upward_at_dawn(self) -> None:
        eye = MobState(2, get_mob_spec("demon_eye"), x=12.0, y=6.0, z=0.0)
        start_dist = math.hypot(eye.x - 0.0, eye.z - 0.0)

        for _ in range(25):
            step_mob_ai(eye, 0.0, 2.0, 0.0, 0.05, is_night=True)
        night_dist = math.hypot(eye.x - 0.0, eye.z - 0.0)
        self.assertLess(night_dist, start_dist - 2.0)

        # Dawn arrives: Demon Eye climbs and retreats away from player
        y_at_dawn = eye.y
        for _ in range(30):
            step_mob_ai(eye, 0.0, 2.0, 0.0, 0.05, is_night=False)
        self.assertGreater(eye.y, y_at_dawn + 2.0)

    def test_04_zombie_pursues_jumps_ledges_and_retreats_at_dawn(self) -> None:
        zombie = MobState(3, get_mob_spec("zombie"), x=0.0, y=1.85, z=0.0)

        # 1-block tall ledge at x == 1, y == 1
        def ledge_world(ix: int, iy: int, iz: int) -> bool:
            return iy <= 0 or (ix == 1 and iy == 1)

        jumped = False
        for _ in range(20):
            step_mob_ai(zombie, 10.0, 1.85, 0.0, 0.05, is_night=True, solid_fn=ledge_world)
            if zombie.vy > 4.0:
                jumped = True
        self.assertTrue(jumped)

        # At dawn, zombie reverses away from player
        x_dawn = zombie.x
        for _ in range(20):
            step_mob_ai(zombie, 10.0, 1.85, 0.0, 0.05, is_night=False, solid_fn=_flat_ground)
        self.assertLess(zombie.x, x_dawn)

    def test_05_spawn_director_day_night_rules_annulus_and_cap(self) -> None:
        director = SpawnDirector(
            max_active_mobs=3,
            day_spawn_interval_s=0.1,
            night_spawn_interval_s=0.1,
            min_spawn_dist=14.0,
            max_spawn_dist=30.0,
            seed=1234,
        )
        active = []
        day_types = set()
        for i in range(20):
            req = director.tick(
                0.2,
                (0.0, 2.0, 0.0),
                [],
                is_night=False,
                height_fn=lambda x, z: 4,
            )
            self.assertIsNotNone(req)
            dist = math.hypot(req.x, req.z)
            self.assertGreaterEqual(dist, 14.0 - 1e-6)
            self.assertLessEqual(dist, 30.0 + 1e-6)
            day_types.add(req.mob_key)

        # Daytime only spawns slimes (never zombies or demon eyes)
        self.assertTrue(day_types.issubset({"green_slime", "blue_slime"}))

        # Nighttime spawns zombies / demon eyes and respects max_active_mobs=3
        night_types = set()
        for i in range(30):
            req = director.tick(
                0.2,
                (0.0, 2.0, 0.0),
                [],
                is_night=True,
                height_fn=lambda x, z: 4,
            )
            if req:
                night_types.add(req.mob_key)
        self.assertIn("zombie", night_types)
        self.assertIn("demon_eye", night_types)

        # Cap enforcement
        for i in range(3):
            active.append(MobState(i, MOB_SPECS["zombie"], 16.0 + i, 5.0, 0.0))
        self.assertIsNone(
            director.tick(1.0, (0.0, 2.0, 0.0), active, is_night=True, height_fn=lambda x, z: 4)
        )

    def test_06_peaceful_difficulty_suppression_and_despawn_collection(self) -> None:
        director = SpawnDirector(despawn_dist=45.0, max_spawn_dist=30.0, seed=7)
        self.assertIsNone(
            director.tick(
                5.0,
                (0.0, 2.0, 0.0),
                [],
                is_night=True,
                height_fn=lambda x, z: 4,
                difficulty="peaceful",
            )
        )

        mobs = [
            MobState(10, MOB_SPECS["green_slime"], 10.0, 2.0, 0.0),   # near, alive -> keep
            MobState(11, MOB_SPECS["zombie"], 60.0, 2.0, 0.0),        # > despawn_dist -> remove
            MobState(12, MOB_SPECS["demon_eye"], 8.0, 30.0, 0.0),     # high in daylight -> remove
        ]
        removed = director.collect_despawns((0.0, 2.0, 0.0), mobs, is_night=False)
        self.assertEqual(removed, [11, 12])

    def test_07_headless_import_without_graphics_context(self) -> None:
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


if __name__ == "__main__":
    unittest.main()