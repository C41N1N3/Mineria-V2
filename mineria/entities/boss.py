"""
Mineria Multi-Phase Boss Framework, Summoning & Loot Progression
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (BOSS-001 to BOSS-005, PROG-002)

Pure-Python headless boss state machine with original cleanroom bosses
(Abyssal Watcher & Gelatinous Monarch), phase transitions, minion spawning,
summoning preconditions, boss health HUD view, and progression flag unlocks.
"""

from dataclasses import dataclass
import math
import random
from typing import Any, Callable, Dict, Mapping, Optional, Set, Tuple

from mineria.entities.ai import GRAVITY
from mineria.entities.combat import calculate_damage_mitigation
from mineria.inventory.inventory import Inventory
from mineria.inventory.items import ItemCategory, ItemDef, register_item
from mineria.loot.tables import (
    LootContext,
    LootEntry,
    LootPool,
    LootTable,
    register_loot_table,
    roll_loot_table,
)

SolidCheckFn = Callable[[int, int, int], bool]

# Register cleanroom boss summoning items into the shared item registry
register_item(ItemDef("suspicious_lens", "Suspicious Lens", ItemCategory.MATERIAL, max_stack=20))
register_item(ItemDef("royal_gel_crown", "Royal Gel Crown", ItemCategory.MATERIAL, max_stack=20))

# Register dedicated boss loot tables (BOSS-005)
register_loot_table(
    LootTable(
        table_id="boss_abyssal_watcher",
        pools=(
            LootPool(
                entries=(
                    LootEntry("diamond", min_count=2, max_count=4, chance=1.0),
                    LootEntry("gold_ore", min_count=6, max_count=12, chance=1.0),
                    LootEntry("lens", min_count=3, max_count=6, chance=1.0),
                    LootEntry("copper_coin", min_count=25, max_count=50, chance=1.0),
                )
            ),
        ),
    )
)

register_loot_table(
    LootTable(
        table_id="boss_gelatinous_monarch",
        pools=(
            LootPool(
                entries=(
                    LootEntry("gel", min_count=25, max_count=45, chance=1.0),
                    LootEntry("iron_ore", min_count=6, max_count=10, chance=1.0),
                    LootEntry("diamond", min_count=1, max_count=2, chance=1.0),
                    LootEntry("copper_coin", min_count=20, max_count=40, chance=1.0),
                )
            ),
        ),
    )
)


@dataclass(frozen=True, slots=True)
class BossPhase:
    """Stat overrides and attack cadence for a single boss phase (BOSS-002)."""

    phase_index: int
    hp_threshold_ratio: float  # Activates when hp / max_hp <= hp_threshold_ratio
    damage: int
    defense: int
    move_speed: float
    dash_speed: float
    attack_cooldown_s: float
    minion_spawn_key: Optional[str] = None
    minion_interval_s: float = 8.0
    phase_banner: str = ""


@dataclass(frozen=True, slots=True)
class BossSpec:
    """Immutable blueprint for an original Mineria boss encounter (BOSS-001, BOSS-006)."""

    boss_id: str
    display_name: str
    max_hp: int
    is_flying: bool
    requires_night: bool
    summon_item_id: str
    loot_table_id: str
    progression_flag: str
    phases: Tuple[BossPhase, ...]
    knockback_resist: float = 1.0
    foot_offset: float = 1.2


BOSS_SPECS: Dict[str, BossSpec] = {
    "abyssal_watcher": BossSpec(
        boss_id="abyssal_watcher",
        display_name="Abyssal Watcher",
        max_hp=600,
        is_flying=True,
        requires_night=True,
        summon_item_id="suspicious_lens",
        loot_table_id="boss_abyssal_watcher",
        progression_flag="defeated_abyssal_watcher",
        phases=(
            BossPhase(
                phase_index=1,
                hp_threshold_ratio=1.0,
                damage=18,
                defense=10,
                move_speed=6.5,
                dash_speed=16.0,
                attack_cooldown_s=3.0,
                minion_spawn_key="demon_eye",
                minion_interval_s=7.0,
                phase_banner="The Abyssal Watcher has awoken!",
            ),
            BossPhase(
                phase_index=2,
                hp_threshold_ratio=0.5,
                damage=26,
                defense=2,
                move_speed=8.5,
                dash_speed=22.0,
                attack_cooldown_s=1.8,
                minion_spawn_key=None,
                minion_interval_s=0.0,
                phase_banner="The Abyssal Watcher's outer shell shatters!",
            ),
        ),
    ),
    "gelatinous_monarch": BossSpec(
        boss_id="gelatinous_monarch",
        display_name="Gelatinous Monarch",
        max_hp=450,
        is_flying=False,
        requires_night=False,
        summon_item_id="royal_gel_crown",
        loot_table_id="boss_gelatinous_monarch",
        progression_flag="defeated_gelatinous_monarch",
        phases=(
            BossPhase(
                phase_index=1,
                hp_threshold_ratio=1.0,
                damage=16,
                defense=8,
                move_speed=5.5,
                dash_speed=10.0,
                attack_cooldown_s=2.2,
                minion_spawn_key="green_slime",
                minion_interval_s=6.0,
                phase_banner="The Gelatinous Monarch has awoken!",
            ),
            BossPhase(
                phase_index=2,
                hp_threshold_ratio=0.5,
                damage=22,
                defense=6,
                move_speed=7.5,
                dash_speed=12.5,
                attack_cooldown_s=1.3,
                minion_spawn_key="blue_slime",
                minion_interval_s=4.5,
                phase_banner="The Gelatinous Monarch swells with fury!",
            ),
        ),
    ),
}


