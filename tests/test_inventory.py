"""
Pure-Python Headless Unit Tests for Mineria Inventory & Item Stacks
Covers ITEM-001, ITEM-002, INV-001, INV-002, INV-003, INV-007, and SAVE-002 serialization.
"""

import json
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.blocks.registry import BLOCK_PROPERTIES
from mineria.inventory import (
    DEFAULT_HOTBAR_SIZE,
    DEFAULT_STORAGE_SIZE,
    ITEM_REGISTRY,
    Inventory,
    ItemCategory,
    ItemDef,
    ItemStack,
    block_drop_item_id,
    create_starter_inventory,
    get_item_def,
    normalize_item_id,
    register_item,
)


class TestInventoryAndItemStacks(unittest.TestCase):
    def test_01_item_registry_covers_blocks_and_mob_drops(self):
        for block_name in BLOCK_PROPERTIES:
            item_def = get_item_def(block_name)
            self.assertEqual(item_def.category, ItemCategory.BLOCK)
            self.assertEqual(item_def.placeable_block, block_name)
            self.assertEqual(item_def.max_stack, 64)

        self.assertEqual(normalize_item_id("Gel"), "gel")
        self.assertEqual(normalize_item_id("Lens"), "lens")
        self.assertEqual(normalize_item_id("Copper Coin"), "copper_coin")
        self.assertEqual(get_item_def("Gel").max_stack, 999)
        self.assertEqual(get_item_def("wooden_sword").max_stack, 1)

        self.assertEqual(block_drop_item_id("grass"), "dirt")
        self.assertEqual(block_drop_item_id("stone"), "cobblestone")
        self.assertEqual(block_drop_item_id("coal_ore"), "coal")
        self.assertEqual(block_drop_item_id("diamond_ore"), "diamond")
        self.assertIsNone(block_drop_item_id("bedrock"))

    def test_02_item_stack_validation_merge_and_split(self):
        with self.assertRaises(ValueError):
            ItemStack("dirt", 0)
        with self.assertRaises(ValueError):
            ItemStack("dirt", 65)
        with self.assertRaises(ValueError):
            ItemStack("wooden_sword", 2)
        with self.assertRaises(KeyError):
            ItemStack("nonexistent_item", 1)

        a = ItemStack("stone", 40)
        b = ItemStack("stone", 30)
        transferred = a.merge_from(b)
        self.assertEqual(transferred, 24)
        self.assertEqual(a.count, 64)
        self.assertEqual(b.count, 6)
        self.assertTrue(a.is_full)

        # Incompatible metadata prevents merging
        tagged = ItemStack("stone", 5, metadata={"enchant": "silk"})
        self.assertFalse(a.can_stack_with(tagged))
        self.assertEqual(b.merge_from(tagged), 0)

        # Default half-ceil split on odd stack
        odd = ItemStack("wood", 5)
        half = odd.split()
        self.assertIsNotNone(half)
        self.assertEqual(half.count, 3)
        self.assertEqual(odd.count, 2)

        # Cannot split a single-item stack
        single = ItemStack("wood", 1)
        self.assertIsNone(single.split())

    def test_03_inventory_add_remove_and_overflow(self):
        inv = Inventory(hotbar_size=2, storage_size=1)  # 3 slots total
        self.assertEqual(inv.total_slots, 3)

        # Partial stack fills first, then spills to remaining slots, then reports overflow (INV-007)
        inv.set_slot(0, ItemStack("dirt", 60))
        overflow = inv.add_item("dirt", 140)  # fits 4 + 64 + 64 = 132, overflow = 8
        self.assertEqual(overflow, 8)
        self.assertEqual(inv.count_item("dirt"), 192)
        self.assertEqual(inv.get_slot(0).count, 64)
        self.assertEqual(inv.get_slot(1).count, 64)
        self.assertEqual(inv.get_slot(2).count, 64)

        # Transactional require_all=True leaves inventory untouched if insufficient
        self.assertEqual(inv.remove_item("dirt", 200, require_all=True), 0)
        self.assertEqual(inv.count_item("dirt"), 192)

        # Drains storage slot (index 2) before hotbar slots (0..1)
        removed = inv.remove_item("dirt", 70, require_all=True)
        self.assertEqual(removed, 70)
        self.assertIsNone(inv.get_slot(2))
        self.assertEqual(inv.get_slot(1).count, 58)
        self.assertEqual(inv.get_slot(0).count, 64)

    def test_04_hotbar_selection_wrap_and_consume(self):
        inv = create_starter_inventory()
        self.assertEqual(inv.hotbar_size, DEFAULT_HOTBAR_SIZE)
        self.assertEqual(inv.storage_size, DEFAULT_STORAGE_SIZE)
        self.assertEqual(inv.selected_slot, 0)
        self.assertEqual(inv.selected_block, "grass")

        inv.scroll_slot(-1)
        self.assertEqual(inv.selected_slot, 8)
        self.assertEqual(inv.selected_block, "brick")

        inv.scroll_slot(1)
        self.assertEqual(inv.selected_slot, 0)

        with self.assertRaises(IndexError):
            inv.select_slot(9)

        # Placeable vs non-placeable selection
        inv.set_slot(0, ItemStack("gel", 2))
        self.assertIsNone(inv.selected_block)
        self.assertEqual(inv.consume_selected(1), "gel")
        self.assertEqual(inv.selected_stack.count, 1)
        self.assertEqual(inv.consume_selected(1), "gel")
        self.assertIsNone(inv.selected_stack)
        self.assertIsNone(inv.consume_selected(1))

    def test_05_stack_split_merge_and_swap(self):
        inv = Inventory()
        inv.set_slot(0, ItemStack("planks", 50))
        inv.set_slot(1, ItemStack("planks", 30))
        inv.set_slot(2, ItemStack("sand", 10))

        # Merge compatible slots: slot 1 -> slot 0 (14 transferred, 16 left in slot 1)
        moved = inv.move_or_merge(1, 0)
        self.assertEqual(moved, 14)
        self.assertEqual(inv.get_slot(0).count, 64)
        self.assertEqual(inv.get_slot(1).count, 16)

        # Incompatible move_or_merge swaps both slots
        self.assertEqual(inv.move_or_merge(1, 2), 0)
        self.assertEqual(inv.get_slot(1).item_id, "sand")
        self.assertEqual(inv.get_slot(2).item_id, "planks")

        # Half-split into empty slot
        split_count = inv.split_slot(2, 5)
        self.assertEqual(split_count, 8)
        self.assertEqual(inv.get_slot(2).count, 8)
        self.assertEqual(inv.get_slot(5).count, 8)

        # Explicit split into compatible partial stack respects max_stack
        inv.set_slot(6, ItemStack("planks", 60))
        moved_partial = inv.split_slot(5, 6, amount=6)
        self.assertEqual(moved_partial, 4)
        self.assertEqual(inv.get_slot(6).count, 64)
        self.assertEqual(inv.get_slot(5).count, 4)

    def test_06_dirty_flag_and_json_serialization_roundtrip(self):
        inv = Inventory()
        inv.clear_dirty()
        self.assertFalse(inv.dirty)

        inv.add_item("Gel", 25)
        self.assertTrue(inv.dirty)
        inv.clear_dirty()

        inv.set_slot(10, ItemStack("wooden_sword", 1, metadata={"custom_name": "Oak Blade"}))
        inv.select_slot(4)

        raw_json = json.dumps(inv.to_dict())
        restored = Inventory.from_dict(json.loads(raw_json))

        self.assertEqual(restored.hotbar_size, inv.hotbar_size)
        self.assertEqual(restored.storage_size, inv.storage_size)
        self.assertEqual(restored.selected_slot, 4)
        self.assertEqual(restored.get_slot(0), ItemStack("gel", 25))
        self.assertEqual(
            restored.get_slot(10),
            ItemStack("wooden_sword", 1, metadata={"custom_name": "Oak Blade"}),
        )
        self.assertIsNone(restored.get_slot(1))

    def test_07_headless_import_without_graphics_context(self):
        code = (
            "import sys; "
            "import mineria.inventory; "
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