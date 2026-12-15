"""
Mineria Headless Enemy Specs & Terraria-Style Mob AI
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (AI-003, AI-004, AI-005)

Pure-Python mob roster (Green Slime, Blue Slime, Demon Eye, Zombie), combat hit
integration via mineria.entities.combat, and deterministic kinematic AI steppers.
"""

from dataclasses import dataclass
import math
import random
from typing import Callable, Dict, Optional, Tuple

from mineria.entities.combat import (
    calculate_damage_mitigation,
    calculate_knockback,
)

SolidCheckFn = Callable[[int, int, int], bool]

GRAVITY: float = 24.0
DEFAULT_HURT_IFRAMES: float = 0.25


@dataclass(frozen=True, slots=True)
class MobSpec:
    """Immutable stat and behavior blueprint for an enemy archetype."""

    key: str
    net_id: int
    name: str
    max_hp: int
    damage: int
    defense: int
    knockback_resist: float
    ai_style: str  # "slime" | "demon_eye" | "zombie"
    loot_table_id: str
    move_speed: float
    jump_speed: float
    foot_offset: float = 0.5
    is_flying: bool = False
    nocturnal: bool = False


MOB_SPECS: Dict[str, MobSpec] = {
    "green_slime": MobSpec(
        key="green_slime",
        net_id=-3,
        name="Green Slime",
        max_hp=14,
        damage=6,
        defense=0,
        knockback_resist=0.0,
        ai_style="slime",
        loot_table_id="green_slime",
        move_speed=4.2,
        jump_speed=8.0,
        foot_offset=0.45,
    ),
    "blue_slime": MobSpec(
        key="blue_slime",
        net_id=1,
        name="Blue Slime",
        max_hp=25,
        damage=7,
        defense=2,
        knockback_resist=0.2,
        ai_style="slime",
        loot_table_id="blue_slime",
        move_speed=4.8,
        jump_speed=8.6,
        foot_offset=0.55,
    ),
    "demon_eye": MobSpec(
        key="demon_eye",
        net_id=2,
        name="Demon Eye",
        max_hp=60,
        damage=18,
        defense=2,
        knockback_resist=0.2,
        ai_style="demon_eye",
        loot_table_id="demon_eye",
        move_speed=5.8,
        jump_speed=0.0,
        foot_offset=0.5,
        is_flying=True,
        nocturnal=True,
    ),
    "zombie": MobSpec(
        key="zombie",
        net_id=3,
        name="Zombie",
        max_hp=45,
        damage=14,
        defense=6,
        knockback_resist=0.5,
        ai_style="zombie",
        loot_table_id="zombie",
        move_speed=3.4,
        jump_speed=8.4,
        foot_offset=0.85,
        nocturnal=True,
    ),
}


def get_mob_spec(key: str) -> MobSpec:
    spec = MOB_SPECS.get(key.strip().lower())
    if spec is None:
        raise KeyError(f"Unknown mob spec: {key!r}")
    return spec


