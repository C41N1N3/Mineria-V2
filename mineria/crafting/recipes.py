"""
Mineria Crafting Recipe Registry & Progression Definitions
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (REG-005, CRAFT-001, CRAFT-003, CRAFT-004)

Pure-Python headless recipe definitions for hand crafting and crafting-table
progression tiers, auto-registering progression items into ITEM_REGISTRY.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Tuple

from mineria.inventory.items import (
    ITEM_REGISTRY,
    ItemCategory,
    ItemDef,
    get_item_def,
    normalize_item_id,
    register_item,
)


class CraftingStation(str, Enum):
    HAND = "hand"
    CRAFTING_TABLE = "crafting_table"


_STATION_TIER: Dict[CraftingStation, int] = {
    CraftingStation.HAND: 0,
    CraftingStation.CRAFTING_TABLE: 1,
}


def station_allows(available: CraftingStation, required: CraftingStation) -> bool:
    """Returns True if `available` station satisfies `required` station."""
    return _STATION_TIER[available] >= _STATION_TIER[required]


@dataclass(frozen=True, slots=True)
class Ingredient:
    """Single immutable ingredient requirement for a crafting recipe."""

    item_id: str
    count: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.count, int) or isinstance(self.count, bool) or self.count < 1:
            raise ValueError(f"Ingredient count must be an int >= 1, got {self.count!r}")
        cid = normalize_item_id(self.item_id)
        get_item_def(cid)
        object.__setattr__(self, "item_id", cid)


@dataclass(frozen=True, slots=True)
class Recipe:
    """Immutable crafting recipe definition (CRAFT-001)."""

    recipe_id: str
    output_item_id: str
    output_count: int
    ingredients: Tuple[Ingredient, ...]
    station: CraftingStation = CraftingStation.HAND
    category: str = "general"

    def __post_init__(self) -> None:
        if not self.recipe_id or not isinstance(self.recipe_id, str):
            raise ValueError("recipe_id must be a non-empty string")
        if not isinstance(self.output_count, int) or isinstance(self.output_count, bool) or self.output_count < 1:
            raise ValueError(f"output_count must be >= 1, got {self.output_count!r}")
        if not self.ingredients:
            raise ValueError(f"Recipe {self.recipe_id!r} must have at least one ingredient")
        cid = normalize_item_id(self.output_item_id)
        get_item_def(cid)
        object.__setattr__(self, "output_item_id", cid)
        object.__setattr__(self, "ingredients", tuple(self.ingredients))


# Register crafting & tool-tier items cleanly without duplicating existing items
_CRAFTING_ITEMS: Tuple[ItemDef, ...] = (
    ItemDef("stick", "Stick", ItemCategory.MATERIAL, max_stack=64),
    ItemDef("crafting_table", "Crafting Table", ItemCategory.MATERIAL, max_stack=64),
    ItemDef("torch", "Torch", ItemCategory.MATERIAL, max_stack=64),
    ItemDef("iron_ingot", "Iron Ingot", ItemCategory.MATERIAL, max_stack=64),
    ItemDef("gold_ingot", "Gold Ingot", ItemCategory.MATERIAL, max_stack=64),
    ItemDef("wooden_axe", "Wooden Axe", ItemCategory.TOOL, max_stack=1, damage=5, mining_power=35),
    ItemDef("wooden_shovel", "Wooden Shovel", ItemCategory.TOOL, max_stack=1, damage=3, mining_power=35),
    ItemDef("stone_pickaxe", "Stone Pickaxe", ItemCategory.TOOL, max_stack=1, damage=6, mining_power=55),
    ItemDef("stone_axe", "Stone Axe", ItemCategory.TOOL, max_stack=1, damage=7, mining_power=55),
    ItemDef("stone_shovel", "Stone Shovel", ItemCategory.TOOL, max_stack=1, damage=4, mining_power=55),
    ItemDef("stone_sword", "Stone Sword", ItemCategory.WEAPON, max_stack=1, damage=18),
    ItemDef("iron_pickaxe", "Iron Pickaxe", ItemCategory.TOOL, max_stack=1, damage=8, mining_power=75),
    ItemDef("iron_sword", "Iron Sword", ItemCategory.WEAPON, max_stack=1, damage=24),
    ItemDef("diamond_pickaxe", "Diamond Pickaxe", ItemCategory.TOOL, max_stack=1, damage=10, mining_power=100),
    ItemDef("diamond_sword", "Diamond Sword", ItemCategory.WEAPON, max_stack=1, damage=32),
)

for _item_def in _CRAFTING_ITEMS:
    if _item_def.item_id not in ITEM_REGISTRY:
        register_item(_item_def)


RECIPE_REGISTRY: Dict[str, Recipe] = {}


def register_recipe(recipe: Recipe) -> Recipe:
    """Registers a Recipe in RECIPE_REGISTRY."""
    RECIPE_REGISTRY[recipe.recipe_id] = recipe
    return recipe


def get_recipe(recipe_id: str) -> Recipe:
    """Returns a registered Recipe by ID, raising KeyError if unknown."""
    recipe = RECIPE_REGISTRY.get(recipe_id)
    if recipe is None:
        raise KeyError(f"Unknown recipe_id: {recipe_id!r}")
    return recipe


def list_recipes(station: Optional[CraftingStation] = None) -> List[Recipe]:
    """Lists all registered recipes, optionally filtered to those accessible at `station`."""
    if station is None:
        return list(RECIPE_REGISTRY.values())
    return [r for r in RECIPE_REGISTRY.values() if station_allows(station, r.station)]


# Built-in Milestone B progression recipes
_BUILTIN_RECIPES: Tuple[Recipe, ...] = (
    # Hand crafting (CRAFT-003)
    Recipe(
        recipe_id="planks_from_wood",
        output_item_id="planks",
        output_count=4,
        ingredients=(Ingredient("wood", 1),),
        station=CraftingStation.HAND,
        category="materials",
    ),
    Recipe(
        recipe_id="sticks_from_planks",
        output_item_id="stick",
        output_count=4,
        ingredients=(Ingredient("planks", 2),),
        station=CraftingStation.HAND,
        category="materials",
    ),
    Recipe(
        recipe_id="crafting_table_from_planks",
        output_item_id="crafting_table",
        output_count=1,
        ingredients=(Ingredient("planks", 4),),
        station=CraftingStation.HAND,
        category="stations",
    ),
    Recipe(
        recipe_id="torch_from_gel",
        output_item_id="torch",
        output_count=4,
        ingredients=(Ingredient("stick", 1), Ingredient("gel", 1)),
        station=CraftingStation.HAND,
        category="lighting",
    ),
    Recipe(
        recipe_id="torch_from_coal",
        output_item_id="torch",
        output_count=4,
        ingredients=(Ingredient("stick", 1), Ingredient("coal", 1)),
        station=CraftingStation.HAND,
        category="lighting",
    ),
    # Crafting table recipes (CRAFT-004)
    Recipe(
        recipe_id="wooden_pickaxe",
        output_item_id="wooden_pickaxe",
        output_count=1,
        ingredients=(Ingredient("planks", 3), Ingredient("stick", 2)),
        station=CraftingStation.CRAFTING_TABLE,
        category="tools",
    ),
    Recipe(
        recipe_id="wooden_axe",
        output_item_id="wooden_axe",
        output_count=1,
        ingredients=(Ingredient("planks", 3), Ingredient("stick", 2)),
        station=CraftingStation.CRAFTING_TABLE,
        category="tools",
    ),
    Recipe(
        recipe_id="wooden_shovel",
        output_item_id="wooden_shovel",
        output_count=1,
        ingredients=(Ingredient("planks", 1), Ingredient("stick", 2)),
        station=CraftingStation.CRAFTING_TABLE,
        category="tools",
    ),
    Recipe(
        recipe_id="wooden_sword",
        output_item_id="wooden_sword",
        output_count=1,
        ingredients=(Ingredient("planks", 2), Ingredient("stick", 1)),
        station=CraftingStation.CRAFTING_TABLE,
        category="weapons",
    ),
    Recipe(
        recipe_id="stone_pickaxe",
        output_item_id="stone_pickaxe",
        output_count=1,
        ingredients=(Ingredient("cobblestone", 3), Ingredient("stick", 2)),
        station=CraftingStation.CRAFTING_TABLE,
        category="tools",
    ),
    Recipe(
        recipe_id="stone_axe",
        output_item_id="stone_axe",
        output_count=1,
        ingredients=(Ingredient("cobblestone", 3), Ingredient("stick", 2)),
        station=CraftingStation.CRAFTING_TABLE,
        category="tools",
    ),
    Recipe(
        recipe_id="stone_shovel",
        output_item_id="stone_shovel",
        output_count=1,
        ingredients=(Ingredient("cobblestone", 1), Ingredient("stick", 2)),
        station=CraftingStation.CRAFTING_TABLE,
        category="tools",
    ),
    Recipe(
        recipe_id="stone_sword",
        output_item_id="stone_sword",
        output_count=1,
        ingredients=(Ingredient("cobblestone", 2), Ingredient("stick", 1)),
        station=CraftingStation.CRAFTING_TABLE,
        category="weapons",
    ),
    Recipe(
        recipe_id="iron_ingot_from_ore",
        output_item_id="iron_ingot",
        output_count=1,
        ingredients=(Ingredient("iron_ore", 1), Ingredient("coal", 1)),
        station=CraftingStation.CRAFTING_TABLE,
        category="materials",
    ),
    Recipe(
        recipe_id="gold_ingot_from_ore",
        output_item_id="gold_ingot",
        output_count=1,
        ingredients=(Ingredient("gold_ore", 1), Ingredient("coal", 1)),
        station=CraftingStation.CRAFTING_TABLE,
        category="materials",
    ),
    Recipe(
        recipe_id="iron_pickaxe",
        output_item_id="iron_pickaxe",
        output_count=1,
        ingredients=(Ingredient("iron_ingot", 3), Ingredient("stick", 2)),
        station=CraftingStation.CRAFTING_TABLE,
        category="tools",
    ),
    Recipe(
        recipe_id="iron_sword",
        output_item_id="iron_sword",
        output_count=1,
        ingredients=(Ingredient("iron_ingot", 2), Ingredient("stick", 1)),
        station=CraftingStation.CRAFTING_TABLE,
        category="weapons",
    ),
    Recipe(
        recipe_id="diamond_pickaxe",
        output_item_id="diamond_pickaxe",
        output_count=1,
        ingredients=(Ingredient("diamond", 3), Ingredient("stick", 2)),
        station=CraftingStation.CRAFTING_TABLE,
        category="tools",
    ),
    Recipe(
        recipe_id="diamond_sword",
        output_item_id="diamond_sword",
        output_count=1,
        ingredients=(Ingredient("diamond", 2), Ingredient("stick", 1)),
        station=CraftingStation.CRAFTING_TABLE,
        category="weapons",
    ),
    Recipe(
        recipe_id="brick_from_cobblestone",
        output_item_id="brick",
        output_count=4,
        ingredients=(Ingredient("cobblestone", 4),),
        station=CraftingStation.CRAFTING_TABLE,
        category="building",
    ),
)

for _recipe in _BUILTIN_RECIPES:
    register_recipe(_recipe)