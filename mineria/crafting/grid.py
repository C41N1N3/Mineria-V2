"""
Mineria Hybrid Crafting Grid (Minecraft 2x2 / 3x3 Shaped) & Recipe Book (Terraria-Style)

Pure-Python headless coordinator with zero Ursina/Panda3D imports:
- Canonical shaped patterns for 2x2 hand and 3x3 crafting-table recipes (with trimming & mirroring)
- Shapeless fallback matching for smelting-style ingot recipes
- CraftingGridSession: click/right-click stack manipulation, autofill, output preview, atomic take, safe refund
- build_recipe_book(): categorized, paginated recipe list with explicit ingredient cost strings
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from mineria.crafting.engine import CraftResult, CraftingEngine, _clone_inventory
from mineria.crafting.recipes import (
    CraftingStation,
    RECIPE_REGISTRY,
    Recipe,
    get_recipe,
    station_allows,
)
from mineria.inventory import Inventory, ItemStack, get_item_def

Pattern2D = Tuple[Tuple[Optional[str], ...], ...]

# Canonical shaped patterns keyed by recipe_id (recipes omitted here match shapelessly).
SHAPED_PATTERNS: Dict[str, Pattern2D] = {
    # 2x2 Hand recipes
    "planks_from_wood": (("wood",),),
    "sticks_from_planks": (("planks",), ("planks",)),
    "crafting_table_from_planks": (
        ("planks", "planks"),
        ("planks", "planks"),
    ),
    "torch_from_gel": (("gel",), ("stick",)),
    "torch_from_coal": (("coal",), ("stick",)),
    "brick_from_cobblestone": (
        ("cobblestone", "cobblestone"),
        ("cobblestone", "cobblestone"),
    ),
    # 3x3 Crafting Table recipes: pickaxes
    "wooden_pickaxe": (
        ("planks", "planks", "planks"),
        (None, "stick", None),
        (None, "stick", None),
    ),
    "stone_pickaxe": (
        ("cobblestone", "cobblestone", "cobblestone"),
        (None, "stick", None),
        (None, "stick", None),
    ),
    "iron_pickaxe": (
        ("iron_ingot", "iron_ingot", "iron_ingot"),
        (None, "stick", None),
        (None, "stick", None),
    ),
    "diamond_pickaxe": (
        ("diamond", "diamond", "diamond"),
        (None, "stick", None),
        (None, "stick", None),
    ),
    # Axes (horizontal mirror also matched)
    "wooden_axe": (
        ("planks", "planks"),
        ("planks", "stick"),
        (None, "stick"),
    ),
    "stone_axe": (
        ("cobblestone", "cobblestone"),
        ("cobblestone", "stick"),
        (None, "stick"),
    ),
    # Shovels
    "wooden_shovel": (("planks",), ("stick",), ("stick",)),
    "stone_shovel": (("cobblestone",), ("stick",), ("stick",)),
    # Swords
    "wooden_sword": (("planks",), ("planks",), ("stick",)),
    "stone_sword": (("cobblestone",), ("cobblestone",), ("stick",)),
    "iron_sword": (("iron_ingot",), ("iron_ingot",), ("stick",)),
    "diamond_sword": (("diamond",), ("diamond",), ("stick",)),
}

_SHORT_ITEM_NAMES: Dict[str, str] = {
    "cobblestone": "Cobble",
    "crafting_table": "Table",
    "iron_ingot": "Iron Bar",
    "gold_ingot": "Gold Bar",
    "iron_ore": "Iron Ore",
    "gold_ore": "Gold Ore",
}

_CATEGORY_MAP: Dict[str, Tuple[str, ...]] = {
    "all": (),
    "materials": ("materials",),
    "tools": ("tools",),
    "weapons": ("weapons",),
    "blocks": ("building", "lighting", "stations"),
}


def _short_name(item_id: str) -> str:
    if item_id in _SHORT_ITEM_NAMES:
        return _SHORT_ITEM_NAMES[item_id]
    try:
        return get_item_def(item_id).display_name
    except KeyError:
        return item_id.replace("_", " ").title()


def _trim_pattern(grid_2d: Pattern2D) -> Pattern2D:
    """Trims empty outer rows and columns from a 2D crafting grid."""
    rows = len(grid_2d)
    cols = len(grid_2d[0]) if rows > 0 else 0
    min_r, max_r = rows, -1
    min_c, max_c = cols, -1
    for r in range(rows):
        for c in range(cols):
            if grid_2d[r][c] is not None:
                if r < min_r:
                    min_r = r
                if r > max_r:
                    max_r = r
                if c < min_c:
                    min_c = c
                if c > max_c:
                    max_c = c
    if max_r < min_r:
        return ()
    return tuple(
        tuple(grid_2d[r][c] for c in range(min_c, max_c + 1))
        for r in range(min_r, max_r + 1)
    )


def _mirror_pattern(pattern: Pattern2D) -> Pattern2D:
    return tuple(tuple(reversed(row)) for row in pattern)


def _pattern_matches(trimmed: Pattern2D, target: Pattern2D) -> bool:
    if trimmed == target:
        return True
    return _mirror_pattern(trimmed) == target


def _format_ingredients_text(recipe: Recipe, *, requires_table: bool = False) -> str:
    parts = [f"{ing.count} {_short_name(ing.item_id)}" for ing in recipe.ingredients]
    text = " + ".join(parts)
    if requires_table:
        text += " [3x3]"
    return text


class CraftingGridSession:
    """Stateful pure-Python 2x2 / 3x3 crafting grid session paired with an Inventory."""

    def __init__(self, grid_size: int = 2) -> None:
        if grid_size not in (2, 3):
            raise ValueError(f"grid_size must be 2 or 3, got {grid_size!r}")
        self.grid_size: int = grid_size
        self.slots: List[Optional[ItemStack]] = [None] * (grid_size * grid_size)

    def set_grid_size(self, new_size: int, inventory: Inventory) -> None:
        if new_size not in (2, 3):
            raise ValueError(f"grid_size must be 2 or 3, got {new_size!r}")
        if new_size == self.grid_size:
            return
        self.clear_and_refund(inventory)
        self.grid_size = new_size
        self.slots = [None] * (new_size * new_size)

    def click_slot(
        self,
        index: int,
        cursor_stack: Optional[ItemStack],
        *,
        right_click: bool = False,
    ) -> Optional[ItemStack]:
        """
        Interacts with a single grid slot using the player's cursor stack.
        Returns the updated cursor stack (or None if empty).
        """
        if not (0 <= index < len(self.slots)):
            raise IndexError(f"Grid slot {index} out of range for {self.grid_size}x{self.grid_size}")

        slot = self.slots[index]

        if right_click:
            if cursor_stack is None:
                if slot is None:
                    return None
                take = (slot.count + 1) // 2
                rem = slot.count - take
                self.slots[index] = ItemStack(slot.item_id, rem) if rem > 0 else None
                return ItemStack(slot.item_id, take)
            max_stack = get_item_def(cursor_stack.item_id).max_stack
            if slot is None:
                self.slots[index] = ItemStack(cursor_stack.item_id, 1)
                rem = cursor_stack.count - 1
                return ItemStack(cursor_stack.item_id, rem) if rem > 0 else None
            if slot.item_id == cursor_stack.item_id and slot.count < max_stack:
                self.slots[index] = ItemStack(slot.item_id, slot.count + 1)
                rem = cursor_stack.count - 1
                return ItemStack(cursor_stack.item_id, rem) if rem > 0 else None
            return cursor_stack

        # Left-click
        if cursor_stack is None:
            self.slots[index] = None
            return slot
        if slot is None:
            self.slots[index] = cursor_stack.copy()
            return None
        if slot.item_id == cursor_stack.item_id:
            max_stack = get_item_def(slot.item_id).max_stack
            space = max_stack - slot.count
            if space > 0:
                move = min(space, cursor_stack.count)
                self.slots[index] = ItemStack(slot.item_id, slot.count + move)
                rem = cursor_stack.count - move
                return ItemStack(cursor_stack.item_id, rem) if rem > 0 else None
            return cursor_stack
        # Swap
        self.slots[index] = cursor_stack.copy()
        return slot

    def _grid_2d(self) -> Pattern2D:
        n = self.grid_size
        return tuple(
            tuple(
                self.slots[r * n + c].item_id if self.slots[r * n + c] is not None else None
                for c in range(n)
            )
            for r in range(n)
        )

    def match(self, station: CraftingStation) -> Optional[Recipe]:
        """Returns the Recipe matching the current grid layout at `station`, or None."""
        trimmed = _trim_pattern(self._grid_2d())
        if not trimmed:
            return None

        # 1. Check shaped patterns first (trimmed + horizontal mirror)
        for recipe_id, pattern in SHAPED_PATTERNS.items():
            recipe = RECIPE_REGISTRY.get(recipe_id)
            if recipe is None or not station_allows(station, recipe.station):
                continue
            if _pattern_matches(trimmed, pattern):
                return recipe

        # 2. Check shapeless recipes (exact multiset match)
        present = Counter(
            cell for row in trimmed for cell in row if cell is not None
        )
        for recipe_id, recipe in RECIPE_REGISTRY.items():
            if recipe_id in SHAPED_PATTERNS:
                continue
            if not station_allows(station, recipe.station):
                continue
            needed = Counter()
            for ing in recipe.ingredients:
                needed[ing.item_id] += ing.count
            if present == needed:
                return recipe

        return None

    def autofill_recipe(
        self,
        recipe_id: str,
        inventory: Inventory,
        station: CraftingStation,
    ) -> bool:
        """
        Refunds the current grid, verifies `recipe_id` is craftable at `station`,
        and moves one craft's worth of ingredients from `inventory` into the grid.
        """
        self.clear_and_refund(inventory)
        ok, _ = CraftingEngine.can_craft(inventory, recipe_id, station=station, times=1)
        if not ok:
            return False

        recipe = get_recipe(recipe_id)
        placements: List[Tuple[int, str]] = []
        if recipe_id in SHAPED_PATTERNS:
            pattern = SHAPED_PATTERNS[recipe_id]
            p_rows = len(pattern)
            p_cols = max(len(row) for row in pattern)
            if p_rows > self.grid_size or p_cols > self.grid_size:
                return False
            for r, row in enumerate(pattern):
                for c, item_id in enumerate(row):
                    if item_id is not None:
                        placements.append((r * self.grid_size + c, item_id))
        else:
            cell_idx = 0
            for ing in recipe.ingredients:
                for _ in range(ing.count):
                    if cell_idx >= len(self.slots):
                        return False
                    placements.append((cell_idx, ing.item_id))
                    cell_idx += 1

        # Verify total counts and consume atomically
        totals = Counter(item_id for _, item_id in placements)
        for item_id, qty in totals.items():
            if not inventory.has_item(item_id, qty):
                return False

        for item_id, qty in totals.items():
            inventory.remove_item(item_id, qty, require_all=True)
        for slot_idx, item_id in placements:
            self.slots[slot_idx] = ItemStack(item_id, 1)
        return True

    def take_output(self, inventory: Inventory, station: CraftingStation) -> CraftResult:
        """
        Consumes 1 item from each occupied grid slot and inserts the matched recipe's
        output into `inventory`. Leaves both grid and inventory untouched on failure.
        """
        recipe = self.match(station)
        if recipe is None:
            return CraftResult(success=False, recipe_id="", reason="no_matching_recipe")

        # Dry-run capacity check on cloned inventory
        sim = _clone_inventory(inventory)
        overflow = sim.add_item(recipe.output_item_id, recipe.output_count)
        if overflow > 0:
            return CraftResult(success=False, recipe_id=recipe.recipe_id, reason="inventory_full")

        for i, st in enumerate(self.slots):
            if st is not None:
                if st.count <= 1:
                    self.slots[i] = None
                else:
                    self.slots[i] = ItemStack(st.item_id, st.count - 1)

        inventory.add_item(recipe.output_item_id, recipe.output_count)
        return CraftResult(
            success=True,
            recipe_id=recipe.recipe_id,
            output_item_id=recipe.output_item_id,
            crafted_count=recipe.output_count,
            reason="ok",
        )

    def clear_and_refund(self, inventory: Inventory) -> None:
        """Returns every item remaining in the crafting grid back into `inventory`."""
        for i, st in enumerate(self.slots):
            if st is not None:
                inventory.add_item(st.item_id, st.count)
                self.slots[i] = None


@dataclass(frozen=True, slots=True)
class RecipeBookEntry:
    """Display descriptor for a single row in the Terraria-style Recipe Book."""

    recipe_id: str
    output_name: str
    output_count: int
    ingredients_text: str
    category: str
    requires_table: bool
    can_craft: bool
    reason: str


def build_recipe_book(
    inventory: Inventory,
    station: CraftingStation,
    *,
    category: str = "all",
    page: int = 0,
    page_size: int = 6,
) -> Tuple[Tuple[RecipeBookEntry, ...], int, int]:
    """
    Returns `(page_entries, safe_page, total_pages)` for the categorized Recipe Book.
    Craftable recipes are sorted first, then hand recipes before table recipes.
    """
    cat_key = category.lower().strip()
    allowed_cats = _CATEGORY_MAP.get(cat_key, ())

    entries: List[RecipeBookEntry] = []
    for recipe in RECIPE_REGISTRY.values():
        if allowed_cats and recipe.category not in allowed_cats:
            continue
        ok, reason = CraftingEngine.can_craft(inventory, recipe.recipe_id, station=station, times=1)
        out_name = _short_name(recipe.output_item_id)
        req_table = recipe.station == CraftingStation.CRAFTING_TABLE
        entries.append(
            RecipeBookEntry(
                recipe_id=recipe.recipe_id,
                output_name=out_name,
                output_count=recipe.output_count,
                ingredients_text=_format_ingredients_text(recipe, requires_table=req_table),
                category=recipe.category,
                requires_table=req_table,
                can_craft=ok,
                reason=reason,
            )
        )

    entries.sort(key=lambda e: (not e.can_craft, e.requires_table, e.recipe_id))
    safe_size = max(1, int(page_size))
    total_pages = max(1, (len(entries) + safe_size - 1) // safe_size)
    safe_page = max(0, min(int(page), total_pages - 1))
    start = safe_page * safe_size
    return tuple(entries[start : start + safe_size]), safe_page, total_pages