class MobState:
    """Mutable per-instance runtime state for a headless or Ursina-backed mob."""

    __slots__ = (
        "entity_id",
        "spec",
        "x",
        "y",
        "z",
        "vx",
        "vy",
        "vz",
        "hp",
        "grounded",
        "ai_timer",
        "hop_cooldown",
        "hurt_iframes",
        "aggro_active",
        "alive",
    )

    def __init__(
        self,
        entity_id: int,
        spec: MobSpec,
        x: float,
        y: float,
        z: float,
    ) -> None:
        self.entity_id: int = entity_id
        self.spec: MobSpec = spec
        self.x: float = float(x)
        self.y: float = float(y)
        self.z: float = float(z)
        self.vx: float = 0.0
        self.vy: float = 0.0
        self.vz: float = 0.0
        self.hp: int = spec.max_hp
        self.grounded: bool = not spec.is_flying
        self.ai_timer: float = 0.0
        self.hop_cooldown: float = 0.8
        self.hurt_iframes: float = 0.0
        self.aggro_active: bool = spec.nocturnal
        self.alive: bool = True

    def apply_hit(
        self,
        raw_damage: int,
        dir_x: float = 0.0,
        dir_z: float = 0.0,
        knockback_strength: float = 5.0,
        *,
        is_crit: bool = False,
    ) -> Tuple[int, bool]:
        """
        Applies Terraria defense mitigation, knockback resistance, and i-frames.
        Returns (final_damage, died). Returns (0, False) if currently invulnerable.
        """
        if not self.alive or self.hurt_iframes > 0.0:
            return (0, False)

        final_dmg = calculate_damage_mitigation(raw_damage, self.spec.defense)
        if is_crit:
            final_dmg = max(1, final_dmg * 2)

        self.hp = max(0, self.hp - final_dmg)
        self.hurt_iframes = DEFAULT_HURT_IFRAMES
        self.aggro_active = True

        kx, _, kz = calculate_knockback((dir_x, 0.0, dir_z), knockback_strength, self.spec.knockback_resist)
        if kx != 0.0 or kz != 0.0:
            self.vx += kx
            self.vz += kz
            if not self.spec.is_flying:
                kb_mag = math.hypot(kx, kz)
                self.vy = max(self.vy, min(6.0, kb_mag * 0.7))
                self.grounded = False

        if self.hp <= 0:
            self.alive = False
            return (final_dmg, True)
        return (final_dmg, False)


def _horizontal_dir(mob: MobState, tx: float, tz: float) -> Tuple[float, float, float]:
    dx = tx - mob.x
    dz = tz - mob.z
    dist = math.hypot(dx, dz)
    if dist < 1e-6:
        return (0.0, 0.0, 0.0)
    return (dx / dist, dz / dist, dist)


def _step_slime(
    mob: MobState,
    tx: float,
    ty: float,
    tz: float,
    dt: float,
    rng: random.Random,
) -> None:
    """Slime AI (AI-003): periodic directed hops toward nearby or provoked targets."""
    _ = ty
    ux, uz, dist = _horizontal_dir(mob, tx, tz)
    if dist <= 14.0:
        mob.aggro_active = True

    mob.hop_cooldown -= dt
    if mob.grounded:
        # Apply ground damping between hops
        damp = max(0.0, 1.0 - 10.0 * dt)
        mob.vx *= damp
        mob.vz *= damp

        if mob.hop_cooldown <= 0.0:
            if mob.aggro_active and dist > 0.25:
                mob.vx = ux * mob.spec.move_speed
                mob.vz = uz * mob.spec.move_speed
            else:
                angle = rng.uniform(0.0, math.tau)
                mob.vx = math.cos(angle) * (mob.spec.move_speed * 0.5)
                mob.vz = math.sin(angle) * (mob.spec.move_speed * 0.5)
            mob.vy = mob.spec.jump_speed
            mob.grounded = False
            mob.hop_cooldown = rng.uniform(1.1, 1.8)


def _step_demon_eye(
    mob: MobState,
    tx: float,
    ty: float,
    tz: float,
    dt: float,
    is_night: bool,
) -> None:
    """Demon Eye AI (AI-004): swooping aerial pursuit at night; ascends and flees at dawn."""
    ux, uz, dist = _horizontal_dir(mob, tx, tz)
    accel = 8.5 * dt

    if not is_night:
        # Flee away from player and climb into the sky at dawn
        flee_x = -ux if dist > 1e-3 else 1.0
        flee_z = -uz if dist > 1e-3 else 0.0
        mob.vx += (flee_x * mob.spec.move_speed - mob.vx) * min(1.0, accel)
        mob.vz += (flee_z * mob.spec.move_speed - mob.vz) * min(1.0, accel)
        mob.vy += (4.5 - mob.vy) * min(1.0, accel)
        return

    hover_y = ty + 1.4 + math.sin(mob.ai_timer * 2.6) * 0.8
    dy = hover_y - mob.y
    mag3 = math.sqrt((tx - mob.x) ** 2 + dy * dy + (tz - mob.z) ** 2)
    if mag3 > 1e-4:
        desired_vx = ((tx - mob.x) / mag3) * mob.spec.move_speed
        desired_vy = (dy / mag3) * mob.spec.move_speed
        desired_vz = ((tz - mob.z) / mag3) * mob.spec.move_speed
        blend = min(1.0, accel)
        mob.vx += (desired_vx - mob.vx) * blend
        mob.vy += (desired_vy - mob.vy) * blend
        mob.vz += (desired_vz - mob.vz) * blend


