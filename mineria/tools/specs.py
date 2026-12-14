"""
Mineria Tool Categories, Tiers & Block Mining Specifications
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (TOOL-001, TOOL-003, TOOL-004..006)

Pure-Python headless specifications mapping tool items to mining categories/tiers
and mapping registered blocks to preferred tool categories, hardness, and harvest tiers.
"""

from dataclasses import dataclass
from enum import Enum, IntEnum
from typing import Dict, Optional, Tuple

from mineria.blocks.registry import BLOCK_PROPERTIES
from mineria.inventory.items import normalize_item_id


class ToolCategory(str, Enum):
    HAND = "hand"
    PICKAXE = "pickaxe"
    AXE = "axe"
    SHOVEL = "shovel"
    SWORD = "sword"


class ToolTier(IntEnum):
    NONE = 0
    WOOD = 1
    STONE = 2
    IRON = 3
    DIAMOND = 4


TIER_SPEED_MULTIPLIER: Dict[ToolTier, float] = {
    ToolTier.NONE: 1.0,
    ToolTier.WOOD: 2.0,
    ToolTier.STONE: 4.0,
    ToolTier.IRON: 6.0,
    ToolTier.DIAMOND: 8.0,
}


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """Immutable mining tool specification (TOOL-004..006)."""

    item_id: str
    category: ToolCategory
    tier: ToolTier
    speed_multiplier: float
    mining_power: int


@dataclass(frozen=True, slots=True)
class BlockMiningSpec:
    """Immutable block mining properties combining registry hardness and tool gates."""

    block_name: str
    preferred_tool: ToolCategory
    hardness: float
    min_tier: ToolTier = ToolTier.NONE
    requires_preferred_tool: bool = False

    @property
    def is_unbreakable(self) -> bool:
        return self.hardness < 0.0


TOOL_SPECS: Dict[str, ToolSpec] = {
    spec.item_id: spec
    for spec in (
        # Pickaxe tiers (TOOL-004)
        ToolSpec("wooden_pickaxe", ToolCategory.PICKAXE, ToolTier.WOOD, TIER_SPEED_MULTIPLIER[ToolTier.WOOD], 35),
        ToolSpec("stone_pickaxe", ToolCategory.PICKAXE, ToolTier.STONE, TIER_SPEED_MULTIPLIER[ToolTier.STONE], 55),
        ToolSpec("iron_pickaxe", ToolCategory.PICKAXE, ToolTier.IRON, TIER_SPEED_MULTIPLIER[ToolTier.IRON], 75),
        ToolSpec("diamond_pickaxe", ToolCategory.PICKAXE, ToolTier.DIAMOND, TIER_SPEED_MULTIPLIER[ToolTier.DIAMOND], 100),
        # Axe tiers (TOOL-005)
        ToolSpec("wooden_axe", ToolCategory.AXE, ToolTier.WOOD, TIER_SPEED_MULTIPLIER[ToolTier.WOOD], 35),
        ToolSpec("stone_axe", ToolCategory.AXE, ToolTier.STONE, TIER_SPEED_MULTIPLIER[ToolTier.STONE], 55),
        # Shovel tiers (TOOL-006)
        ToolSpec("wooden_shovel", ToolCategory.SHOVEL, ToolTier.WOOD, TIER_SPEED_MULTIPLIER[ToolTier.WOOD], 35),
        ToolSpec("stone_shovel", ToolCategory.SHOVEL, ToolTier.STONE, TIER_SPEED_MULTIPLIER[ToolTier.STONE], 55),
    )
}

# Block category & harvest-tier rules (TOOL-001, TOOL-003)
_BLOCK_CATEGORY_RULES: Dict[str, Tuple[ToolCategory, ToolTier, bool]] = {
    "grass": (ToolCategory.SHOVEL, ToolTier.NONE, False),
    "dirt": (ToolCategory.SHOVEL, ToolTier.NONE, False),
    "sand": (ToolCategory.SHOVEL, ToolTier.NONE, False),
    "wood": (ToolCategory.AXE, ToolTier.NONE, False),
    "planks": (ToolCategory.AXE, ToolTier.NONE, False),
    "leaves": (ToolCategory.AXE, ToolTier.NONE, False),
    "stone": (ToolCategory.PICKAXE, ToolTier.WOOD, True),
    "cobblestone": (ToolCategory.PICKAXE, ToolTier.WOOD, True),
    "brick": (ToolCategory.PICKAXE, ToolTier.WOOD, True),
    "coal_ore": (ToolCategory.PICKAXE, ToolTier.WOOD, True),
    "iron_ore": (ToolCategory.PICKAXE, ToolTier.STONE, True),
    "gold_ore": (ToolCategory.PICKAXE, ToolTier.IRON, True),
    "diamond_ore": (ToolCategory.PICKAXE, ToolTier.IRON, True),
    "bedrock": (ToolCategory.PICKAXE, ToolTier.DIAMOND, True),
}

BLOCK_MINING_SPECS: Dict[str, BlockMiningSpec] = {}
for _block_name, _props in BLOCK_PROPERTIES.items():
    _cat, _min_tier, _req = _BLOCK_CATEGORY_RULES.get(
        _block_name,
        (ToolCategory.HAND, ToolTier.NONE, False),
    )
    BLOCK_MINING_SPECS[_block_name] = BlockMiningSpec(
        block_name=_block_name,
        preferred_tool=_cat,
        hardness=float(_props.get("hardness", 1.0)),
        min_tier=_min_tier,
        requires_preferred_tool=_req,
    )


def get_tool_spec(item_id: Optional[str]) -> Optional[ToolSpec]:
    """Returns ToolSpec for a canonical item_id (or display alias), or None if not a mining tool."""
    if not item_id:
        return None
    cid = normalize_item_id(item_id)
    return TOOL_SPECS.get(cid)


def get_block_mining_spec(block_name: str) -> BlockMiningSpec:
    """Returns BlockMiningSpec for `block_name`, falling back to a default hand-minable spec."""
    spec = BLOCK_MINING_SPECS.get(block_name)
    if spec is not None:
        return spec
    return BlockMiningSpec(
        block_name=block_name,
        preferred_tool=ToolCategory.HAND,
        hardness=1.0,
        min_tier=ToolTier.NONE,
        requires_preferred_tool=False,
    )