"""
Pure-Python Headless Unit Tests for Hybrid Crafting Grid & Recipe Book.
"""

from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.crafting import (
    CraftingGridSession,
    CraftingStation,
    SHAPED_PATTERNS,
    build_recipe_book,
)
from mineria.inventory import Inventory, ItemStack


class TestCraftingGrid(unittest.TestCase):
    def test_01_hand_2x2_pattern_matching(self):
        grid = CraftingGridSession(grid_size=2)

        # Planks in bottom-right corner still matches (trimmed)
        grid.slots[3] = ItemStack("wood", 1)
        m = grid.match(CraftingStation.HAND)
        self.assertIsNotNone(m)
        self.assertEqual(m.recipe_id, "planks_from_wood")

        # Sticks vertical in left column
        grid.slots = [ItemStack("planks", 1), None, ItemStack("planks", 1), None]
        self.assertEqual(grid.match(CraftingStation.HAND).recipe_id, "sticks_from_planks")

        # Crafting table 2x2
        grid.slots = [ItemStack("planks", 1)] * 4
        self.assertEqual(grid.match(CraftingStation.HAND).recipe_id, "crafting_table_from_planks")

        # Torch (gel above stick)
        grid.slots = [ItemStack("gel", 1), None, ItemStack("stick", 1), None]
        self.assertEqual(grid.match(CraftingStation.HAND).recipe_id, "torch_from_gel")

    def test_02_table_3x3_patterns_mirrored_and_shapeless(self):
        grid = CraftingGridSession(grid_size=3)

        # Stone pickaxe
        grid.slots = [
            ItemStack("cobblestone", 1), ItemStack("cobblestone", 1), ItemStack("cobblestone", 1),
            None, ItemStack("stick", 1), None,
            None, ItemStack("stick", 1), None,
        ]
        self.assertIsNone(grid.match(CraftingStation.HAND))
        self.assertEqual(grid.match(CraftingStation.CRAFTING_TABLE).recipe_id, "stone_pickaxe")

        # Mirrored wooden axe
        grid.slots = [
            ItemStack("planks", 1), ItemStack("planks", 1), None,
            ItemStack("stick", 1), ItemStack("planks", 1), None,
            ItemStack("stick", 1), None, None,
        ]
        self.assertEqual(grid.match(CraftingStation.CRAFTING_TABLE).recipe_id, "wooden_axe")

        # Sword in right column
        grid.slots = [
            None, None, ItemStack("diamond", 1),
            None, None, ItemStack("diamond", 1),
            None, None, ItemStack("stick", 1),
        ]
        self.assertEqual(grid.match(CraftingStation.CRAFTING_TABLE).recipe_id, "diamond_sword")

        # Shapeless iron ingot anywhere in 3x3
        grid.slots = [None] * 9
        grid.slots[0] = ItemStack("iron_ore", 1)
        grid.slots[8] = ItemStack("coal", 1)
        self.assertEqual(grid.match(CraftingStation.CRAFTING_TABLE).recipe_id, "iron_ingot_from_ore")

    def test_03_autofill_take_output_and_refund(self):
        inv = Inventory()
        inv.add_item("cobblestone", 3)
        inv.add_item("stick", 2)
        grid = CraftingGridSession(grid_size=3)

        ok = grid.autofill_recipe("stone_pickaxe", inv, CraftingStation.CRAFTING_TABLE)
        self.assertTrue(ok)
        self.assertEqual(inv.count_item("cobblestone"), 0)
        self.assertEqual(inv.count_item("stick"), 0)
        self.assertEqual(grid.match(CraftingStation.CRAFTING_TABLE).recipe_id, "stone_pickaxe")

        res = grid.take_output(inv, CraftingStation.CRAFTING_TABLE)
        self.assertTrue(res.success)
        self.assertEqual(res.output_item_id, "stone_pickaxe")
        self.assertEqual(inv.count_item("stone_pickaxe"), 1)
        self.assertTrue(all(s is None for s in grid.slots))

        # Refund returns unused items cleanly on clear or resize
        inv.add_item("wood", 2)
        self.assertTrue(grid.autofill_recipe("planks_from_wood", inv, CraftingStation.HAND))
        self.assertEqual(inv.count_item("wood"), 1)
        grid.set_grid_size(2, inv)
        self.assertEqual(inv.count_item("wood"), 2)
        self.assertEqual(len(grid.slots), 4)

    def test_04_click_slot_left_and_right_operations(self):
        grid = CraftingGridSession(grid_size=2)
        cursor = ItemStack("planks", 5)

        # Right-click places 1 item
        cursor = grid.click_slot(0, cursor, right_click=True)
        self.assertEqual(grid.slots[0], ItemStack("planks", 1))
        self.assertEqual(cursor, ItemStack("planks", 4))

        # Right-click same slot adds 1 more
        cursor = grid.click_slot(0, cursor, right_click=True)
        self.assertEqual(grid.slots[0], ItemStack("planks", 2))
        self.assertEqual(cursor, ItemStack("planks", 3))

        # Left-click merges rest
        cursor = grid.click_slot(0, cursor, right_click=False)
        self.assertIsNone(cursor)
        self.assertEqual(grid.slots[0], ItemStack("planks", 5))

        # Left-click with empty cursor picks up stack
        cursor = grid.click_slot(0, None, right_click=False)
        self.assertIsNone(grid.slots[0])
        self.assertEqual(cursor, ItemStack("planks", 5))

    def test_05_recipe_book_categories_sorting_and_pagination(self):
        inv = Inventory()
        inv.add_item("wood", 2)

        entries, page, total_pages = build_recipe_book(
            inv, CraftingStation.HAND, category="all", page=0, page_size=6
        )
        self.assertEqual(page, 0)
        self.assertGreaterEqual(total_pages, 3)
        self.assertEqual(len(entries), 6)
        # Craftable planks_from_wood sorts first with clear ingredient cost text
        self.assertEqual(entries[0].recipe_id, "planks_from_wood")
        self.assertTrue(entries[0].can_craft)
        self.assertIn("Wood", entries[0].ingredients_text)

        tool_entries, _, _ = build_recipe_book(
            inv, CraftingStation.HAND, category="tools", page=0, page_size=10
        )
        self.assertGreater(len(tool_entries), 0)
        self.assertTrue(all(e.category == "tools" for e in tool_entries))
        self.assertTrue(all(e.requires_table and "[3x3]" in e.ingredients_text for e in tool_entries))

    def test_06_all_shaped_patterns_reference_valid_recipes(self):
        from mineria.crafting import RECIPE_REGISTRY

        for rid in SHAPED_PATTERNS:
            self.assertIn(rid, RECIPE_REGISTRY)

    def test_07_headless_import_without_graphics_context(self):
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


if __name__ == "__main__":
    unittest.main()
