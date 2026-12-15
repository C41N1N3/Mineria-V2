"""
Mineria Headless Sound Event Bus & Spatial Audio Attenuation
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (AUDIO-001)

Pure-Python, zero-Ursina/Panda3D audio routing layer:
- Spatial 3D distance attenuation (linear & smooth inverse-square rolloff)
- Stereo panning in Ursina/Panda3D Y-up coordinates (+X right, +Y up, +Z forward)
- Underwater low-pass/muffle scaling via ListenerState.submerged
- Cooldown throttling, per-sound polyphony limits, and priority voice-cap pruning
- Dirty-flagged music track selection (boss > night > day) synced with GameConfig
"""

from dataclasses import dataclass
from enum import Enum
import math
import random
from typing import Any, Callable, Dict, List, Optional, Tuple


class SoundCategory(str, Enum):
    SFX = "sfx"
    MUSIC = "music"
    AMBIENT = "ambient"
    UI = "ui"


class AttenuationModel(str, Enum):
    NONE = "none"
    LINEAR = "linear"
    INVERSE_SQUARE = "inverse_square"


@dataclass(frozen=True, slots=True)
class SoundSpec:
    """Immutable metadata for a registered sound cue."""

    sound_id: str
    category: SoundCategory = SoundCategory.SFX
    base_gain: float = 1.0
    min_distance: float = 2.0
    max_distance: float = 24.0
    attenuation: AttenuationModel = AttenuationModel.INVERSE_SQUARE
    pitch_jitter: float = 0.0
    cooldown_s: float = 0.0
    max_polyphony: int = 4
    priority: int = 5


@dataclass(frozen=True, slots=True)
class ListenerState:
    """Camera/player ear orientation and medium state."""

    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    forward: Tuple[float, float, float] = (0.0, 0.0, 1.0)
    up: Tuple[float, float, float] = (0.0, 1.0, 0.0)
    submerged: bool = False


@dataclass(frozen=True, slots=True)
class SoundEvent:
    """Resolved, playback-ready sound command emitted by SoundEventBus."""

    sound_id: str
    category: SoundCategory
    gain: float
    pan: float
    pitch: float
    distance: float
    position: Optional[Tuple[float, float, float]]
    priority: int
    timestamp_s: float


BUILTIN_SOUNDS: Dict[str, SoundSpec] = {
    "block.break.stone": SoundSpec("block.break.stone", SoundCategory.SFX, 0.85, 2.0, 20.0, AttenuationModel.INVERSE_SQUARE, 0.08, 0.05, 4, 5),
    "block.break.wood": SoundSpec("block.break.wood", SoundCategory.SFX, 0.80, 2.0, 20.0, AttenuationModel.INVERSE_SQUARE, 0.08, 0.05, 4, 5),
    "block.break.dirt": SoundSpec("block.break.dirt", SoundCategory.SFX, 0.75, 2.0, 18.0, AttenuationModel.INVERSE_SQUARE, 0.10, 0.05, 4, 4),
    "block.place": SoundSpec("block.place", SoundCategory.SFX, 0.75, 2.0, 18.0, AttenuationModel.INVERSE_SQUARE, 0.06, 0.04, 4, 5),
    "player.step": SoundSpec("player.step", SoundCategory.SFX, 0.45, 1.5, 14.0, AttenuationModel.LINEAR, 0.10, 0.22, 2, 2),
    "player.hurt": SoundSpec("player.hurt", SoundCategory.SFX, 0.95, 2.0, 24.0, AttenuationModel.INVERSE_SQUARE, 0.05, 0.12, 2, 8),
    "combat.hit": SoundSpec("combat.hit", SoundCategory.SFX, 0.90, 2.0, 22.0, AttenuationModel.INVERSE_SQUARE, 0.08, 0.04, 4, 7),
    "combat.crit": SoundSpec("combat.crit", SoundCategory.SFX, 1.00, 2.0, 28.0, AttenuationModel.INVERSE_SQUARE, 0.04, 0.05, 3, 8),
    "boss.roar": SoundSpec("boss.roar", SoundCategory.SFX, 1.00, 8.0, 96.0, AttenuationModel.LINEAR, 0.03, 0.50, 2, 10),
    "fluid.splash": SoundSpec("fluid.splash", SoundCategory.SFX, 0.80, 2.0, 22.0, AttenuationModel.INVERSE_SQUARE, 0.10, 0.15, 3, 5),
    "ambient.cave": SoundSpec("ambient.cave", SoundCategory.AMBIENT, 0.50, 4.0, 32.0, AttenuationModel.LINEAR, 0.02, 2.00, 1, 3),
    "ui.click": SoundSpec("ui.click", SoundCategory.UI, 0.70, 0.0, 0.0, AttenuationModel.NONE, 0.02, 0.03, 2, 9),
    "ui.craft": SoundSpec("ui.craft", SoundCategory.UI, 0.85, 0.0, 0.0, AttenuationModel.NONE, 0.04, 0.08, 2, 9),
    "music.day": SoundSpec("music.day", SoundCategory.MUSIC, 0.65, 0.0, 0.0, AttenuationModel.NONE, 0.0, 0.0, 1, 10),
    "music.night": SoundSpec("music.night", SoundCategory.MUSIC, 0.65, 0.0, 0.0, AttenuationModel.NONE, 0.0, 0.0, 1, 10),
    "music.boss": SoundSpec("music.boss", SoundCategory.MUSIC, 0.80, 0.0, 0.0, AttenuationModel.NONE, 0.0, 0.0, 1, 10),
}

