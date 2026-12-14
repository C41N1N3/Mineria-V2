"""
Mineria Transactional Crafting Engine
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (CRAFT-002, CRAFT-003, CRAFT-004)

Executes atomic, all-or-nothing ingredient consumption and output insertion against
mineria.inventory.Inventory so failed crafts never lose partial ingredients.
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from mineria.crafting.recipes import (
    CraftingStation,
    RECIPE_REGISTRY,
    Recipe,
    get_recipe,
    list_recipes,
    station_allows,
)
from mineria.inventory import Inventory


@dataclass(frozen=True, slots=True)
class CraftResult:
    """Outcome of a single transactional craft() attempt."""

    success: bool
    recipe_id: str
    output_item_id: Optional[str] = None
    crafted_count: int = 0
    reason: str = ""


def _aggregate_ingredients(recipe: Recipe, times: int) -> Dict[str, int]:
    totals: Dict[str, int] = {}
    for ing in recipe.ingredients:
        totals[ing.item_id] = totals.get(ing.item_id, 0) + (ing.count * times)
    return totals


def _clone_inventory(inventory: Inventory) -> Inventory:
    """Creates a lightweight deep copy of an Inventory for dry-run overflow simulation."""
    clone = Inventory(hotbar_size=inventory.hotbar_size, storage_size=inventory.storage_size)
    for idx in range(inventory.total_slots):
        stack = inventory.get_slot(idx)
        if stack is not None:
            clone.set_slot(idx, stack.copy())
    clone.select_slot(inventory.selected_slot)
    return clone


class CraftingEngine:
    """Pure-Python transactional crafting evaluator and executor (CRAFT-002)."""

    __slots__ = ()

    @staticmethod
    def can_craft(
        inventory: Inventory,
        recipe_id: str,
        *,
        station: CraftingStation = CraftingStation.HAND,
        times: int = 1,
    ) -> Tuple[bool, str]:
        """
        Checks whether `recipe_id` can be crafted `times` times at `station`
        without mutating `inventory`. Returns `(True, "ok")` or `(False, reason)`.
        """
        if not isinstance(times, int) or isinstance(times, bool) or times < 1:
            return False, "invalid_count"
        if recipe_id not in RECIPE_REGISTRY:
            return False, "unknown_recipe"

        recipe = get_recipe(recipe_id)
        if not station_allows(station, recipe.station):
            return False, f"requires_{recipe.station.value}"

        required = _aggregate_ingredients(recipe, times)
        for item_id, qty in required.items():
            if not inventory.has_item(item_id, qty):
                return False, f"missing_{item_id}"

        # Dry-run on a cloned inventory so freeing an ingredient slot counts toward output space
        sim = _clone_inventory(inventory)
        for item_id, qty in required.items():
            removed = sim.remove_item(item_id, qty, require_all=True)
            if removed != qty:
                return False, f"missing_{item_id}"

        overflow = sim.add_item(recipe.output_item_id, recipe.output_count * times)
        if overflow > 0:
            return False, "inventory_full"

        return True, "ok"

    @classmethod
    def craft(
        cls,
        inventory: Inventory,
        recipe_id: str,
        *,
        station: CraftingStation = CraftingStation.HAND,
        times: int = 1,
    ) -> CraftResult:
        """
        Atomically consumes all required ingredients and inserts crafted output into `inventory`.
        On any validation or capacity failure, leaves `inventory` completely untouched.
        """
        ok, reason = cls.can_craft(inventory, recipe_id, station=station, times=times)
        if not ok:
            return CraftResult(success=False, recipe_id=recipe_id, reason=reason)

        recipe = get_recipe(recipe_id)
        required = _aggregate_ingredients(recipe, times)
        for item_id, qty in required.items():
            inventory.remove_item(item_id, qty, require_all=True)

        total_out = recipe.output_count * times
        inventory.add_item(recipe.output_item_id, total_out)
        return CraftResult(
            success=True,
            recipe_id=recipe.recipe_id,
            output_item_id=recipe.output_item_id,
            crafted_count=total_out,
            reason="ok",
        )

    @classmethod
    def list_craftable(
        cls,
        inventory: Inventory,
        *,
        station: CraftingStation = CraftingStation.HAND,
    ) -> List[Recipe]:
        """Returns all recipes currently craftable at least once with `inventory` at `station`."""
        craftable: List[Recipe] = []
        for recipe in list_recipes(station=station):
            ok, _ = cls.can_craft(inventory, recipe.recipe_id, station=station, times=1)
            if ok:
                craftable.append(recipe)
        return craftable