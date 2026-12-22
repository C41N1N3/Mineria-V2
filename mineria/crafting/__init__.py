"""
Mineria Pure-Python Crafting & Recipe Subsystem
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (REG-005, CRAFT-001..CRAFT-004)
"""

from mineria.crafting.engine import CraftResult, CraftingEngine
from mineria.crafting.grid import (
    CraftingGridSession,
    RecipeBookEntry,
    SHAPED_PATTERNS,
    build_recipe_book,
)
from mineria.crafting.recipes import (
    CraftingStation,
    Ingredient,
    RECIPE_REGISTRY,
    Recipe,
    get_recipe,
    list_recipes,
    register_recipe,
    station_allows,
)

__all__ = [
    "CraftResult",
    "CraftingEngine",
    "CraftingGridSession",
    "CraftingStation",
    "Ingredient",
    "RECIPE_REGISTRY",
    "Recipe",
    "RecipeBookEntry",
    "SHAPED_PATTERNS",
    "build_recipe_book",
    "get_recipe",
    "list_recipes",
    "register_recipe",
    "station_allows",
]