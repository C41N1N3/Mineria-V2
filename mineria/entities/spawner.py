"""
Mineria Day/Night Spawn Director & Despawn Manager
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (EVENT-002, ENT-006)

Pure-Python annular spawn director enforcing mob caps, day/night & biome spawn
tables, safe distance rings, peaceful difficulty suppression, and distance despawning.
"""

from dataclasses import dataclass
import math
import random
from typing import Callable, FrozenSet, Iterable, List, Optional, Sequence, Tuple

from mineria.entities.ai import MOB_SPECS, MobSpec, MobState

HeightFn = Callable[[int, int], int]
BiomeFn = Callable[[int, int], str]


@dataclass(frozen=True, slots=True)
class SpawnRule:
    """Weighted spawn entry gated by time of day, biome, and elevation."""

    mob_key: str
    weight: int
    allow_day: bool
    allow_night: bool
    allowed_biomes: Optional[FrozenSet[str]] = None
    min_y: int = -8
    max_y: int = 40
    spawn_air_offset: float = 0.0


DEFAULT_SPAWN_RULES: Tuple[SpawnRule, ...] = (
    SpawnRule("green_slime", weight=60, allow_day=True, allow_night=False),
    SpawnRule("blue_slime", weight=40, allow_day=True, allow_night=True),
    SpawnRule("zombie", weight=50, allow_day=False, allow_night=True),
    SpawnRule("demon_eye", weight=40, allow_day=False, allow_night=True, spawn_air_offset=4.0),
)


@dataclass(frozen=True, slots=True)
class SpawnRequest:
    """Validated spawn location and archetype emitted by SpawnDirector.tick()."""

    mob_key: str
    spec: MobSpec
    x: float
    y: float
    z: float


class SpawnDirector:
    """
    Deterministic, cap-enforced mob spawner and despawn collector (EVENT-002).
    """

    __slots__ = (
        "rules",
        "max_active_mobs",
        "day_spawn_interval_s",
        "night_spawn_interval_s",
        "min_spawn_dist",
        "max_spawn_dist",
        "despawn_dist",
        "_cooldown",
        "_rng",
    )

    def __init__(
        self,
        *,
        rules: Sequence[SpawnRule] = DEFAULT_SPAWN_RULES,
        max_active_mobs: int = 12,
        day_spawn_interval_s: float = 4.5,
        night_spawn_interval_s: float = 2.5,
        min_spawn_dist: float = 14.0,
        max_spawn_dist: float = 34.0,
        despawn_dist: float = 48.0,
        seed: Optional[int] = None,
    ) -> None:
        self.rules: Tuple[SpawnRule, ...] = tuple(rules)
        self.max_active_mobs: int = max(0, int(max_active_mobs))
        self.day_spawn_interval_s: float = max(0.1, float(day_spawn_interval_s))
        self.night_spawn_interval_s: float = max(0.1, float(night_spawn_interval_s))
        self.min_spawn_dist: float = max(2.0, float(min_spawn_dist))
        self.max_spawn_dist: float = max(self.min_spawn_dist + 1.0, float(max_spawn_dist))
        self.despawn_dist: float = max(self.max_spawn_dist + 4.0, float(despawn_dist))
        self._cooldown: float = 0.0
        self._rng: random.Random = random.Random(seed)

    def eligible_rules(
        self,
        *,
        is_night: bool,
        surface_y: int,
        biome_id: Optional[str] = None,
    ) -> List[SpawnRule]:
        out: List[SpawnRule] = []
        for rule in self.rules:
            if is_night and not rule.allow_night:
                continue
            if not is_night and not rule.allow_day:
                continue
            if not (rule.min_y <= surface_y <= rule.max_y):
                continue
            if rule.allowed_biomes is not None and biome_id is not None:
                if biome_id not in rule.allowed_biomes:
                    continue
            out.append(rule)
        return out

    def tick(
        self,
        dt: float,
        player_pos: Tuple[float, float, float],
        active_mobs: Sequence[MobState],
        *,
        is_night: bool,
        height_fn: HeightFn,
        biome_fn: Optional[BiomeFn] = None,
        difficulty: str = "normal",
    ) -> Optional[SpawnRequest]:
        """
        Advances the spawn timer and emits at most one SpawnRequest when eligible.
        Returns None on peaceful difficulty, when at mob cap, or during cooldown.
        """
        if difficulty.lower() == "peaceful" or self.max_active_mobs <= 0:
            return None

        alive_count = sum(1 for m in active_mobs if m.alive)
        if alive_count >= self.max_active_mobs:
            return None

        self._cooldown -= max(0.0, dt)
        if self._cooldown > 0.0:
            return None

        px, _, pz = player_pos
        angle = self._rng.uniform(0.0, math.tau)
        radius = self._rng.uniform(self.min_spawn_dist, self.max_spawn_dist)
        sx = px + math.cos(angle) * radius
        sz = pz + math.sin(angle) * radius
        ix = int(math.floor(sx))
        iz = int(math.floor(sz))
        surface_y = int(height_fn(ix, iz))
        biome_id = biome_fn(ix, iz) if biome_fn is not None else None

        candidates = self.eligible_rules(
            is_night=is_night,
            surface_y=surface_y,
            biome_id=biome_id,
        )
        if not candidates:
            return None

        total_weight = sum(r.weight for r in candidates)
        pick = self._rng.uniform(0.0, total_weight)
        chosen = candidates[-1]
        acc = 0.0
        for rule in candidates:
            acc += rule.weight
            if pick <= acc:
                chosen = rule
                break

        spec = MOB_SPECS[chosen.mob_key]
        sy = surface_y + 1.0 + spec.foot_offset + chosen.spawn_air_offset

        interval = self.night_spawn_interval_s if is_night else self.day_spawn_interval_s
        if difficulty.lower() == "expert":
            interval *= 0.75
        self._cooldown = interval

        return SpawnRequest(
            mob_key=chosen.mob_key,
            spec=spec,
            x=sx,
            y=sy,
            z=sz,
        )

    def collect_despawns(
        self,
        player_pos: Tuple[float, float, float],
        active_mobs: Iterable[MobState],
        *,
        is_night: bool,
    ) -> List[int]:
        """
        Returns entity IDs that should be despawned (dead, beyond despawn_dist,
        or fleeing nocturnal mobs that climbed/retreated far away in daylight).
        """
        px, py, pz = player_pos
        despawn_sq = self.despawn_dist * self.despawn_dist
        day_flee_sq = (self.max_spawn_dist * 0.9) ** 2
        to_remove: List[int] = []

        for mob in active_mobs:
            if not mob.alive:
                to_remove.append(mob.entity_id)
                continue
            dx = mob.x - px
            dz = mob.z - pz
            horiz_sq = dx * dx + dz * dz
            if horiz_sq > despawn_sq:
                to_remove.append(mob.entity_id)
                continue
            if not is_night and mob.spec.nocturnal:
                if mob.spec.is_flying and (mob.y - py) > 20.0:
                    to_remove.append(mob.entity_id)
                elif horiz_sq > day_flee_sq:
                    to_remove.append(mob.entity_id)

        return to_remove