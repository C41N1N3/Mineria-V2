"""
Mineria Day/Night Cycle & Sky Lighting State
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (EVENT-001)

Pure-Python deterministic time-of-day simulation producing smooth sky RGB
interpolation, ambient light levels, day counter, and HUD labels.
"""

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Tuple

DEFAULT_CYCLE_SPEED: float = 1.0 / 240.0  # 4 real minutes per full in-game day

_DAY_RGB = (135, 206, 250)
_DUSK_RGB = (255, 130, 75)
_NIGHT_RGB = (15, 22, 48)


def _lerp_rgb(
    a: Tuple[int, int, int],
    b: Tuple[int, int, int],
    t: float,
) -> Tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(a[0] + (b[0] - a[0]) * t)),
        int(round(a[1] + (b[1] - a[1]) * t)),
        int(round(a[2] + (b[2] - a[2]) * t)),
    )


@dataclass(frozen=True, slots=True)
class TimeSnapshot:
    """Immutable snapshot of the current in-game time and atmosphere."""

    time_of_day: float
    day_count: int
    period: str
    is_night: bool
    sky_rgb: Tuple[int, int, int]
    ambient_light: float
    hud_label: str


class DayNightCycle:
    """Deterministic [0.0, 1.0) day/night clock with persistence support."""

    __slots__ = ("time_of_day", "day_count", "cycle_speed")

    def __init__(
        self,
        time_of_day: float = 0.25,
        day_count: int = 1,
        cycle_speed: float = DEFAULT_CYCLE_SPEED,
    ) -> None:
        self.time_of_day: float = float(time_of_day) % 1.0
        self.day_count: int = max(1, int(day_count))
        self.cycle_speed: float = max(0.0, float(cycle_speed))

    def advance(self, dt: float) -> TimeSnapshot:
        """Advances the clock by `dt` seconds and returns the updated TimeSnapshot."""
        if dt > 0.0 and self.cycle_speed > 0.0:
            raw = self.time_of_day + dt * self.cycle_speed
            wraps = int(raw)
            if wraps > 0:
                self.day_count += wraps
            self.time_of_day = raw - wraps
        return self.snapshot()

    def set_time(self, time_of_day: float, day_count: int | None = None) -> TimeSnapshot:
        self.time_of_day = float(time_of_day) % 1.0
        if day_count is not None:
            self.day_count = max(1, int(day_count))
        return self.snapshot()

    def snapshot(self) -> TimeSnapshot:
        tod = self.time_of_day
        if 0.15 <= tod < 0.45:
            period = "Day"
            sky_rgb = _DAY_RGB
            ambient = 1.0
        elif 0.45 <= tod < 0.55:
            period = "Dusk"
            t = (tod - 0.45) / 0.10
            sky_rgb = _lerp_rgb(_DAY_RGB, _DUSK_RGB, t * 2.0) if t < 0.5 else _lerp_rgb(_DUSK_RGB, _NIGHT_RGB, (t - 0.5) * 2.0)
            ambient = 1.0 - 0.75 * t
        elif 0.55 <= tod < 0.85:
            period = "Night"
            sky_rgb = _NIGHT_RGB
            ambient = 0.25
        else:
            period = "Dawn"
            t = (tod - 0.85) / 0.30 if tod >= 0.85 else (tod + 0.15) / 0.30
            sky_rgb = _lerp_rgb(_NIGHT_RGB, _DUSK_RGB, t * 2.0) if t < 0.5 else _lerp_rgb(_DUSK_RGB, _DAY_RGB, (t - 0.5) * 2.0)
            ambient = 0.25 + 0.75 * t

        is_night = 0.50 <= tod <= 0.88
        hour = int(tod * 24.0) % 24
        hud_label = f"Day {self.day_count} | {period} ({hour:02d}:00)"

        return TimeSnapshot(
            time_of_day=tod,
            day_count=self.day_count,
            period=period,
            is_night=is_night,
            sky_rgb=sky_rgb,
            ambient_light=round(ambient, 3),
            hud_label=hud_label,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "time_of_day": round(self.time_of_day, 6),
            "day_count": self.day_count,
            "cycle_speed": self.cycle_speed,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DayNightCycle":
        return cls(
            time_of_day=float(data.get("time_of_day", 0.25)),
            day_count=int(data.get("day_count", 1)),
            cycle_speed=float(data.get("cycle_speed", DEFAULT_CYCLE_SPEED)),
        )