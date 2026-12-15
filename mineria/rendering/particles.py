"""
Mineria Headless Ambient & Weather Particle Pool
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (EVENT-003)

Pure-Python bounded-capacity particle pool (zero Ursina/Panda3D imports):
- Supports rain streaks, snowflakes, desert sand gusts, night fireflies, block-break chips, splashes
- O(1) swap-pop expiration and optional solid-block collision culling via ChunkStore
- Packs flat float32 array('f') (x, y, z, size, r, g, b, a; stride=8) for fast GPU upload
"""

from array import array
from dataclasses import dataclass
from enum import Enum
import math
import random
from typing import List, Optional, Tuple

from mineria.world.chunk_storage import AIR_ID, ChunkStore
from mineria.world.weather import PrecipitationKind, WeatherSnapshot, WeatherSystem


class ParticleKind(str, Enum):
    RAIN = "rain"
    SNOW = "snow"
    SAND = "sand"
    FIREFLY = "firefly"
    BLOCK_BREAK = "block_break"
    SPLASH = "splash"
    TORCH_SPARK = "torch_spark"


PARTICLE_STRIDE: int = 8  # x, y, z, size, r, g, b, a


@dataclass(slots=True)
class Particle:
    kind: ParticleKind
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    age_s: float
    max_age_s: float
    size: float
    r: float
    g: float
    b: float
    a: float
    gravity: float


