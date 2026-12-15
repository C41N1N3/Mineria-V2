"""
Mineria Data-Driven Loot Tables & Quantity/Chance Roll Engine
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (REG-007, LOOT-001..LOOT-004, LOOT-006)

Pure-Python headless loot table definitions supporting independent chance rolls,
weighted pool draws, inclusive quantity ranges, contextual conditions (day/night,
depth, progression flags), and deterministic seeded RNG evaluation.
"""

from dataclasses import dataclass, field
import random
from typing import Dict, FrozenSet, List, Optional, Tuple, Union

from mineria.inventory.items import get_item_def, normalize_item_id


@dataclass(frozen=True, slots=True)
class LootContext:
    """Runtime context passed when evaluating conditional loot entries (LOOT-002, LOOT-006)."""

    is_night: bool = False
    y_level: Optional[int] = None
    progression_flags: FrozenSet[str] = field(default_factory=frozenset)
    luck: float = 0.0


@dataclass(frozen=True, slots=True)
class LootCondition:
    """Optional predicate gating a LootEntry or LootPool (LOOT-002, LOOT-006)."""

    is_night: Optional[bool] = None
    required_flags: Tuple[str, ...] = ()
    min_depth_y: Optional[int] = None
    max_depth_y: Optional[int] = None

    def matches(self, ctx: LootContext) -> bool:
        if self.is_night is not None and ctx.is_night != self.is_night:
            return False
        if self.required_flags:
            for flag in self.required_flags:
                if flag not in ctx.progression_flags:
                    return False
        if self.min_depth_y is not None:
            if ctx.y_level is None or ctx.y_level < self.min_depth_y:
                return False
        if self.max_depth_y is not None:
            if ctx.y_level is None or ctx.y_level > self.max_depth_y:
                return False
        return True


@dataclass(frozen=True, slots=True)
class LootEntry:
    """Single item drop rule with quantity range (LOOT-003) and chance/weight (LOOT-004)."""

    item_id: str
    min_count: int = 1
    max_count: int = 1
    chance: float = 1.0
    weight: int = 1
    condition: Optional[LootCondition] = None

    def __post_init__(self) -> None:
        cid = normalize_item_id(self.item_id)
        get_item_def(cid)
        object.__setattr__(self, "item_id", cid)

        if self.min_count < 1 or self.max_count < self.min_count:
            raise ValueError(
                f"Invalid quantity range [{self.min_count}, {self.max_count}] for {cid!r}"
            )
        if not (0.0 < self.chance <= 1.0):
            raise ValueError(f"chance must be in (0.0, 1.0], got {self.chance}")
        if self.weight < 1:
            raise ValueError(f"weight must be >= 1, got {self.weight}")


@dataclass(frozen=True, slots=True)
class LootPool:
    """Collection of LootEntry rules rolled in 'independent' or 'weighted' mode."""

    entries: Tuple[LootEntry, ...]
    rolls: int = 1
    mode: str = "independent"
    condition: Optional[LootCondition] = None

    def __post_init__(self) -> None:
        if self.rolls < 1:
            raise ValueError(f"rolls must be >= 1, got {self.rolls}")
        if self.mode not in ("independent", "weighted"):
            raise ValueError(f"mode must be 'independent' or 'weighted', got {self.mode!r}")
        if not self.entries:
            raise ValueError("LootPool must contain at least one LootEntry")
        object.__setattr__(self, "entries", tuple(self.entries))


@dataclass(frozen=True, slots=True)
class LootDrop:
    """Resolved item drop produced by rolling a LootTable."""

    item_id: str
    count: int


_DEFAULT_CONTEXT = LootContext()


