"""
Pure-Python Headless Unit Tests for Mineria Data-Driven Loot Tables
Covers REG-007, LOOT-001, LOOT-002, LOOT-003, LOOT-004, and LOOT-006.
"""

from pathlib import Path
import random
import subprocess
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.inventory import ITEM_REGISTRY
from mineria.loot import (
    LOOT_TABLE_REGISTRY,
    LootCondition,
    LootContext,
    LootEntry,
    LootPool,
    LootTable,
    get_loot_table,
    mob_loot_table_id,
    roll_loot_table,
)


class TestLootTables(unittest.TestCase):
    def test_01_builtin_tables_and_mob_lookup_integrity(self):
        self.assertEqual(mob_loot_table_id(-3), "mob:green_slime")
        self.assertEqual(mob_loot_table_id("Green Slime"), "mob:green_slime")
        self.assertEqual(mob_loot_table_id(1), "mob:blue_slime")
        self.assertEqual(mob_loot_table_id(2), "mob:demon_eye")
        self.assertEqual(mob_loot_table_id(3), "mob:zombie")

        for table_id, table in LOOT_TABLE_REGISTRY.items():
            self.assertEqual(table.table_id, table_id)
            for pool in table.pools:
                for entry in pool.entries:
                    self.assertIn(entry.item_id, ITEM_REGISTRY)

        # Validation errors on bad entries
        with self.assertRaises(ValueError):
            LootEntry("gel", min_count=3, max_count=2)
        with self.assertRaises(ValueError):
            LootEntry("gel", chance=0.0)
        with self.assertRaises(ValueError):
            LootEntry("gel", chance=1.5)
        with self.assertRaises(KeyError):
            LootEntry("not_a_real_item")

    def test_02_quantity_ranges_and_chance_distribution(self):
        rng = random.Random(12345)
        gel_counts = set()
        lens_hits = 0
        trials = 600

        for _ in range(trials):
            slime_drops = {d.item_id: d.count for d in roll_loot_table("mob:blue_slime", rng=rng)}
            self.assertIn("gel", slime_drops)
            self.assertGreaterEqual(slime_drops["gel"], 1)
            self.assertLessEqual(slime_drops["gel"], 3)
            gel_counts.add(slime_drops["gel"])

            eye_drops = {d.item_id: d.count for d in roll_loot_table("mob:demon_eye", rng=rng)}
            self.assertIn("copper_coin", eye_drops)
            self.assertTrue(5 <= eye_drops["copper_coin"] <= 10)
            if "lens" in eye_drops:
                self.assertEqual(eye_drops["lens"], 1)
                lens_hits += 1

        # All inclusive bounds hit & 33.3% chance falls comfortably inside expected window
        self.assertEqual(gel_counts, {1, 2, 3})
        self.assertGreater(lens_hits, 140)
        self.assertLess(lens_hits, 260)

    def test_03_conditional_and_progression_gated_drops(self):
        # Zombie iron_ore drop requires is_night=True
        day_ctx = LootContext(is_night=False)
        night_ctx = LootContext(is_night=True)
        day_iron = 0
        night_iron = 0
        rng = random.Random(99)
        for _ in range(300):
            if any(d.item_id == "iron_ore" for d in roll_loot_table("mob:zombie", rng=rng, context=day_ctx)):
                day_iron += 1
            if any(d.item_id == "iron_ore" for d in roll_loot_table("mob:zombie", rng=rng, context=night_ctx)):
                night_iron += 1
        self.assertEqual(day_iron, 0)
        self.assertGreater(night_iron, 10)

        # Custom progression + depth gated weighted pool
        boss_table = LootTable(
            table_id="test:underground_chest",
            pools=(
                LootPool(
                    mode="weighted",
                    rolls=2,
                    entries=(
                        LootEntry("coal", min_count=2, max_count=2, weight=1),
                        LootEntry(
                            "diamond",
                            min_count=1,
                            max_count=1,
                            weight=100,
                            condition=LootCondition(
                                required_flags=("boss_eye_defeated",),
                                max_depth_y=-4,
                            ),
                        ),
                    ),
                ),
            ),
        )
        # Without flag or depth, only coal is eligible (2 rolls -> 4 coal)
        surface = boss_table.roll(rng=random.Random(1), context=LootContext(y_level=5))
        self.assertEqual([(d.item_id, d.count) for d in surface], [("coal", 4)])

        # With flag + underground depth, diamond heavily dominates
        deep = boss_table.roll(
            rng=random.Random(1),
            context=LootContext(y_level=-6, progression_flags=frozenset({"boss_eye_defeated"})),
        )
        self.assertTrue(any(d.item_id == "diamond" for d in deep))

    def test_04_deterministic_seeded_rolls(self):
        a = get_loot_table("mob:zombie").roll(rng=random.Random(777), context=LootContext(is_night=True))
        b = get_loot_table("mob:zombie").roll(rng=random.Random(777), context=LootContext(is_night=True))
        self.assertEqual(a, b)

    def test_05_headless_import_without_graphics_context(self):
        code = (
            "import sys; "
            "import mineria.loot; "
            "assert 'ursina' not in sys.modules; "
            "assert 'panda3d' not in sys.modules"
        )
        res = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()