def _step_zombie(
    mob: MobState,
    tx: float,
    ty: float,
    tz: float,
    dt: float,
    is_night: bool,
    solid_fn: Optional[SolidCheckFn],
) -> None:
    """Zombie AI (AI-005): relentless ground pursuit with 1-block ledge jumping; retreats at dawn."""
    _ = ty
    ux, uz, dist = _horizontal_dir(mob, tx, tz)
    if not is_night:
        # Retreat away from player during daylight
        ux = -ux if dist > 1e-3 else 1.0
        uz = -uz if dist > 1e-3 else 0.0

    blend = min(1.0, 9.0 * dt)
    mob.vx += (ux * mob.spec.move_speed - mob.vx) * blend
    mob.vz += (uz * mob.spec.move_speed - mob.vz) * blend

    # Auto-jump 1-block ledges when grounded and a solid block lies directly ahead
    if mob.grounded and solid_fn is not None and (abs(ux) > 1e-3 or abs(uz) > 1e-3):
        ahead_x = int(math.floor(mob.x + ux * 0.8))
        ahead_z = int(math.floor(mob.z + uz * 0.8))
        foot_y = int(math.floor(mob.y - mob.spec.foot_offset + 0.1))
        if solid_fn(ahead_x, foot_y, ahead_z) and not solid_fn(ahead_x, foot_y + 1, ahead_z):
            mob.vy = mob.spec.jump_speed
            mob.grounded = False


def step_mob_ai(
    mob: MobState,
    target_x: float,
    target_y: float,
    target_z: float,
    dt: float,
    *,
    is_night: bool = False,
    solid_fn: Optional[SolidCheckFn] = None,
    rng: Optional[random.Random] = None,
) -> None:
    """
    Advances a single MobState by `dt` seconds (clamped for stability):
      - Updates i-frames & AI timers
      - Runs archetype-specific steering (slime / demon_eye / zombie)
      - Integrates velocity + gravity and resolves simple voxel ground contact
    """
    if not mob.alive or dt <= 0.0:
        return
    dt = min(dt, 0.1)

    mob.ai_timer += dt
    if mob.hurt_iframes > 0.0:
        mob.hurt_iframes = max(0.0, mob.hurt_iframes - dt)

    local_rng = rng if rng is not None else random.Random(mob.entity_id ^ int(mob.ai_timer * 1000))

    style = mob.spec.ai_style
    if style == "slime":
        _step_slime(mob, target_x, target_y, target_z, dt, local_rng)
    elif style == "demon_eye":
        _step_demon_eye(mob, target_x, target_y, target_z, dt, is_night)
    elif style == "zombie":
        _step_zombie(mob, target_x, target_y, target_z, dt, is_night, solid_fn)

    # Gravity for non-flying mobs
    if not mob.spec.is_flying:
        mob.vy -= GRAVITY * dt

    # Integrate position
    next_x = mob.x + mob.vx * dt
    next_z = mob.z + mob.vz * dt
    next_y = mob.y + mob.vy * dt

    if solid_fn is not None and not mob.spec.is_flying:
        foot_y = int(math.floor(next_y - mob.spec.foot_offset))
        ix = int(math.floor(next_x))
        iz = int(math.floor(next_z))

        # Horizontal block check at knee height
        knee_y = int(math.floor(mob.y - mob.spec.foot_offset + 0.15))
        if solid_fn(ix, knee_y, iz):
            next_x = mob.x
            next_z = mob.z
            mob.vx = 0.0
            mob.vz = 0.0
            ix = int(math.floor(next_x))
            iz = int(math.floor(next_z))

        # Vertical ground landing
        if mob.vy <= 0.0 and solid_fn(ix, foot_y, iz):
            next_y = foot_y + 1.0 + mob.spec.foot_offset
            mob.vy = 0.0
            mob.grounded = True
        else:
            mob.grounded = False

    mob.x = next_x
    mob.y = next_y
    mob.z = next_z