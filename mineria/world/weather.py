"""
Mineria Deterministic Weather System
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (EVENT-003)

Pure-Python, zero-Ursina/Panda3D weather state machine:
- Smooth transitions across CLEAR, RAIN, and STORM with intensity ramping
- Biome-aware precipitation mapping (plains/forest rain, desert sand gusts, high-mountain snow)
- Wind vector drift, sky darkening, fog density, and storm lightning flashes
- Serialization (to_dict / from_dict) and optional SoundEventBus integration
"""

from dataclasses import dataclass
from enum import Enum
import math
import random
from typing import Any, Dict, Mapping, Optional, Tuple


class WeatherKind(str, Enum):
    CLEAR = "clear"
    RAIN = "rain"
    STORM = "storm"


class PrecipitationKind(str, Enum):
    NONE = "none"
    RAIN = "rain"
    SNOW = "snow"
    SAND = "sand"


@dataclass(frozen=True, slots=True)
class WeatherSnapshot:
    """Immutable per-frame weather state for lighting, fog, audio, and particles."""

    kind: WeatherKind
    intensity: float
    wind_x: float
    wind_z: float
    sky_darkening: float
    fog_density: float
    lightning_flash: float
    time_remaining_s: float


class WeatherSystem:
    """Deterministic weather scheduler with smooth intensity transitions (EVENT-003)."""

    def __init__(
        self,
        *,
        seed: int = 1337,
        initial_kind: WeatherKind = WeatherKind.CLEAR,
        initial_duration_s: float = 180.0,
        transition_s: float = 8.0,
        lightning_interval_s: float = 14.0,
    ) -> None:
        self.seed = int(seed)
        self._rng = random.Random(self.seed ^ 0x4B1D)
        self.kind: WeatherKind = initial_kind
        self.time_remaining_s: float = max(1.0, float(initial_duration_s))
        self.transition_s: float = max(0.5, float(transition_s))
        self.lightning_interval_s: float = max(1.0, float(lightning_interval_s))

        self.intensity: float = 0.0 if initial_kind == WeatherKind.CLEAR else 1.0
        self._wind_angle: float = self._rng.uniform(0.0, math.tau)
        self.lightning_flash: float = 0.0
        self._lightning_cooldown_s: float = self.lightning_interval_s * 0.5
        self.lightning_strikes_total: int = 0

    def _target_intensity(self) -> float:
        if self.kind == WeatherKind.CLEAR:
            return 0.0
        if self.kind == WeatherKind.RAIN:
            return 0.65
        return 1.0

    def _wind_speed(self) -> float:
        return 0.6 + self.intensity * 4.4

    def set_weather(
        self,
        kind: WeatherKind,
        *,
        duration_s: float = 120.0,
        instant: bool = False,
    ) -> WeatherSnapshot:
        """Explicitly switches weather state (for commands, boss triggers, or tests)."""
        self.kind = kind
        self.time_remaining_s = max(1.0, float(duration_s))
        if instant:
            self.intensity = self._target_intensity()
            self.lightning_flash = 0.0
        return self.snapshot()

    def _pick_next_weather(self) -> Tuple[WeatherKind, float]:
        if self.kind == WeatherKind.CLEAR:
            roll = self._rng.random()
            if roll < 0.70:
                return WeatherKind.RAIN, self._rng.uniform(90.0, 210.0)
            return WeatherKind.STORM, self._rng.uniform(60.0, 150.0)
        if self.kind == WeatherKind.RAIN:
            roll = self._rng.random()
            if roll < 0.30:
                return WeatherKind.STORM, self._rng.uniform(60.0, 140.0)
            return WeatherKind.CLEAR, self._rng.uniform(180.0, 360.0)
        # After STORM, calm to RAIN or CLEAR
        if self._rng.random() < 0.45:
            return WeatherKind.RAIN, self._rng.uniform(60.0, 140.0)
        return WeatherKind.CLEAR, self._rng.uniform(200.0, 420.0)

    def step(self, dt_s: float) -> WeatherSnapshot:
        """Advances weather timers, smooth intensity ramp, wind drift, and storm lightning."""
        dt = max(0.0, float(dt_s))
        if dt > 0.0:
            self.time_remaining_s -= dt
            if self.time_remaining_s <= 0.0:
                next_kind, next_dur = self._pick_next_weather()
                self.kind = next_kind
                self.time_remaining_s = next_dur

            target = self._target_intensity()
            step_mag = dt / self.transition_s
            if self.intensity < target:
                self.intensity = min(target, self.intensity + step_mag)
            elif self.intensity > target:
                self.intensity = max(target, self.intensity - step_mag)

            # Gentle wind direction drift
            self._wind_angle = (self._wind_angle + dt * 0.03) % math.tau

            # Lightning flash decay & storm strike timer
            if self.lightning_flash > 0.0:
                self.lightning_flash = max(0.0, self.lightning_flash - dt * 2.5)

            if self.kind == WeatherKind.STORM and self.intensity >= 0.75:
                self._lightning_cooldown_s -= dt
                if self._lightning_cooldown_s <= 0.0:
                    self.lightning_flash = 1.0
                    self.lightning_strikes_total += 1
                    self._lightning_cooldown_s = self._rng.uniform(
                        self.lightning_interval_s * 0.6,
                        self.lightning_interval_s * 1.4,
                    )

        return self.snapshot()

    def snapshot(self) -> WeatherSnapshot:
        spd = self._wind_speed()
        wx = math.cos(self._wind_angle) * spd
        wz = math.sin(self._wind_angle) * spd
        sky_dark = round(self.intensity * (0.42 if self.kind == WeatherKind.STORM else 0.28), 4)
        fog = round(0.08 + self.intensity * 0.48, 4)
        return WeatherSnapshot(
            kind=self.kind,
            intensity=round(self.intensity, 4),
            wind_x=round(wx, 4),
            wind_z=round(wz, 4),
            sky_darkening=sky_dark,
            fog_density=fog,
            lightning_flash=round(self.lightning_flash, 4),
            time_remaining_s=round(max(0.0, self.time_remaining_s), 3),
        )

    def precipitation_for_biome(self, biome_id: str, y: float = 10.0) -> PrecipitationKind:
        """Maps active weather + local biome & altitude to visible precipitation type."""
        if self.intensity <= 0.01:
            return PrecipitationKind.NONE
        b = str(biome_id).lower()
        if b == "desert":
            return PrecipitationKind.SAND
        if b == "mountains" and float(y) >= 16.0:
            return PrecipitationKind.SNOW
        return PrecipitationKind.RAIN

    def effective_sky_ambient(self, base_sky_ambient: float) -> float:
        """Modulates DayNightCycle sky ambient by cloud darkening and lightning flash."""
        snap = self.snapshot()
        lit = float(base_sky_ambient) * (1.0 - snap.sky_darkening) + snap.lightning_flash * 0.45
        return round(max(0.15, min(1.0, lit)), 4)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seed": self.seed,
            "kind": self.kind.value,
            "intensity": self.intensity,
            "time_remaining_s": self.time_remaining_s,
            "wind_angle": self._wind_angle,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "WeatherSystem":
        kind_raw = str(data.get("kind", WeatherKind.CLEAR.value))
        try:
            kind = WeatherKind(kind_raw)
        except ValueError:
            kind = WeatherKind.CLEAR
        ws = cls(
            seed=int(data.get("seed", 1337)),
            initial_kind=kind,
            initial_duration_s=float(data.get("time_remaining_s", 180.0)),
        )
        ws.intensity = max(0.0, min(1.0, float(data.get("intensity", ws.intensity))))
        ws._wind_angle = float(data.get("wind_angle", ws._wind_angle))
        return ws