SUBMERGED_GAIN_SCALE: float = 0.55
SUBMERGED_PITCH_SCALE: float = 0.85
MIN_AUDIBLE_GAIN: float = 0.001


def _normalize(vx: float, vy: float, vz: float) -> Tuple[float, float, float]:
    mag = math.sqrt(vx * vx + vy * vy + vz * vz)
    if mag <= 1e-9:
        return (0.0, 0.0, 1.0)
    inv = 1.0 / mag
    return (vx * inv, vy * inv, vz * inv)


def _cross(
    a: Tuple[float, float, float],
    b: Tuple[float, float, float],
) -> Tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def compute_spatial_params(
    source_pos: Tuple[float, float, float],
    listener: ListenerState,
    *,
    min_distance: float = 2.0,
    max_distance: float = 24.0,
    model: AttenuationModel = AttenuationModel.INVERSE_SQUARE,
) -> Tuple[float, float, float]:
    """
    Computes (attenuation_gain, stereo_pan, distance) in Ursina/Panda3D Y-up
    coordinates (+X right, +Y up, +Z forward).
    """
    dx = source_pos[0] - listener.position[0]
    dy = source_pos[1] - listener.position[1]
    dz = source_pos[2] - listener.position[2]
    dist = math.sqrt(dx * dx + dy * dy + dz * dz)

    if model == AttenuationModel.NONE:
        gain = 1.0
    elif dist <= min_distance:
        gain = 1.0
    elif max_distance <= min_distance or dist >= max_distance:
        gain = 0.0
    elif model == AttenuationModel.LINEAR:
        gain = 1.0 - (dist - min_distance) / (max_distance - min_distance)
    else:
        # Smooth inverse-square rolloff tapered to 0.0 at max_distance (no pop at cutoff)
        raw = (min_distance * min_distance) / (dist * dist)
        edge = (min_distance * min_distance) / (max_distance * max_distance)
        gain = max(0.0, (raw - edge) / (1.0 - edge))

    if dist <= 1e-6:
        pan = 0.0
    else:
        fwd = _normalize(*listener.forward)
        up = _normalize(*listener.up)
        # In left-handed Y-up (+Z forward, +Y up), right = up x forward = (+1, 0, 0)
        rx, ry, rz = _cross(up, fwd)
        rmag = math.sqrt(rx * rx + ry * ry + rz * rz)
        if rmag <= 1e-9:
            pan = 0.0
        else:
            inv_r = 1.0 / rmag
            inv_d = 1.0 / dist
            dot = (dx * inv_d) * (rx * inv_r) + (dy * inv_d) * (ry * inv_r) + (dz * inv_d) * (rz * inv_r)
            pan = max(-1.0, min(1.0, dot))

    return (gain, pan, dist)