class ParticlePool:
    """Bounded pure-Python particle simulator with O(1) swap-pop eviction."""

    def __init__(self, *, max_particles: int = 256, seed: int = 1337) -> None:
        self.max_particles = max(1, int(max_particles))
        self._rng = random.Random(seed ^ 0x71E2)
        self.particles: List[Particle] = []
        self._spawn_accum: float = 0.0

    def __len__(self) -> int:
        return len(self.particles)

    def clear(self) -> None:
        self.particles.clear()
        self._spawn_accum = 0.0

    def spawn(
        self,
        kind: ParticleKind,
        pos: Tuple[float, float, float],
        vel: Tuple[float, float, float],
        *,
        max_age_s: float = 1.0,
        size: float = 0.12,
        rgba: Tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
        gravity: float = 0.0,
    ) -> bool:
        if len(self.particles) >= self.max_particles:
            return False
        self.particles.append(
            Particle(
                kind=kind,
                x=float(pos[0]),
                y=float(pos[1]),
                z=float(pos[2]),
                vx=float(vel[0]),
                vy=float(vel[1]),
                vz=float(vel[2]),
                age_s=0.0,
                max_age_s=max(0.05, float(max_age_s)),
                size=max(0.01, float(size)),
                r=float(rgba[0]),
                g=float(rgba[1]),
                b=float(rgba[2]),
                a=float(rgba[3]),
                gravity=float(gravity),
            )
        )
        return True

    def emit_block_break(
        self,
        pos: Tuple[float, float, float],
        *,
        rgba: Tuple[float, float, float, float] = (0.62, 0.56, 0.48, 1.0),
        count: int = 8,
    ) -> int:
        """Spawns a burst of gravity-affected block debris chips."""
        spawned = 0
        bx, by, bz = pos
        for _ in range(max(0, int(count))):
            vx = self._rng.uniform(-2.6, 2.6)
            vy = self._rng.uniform(1.5, 4.2)
            vz = self._rng.uniform(-2.6, 2.6)
            if self.spawn(
                ParticleKind.BLOCK_BREAK,
                (bx + self._rng.uniform(-0.3, 0.3), by + self._rng.uniform(-0.3, 0.3), bz + self._rng.uniform(-0.3, 0.3)),
                (vx, vy, vz),
                max_age_s=self._rng.uniform(0.35, 0.75),
                size=self._rng.uniform(0.08, 0.16),
                rgba=rgba,
                gravity=-14.0,
            ):
                spawned += 1
        return spawned

    def emit_weather_ambient(
        self,
        center_pos: Tuple[float, float, float],
        weather: WeatherSystem,
        *,
        biome_id: str = "plains",
        is_night: bool = False,
        dt_s: float = 0.016,
        radius: float = 14.0,
    ) -> int:
        """Spawns biome-aware precipitation or clear-night fireflies around the camera/player."""
        snap: WeatherSnapshot = weather.snapshot()
        cx, cy, cz = center_pos
        precip = weather.precipitation_for_biome(biome_id, y=cy)
        spawned = 0

        if precip != PrecipitationKind.NONE:
            rate = 140.0 * snap.intensity if precip == PrecipitationKind.RAIN else 65.0 * snap.intensity
            self._spawn_accum += rate * max(0.0, float(dt_s))
            to_spawn = int(self._spawn_accum)
            self._spawn_accum -= to_spawn
            for _ in range(to_spawn):
                angle = self._rng.uniform(0.0, math.tau)
                dist = math.sqrt(self._rng.random()) * radius
                px = cx + math.cos(angle) * dist
                pz = cz + math.sin(angle) * dist
                py = cy + self._rng.uniform(6.0, 14.0)

                if precip == PrecipitationKind.RAIN:
                    ok = self.spawn(
                        ParticleKind.RAIN,
                        (px, py, pz),
                        (snap.wind_x * 0.6, -18.0, snap.wind_z * 0.6),
                        max_age_s=1.1,
                        size=0.06,
                        rgba=(0.55, 0.75, 0.96, 0.75),
                    )
                elif precip == PrecipitationKind.SNOW:
                    ok = self.spawn(
                        ParticleKind.SNOW,
                        (px, py, pz),
                        (snap.wind_x * 0.4, -2.4, snap.wind_z * 0.4),
                        max_age_s=3.5,
                        size=0.11,
                        rgba=(0.95, 0.97, 1.0, 0.9),
                    )
                else:  # SAND
                    ok = self.spawn(
                        ParticleKind.SAND,
                        (px, cy + self._rng.uniform(0.5, 6.0), pz),
                        (snap.wind_x * 1.4, self._rng.uniform(-0.6, 0.4), snap.wind_z * 1.4),
                        max_age_s=1.8,
                        size=0.10,
                        rgba=(0.88, 0.76, 0.52, 0.65),
                    )
                if ok:
                    spawned += 1
                else:
                    break
        elif is_night and biome_id in ("plains", "forest"):
            self._spawn_accum += 6.0 * max(0.0, float(dt_s))
            to_spawn = int(self._spawn_accum)
            self._spawn_accum -= to_spawn
            for _ in range(to_spawn):
                angle = self._rng.uniform(0.0, math.tau)
                dist = self._rng.uniform(2.0, radius)
                ok = self.spawn(
                    ParticleKind.FIREFLY,
                    (cx + math.cos(angle) * dist, cy + self._rng.uniform(0.5, 4.5), cz + math.sin(angle) * dist),
                    (self._rng.uniform(-0.4, 0.4), self._rng.uniform(-0.2, 0.3), self._rng.uniform(-0.4, 0.4)),
                    max_age_s=self._rng.uniform(2.5, 4.5),
                    size=0.09,
                    rgba=(0.85, 1.0, 0.45, 0.95),
                )
                if ok:
                    spawned += 1
        return spawned

    def step(self, dt_s: float, *, chunk_store: Optional[ChunkStore] = None) -> int:
        """Advances all live particles; removes expired or solid-collided ones in O(1)."""
        dt = max(0.0, float(dt_s))
        plist = self.particles
        get_solid = chunk_store.get_block_id if chunk_store is not None else None
        i = 0
        n = len(plist)
        while i < n:
            p = plist[i]
            p.age_s += dt
            if p.age_s >= p.max_age_s:
                n -= 1
                plist[i] = plist[n]
                plist.pop()
                continue

            p.vy += p.gravity * dt
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.z += p.vz * dt

            if get_solid is not None and get_solid(math.floor(p.x), math.floor(p.y), math.floor(p.z)) != AIR_ID:
                n -= 1
                plist[i] = plist[n]
                plist.pop()
                continue

            i += 1
        return len(plist)

    def pack_billboard_buffer(self) -> array:
        """Packs live particles into a flat float32 array (x, y, z, size, r, g, b, a)."""
        buf = array("f")
        for p in self.particles:
            life_fade = max(0.0, 1.0 - (p.age_s / p.max_age_s))
            buf.extend((p.x, p.y, p.z, p.size, p.r, p.g, p.b, round(p.a * life_fade, 4)))
        return buf