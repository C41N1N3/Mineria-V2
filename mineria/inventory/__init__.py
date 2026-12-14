"""
Mineria Pure-Python Inventory & Item Stack Subsystem
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (ITEM-001, ITEM-002, INV-001..INV-003, INV-007)
"""

from mineria.inventory.items import (
    DEFAULT_MAX_STACK,
    ITEM_REGISTRY,
    ItemCategory,
    ItemDef,
    ItemStack,
    block_drop_item_id,
    get_item_def,
    normalize_item_id,
    register_item,
)
from mineria.inventory.inventory import (
    DEFAULT_HOTBAR_SIZE,
    DEFAULT_STORAGE_SIZE,
    INVENTORY_SCHEMA_VERSION,
    Inventory,
    create_starter_inventory,
)

__all__ = [
    "DEFAULT_HOTBAR_SIZE",
    "DEFAULT_MAX_STACK",
    "DEFAULT_STORAGE_SIZE",
    "INVENTORY_SCHEMA_VERSION",
    "ITEM_REGISTRY",
    "Inventory",
    "ItemCategory",
    "ItemDef",
    "ItemStack",
    "block_drop_item_id",
    "create_starter_inventory",
    "get_item_def",
    "normalize_item_id",
    "register_item",
]