@dataclass(frozen=True, slots=True)
class LootTable:
    """Immutable loot table containing one or more LootPools (LOOT-001)."""

    table_id: str
    pools: Tuple[LootPool, ...]

    def __post_init__(self) -> None:
        if not self.table_id or not isinstance(self.table_id, str):
            raise ValueError("table_id must be a non-empty string")
        object.__setattr__(self, "pools", tuple(self.pools))

    def roll(
        self,
        rng: Optional[random.Random] = None,
        context: Optional[LootContext] = None,
    ) -> List[LootDrop]:
        """Evaluates all eligible pools and returns aggregated LootDrop instances."""
        r = rng if rng is not None else random
        ctx = context if context is not None else _DEFAULT_CONTEXT
        luck_bonus = max(0.0, min(1.0, ctx.luck))

        totals: Dict[str, int] = {}

        for pool in self.pools:
            if pool.condition is not None and not pool.condition.matches(ctx):
                continue

            eligible = [
                e for e in pool.entries if e.condition is None or e.condition.matches(ctx)
            ]
            if not eligible:
                continue

            if pool.mode == "independent":
                for _ in range(pool.rolls):
                    for entry in eligible:
                        eff_chance = min(1.0, entry.chance + luck_bonus * (1.0 - entry.chance))
                        if eff_chance >= 1.0 or r.random() < eff_chance:
                            qty = (
                                entry.min_count
                                if entry.min_count == entry.max_count
                                else r.randint(entry.min_count, entry.max_count)
                            )
                            totals[entry.item_id] = totals.get(entry.item_id, 0) + qty
            else:
                total_weight = sum(e.weight for e in eligible)
                for _ in range(pool.rolls):
                    pick = r.randrange(total_weight)
                    acc = 0
                    chosen = eligible[-1]
                    for entry in eligible:
                        acc += entry.weight
                        if pick < acc:
                            chosen = entry
                            break
                    eff_chance = min(1.0, chosen.chance + luck_bonus * (1.0 - chosen.chance))
                    if eff_chance >= 1.0 or r.random() < eff_chance:
                        qty = (
                            chosen.min_count
                            if chosen.min_count == chosen.max_count
                            else r.randint(chosen.min_count, chosen.max_count)
                        )
                        totals[chosen.item_id] = totals.get(chosen.item_id, 0) + qty

        return [LootDrop(item_id=iid, count=cnt) for iid, cnt in totals.items()]


LOOT_TABLE_REGISTRY: Dict[str, LootTable] = {}


def register_loot_table(table: LootTable) -> LootTable:
    """Registers a LootTable in LOOT_TABLE_REGISTRY (REG-007)."""
    LOOT_TABLE_REGISTRY[table.table_id] = table
    return table


def get_loot_table(table_id: str) -> LootTable:
    """Returns a registered LootTable by ID, raising KeyError if unknown."""
    table = LOOT_TABLE_REGISTRY.get(table_id)
    if table is None:
        raise KeyError(f"Unknown loot table_id: {table_id!r}")
    return table


def roll_loot_table(
    table_id: str,
    rng: Optional[random.Random] = None,
    context: Optional[LootContext] = None,
) -> List[LootDrop]:
    """Convenience helper to look up and roll a registered loot table."""
    return get_loot_table(table_id).roll(rng=rng, context=context)


_MOB_KEY_TO_TABLE: Dict[Union[int, str], str] = {
    -3: "mob:green_slime",
    "green_slime": "mob:green_slime",
    "green slime": "mob:green_slime",
    1: "mob:blue_slime",
    "blue_slime": "mob:blue_slime",
    "blue slime": "mob:blue_slime",
    2: "mob:demon_eye",
    "demon_eye": "mob:demon_eye",
    "demon eye": "mob:demon_eye",
    3: "mob:zombie",
    "zombie": "mob:zombie",
}


def mob_loot_table_id(mob_name_or_net_id: Union[int, str]) -> Optional[str]:
    """Resolves a MobSpec net_id or name to its registered loot table ID."""
    if isinstance(mob_name_or_net_id, int):
        return _MOB_KEY_TO_TABLE.get(mob_name_or_net_id)
    return _MOB_KEY_TO_TABLE.get(mob_name_or_net_id.strip().lower())


# Built-in Terraria-inspired enemy loot tables matching active MobSpec roster
_BUILTIN_TABLES: Tuple[LootTable, ...] = (
    LootTable(
        table_id="mob:green_slime",
        pools=(
            LootPool(
                entries=(
                    LootEntry("gel", min_count=1, max_count=2, chance=1.0),
                    LootEntry("copper_coin", min_count=1, max_count=3, chance=0.5),
                ),
            ),
        ),
    ),
    LootTable(
        table_id="mob:blue_slime",
        pools=(
            LootPool(
                entries=(
                    LootEntry("gel", min_count=1, max_count=3, chance=1.0),
                    LootEntry("copper_coin", min_count=2, max_count=5, chance=0.75),
                ),
            ),
        ),
    ),
    LootTable(
        table_id="mob:demon_eye",
        pools=(
            LootPool(
                entries=(
                    LootEntry("lens", min_count=1, max_count=1, chance=0.333),
                    LootEntry("copper_coin", min_count=5, max_count=10, chance=1.0),
                ),
            ),
        ),
    ),
    LootTable(
        table_id="mob:zombie",
        pools=(
            LootPool(
                entries=(
                    LootEntry("copper_coin", min_count=5, max_count=12, chance=1.0),
                    LootEntry("iron_ore", min_count=1, max_count=1, chance=0.10, condition=LootCondition(is_night=True)),
                    LootEntry("coal", min_count=1, max_count=2, chance=0.20),
                ),
            ),
        ),
    ),
)

for _table in _BUILTIN_TABLES:
    register_loot_table(_table)