def get_boss_spec(boss_id: str) -> BossSpec:
    spec = BOSS_SPECS.get(boss_id.strip().lower())
    if spec is None:
        raise KeyError(f"Unknown boss spec: {boss_id!r}")
    return spec


@dataclass(frozen=True, slots=True)
class BossHudView:
    """Read-only HUD boss bar model (BOSS-003)."""

    boss_id: str
    display_name: str
    hp: int
    max_hp: int
    hp_ratio: float
    phase_index: int
    total_phases: int
    active: bool
    banner_text: str


@dataclass(frozen=True, slots=True)
class BossStepResult:
    """Events emitted during a single BossInstance.step() tick."""

    phase_changed_to: Optional[int] = None
    banner_event: Optional[str] = None
    minion_spawns: Tuple[Tuple[str, float, float, float], ...] = ()
    fled: bool = False
    defeated: bool = False
    loot_drops: Tuple[Tuple[str, int], ...] = ()
    unlocked_flag: Optional[str] = None


class BossInstance:
    """Mutable runtime state machine for an active multi-phase boss (BOSS-001, BOSS-002)."""

    __slots__ = (
        "spec",
        "x",
        "y",
        "z",
        "vx",
        "vy",
        "vz",
        "hp",
        "phase_index",
        "state",
        "state_timer",
        "minion_timer",
        "hurt_iframes",
        "grounded",
        "alive",
        "fled",
        "_pending_phase_banner",
        "_loot_resolved",
    )

    def __init__(self, spec: BossSpec, x: float, y: float, z: float) -> None:
        self.spec: BossSpec = spec
        self.x: float = float(x)
        self.y: float = float(y)
        self.z: float = float(z)
        self.vx: float = 0.0
        self.vy: float = 0.0
        self.vz: float = 0.0
        self.hp: int = spec.max_hp
        self.phase_index: int = 1
        self.state: str = "hover" if spec.is_flying else "hop_idle"
        self.state_timer: float = spec.phases[0].attack_cooldown_s
        self.minion_timer: float = spec.phases[0].minion_interval_s
        self.hurt_iframes: float = 0.0
        self.grounded: bool = not spec.is_flying
        self.alive: bool = True
        self.fled: bool = False
        self._pending_phase_banner: Optional[str] = None
        self._loot_resolved: bool = False

    @property
    def current_phase(self) -> BossPhase:
        return self.spec.phases[self.phase_index - 1]

    def hud_view(self) -> BossHudView:
        ratio = max(0.0, min(1.0, self.hp / max(1, self.spec.max_hp)))
        return BossHudView(
            boss_id=self.spec.boss_id,
            display_name=self.spec.display_name,
            hp=self.hp,
            max_hp=self.spec.max_hp,
            hp_ratio=round(ratio, 4),
            phase_index=self.phase_index,
            total_phases=len(self.spec.phases),
            active=self.alive and not self.fled,
            banner_text=self.current_phase.phase_banner,
        )

    def apply_hit(
        self,
        raw_damage: int,
        *,
        is_crit: bool = False,
        difficulty: str = "normal",
    ) -> Tuple[int, bool]:
        """
        Applies Terraria defense mitigation against the active phase's defense,
        triggers phase transitions when HP crosses thresholds, and returns (final_dmg, died).
        """
        if not self.alive or self.fled or self.hurt_iframes > 0.0:
            return (0, False)

        def_factor = 0.75 if difficulty.lower() == "expert" else 0.5
        final_dmg = calculate_damage_mitigation(
            raw_damage, self.current_phase.defense, defense_factor=def_factor
        )
        if is_crit:
            final_dmg = max(1, final_dmg * 2)

        self.hp = max(0, self.hp - final_dmg)
        self.hurt_iframes = 0.2

        # Check multi-phase HP threshold progression
        hp_ratio = self.hp / max(1, self.spec.max_hp)
        for phase in self.spec.phases:
            if phase.phase_index > self.phase_index and hp_ratio <= phase.hp_threshold_ratio:
                self.phase_index = phase.phase_index
                self._pending_phase_banner = phase.phase_banner
                self.state_timer = min(self.state_timer, phase.attack_cooldown_s)

        if self.hp <= 0:
            self.alive = False
            return (final_dmg, True)
        return (final_dmg, False)

    def step(
        self,
        target_x: float,
        target_y: float,
        target_z: float,
        dt: float,
        *,
        is_night: bool,
        solid_fn: Optional[SolidCheckFn] = None,
        rng: Optional[random.Random] = None,
        progression_flags: Optional[Set[str]] = None,
    ) -> BossStepResult:
        """Advances boss AI, phase events, minion spawns, dawn fleeing, and defeat loot."""
        if not self.alive:
            if not self._loot_resolved:
                self._loot_resolved = True
                ctx = LootContext(
                    progression_flags=frozenset(progression_flags or ()),
                    is_night=is_night,
                )
                drops = tuple(
                    (stack.item_id, stack.count)
                    for stack in roll_loot_table(self.spec.loot_table_id, context=ctx, rng=rng)
                )
                return BossStepResult(
                    banner_event=f"{self.spec.display_name} has been defeated!",
                    defeated=True,
                    loot_drops=drops,
                    unlocked_flag=self.spec.progression_flag,
                )
            return BossStepResult(defeated=True)

        if self.fled or dt <= 0.0:
            return BossStepResult(fled=self.fled)

        dt = min(dt, 0.1)
        if self.hurt_iframes > 0.0:
            self.hurt_iframes = max(0.0, self.hurt_iframes - dt)

        phase = self.current_phase
        phase_changed: Optional[int] = None
        banner: Optional[str] = None
        if self._pending_phase_banner is not None:
            phase_changed = self.phase_index
            banner = self._pending_phase_banner
            self._pending_phase_banner = None

        # Nocturnal boss flees upward at dawn
        if self.spec.requires_night and not is_night:
            self.state = "flee"
            self.vx *= max(0.0, 1.0 - 4.0 * dt)
            self.vz *= max(0.0, 1.0 - 4.0 * dt)
            self.vy = 14.0
            self.x += self.vx * dt
            self.y += self.vy * dt
            self.z += self.vz * dt
            if self.y - target_y > 32.0:
                self.fled = True
                return BossStepResult(
                    banner_event=f"{self.spec.display_name} fled into the dawn sky.",
                    fled=True,
                )
            return BossStepResult(phase_changed_to=phase_changed, banner_event=banner)

        # Minion spawning timer
        minions = []
        if phase.minion_spawn_key and phase.minion_interval_s > 0.0:
            self.minion_timer -= dt
            if self.minion_timer <= 0.0:
                self.minion_timer = phase.minion_interval_s
                minions.append((phase.minion_spawn_key, self.x, self.y, self.z))

        # Archetype movement & attack state machine
        self.state_timer -= dt
        dx = target_x - self.x
        dy = (target_y + (5.5 if self.spec.is_flying else 0.0)) - self.y
        dz = target_z - self.z

        if self.spec.is_flying:
            if self.state == "hover":
                mag = math.sqrt(dx * dx + dy * dy + dz * dz)
                if mag > 1e-4:
                    blend = min(1.0, 6.0 * dt)
                    self.vx += ((dx / mag) * phase.move_speed - self.vx) * blend
                    self.vy += ((dy / mag) * phase.move_speed - self.vy) * blend
                    self.vz += ((dz / mag) * phase.move_speed - self.vz) * blend
                if self.state_timer <= 0.0:
                    # Launch high-speed dash directly through player position
                    tdy = (target_y + 1.2) - self.y
                    tmag = math.sqrt(dx * dx + tdy * tdy + dz * dz)
                    if tmag > 1e-4:
                        self.vx = (dx / tmag) * phase.dash_speed
                        self.vy = (tdy / tmag) * phase.dash_speed
                        self.vz = (dz / tmag) * phase.dash_speed
                    self.state = "dash"
                    self.state_timer = 0.65
            elif self.state == "dash":
                if self.state_timer <= 0.0:
                    self.state = "hover"
                    self.state_timer = phase.attack_cooldown_s

            self.x += self.vx * dt
            self.y += self.vy * dt
            self.z += self.vz * dt
        else:
            # Grounded leaping boss (Gelatinous Monarch)
            if self.grounded:
                damp = max(0.0, 1.0 - 8.0 * dt)
                self.vx *= damp
                self.vz *= damp
                if self.state_timer <= 0.0:
                    hdist = math.hypot(dx, dz)
                    if hdist > 1e-4:
                        self.vx = (dx / hdist) * phase.move_speed
                        self.vz = (dz / hdist) * phase.move_speed
                    self.vy = phase.dash_speed
                    self.grounded = False
                    self.state = "leap"
                    self.state_timer = phase.attack_cooldown_s

            self.vy -= GRAVITY * dt
            next_x = self.x + self.vx * dt
            next_y = self.y + self.vy * dt
            next_z = self.z + self.vz * dt

            if solid_fn is not None:
                foot_y = int(math.floor(next_y - self.spec.foot_offset))
                if self.vy <= 0.0 and solid_fn(int(math.floor(next_x)), foot_y, int(math.floor(next_z))):
                    next_y = foot_y + 1.0 + self.spec.foot_offset
                    self.vy = 0.0
                    self.grounded = True
                    self.state = "hop_idle"
                else:
                    self.grounded = False

            self.x = next_x
            self.y = next_y
            self.z = next_z

        return BossStepResult(
            phase_changed_to=phase_changed,
            banner_event=banner,
            minion_spawns=tuple(minions),
        )


