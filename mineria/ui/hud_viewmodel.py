"""
Mineria Dirty-Flagged HUD, Hotbar & Inventory View-Model
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (UI-001, UI-002, UI-003, UI-004, INV-006)

Pure-Python headless view-model that translates Inventory, EquipmentLoadout,
player vitals, and GameConfig into immutable snapshots ONLY when state changes,
eliminating per-frame UI text/entity rebuilds in Ursina/Panda3D.
"""

from dataclasses import dataclass
import math
from typing import Optional, Set, Tuple

from mineria.core.config import GameConfig
from mineria.entities.gear import EquipmentLoadout
from mineria.inventory.inventory import Inventory
from mineria.inventory.items import ItemStack, get_item_def


@dataclass(frozen=True, slots=True)
class SlotView:
    """Read-only UI representation of a single hotbar, inventory, or cursor slot."""

    index: int
    item_id: Optional[str]
    display_name: str
    count: int
    max_stack: int
    is_selected: bool = False
    is_hotbar: bool = False


@dataclass(frozen=True, slots=True)
class HealthView:
    """Read-only HUD health & defense representation (UI-002)."""

    hp: int
    max_hp: int
    defense: int
    heart_count: int
    full_hearts: int
    half_heart: bool
    empty_hearts: int
    label: str


@dataclass(frozen=True, slots=True)
class HudSnapshot:
    """Immutable frame snapshot emitted by HudViewModel.sync() when dirty."""

    health: HealthView
    hotbar: Tuple[SlotView, ...]
    selected_slot: int
    selected_label: str
    coords_label: str
    time_label: str
    fps_label: str
    inventory_open: bool
    inventory_grid: Tuple[SlotView, ...]
    cursor_item: Optional[SlotView]
    changed_sections: Tuple[str, ...]
    revision: int


def _stack_to_slot_view(
    index: int,
    stack: Optional[ItemStack],
    *,
    is_selected: bool = False,
    is_hotbar: bool = False,
) -> SlotView:
    if stack is None or stack.count <= 0:
        return SlotView(
            index=index,
            item_id=None,
            display_name="",
            count=0,
            max_stack=0,
            is_selected=is_selected,
            is_hotbar=is_hotbar,
        )
    spec = get_item_def(stack.item_id)
    return SlotView(
        index=index,
        item_id=stack.item_id,
        display_name=spec.display_name,
        count=stack.count,
        max_stack=spec.max_stack,
        is_selected=is_selected,
        is_hotbar=is_hotbar,
    )


def build_health_view(
    hp: int,
    max_hp: int,
    defense: int = 0,
    heart_count: int = 10,
) -> HealthView:
    """Computes heart icons (full/half/empty) and formatted HUD label from HP & defense."""
    safe_max = max(1, int(max_hp))
    safe_hp = max(0, min(safe_max, int(hp)))
    safe_def = max(0, int(defense))
    hearts = max(1, int(heart_count))

    # Scale HP onto 2 * heart_count half-heart units
    half_units = int(round((safe_hp / safe_max) * (hearts * 2)))
    if safe_hp > 0 and half_units == 0:
        half_units = 1
    full_hearts = half_units // 2
    half_heart = (half_units % 2) == 1
    empty_hearts = max(0, hearts - full_hearts - (1 if half_heart else 0))

    label = f"HP {safe_hp}/{safe_max} | DEF {safe_def}"
    return HealthView(
        hp=safe_hp,
        max_hp=safe_max,
        defense=safe_def,
        heart_count=hearts,
        full_hearts=full_hearts,
        half_heart=half_heart,
        empty_hearts=empty_hearts,
        label=label,
    )


