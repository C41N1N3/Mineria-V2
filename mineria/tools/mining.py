"""
Mineria Mining Speed Calculator & Continuous Mining Session
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (TOOL-001..TOOL-004)

Computes deterministic block break times and harvest eligibility from block hardness
and equipped tool tier, and tracks stateful continuous mining progress per target voxel.
"""

import math
from typing import Optional, Tuple

from mineria.inventory.items import block_drop_item_id
from mineria.tools.specs import (
    get_block_mining_spec,
    get_tool_spec,
)

HARVESTABLE_TIME_FACTOR: float = 1.5
UNHARVESTABLE_TIME_FACTOR: float = 5.0


def can_harvest_block(block_name: str, tool_item_id: Optional[str] = None) -> bool:
    """
    Returns True if breaking `block_name` with `tool_item_id` yields its drop item.
    Unbreakable blocks (hardness < 0) always return False.
    """
    b_spec = get_block_mining_spec(block_name)
    if b_spec.is_unbreakable:
        return False
    if not b_spec.requires_preferred_tool:
        return True

    t_spec = get_tool_spec(tool_item_id)
    if t_spec is None:
        return False
    return t_spec.category == b_spec.preferred_tool and t_spec.tier >= b_spec.min_tier


def calculate_break_time(block_name: str, tool_item_id: Optional[str] = None) -> float:
    """
    Returns the time in seconds required to mine `block_name` with `tool_item_id`.
    Returns math.inf for unbreakable blocks (e.g. bedrock) and 0.0 for zero-hardness blocks.
    """
    b_spec = get_block_mining_spec(block_name)
    if b_spec.is_unbreakable:
        return math.inf
    if b_spec.hardness == 0.0:
        return 0.0

    t_spec = get_tool_spec(tool_item_id)
    if t_spec is not None and t_spec.category == b_spec.preferred_tool:
        speed = t_spec.speed_multiplier
    else:
        speed = 1.0

    factor = HARVESTABLE_TIME_FACTOR if can_harvest_block(block_name, tool_item_id) else UNHARVESTABLE_TIME_FACTOR
    return (b_spec.hardness * factor) / speed


def resolve_mining_drop(block_name: str, tool_item_id: Optional[str] = None) -> Optional[str]:
    """Returns the canonical dropped item_id if the tool meets harvest requirements, else None."""
    if not can_harvest_block(block_name, tool_item_id):
        return None
    return block_drop_item_id(block_name)


class MiningSession:
    """
    Zero-allocation stateful tracker for hold-to-mine progress on a single voxel.
    Automatically resets whenever target coordinates, block type, or active tool changes.
    """

    __slots__ = ("target_pos", "block_name", "tool_item_id", "elapsed", "total_time")

    def __init__(self) -> None:
        self.target_pos: Optional[Tuple[int, int, int]] = None
        self.block_name: Optional[str] = None
        self.tool_item_id: Optional[str] = None
        self.elapsed: float = 0.0
        self.total_time: float = math.inf

    @property
    def active(self) -> bool:
        return self.target_pos is not None

    @property
    def progress(self) -> float:
        if not self.active or math.isinf(self.total_time):
            return 0.0
        if self.total_time <= 0.0:
            return 1.0
        return min(1.0, self.elapsed / self.total_time)

    def reset(self) -> None:
        self.target_pos = None
        self.block_name = None
        self.tool_item_id = None
        self.elapsed = 0.0
        self.total_time = math.inf

    def tick(
        self,
        dt: float,
        target_pos: Tuple[int, int, int],
        block_name: str,
        tool_item_id: Optional[str] = None,
    ) -> Tuple[bool, float]:
        """
        Advances mining by `dt` seconds on `target_pos`.
        Returns `(completed, progress)` where `progress` is in [0.0, 1.0].
        When `completed` is True, the session resets automatically for the next block.
        """
        if (
            self.target_pos != target_pos
            or self.block_name != block_name
            or self.tool_item_id != tool_item_id
        ):
            self.target_pos = target_pos
            self.block_name = block_name
            self.tool_item_id = tool_item_id
            self.elapsed = 0.0
            self.total_time = calculate_break_time(block_name, tool_item_id)

        if math.isinf(self.total_time):
            return False, 0.0

        if dt > 0.0:
            self.elapsed += dt

        if self.elapsed >= self.total_time:
            self.reset()
            return True, 1.0

        return False, self.progress