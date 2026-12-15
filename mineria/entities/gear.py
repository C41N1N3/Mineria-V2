"""
Mineria Weapon Tiers, Armor Sets & Equipment Loadout
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (COMBAT-006..008, COMBAT-011, INV-004)

Pure-Python headless weapon specs (sword/tool tiers with swing timing & crit rates),
armor pieces with Terraria-style full-set defense bonuses, and JSON-serializable
EquipmentLoadout for SAVE-002 integration.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Mapping, Optional, Tuple

from mineria.inventory.items import (
    ITEM_REGISTRY,
    ItemCategory,
    ItemDef,
    normalize_item_id,
    register_item,
)


class DamageType(str, Enum):
    MELEE = "melee"
    RANGED = "ranged"
    CONTACT = "contact"
    FALL = "fall"
    TRUE = "true"


class ArmorSlot(str, Enum):
    HELMET = "helmet"
    CHESTPLATE = "chestplate"
    LEGGINGS = "leggings"


@dataclass(frozen=True, slots=True)
class WeaponSpec:
    """Immutable weapon/tool combat stats and attack cadence (COMBAT-007, COMBAT-008)."""

    item_id: str
    damage: int
    damage_type: DamageType = DamageType.MELEE
    use_time: float = 0.40
    knockback: float = 5.5
    crit_chance: float = 0.04
    crit_multiplier: float = 1.5
    reach: float = 4.8

    def __post_init__(self) -> None:
        if self.damage < 1:
            raise ValueError(f"damage must be >= 1, got {self.damage}")
        if self.use_time <= 0.0:
            raise ValueError(f"use_time must be > 0, got {self.use_time}")
        if not (0.0 <= self.crit_chance <= 1.0):
            raise ValueError(f"crit_chance must be in [0.0, 1.0], got {self.crit_chance}")


@dataclass(frozen=True, slots=True)
class ArmorSpec:
    """Immutable armor piece definition (COMBAT-011)."""

    item_id: str
    slot: ArmorSlot
    defense: int
    set_name: str
    knockback_resist: float = 0.0

    def __post_init__(self) -> None:
        if self.defense < 0:
            raise ValueError(f"defense must be >= 0, got {self.defense}")
        if not (0.0 <= self.knockback_resist <= 1.0):
            raise ValueError(f"knockback_resist must be in [0.0, 1.0], got {self.knockback_resist}")


UNARMED_WEAPON = WeaponSpec(
    item_id="unarmed",
    damage=6,
    damage_type=DamageType.MELEE,
    use_time=0.45,
    knockback=4.0,
    crit_chance=0.04,
    crit_multiplier=1.5,
    reach=4.2,
)

WEAPON_SPECS: Dict[str, WeaponSpec] = {
    spec.item_id: spec
    for spec in (
        # Sword progression tiers (COMBAT-008)
        WeaponSpec("wooden_sword", damage=14, use_time=0.42, knockback=5.5, crit_chance=0.06, reach=4.8),
        WeaponSpec("stone_sword", damage=18, use_time=0.40, knockback=6.0, crit_chance=0.08, reach=4.8),
        WeaponSpec("iron_sword", damage=24, use_time=0.36, knockback=6.5, crit_chance=0.10, reach=5.0),
        WeaponSpec("diamond_sword", damage=32, use_time=0.32, knockback=7.0, crit_chance=0.15, reach=5.2),
        # Tool combat fallback stats
        WeaponSpec("wooden_pickaxe", damage=4, use_time=0.45, knockback=3.5, crit_chance=0.04, reach=4.5),
        WeaponSpec("stone_pickaxe", damage=6, use_time=0.44, knockback=4.0, crit_chance=0.04, reach=4.5),
        WeaponSpec("iron_pickaxe", damage=8, use_time=0.42, knockback=4.5, crit_chance=0.04, reach=4.5),
        WeaponSpec("diamond_pickaxe", damage=10, use_time=0.40, knockback=5.0, crit_chance=0.05, reach=4.5),
        WeaponSpec("wooden_axe", damage=5, use_time=0.48, knockback=4.5, crit_chance=0.04, reach=4.5),
        WeaponSpec("stone_axe", damage=7, use_time=0.46, knockback=5.0, crit_chance=0.05, reach=4.5),
        WeaponSpec("wooden_shovel", damage=3, use_time=0.45, knockback=3.0, crit_chance=0.04, reach=4.5),
        WeaponSpec("stone_shovel", damage=4, use_time=0.44, knockback=3.5, crit_chance=0.04, reach=4.5),
    )
}

ARMOR_SET_BONUSES: Dict[str, int] = {
    "wood": 1,
    "iron": 2,
    "gold": 3,
    "diamond": 4,
}

ARMOR_SPECS: Dict[str, ArmorSpec] = {
    spec.item_id: spec
    for spec in (
        # Wood set (total 4 + 1 set bonus = 5 DEF)
        ArmorSpec("wooden_helmet", ArmorSlot.HELMET, defense=1, set_name="wood"),
        ArmorSpec("wooden_chestplate", ArmorSlot.CHESTPLATE, defense=2, set_name="wood"),
        ArmorSpec("wooden_leggings", ArmorSlot.LEGGINGS, defense=1, set_name="wood"),
        # Iron set (total 12 + 2 set bonus = 14 DEF)
        ArmorSpec("iron_helmet", ArmorSlot.HELMET, defense=3, set_name="iron", knockback_resist=0.05),
        ArmorSpec("iron_chestplate", ArmorSlot.CHESTPLATE, defense=5, set_name="iron", knockback_resist=0.10),
        ArmorSpec("iron_leggings", ArmorSlot.LEGGINGS, defense=4, set_name="iron", knockback_resist=0.05),
        # Gold set (total 15 + 3 set bonus = 18 DEF)
        ArmorSpec("gold_helmet", ArmorSlot.HELMET, defense=4, set_name="gold", knockback_resist=0.05),
        ArmorSpec("gold_chestplate", ArmorSlot.CHESTPLATE, defense=6, set_name="gold", knockback_resist=0.10),
        ArmorSpec("gold_leggings", ArmorSlot.LEGGINGS, defense=5, set_name="gold", knockback_resist=0.05),
        # Diamond set (total 20 + 4 set bonus = 24 DEF)
        ArmorSpec("diamond_helmet", ArmorSlot.HELMET, defense=6, set_name="diamond", knockback_resist=0.10),
        ArmorSpec("diamond_chestplate", ArmorSlot.CHESTPLATE, defense=8, set_name="diamond", knockback_resist=0.15),
        ArmorSpec("diamond_leggings", ArmorSlot.LEGGINGS, defense=6, set_name="diamond", knockback_resist=0.10),
    )
}

# Register armor items into ITEM_REGISTRY so they can live in Inventory slots cleanly
for _armor in ARMOR_SPECS.values():
    if _armor.item_id not in ITEM_REGISTRY:
        register_item(
            ItemDef(
                item_id=_armor.item_id,
                display_name=_armor.item_id.replace("_", " ").title(),
                category=ItemCategory.MATERIAL,
                max_stack=1,
                defense=_armor.defense,
            )
        )


def get_weapon_spec(item_id: Optional[str]) -> WeaponSpec:
    """Returns WeaponSpec for `item_id`, falling back to UNARMED_WEAPON if None or non-weapon."""
    if not item_id:
        return UNARMED_WEAPON
    cid = normalize_item_id(item_id)
    return WEAPON_SPECS.get(cid, UNARMED_WEAPON)


def get_armor_spec(item_id: Optional[str]) -> Optional[ArmorSpec]:
    """Returns ArmorSpec for `item_id`, or None if not an armor piece."""
    if not item_id:
        return None
    cid = normalize_item_id(item_id)
    return ARMOR_SPECS.get(cid)


class EquipmentLoadout:
    """Tracks equipped armor slots, full-set bonuses, and defense/knockback totals (COMBAT-011, INV-004)."""

    __slots__ = ("_slots", "_dirty")

    def __init__(self) -> None:
        self._slots: Dict[ArmorSlot, Optional[str]] = {
            ArmorSlot.HELMET: None,
            ArmorSlot.CHESTPLATE: None,
            ArmorSlot.LEGGINGS: None,
        }
        self._dirty: bool = True

    @property
    def dirty(self) -> bool:
        return self._dirty

    def clear_dirty(self) -> None:
        self._dirty = False

    def equip(self, item_id: str) -> Optional[str]:
        """Equips an armor piece into its matching slot, returning the previously equipped item_id."""
        spec = get_armor_spec(item_id)
        if spec is None:
            raise ValueError(f"Item {item_id!r} is not an equippable armor piece")
        previous = self._slots[spec.slot]
        self._slots[spec.slot] = spec.item_id
        self._dirty = True
        return previous

    def unequip(self, slot: ArmorSlot) -> Optional[str]:
        previous = self._slots[slot]
        if previous is not None:
            self._slots[slot] = None
            self._dirty = True
        return previous

    def get_equipped(self, slot: ArmorSlot) -> Optional[ArmorSpec]:
        cid = self._slots[slot]
        return ARMOR_SPECS.get(cid) if cid is not None else None

    def active_set_bonus(self) -> Tuple[Optional[str], int]:
        """Returns `(set_name, bonus_defense)` if all 3 armor slots belong to the same set."""
        specs = [self.get_equipped(s) for s in (ArmorSlot.HELMET, ArmorSlot.CHESTPLATE, ArmorSlot.LEGGINGS)]
        if any(sp is None for sp in specs):
            return None, 0
        set_names = {sp.set_name for sp in specs if sp is not None}
        if len(set_names) == 1:
            name = next(iter(set_names))
            return name, ARMOR_SET_BONUSES.get(name, 0)
        return None, 0

    def total_defense(self, base_defense: int = 0) -> int:
        piece_def = sum(
            sp.defense
            for s in (ArmorSlot.HELMET, ArmorSlot.CHESTPLATE, ArmorSlot.LEGGINGS)
            if (sp := self.get_equipped(s)) is not None
        )
        _, set_bonus = self.active_set_bonus()
        return max(0, int(base_defense) + piece_def + set_bonus)

    def total_knockback_resist(self, base_resist: float = 0.0) -> float:
        piece_kb = sum(
            sp.knockback_resist
            for s in (ArmorSlot.HELMET, ArmorSlot.CHESTPLATE, ArmorSlot.LEGGINGS)
            if (sp := self.get_equipped(s)) is not None
        )
        return max(0.0, min(1.0, float(base_resist) + piece_kb))

    def to_dict(self) -> Dict[str, Optional[str]]:
        return {slot.value: item_id for slot, item_id in self._slots.items()}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "EquipmentLoadout":
        loadout = cls()
        for slot in (ArmorSlot.HELMET, ArmorSlot.CHESTPLATE, ArmorSlot.LEGGINGS):
            raw = data.get(slot.value)
            if raw is not None:
                spec = get_armor_spec(str(raw))
                if spec is None or spec.slot != slot:
                    raise ValueError(f"Invalid armor item {raw!r} for slot {slot.value!r}")
                loadout._slots[slot] = spec.item_id
        loadout._dirty = True
        return loadout