class HudViewModel:
    """
    Event/dirty-flag driven UI state container for HUD, Hotbar, and Inventory UI.

    Call `sync()` once per frame: returns `None` on idle frames (zero UI work),
    or an immutable `HudSnapshot` with `changed_sections` whenever state changed.
    """

    __slots__ = (
        "inventory",
        "equipment",
        "config",
        "_hp",
        "_max_hp",
        "_defense_override",
        "_last_defense",
        "_pos_key",
        "_time_label",
        "_debug_key",
        "_inventory_open",
        "_cursor_stack",
        "_dirty_sections",
        "_revision",
    )

    def __init__(
        self,
        inventory: Inventory,
        *,
        equipment: Optional[EquipmentLoadout] = None,
        config: Optional[GameConfig] = None,
        hp: int = 100,
        max_hp: int = 100,
    ) -> None:
        self.inventory: Inventory = inventory
        self.equipment: Optional[EquipmentLoadout] = equipment
        self.config: GameConfig = config if config is not None else GameConfig()

        self._hp: int = hp
        self._max_hp: int = max(1, max_hp)
        self._defense_override: Optional[int] = None
        self._last_defense: int = self._current_defense()

        self._pos_key: Tuple[int, int, int, str] = (0, 0, 0, "")
        self._time_label: str = ""
        self._debug_key: Tuple[int, int, int] = (0, 0, 0)
        self._inventory_open: bool = False
        self._cursor_stack: Optional[ItemStack] = None

        self._dirty_sections: Set[str] = {"health", "hotbar", "coords", "time"}
        self._revision: int = 0

    def _current_defense(self) -> int:
        if self._defense_override is not None:
            return max(0, self._defense_override)
        if self.equipment is not None:
            return self.equipment.total_defense()
        return 0

    @property
    def inventory_open(self) -> bool:
        return self._inventory_open

    @property
    def cursor_stack(self) -> Optional[ItemStack]:
        return self._cursor_stack

    @property
    def revision(self) -> int:
        return self._revision

    def update_vitals(
        self,
        hp: int,
        max_hp: int,
        *,
        defense: Optional[int] = None,
    ) -> None:
        safe_max = max(1, int(max_hp))
        safe_hp = max(0, min(safe_max, int(hp)))
        new_def = (
            max(0, int(defense))
            if defense is not None
            else (self.equipment.total_defense() if self.equipment is not None else 0)
        )
        if safe_hp != self._hp or safe_max != self._max_hp or new_def != self._last_defense:
            self._hp = safe_hp
            self._max_hp = safe_max
            self._defense_override = defense
            self._last_defense = new_def
            self._dirty_sections.add("health")

    def update_position(self, x: float, y: float, z: float, biome_name: str = "") -> None:
        """Integer-quantizes coordinates so sub-block motion never triggers HUD redraws."""
        key = (int(math.floor(x)), int(math.floor(y)), int(math.floor(z)), biome_name)
        if key != self._pos_key:
            self._pos_key = key
            self._dirty_sections.add("coords")

    def update_time_label(self, label: str) -> None:
        if label != self._time_label:
            self._time_label = label
            self._dirty_sections.add("time")

    def update_debug_stats(
        self,
        fps: float,
        rendered_chunks: int,
        total_chunks: int,
    ) -> None:
        if not self.config.show_debug_hud:
            return
        key = (int(round(fps)), int(rendered_chunks), int(total_chunks))
        if key != self._debug_key:
            self._debug_key = key
            self._dirty_sections.add("debug")

    def set_inventory_open(self, is_open: bool) -> None:
        if is_open == self._inventory_open:
            return
        self._inventory_open = is_open
        if not is_open and self._cursor_stack is not None:
            # Return any held cursor stack to inventory so closing the UI never drops items
            leftover = self.inventory.add_item(
                self._cursor_stack.item_id, self._cursor_stack.count
            )
            self._cursor_stack = (
                ItemStack(self._cursor_stack.item_id, leftover) if leftover > 0 else None
            )
            self._dirty_sections.add("hotbar")
        self._dirty_sections.add("inventory")

    def toggle_inventory(self) -> bool:
        self.set_inventory_open(not self._inventory_open)
        return self._inventory_open

    def click_slot(self, slot_index: int, *, right_click: bool = False) -> None:
        """
        Minecraft/Terraria-style click interaction between cursor stack and inventory slot
        (UI-004, INV-006):
          - Empty cursor + filled slot: left picks up all; right splits half onto cursor.
          - Filled cursor + empty slot: left places all; right places 1.
          - Filled cursor + same item: left merges up to max_stack; right places 1 if space.
          - Filled cursor + different item: swaps cursor and slot.
        """
        if not (0 <= slot_index < self.inventory.total_slots):
            raise IndexError(f"Slot index {slot_index} out of range")

        slot = self.inventory.get_slot(slot_index)
        cur = self._cursor_stack

        if cur is None:
            if slot is None:
                return
            if not right_click or slot.count == 1:
                self._cursor_stack = slot
                self.inventory.set_slot(slot_index, None)
            else:
                take = (slot.count + 1) // 2
                rem = slot.count - take
                self._cursor_stack = ItemStack(slot.item_id, take)
                self.inventory.set_slot(
                    slot_index, ItemStack(slot.item_id, rem) if rem > 0 else None
                )
        else:
            if slot is None:
                if not right_click or cur.count == 1:
                    self.inventory.set_slot(slot_index, cur)
                    self._cursor_stack = None
                else:
                    self.inventory.set_slot(slot_index, ItemStack(cur.item_id, 1))
                    self._cursor_stack = ItemStack(cur.item_id, cur.count - 1)
            elif slot.item_id == cur.item_id:
                spec = get_item_def(slot.item_id)
                space = spec.max_stack - slot.count
                if space <= 0:
                    return
                move = 1 if right_click else min(space, cur.count)
                self.inventory.set_slot(slot_index, ItemStack(slot.item_id, slot.count + move))
                rem = cur.count - move
                self._cursor_stack = ItemStack(cur.item_id, rem) if rem > 0 else None
            else:
                # Swap distinct stacks
                self.inventory.set_slot(slot_index, cur)
                self._cursor_stack = slot

        self._dirty_sections.add("inventory")
        if slot_index < self.inventory.hotbar_size:
            self._dirty_sections.add("hotbar")

    def sync(self, *, force: bool = False) -> Optional[HudSnapshot]:
        """
        Returns a fresh HudSnapshot if any section or underlying Inventory/Equipment
        changed since the last sync (or when ``force=True``); otherwise returns None.
        """
        if self.inventory.dirty:
            self.inventory.clear_dirty()
            self._dirty_sections.add("hotbar")
            if self._inventory_open:
                self._dirty_sections.add("inventory")

        if self._defense_override is None and self.equipment is not None:
            cur_def = self.equipment.total_defense()
            if cur_def != self._last_defense:
                self._last_defense = cur_def
                self._dirty_sections.add("health")

        if not self._dirty_sections and not force:
            return None

        changed = tuple(sorted(self._dirty_sections))
        self._dirty_sections.clear()
        self._revision += 1

        sel = self.inventory.selected_slot
        hotbar_views = tuple(
            _stack_to_slot_view(
                i,
                self.inventory.get_slot(i),
                is_selected=(i == sel),
                is_hotbar=True,
            )
            for i in range(self.inventory.hotbar_size)
        )
        sel_stack = self.inventory.selected_stack
        sel_label = get_item_def(sel_stack.item_id).display_name.upper() if sel_stack else "EMPTY"

        bx, by, bz, biome = self._pos_key
        coords_label = f"X:{bx} Y:{by} Z:{bz}" + (f" ({biome})" if biome else "")

        fps_label = ""
        if self.config.show_debug_hud:
            fps, r_chunks, t_chunks = self._debug_key
            fps_label = f"FPS {fps} | Chunks {r_chunks}/{t_chunks}"

        inv_grid = (
            tuple(
                _stack_to_slot_view(
                    i,
                    self.inventory.get_slot(i),
                    is_selected=(i == sel),
                    is_hotbar=(i < self.inventory.hotbar_size),
                )
                for i in range(self.inventory.total_slots)
            )
            if self._inventory_open
            else ()
        )

        cursor_view = (
            _stack_to_slot_view(-1, self._cursor_stack)
            if self._cursor_stack is not None
            else None
        )

        return HudSnapshot(
            health=build_health_view(self._hp, self._max_hp, self._last_defense),
            hotbar=hotbar_views,
            selected_slot=sel,
            selected_label=sel_label,
            coords_label=coords_label,
            time_label=self._time_label,
            fps_label=fps_label,
            inventory_open=self._inventory_open,
            inventory_grid=inv_grid,
            cursor_item=cursor_view,
            changed_sections=changed,
            revision=self._revision,
        )