class BossEncounterManager:
    """
    Coordinates boss summoning rules, single-active-boss enforcement,
    and world boss progression flags (BOSS-004, BOSS-005, PROG-002).
    """

    __slots__ = ("active_boss", "defeated_flags")

    def __init__(self, defeated_flags: Optional[Set[str]] = None) -> None:
        self.active_boss: Optional[BossInstance] = None
        self.defeated_flags: Set[str] = set(defeated_flags or ())

    def has_defeated(self, boss_id: str) -> bool:
        spec = get_boss_spec(boss_id)
        return spec.progression_flag in self.defeated_flags

    def can_summon(
        self,
        boss_id: str,
        *,
        is_night: bool,
        difficulty: str = "normal",
    ) -> Tuple[bool, str]:
        if difficulty.lower() == "peaceful":
            return (False, "Cannot summon bosses on Peaceful difficulty.")
        if self.active_boss is not None and self.active_boss.alive and not self.active_boss.fled:
            return (False, f"{self.active_boss.spec.display_name} is already active.")
        spec = get_boss_spec(boss_id)
        if spec.requires_night and not is_night:
            return (False, f"{spec.display_name} can only be summoned at night.")
        return (True, "OK")

    def summon(
        self,
        boss_id: str,
        player_pos: Tuple[float, float, float],
        *,
        is_night: bool,
        inventory: Optional[Inventory] = None,
        consume_item: bool = False,
        difficulty: str = "normal",
    ) -> Tuple[Optional[BossInstance], str]:
        """Validates conditions, optionally consumes summon item transactionally, and spawns boss."""
        ok, reason = self.can_summon(boss_id, is_night=is_night, difficulty=difficulty)
        if not ok:
            return (None, reason)

        spec = get_boss_spec(boss_id)
        if consume_item:
            if inventory is None or not inventory.has_item(spec.summon_item_id, 1):
                return (None, f"Requires {spec.summon_item_id} to summon {spec.display_name}.")
            inventory.remove_item(spec.summon_item_id, 1, require_all=True)

        px, py, pz = player_pos
        spawn_y = py + (10.0 if spec.is_flying else 2.0)
        boss = BossInstance(spec, px + 18.0, spawn_y, pz)
        self.active_boss = boss
        return (boss, spec.phases[0].phase_banner)

    def step(
        self,
        player_pos: Tuple[float, float, float],
        dt: float,
        *,
        is_night: bool,
        solid_fn: Optional[SolidCheckFn] = None,
        rng: Optional[random.Random] = None,
    ) -> Optional[BossStepResult]:
        if self.active_boss is None:
            return None
        px, py, pz = player_pos
        res = self.active_boss.step(
            px,
            py,
            pz,
            dt,
            is_night=is_night,
            solid_fn=solid_fn,
            rng=rng,
            progression_flags=self.defeated_flags,
        )
        if res.unlocked_flag:
            self.defeated_flags.add(res.unlocked_flag)
        if res.defeated or res.fled:
            self.active_boss = None
        return res

    def to_dict(self) -> Dict[str, Any]:
        return {"defeated_flags": sorted(self.defeated_flags)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "BossEncounterManager":
        flags = data.get("defeated_flags", ())
        return cls(defeated_flags=set(flags) if isinstance(flags, (list, set, tuple)) else set())