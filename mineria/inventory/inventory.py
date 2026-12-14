"""
Mineria Player Inventory & Nine-Slot Hotbar Subsystem
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (INV-001, INV-002, INV-003, INV-007)

Pure-Python fixed-slot player inventory (9 hotbar slots + 27 storage slots = 36 total)
with stack merging, splitting, overflow reporting, dirty-flag HUD sync, and
SAVE-002-ready JSON dictionary serialization.
"""

import math
from typing import Any, Dict, List, Mapping, Optional, Tuple

from mineria.inventory.items import ItemStack, get_item_def, normalize_item_id

INVENTORY_SCHEMA_VERSION: int = 1
DEFAULT_HOTBAR_SIZE: int = 9
DEFAULT_STORAGE_SIZE: int = 27


class Inventory:
    """
    Fixed-slot player inventory with an integrated hotbar at indices [0, hotbar_size).
    Tracks a dirty flag so HUD/UI layers only redraw when slots or selection change.
    """

    __slots__ = ("hotbar_size", "storage_size", "total_slots", "_slots", "_selected_slot", "_dirty")

    def __init__(
        self,
        hotbar_size: int = DEFAULT_HOTBAR_SIZE,
        storage_size: int = DEFAULT_STORAGE_SIZE,
    ) -> None:
        if hotbar_size < 1:
            raise ValueError(f"hotbar_size must be >= 1, got {hotbar_size}")
        if storage_size < 0:
            raise ValueError(f"storage_size must be >= 0, got {storage_size}")
        self.hotbar_size: int = hotbar_size
        self.storage_size: int = storage_size
        self.total_slots: int = hotbar_size + storage_size
        self._slots: List[Optional[ItemStack]] = [None] * self.total_slots
        self._selected_slot: int = 0
        self._dirty: bool = True

    def _validate_slot(self, index: int) -> None:
        if not isinstance(index, int) or isinstance(index, bool):
            raise TypeError(f"Slot index must be an int, got {type(index).__name__}")
        if index < 0 or index >= self.total_slots:
            raise IndexError(f"Slot index {index} out of range [0, {self.total_slots})")

    @property
    def dirty(self) -> bool:
        return self._dirty

    def clear_dirty(self) -> None:
        self._dirty = False

    # ---------------------------------------------------------
    # Hotbar Selection (INV-002)
    # ---------------------------------------------------------
    @property
    def selected_slot(self) -> int:
        return self._selected_slot

    def select_slot(self, index: int) -> int:
        """Selects a hotbar slot in [0, hotbar_size)."""
        if not isinstance(index, int) or isinstance(index, bool):
            raise TypeError(f"Hotbar slot must be an int, got {type(index).__name__}")
        if index < 0 or index >= self.hotbar_size:
            raise IndexError(f"Hotbar slot {index} out of range [0, {self.hotbar_size})")
        if index != self._selected_slot:
            self._selected_slot = index
            self._dirty = True
        return self._selected_slot

    def scroll_slot(self, delta: int) -> int:
        """Moves hotbar selection by delta with wrap-around across [0, hotbar_size)."""
        new_idx = (self._selected_slot + delta) % self.hotbar_size
        return self.select_slot(new_idx)

    @property
    def selected_stack(self) -> Optional[ItemStack]:
        return self._slots[self._selected_slot]

    @property
    def selected_block(self) -> Optional[str]:
        """Returns the placeable block name for the currently selected hotbar slot, or None."""
        stack = self._slots[self._selected_slot]
        if stack is None:
            return None
        return stack.item_def.placeable_block

    def hotbar_slots(self) -> Tuple[Optional[ItemStack], ...]:
        return tuple(self._slots[: self.hotbar_size])

    # ---------------------------------------------------------
    # Direct Slot Access (INV-001)
    # ---------------------------------------------------------
    def get_slot(self, index: int) -> Optional[ItemStack]:
        self._validate_slot(index)
        return self._slots[index]

    def set_slot(self, index: int, stack: Optional[ItemStack]) -> Optional[ItemStack]:
        """Replaces slot content and returns the previous stack (if any)."""
        self._validate_slot(index)
        previous = self._slots[index]
        self._slots[index] = stack
        self._dirty = True
        return previous

    def clear_slot(self, index: int) -> Optional[ItemStack]:
        return self.set_slot(index, None)

    def count_item(self, item_id: str) -> int:
        cid = normalize_item_id(item_id)
        total = 0
        for stack in self._slots:
            if stack is not None and stack.item_id == cid:
                total += stack.count
        return total

    def has_item(self, item_id: str, count: int = 1) -> bool:
        if count <= 0:
            return True
        return self.count_item(item_id) >= count

    # ---------------------------------------------------------
    # Insertion, Removal & Overflow (INV-001, INV-007)
    # ---------------------------------------------------------
    def add_item(
        self,
        item_id: str,
        count: int = 1,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> int:
        """
        Inserts `count` items by filling compatible partial stacks first
        (hotbar 0..8, then main storage), then occupying empty slots.
        Returns leftover overflow count that did not fit (0 means all inserted).
        """
        if count <= 0:
            return 0
        item_def = get_item_def(item_id)
        cid = item_def.item_id
        max_stack = item_def.max_stack
        meta_norm = dict(metadata) if metadata else None
        remaining = count
        changed = False

        # Pass 1: merge into existing compatible non-full stacks
        for stack in self._slots:
            if remaining <= 0:
                break
            if (
                stack is not None
                and stack.item_id == cid
                and stack.metadata == meta_norm
                and stack.count < max_stack
            ):
                add_now = min(max_stack - stack.count, remaining)
                stack.count += add_now
                remaining -= add_now
                changed = True

        # Pass 2: allocate into empty slots
        if remaining > 0:
            for idx in range(self.total_slots):
                if remaining <= 0:
                    break
                if self._slots[idx] is None:
                    put_now = min(max_stack, remaining)
                    self._slots[idx] = ItemStack(cid, put_now, meta_norm)
                    remaining -= put_now
                    changed = True

        if changed:
            self._dirty = True
        return remaining

    def add_stack(self, stack: ItemStack) -> int:
        """Inserts an ItemStack into the inventory, returning overflow count."""
        return self.add_item(stack.item_id, stack.count, stack.metadata)

    def remove_item(self, item_id: str, count: int = 1, *, require_all: bool = False) -> int:
        """
        Removes up to `count` matching items (draining storage slots before hotbar,
        or draining from the end so hotbar stacks stay intact longer).
        If `require_all=True` and fewer than `count` exist, mutates nothing and returns 0.
        Returns the actual number of items removed.
        """
        if count <= 0:
            return 0
        cid = normalize_item_id(item_id)
        if require_all and not self.has_item(cid, count):
            return 0

        to_remove = count
        removed = 0
        for idx in range(self.total_slots - 1, -1, -1):
            if to_remove <= 0:
                break
            stack = self._slots[idx]
            if stack is None or stack.item_id != cid:
                continue
            take = min(stack.count, to_remove)
            stack.count -= take
            to_remove -= take
            removed += take
            if stack.count == 0:
                self._slots[idx] = None

        if removed > 0:
            self._dirty = True
        return removed

    def consume_selected(self, count: int = 1) -> Optional[str]:
        """
        Consumes `count` items from the currently selected hotbar slot.
        Returns the consumed canonical item_id on success, or None if insufficient.
        """
        if count <= 0:
            return None
        stack = self._slots[self._selected_slot]
        if stack is None or stack.count < count:
            return None
        cid = stack.item_id
        stack.count -= count
        if stack.count == 0:
            self._slots[self._selected_slot] = None
        self._dirty = True
        return cid

    # ---------------------------------------------------------
    # Stack Split, Merge & Swap (INV-003)
    # ---------------------------------------------------------
    def swap_slots(self, slot_a: int, slot_b: int) -> None:
        self._validate_slot(slot_a)
        self._validate_slot(slot_b)
        if slot_a == slot_b:
            return
        self._slots[slot_a], self._slots[slot_b] = self._slots[slot_b], self._slots[slot_a]
        self._dirty = True

    def move_or_merge(self, src_slot: int, dst_slot: int) -> int:
        """
        Moves stack from `src_slot` to `dst_slot`.
        - If `dst_slot` is empty: moves the entire stack and returns moved count.
        - If `dst_slot` holds a compatible stack: merges up to max_stack (clearing
          `src_slot` if fully absorbed) and returns transferred count.
        - If `dst_slot` holds an incompatible stack: swaps both slots and returns 0.
        """
        self._validate_slot(src_slot)
        self._validate_slot(dst_slot)
        if src_slot == dst_slot:
            return 0
        src = self._slots[src_slot]
        if src is None:
            return 0
        dst = self._slots[dst_slot]

        if dst is None:
            moved = src.count
            self._slots[dst_slot] = src
            self._slots[src_slot] = None
            self._dirty = True
            return moved

        if dst.can_stack_with(src):
            transferred = dst.merge_from(src)
            if src.count == 0:
                self._slots[src_slot] = None
            if transferred > 0:
                self._dirty = True
            return transferred

        self._slots[src_slot], self._slots[dst_slot] = dst, src
        self._dirty = True
        return 0

    def split_slot(self, src_slot: int, dst_slot: int, amount: Optional[int] = None) -> int:
        """
        Splits `amount` (or ceil(count / 2) if None) items from `src_slot` into `dst_slot`.
        `dst_slot` must be empty or hold a compatible stack with room.
        Returns the number of items moved (0 if split cannot be performed).
        """
        self._validate_slot(src_slot)
        self._validate_slot(dst_slot)
        if src_slot == dst_slot:
            return 0
        src = self._slots[src_slot]
        if src is None:
            return 0

        if amount is None:
            if src.count <= 1:
                return 0
            requested = math.ceil(src.count / 2)
        else:
            requested = amount
            if requested <= 0 or requested > src.count:
                return 0

        dst = self._slots[dst_slot]
        if dst is None:
            if requested == src.count:
                self._slots[dst_slot] = src
                self._slots[src_slot] = None
            else:
                split_stack = src.split(requested)
                if split_stack is None:
                    return 0
                self._slots[dst_slot] = split_stack
            self._dirty = True
            return requested

        if not dst.can_stack_with(src) or dst.is_full:
            return 0

        movable = min(requested, dst.space_remaining)
        if movable <= 0:
            return 0
        src.count -= movable
        dst.count += movable
        if src.count == 0:
            self._slots[src_slot] = None
        self._dirty = True
        return movable

    # ---------------------------------------------------------
    # SAVE-002 Serialization Contract
    # ---------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        """Serializes inventory state to a compact, JSON-safe dictionary."""
        serialized_slots: List[Dict[str, Any]] = []
        for idx, stack in enumerate(self._slots):
            if stack is not None:
                entry = stack.to_dict()
                entry["slot"] = idx
                serialized_slots.append(entry)
        return {
            "version": INVENTORY_SCHEMA_VERSION,
            "hotbar_size": self.hotbar_size,
            "storage_size": self.storage_size,
            "selected_slot": self._selected_slot,
            "slots": serialized_slots,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Inventory":
        """Reconstructs an Inventory from a serialized dictionary."""
        hotbar_size = int(data.get("hotbar_size", DEFAULT_HOTBAR_SIZE))
        storage_size = int(data.get("storage_size", DEFAULT_STORAGE_SIZE))
        inv = cls(hotbar_size=hotbar_size, storage_size=storage_size)

        selected = int(data.get("selected_slot", 0))
        inv._selected_slot = max(0, min(hotbar_size - 1, selected))

        for entry in data.get("slots", ()):
            slot_idx = int(entry["slot"])
            inv._validate_slot(slot_idx)
            inv._slots[slot_idx] = ItemStack.from_dict(entry)

        inv._dirty = True
        return inv


def create_starter_inventory() -> Inventory:
    """Creates a default 36-slot player inventory with starter building blocks on the 9-slot hotbar."""
    inv = Inventory(hotbar_size=DEFAULT_HOTBAR_SIZE, storage_size=DEFAULT_STORAGE_SIZE)
    starter_hotbar = (
        ("grass", 64),
        ("dirt", 64),
        ("stone", 64),
        ("cobblestone", 64),
        ("wood", 64),
        ("leaves", 64),
        ("planks", 64),
        ("sand", 64),
        ("brick", 64),
    )
    for slot_idx, (item_id, qty) in enumerate(starter_hotbar):
        inv.set_slot(slot_idx, ItemStack(item_id, qty))
    inv.select_slot(0)
    return inv