class SoundEventBus:
    """
    Headless, deterministic audio event queue with spatial attenuation,
    cooldown throttling, per-sound polyphony limits, and frame voice-cap pruning.
    """

    def __init__(
        self,
        *,
        registry: Optional[Dict[str, SoundSpec]] = None,
        master_volume: float = 0.8,
        music_volume: float = 0.5,
        sfx_volume: float = 0.9,
        ambient_volume: float = 0.7,
        ui_volume: float = 0.9,
        max_voices_per_frame: int = 16,
        seed: int = 1337,
    ) -> None:
        self.registry: Dict[str, SoundSpec] = dict(BUILTIN_SOUNDS if registry is None else registry)
        self.master_volume = max(0.0, min(1.0, float(master_volume)))
        self.music_volume = max(0.0, min(1.0, float(music_volume)))
        self.sfx_volume = max(0.0, min(1.0, float(sfx_volume)))
        self.ambient_volume = max(0.0, min(1.0, float(ambient_volume)))
        self.ui_volume = max(0.0, min(1.0, float(ui_volume)))
        self.max_voices_per_frame = max(1, int(max_voices_per_frame))

        self.listener = ListenerState()
        self._rng = random.Random(seed)
        self._clock_s: float = 0.0
        self._last_played: Dict[str, float] = {}
        self._frame_counts: Dict[str, int] = {}
        self._pending: List[SoundEvent] = []
        self._subscribers: List[Callable[[SoundEvent], None]] = []
        self.current_music_track: Optional[str] = None

        self._stats: Dict[str, int] = {
            "emitted": 0,
            "dispatched": 0,
            "culled_distance": 0,
            "culled_cooldown": 0,
            "culled_polyphony": 0,
            "culled_voice_cap": 0,
        }

    def register(self, spec: SoundSpec) -> None:
        self.registry[spec.sound_id] = spec

    def subscribe(self, callback: Callable[[SoundEvent], None]) -> None:
        if callback not in self._subscribers:
            self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[SoundEvent], None]) -> None:
        if callback in self._subscribers:
            self._subscribers.remove(callback)

    def sync_from_config(self, config: Any) -> None:
        """Syncs master, music, and sfx volumes from a GameConfig instance."""
        if hasattr(config, "master_volume"):
            self.master_volume = max(0.0, min(1.0, float(config.master_volume)))
        if hasattr(config, "music_volume"):
            self.music_volume = max(0.0, min(1.0, float(config.music_volume)))
        if hasattr(config, "sfx_volume"):
            self.sfx_volume = max(0.0, min(1.0, float(config.sfx_volume)))

    def set_listener(
        self,
        position: Tuple[float, float, float],
        forward: Tuple[float, float, float] = (0.0, 0.0, 1.0),
        up: Tuple[float, float, float] = (0.0, 1.0, 0.0),
        *,
        submerged: bool = False,
    ) -> None:
        self.listener = ListenerState(
            position=(float(position[0]), float(position[1]), float(position[2])),
            forward=(float(forward[0]), float(forward[1]), float(forward[2])),
            up=(float(up[0]), float(up[1]), float(up[2])),
            submerged=bool(submerged),
        )

    def advance_time(self, dt_s: float) -> None:
        if dt_s > 0.0:
            self._clock_s += float(dt_s)

    def _category_volume(self, category: SoundCategory) -> float:
        if category == SoundCategory.MUSIC:
            return self.music_volume
        if category == SoundCategory.AMBIENT:
            return self.ambient_volume
        if category == SoundCategory.UI:
            return self.ui_volume
        return self.sfx_volume

    def emit(
        self,
        sound_id: str,
        *,
        position: Optional[Tuple[float, float, float]] = None,
        volume_scale: float = 1.0,
        pitch_scale: float = 1.0,
        now_s: Optional[float] = None,
    ) -> Optional[SoundEvent]:
        spec = self.registry.get(sound_id)
        if spec is None:
            raise KeyError(f"Unknown sound_id: {sound_id!r}")

        ts = self._clock_s if now_s is None else float(now_s)
        if spec.cooldown_s > 0.0:
            prev = self._last_played.get(sound_id)
            if prev is not None and (ts - prev) < spec.cooldown_s:
                self._stats["culled_cooldown"] += 1
                return None

        if self._frame_counts.get(sound_id, 0) >= spec.max_polyphony:
            self._stats["culled_polyphony"] += 1
            return None

        if position is not None and spec.attenuation != AttenuationModel.NONE:
            atten, pan, dist = compute_spatial_params(
                position,
                self.listener,
                min_distance=spec.min_distance,
                max_distance=spec.max_distance,
                model=spec.attenuation,
            )
            if atten <= MIN_AUDIBLE_GAIN:
                self._stats["culled_distance"] += 1
                return None
        else:
            atten, pan, dist = 1.0, 0.0, 0.0

        gain = (
            spec.base_gain
            * max(0.0, float(volume_scale))
            * self._category_volume(spec.category)
            * self.master_volume
            * atten
        )

        pitch = max(0.25, float(pitch_scale))
        if spec.pitch_jitter > 0.0:
            pitch += self._rng.uniform(-spec.pitch_jitter, spec.pitch_jitter)

        if self.listener.submerged and spec.category in (SoundCategory.SFX, SoundCategory.AMBIENT):
            gain *= SUBMERGED_GAIN_SCALE
            pitch *= SUBMERGED_PITCH_SCALE

        gain = max(0.0, min(1.0, gain))
        if gain <= MIN_AUDIBLE_GAIN:
            self._stats["culled_distance"] += 1
            return None

        event = SoundEvent(
            sound_id=sound_id,
            category=spec.category,
            gain=round(gain, 4),
            pan=round(pan, 4),
            pitch=round(max(0.25, pitch), 4),
            distance=round(dist, 4),
            position=None if position is None else (float(position[0]), float(position[1]), float(position[2])),
            priority=spec.priority,
            timestamp_s=ts,
        )
        self._last_played[sound_id] = ts
        self._frame_counts[sound_id] = self._frame_counts.get(sound_id, 0) + 1
        self._pending.append(event)
        self._stats["emitted"] += 1
        return event

    def select_music_track(
        self,
        *,
        is_night: bool,
        boss_active: bool = False,
        now_s: Optional[float] = None,
    ) -> Optional[SoundEvent]:
        """Dirty-flagged music selector: emits only when active track changes."""
        target = "music.boss" if boss_active else ("music.night" if is_night else "music.day")
        if target == self.current_music_track:
            return None
        self.current_music_track = target
        return self.emit(target, now_s=now_s)

    def flush(self) -> List[SoundEvent]:
        """
        Prunes pending events to max_voices_per_frame by (priority, gain),
        notifies subscribers, resets per-frame polyphony counters, and returns dispatched events.
        """
        pending = self._pending
        self._pending = []
        self._frame_counts.clear()

        if len(pending) > self.max_voices_per_frame:
            indexed = list(enumerate(pending))
            indexed.sort(key=lambda item: (item[1].priority, item[1].gain), reverse=True)
            kept = sorted(indexed[: self.max_voices_per_frame], key=lambda item: item[0])
            self._stats["culled_voice_cap"] += len(pending) - len(kept)
            dispatched = [item[1] for item in kept]
        else:
            dispatched = pending

        self._stats["dispatched"] += len(dispatched)
        for ev in dispatched:
            for cb in self._subscribers:
                cb(ev)
        return dispatched

    def stats(self) -> Dict[str, int]:
        return dict(self._stats)