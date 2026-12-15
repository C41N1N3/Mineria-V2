"""
Mineria Combat Attack Resolution, Swing Cooldowns & Invulnerability Frames
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (COMBAT-004..COMBAT-007)

Pure-Python headless combat resolver combining Terraria flat-defense mitigation,
damage types, critical hit rolls, weapon swing timing, and i-frame tracking.
"""

from dataclasses import dataclass
import random
from typing import Optional, Tuple

from mineria.entities.combat import calculate_damage_mitigation, calculate_knockback
from mineria.entities.gear import DamageType, WeaponSpec


class InvulnerabilityTracker:
    """Frame-rate-independent invulnerability window tracker (COMBAT-004)."""

    __slots__ = ("default_duration", "remaining")

    def __init__(self, default_duration: float = 0.65) -> None:
        if default_duration < 0.0:
            raise ValueError(f"default_duration must be >= 0, got {default_duration}")
        self.default_duration: float = float(default_duration)
        self.remaining: float = 0.0

    @property
    def is_invulnerable(self) -> bool:
        return self.remaining > 0.0

    def trigger(self, duration: Optional[float] = None) -> None:
        d = self.default_duration if duration is None else float(duration)
        if d > self.remaining:
            self.remaining = d

    def tick(self, dt: float) -> None:
        if dt > 0.0 and self.remaining > 0.0:
            self.remaining = max(0.0, self.remaining - dt)

    def reset(self) -> None:
        self.remaining = 0.0


class AttackCooldown:
    """Weapon swing timing & attack cadence gate (COMBAT-007)."""

    __slots__ = ("remaining", "last_duration")

    def __init__(self) -> None:
        self.remaining: float = 0.0
        self.last_duration: float = 0.0

    @property
    def ready(self) -> bool:
        return self.remaining <= 0.0

    @property
    def progress(self) -> float:
        """Returns 1.0 when ready to attack, or elapsed fraction in [0.0, 1.0) while cooling down."""
        if self.remaining <= 0.0 or self.last_duration <= 0.0:
            return 1.0
        return max(0.0, min(1.0, 1.0 - (self.remaining / self.last_duration)))

    def trigger(self, use_time: float) -> bool:
        """Starts cooldown for `use_time` seconds if ready; returns False if still cooling down."""
        if not self.ready:
            return False
        dur = max(0.0, float(use_time))
        self.last_duration = dur
        self.remaining = dur
        return True

    def tick(self, dt: float) -> None:
        if dt > 0.0 and self.remaining > 0.0:
            self.remaining = max(0.0, self.remaining - dt)


@dataclass(frozen=True, slots=True)
class HitResult:
    """Immutable outcome of resolving a single attack against a target."""

    applied: bool
    damage: int
    is_crit: bool
    damage_type: DamageType
    knockback: Tuple[float, float, float]
    reason: str = "ok"


def resolve_attack(
    raw_damage: int,
    target_defense: int,
    kb_direction: Tuple[float, float, float],
    kb_force: float,
    target_kb_resist: float = 0.0,
    *,
    damage_type: DamageType = DamageType.MELEE,
    defense_factor: float = 0.5,
    crit_chance: float = 0.0,
    crit_multiplier: float = 1.5,
    iframes: Optional[InvulnerabilityTracker] = None,
    rng: Optional[random.Random] = None,
) -> HitResult:
    """
    Resolves an attack with i-frame gating (COMBAT-004), damage-type mitigation
    (COMBAT-006), critical hit rolls (COMBAT-005), and knockback resistance.
    """
    if iframes is not None and iframes.is_invulnerable:
        return HitResult(
            applied=False,
            damage=0,
            is_crit=False,
            damage_type=damage_type,
            knockback=(0.0, 0.0, 0.0),
            reason="invulnerable",
        )

    if damage_type == DamageType.TRUE:
        mitigated = max(1, int(raw_damage))
    else:
        mitigated = calculate_damage_mitigation(
            raw_damage, target_defense, defense_factor=defense_factor
        )

    r = rng if rng is not None else random
    is_crit = (crit_chance > 0.0) and (crit_chance >= 1.0 or r.random() < crit_chance)
    final_damage = max(1, int(mitigated * crit_multiplier)) if is_crit else mitigated

    kb_vec = calculate_knockback(kb_direction, kb_force, target_kb_resist)

    if iframes is not None:
        iframes.trigger()

    return HitResult(
        applied=True,
        damage=final_damage,
        is_crit=is_crit,
        damage_type=damage_type,
        knockback=kb_vec,
        reason="ok",
    )


def resolve_weapon_attack(
    weapon: WeaponSpec,
    target_defense: int,
    kb_direction: Tuple[float, float, float],
    target_kb_resist: float = 0.0,
    *,
    defense_factor: float = 0.5,
    bonus_crit_chance: float = 0.0,
    iframes: Optional[InvulnerabilityTracker] = None,
    rng: Optional[random.Random] = None,
) -> HitResult:
    """Convenience wrapper resolving an attack directly from a WeaponSpec."""
    total_crit = max(0.0, min(1.0, weapon.crit_chance + bonus_crit_chance))
    return resolve_attack(
        raw_damage=weapon.damage,
        target_defense=target_defense,
        kb_direction=kb_direction,
        kb_force=weapon.knockback,
        target_kb_resist=target_kb_resist,
        damage_type=weapon.damage_type,
        defense_factor=defense_factor,
        crit_chance=total_crit,
        crit_multiplier=weapon.crit_multiplier,
        iframes=iframes,
        rng=rng,
    )