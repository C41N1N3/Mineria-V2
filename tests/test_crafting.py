"""
Pure-Python Headless Unit Tests for Mineria Recipes & Transactional Crafting
Covers REG-005, CRAFT-001, CRAFT-002, CRAFT-003, and CRAFT-004.
"""

from pathlib import Path
import subprocess
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.crafting import (
    CraftingEngine,
    CraftingStation,
    Ingredient,
    RECIPE_REGISTRY,
    Recipe,
    get_recipe,
    list_recipes,
)
from mineria.inventory import ITEM_REGISTRY, Inventory, ItemStack


class TestCrafting(unittest.TestCase):
    def test_01_recipe_registry_integrity(self):
        self.assertGreaterEqual(len(RECIPE_REGISTRY), 15)
        for recipe_id, recipe in RECIPE_REGISTRY.items():
            self.assertEqual(recipe.recipe_id, recipe_id)
            self.assertIn(recipe.output_item_id, ITEM_REGISTRY)
            self.assertGreaterEqual(recipe.output_count, 1)
            self.assertGreaterEqual(len(recipe.ingredients), 1)
            for ing in recipe.ingredients:
                self.assertIn(ing.item_id, ITEM_REGISTRY)
                self.assertGreaterEqual(ing.count, 1)

        hand_recipes = list_recipes(CraftingStation.HAND)
        table_recipes = list_recipes(CraftingStation.CRAFTING_TABLE)
        self.assertGreater(len(table_recipes), len(hand_recipes))
        self.assertTrue(all(r.station == CraftingStation.HAND for r in hand_recipes))

    def test_02_hand_crafting_and_station_gating(self):
        inv = Inventory()
        inv.add_item("wood", 2)
        inv.add_item("Gel", 2)

        # Hand-craft planks, sticks, and Terraria-style gel torches
        r_planks = CraftingEngine.craft(inv, "planks_from_wood", station=CraftingStation.HAND, times=2)
        self.assertTrue(r_planks.success)
        self.assertEqual(r_planks.crafted_count, 8)
        self.assertEqual(inv.count_item("wood"), 0)
        self.assertEqual(inv.count_item("planks"), 8)

        r_sticks = CraftingEngine.craft(inv, "sticks_from_planks", station=CraftingStation.HAND)
        self.assertTrue(r_sticks.success)
        self.assertEqual(inv.count_item("stick"), 4)
        self.assertEqual(inv.count_item("planks"), 6)

        r_torch = CraftingEngine.craft(inv, "torch_from_gel", station=CraftingStation.HAND, times=2)
        self.assertTrue(r_torch.success)
        self.assertEqual(inv.count_item("torch"), 8)
        self.assertEqual(inv.count_item("gel"), 0)

        # Crafting-table recipe must be rejected in HAND mode with zero mutation
        blocked = CraftingEngine.craft(inv, "wooden_pickaxe", station=CraftingStation.HAND)
        self.assertFalse(blocked.success)
        self.assertEqual(blocked.reason, "requires_crafting_table")
        self.assertEqual(inv.count_item("planks"), 6)
        self.assertEqual(inv.count_item("stick"), 2)

    def test_03_transactional_failure_on_missing_ingredients_or_full_inventory(self):
        # Missing second ingredient must leave first ingredient untouched
        inv = Inventory()
        inv.add_item("iron_ore", 3)
        res = CraftingEngine.craft(inv, "iron_ingot_from_ore", station=CraftingStation.CRAFTING_TABLE)
        self.assertFalse(res.success)
        self.assertEqual(res.reason, "missing_coal")
        self.assertEqual(inv.count_item("iron_ore"), 3)
        self.assertEqual(inv.count_item("iron_ingot"), 0)

        # Full 2-slot inventory where consuming partial ingredients frees NO slot -> must abort cleanly
        tight = Inventory(hotbar_size=2, storage_size=0)
        tight.set_slot(0, ItemStack("wood", 5))
        tight.set_slot(1, ItemStack("stone", 64))
        full_fail = CraftingEngine.craft(tight, "planks_from_wood", station=CraftingStation.HAND)
        self.assertFalse(full_fail.success)
        self.assertEqual(full_fail.reason, "inventory_full")
        self.assertEqual(tight.get_slot(0), ItemStack("wood", 5))
        self.assertEqual(tight.get_slot(1), ItemStack("stone", 64))

        # Full 2-slot inventory where consuming the entire wood stack frees slot 0 -> MUST succeed!
        tight.set_slot(0, ItemStack("wood", 1))
        freed_ok = CraftingEngine.craft(tight, "planks_from_wood", station=CraftingStation.HAND)
        self.assertTrue(freed_ok.success)
        self.assertEqual(tight.count_item("wood"), 0)
        self.assertEqual(tight.count_item("planks"), 4)

    def test_04_crafting_table_progression_chain_and_list_craftable(self):
        inv = Inventory()
        inv.add_item("wood", 3)
        inv.add_item("cobblestone", 5)

        # Hand craft planks -> crafting table -> sticks
        self.assertTrue(CraftingEngine.craft(inv, "planks_from_wood", times=3).success)  # 12 planks
        self.assertTrue(CraftingEngine.craft(inv, "crafting_table_from_planks").success)  # 8 planks left
        self.assertTrue(CraftingEngine.craft(inv, "sticks_from_planks").success)          # 6 planks, 4 sticks

        # At crafting table, both wooden and stone tools/weapons become craftable
        table_ids = {r.recipe_id for r in CraftingEngine.list_craftable(inv, station=CraftingStation.CRAFTING_TABLE)}
        self.assertIn("wooden_pickaxe", table_ids)
        self.assertIn("stone_pickaxe", table_ids)
        self.assertIn("stone_sword", table_ids)
        self.assertIn("sticks_from_planks", table_ids)  # Hand recipes stay accessible at table

        r_pick = CraftingEngine.craft(inv, "stone_pickaxe", station=CraftingStation.CRAFTING_TABLE)
        r_sword = CraftingEngine.craft(inv, "stone_sword", station=CraftingStation.CRAFTING_TABLE)
        self.assertTrue(r_pick.success)
        self.assertTrue(r_sword.success)
        self.assertEqual(inv.count_item("stone_pickaxe"), 1)
        self.assertEqual(inv.count_item("stone_sword"), 1)
        self.assertEqual(inv.count_item("cobblestone"), 0)
        self.assertEqual(inv.count_item("stick"), 1)

    def test_05_headless_import_without_graphics_context(self):
        code = (
            "import sys; "
            "import mineria.crafting; "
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