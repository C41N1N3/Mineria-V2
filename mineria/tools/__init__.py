"""
Mineria Pure-Python Tool Tiers & Mining Mechanics Subsystem
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (TOOL-001..TOOL-006)
"""

from mineria.tools.mining import (
    HARVESTABLE_TIME_FACTOR,
    UNHARVESTABLE_TIME_FACTOR,
    MiningSession,
    calculate_break_time,
    can_harvest_block,
    resolve_mining_drop,
)
from mineria.tools.specs import (
    BLOCK_MINING_SPECS,
    TIER_SPEED_MULTIPLIER,
    TOOL_SPECS,
    BlockMiningSpec,
    ToolCategory,
    ToolSpec,
    ToolTier,
    get_block_mining_spec,
    get_tool_spec,
)

__all__ = [
    "BLOCK_MINING_SPECS",
    "HARVESTABLE_TIME_FACTOR",
    "TIER_SPEED_MULTIPLIER",
    "TOOL_SPECS",
    "UNHARVESTABLE_TIME_FACTOR",
    "BlockMiningSpec",
    "MiningSession",
    "ToolCategory",
    "ToolSpec",
    "ToolTier",
    "calculate_break_time",
    "can_harvest_block",
    "get_block_mining_spec",
    "get_tool_spec",
    "resolve_mining_drop",
]