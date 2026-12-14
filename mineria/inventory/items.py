"""
Mineria Item Definitions & Stack Primitives
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (ITEM-001, ITEM-002)

Pure-Python headless item registry and validated stack container with
JSON-ready serialization for SAVE-002 player persistence.
"""

from dataclasses import dataclass
from enum import Enum
import math
from typing import Any, Dict, Mapping, Optional

from mineria.blocks.registry import BLOCK_PROPERTIES

DEFAULT_MAX_STACK: int = 64


class ItemCategory(str, Enum):
    BLOCK = "block"
    MATERIAL = "material"
    TOOL = "tool"
    WEAPON = "weapon"
    CURRENCY = "currency"


@dataclass(frozen=True, slots=True)
class ItemDef:
    """Immutable definition for a registered Mineria item."""

    item_id: str
    display_name: str
    category: ItemCategory
    max_stack: int = DEFAULT_MAX_STACK
    placeable_block: Optional[str] = None
    damage: int = 0
    defense: int = 0
    mining_power: int = 0

    def __post_init__(self) -> None:
        if not self.item_id or not isinstance(self.item_id, str):
            raise ValueError("item_id must be a non-empty string")
        if self.max_stack < 1:
            raise ValueError(f"max_stack must be >= 1, got {self.max_stack}")


ITEM_REGISTRY: Dict[str, ItemDef] = {}
_ALIAS_TO_ID: Dict[str, str] = {}


def normalize_item_id(name_or_id: str) -> str:
    """Normalizes a display name or raw ID (e.g. 'Copper Coin' -> 'copper_coin')."""
    if name_or_id in ITEM_REGISTRY:
        return name_or_id
    lowered = name_or_id.strip().lower().replace(" ", "_")
    return _ALIAS_TO_ID.get(lowered, lowered)


def register_item(item_def: ItemDef) -> ItemDef:
    """Registers an ItemDef in ITEM_REGISTRY and indexes its display-name alias."""
    ITEM_REGISTRY[item_def.item_id] = item_def
    alias = item_def.display_name.strip().lower().replace(" ", "_")
    _ALIAS_TO_ID[alias] = item_def.item_id
    _ALIAS_TO_ID[item_def.item_id] = item_def.item_id
    return item_def


def get_item_def(name_or_id: str) -> ItemDef:
    """Returns the ItemDef for a canonical item_id or display-name alias."""
    cid = normalize_item_id(name_or_id)
    item_def = ITEM_REGISTRY.get(cid)
    if item_def is None:
        raise KeyError(f"Unknown item_id: {name_or_id!r}")
    return item_def


def block_drop_item_id(block_name: str) -> Optional[str]:
    """Returns the canonical dropped item_id when mining block_name, or None if unbreakable."""
    props = BLOCK_PROPERTIES.get(block_name)
    if props is None:
        return block_name if block_name in ITEM_REGISTRY else None
    drop = props.get("drop")
    if drop is None:
        return None
    cid = normalize_item_id(str(drop))
    return cid if cid in ITEM_REGISTRY else None


def _title_from_id(item_id: str) -> str:
    return item_id.replace("_", " ").title()


# 1. Auto-register every block from mineria.blocks.registry
for _block_name in BLOCK_PROPERTIES:
    register_item(
        ItemDef(
            item_id=_block_name,
            display_name=_title_from_id(_block_name),
            category=ItemCategory.BLOCK,
            max_stack=DEFAULT_MAX_STACK,
            placeable_block=_block_name,
        )
    )

# 2. Register non-block mining drops & Terraria-inspired mob drops / starter gear
for _extra_def in (
    ItemDef("coal", "Coal", ItemCategory.MATERIAL, max_stack=64),
    ItemDef("diamond", "Diamond", ItemCategory.MATERIAL, max_stack=64),
    ItemDef("sapling", "Sapling", ItemCategory.MATERIAL, max_stack=64),
    ItemDef("gel", "Gel", ItemCategory.MATERIAL, max_stack=999),
    ItemDef("lens", "Lens", ItemCategory.MATERIAL, max_stack=99),
    ItemDef("copper_coin", "Copper Coin", ItemCategory.CURRENCY, max_stack=100),
    ItemDef("wooden_sword", "Wooden Sword", ItemCategory.WEAPON, max_stack=1, damage=14),
    ItemDef("wooden_pickaxe", "Wooden Pickaxe", ItemCategory.TOOL, max_stack=1, damage=4, mining_power=35),
):
    register_item(_extra_def)


class ItemStack:
    """Mutable, validated stack of a single registered item type."""

    __slots__ = ("item_id", "count", "metadata")

    def __init__(
        self,
        item_id: str,
        count: int = 1,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        item_def = get_item_def(item_id)
        if not isinstance(count, int) or isinstance(count, bool):
            raise TypeError(f"count must be an int, got {type(count).__name__}")
        if count < 1 or count > item_def.max_stack:
            raise ValueError(
                f"count for {item_def.item_id!r} must be in 1..{item_def.max_stack}, got {count}"
            )
        self.item_id: str = item_def.item_id
        self.count: int = count
        self.metadata: Optional[Dict[str, Any]] = dict(metadata) if metadata else None

    @property
    def item_def(self) -> ItemDef:
        return ITEM_REGISTRY[self.item_id]

    @property
    def max_stack(self) -> int:
        return ITEM_REGISTRY[self.item_id].max_stack

    @property
    def is_full(self) -> bool:
        return self.count >= self.max_stack

    @property
    def space_remaining(self) -> int:
        return self.max_stack - self.count

    def can_stack_with(self, other: "ItemStack") -> bool:
        return self.item_id == other.item_id and self.metadata == other.metadata

    def merge_from(self, other: "ItemStack") -> int:
        """
        Transfers as many items as possible from `other` into `self`.
        Mutates `self.count` and `other.count` (to 0 if fully absorbed).
        Returns the number of items transferred.
        """
        if not self.can_stack_with(other):
            return 0
        transfer = min(self.space_remaining, other.count)
        if transfer <= 0:
            return 0
        self.count += transfer
        other.count -= transfer
        return transfer

    def split(self, amount: Optional[int] = None) -> Optional["ItemStack"]:
        """
        Splits `amount` items off this stack into a new ItemStack.
        If `amount` is None, splits ceil(count / 2) items (standard right-click half-split).
        Returns None if the stack has only 1 item and cannot leave a non-empty remainder,
        or if amount <= 0. If amount >= self.count, returns None (use slot move instead).
        """
        if amount is None:
            if self.count <= 1:
                return None
            amount = math.ceil(self.count / 2)
        if amount <= 0 or amount >= self.count:
            return None
        self.count -= amount
        return ItemStack(self.item_id, amount, self.metadata)

    def copy(self) -> "ItemStack":
        return ItemStack(self.item_id, self.count, self.metadata)

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "item_id": self.item_id,
            "count": self.count,
        }
        if self.metadata:
            payload["metadata"] = dict(self.metadata)
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ItemStack":
        raw_id = str(data["item_id"])
        raw_count = int(data["count"])
        raw_meta = data.get("metadata")
        meta = dict(raw_meta) if isinstance(raw_meta, Mapping) else None
        return cls(raw_id, raw_count, meta)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ItemStack):
            return NotImplemented
        return (
            self.item_id == other.item_id
            and self.count == other.count
            and self.metadata == other.metadata
        )

    def __repr__(self) -> str:
        if self.metadata:
            return f"ItemStack({self.item_id!r}, {self.count}, metadata={self.metadata!r})"
        return f"ItemStack({self.item_id!r}, {self.count})"