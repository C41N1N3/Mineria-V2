"""
Mineria Configuration Management
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (CORE-004)

Pure-Python validated configuration dataclass and atomic JSON ConfigManager
with clamping, schema versioning, dirty tracking, and corrupt-file fallback.
"""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Dict, Set, Union

CONFIG_SCHEMA_VERSION: int = 1
VALID_DIFFICULTIES = frozenset({"peaceful", "normal", "expert"})

DEFAULT_KEYBINDS: Dict[str, str] = {
    "move_forward": "w",
    "move_backward": "s",
    "move_left": "a",
    "move_right": "d",
    "jump": "space",
    "sprint": "shift",
    "inventory": "e",
    "pause": "escape",
    "debug_hud": "f3",
    "quick_save": "f5",
}


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        if isinstance(val, bool):
            return default
        return max(lo, min(hi, int(val)))
    except (TypeError, ValueError):
        return default


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        if isinstance(val, bool):
            return default
        f = float(val)
        if f != f:  # NaN check
            return default
        return max(lo, min(hi, f))
    except (TypeError, ValueError):
        return default


def _as_bool(val: Any, default: bool) -> bool:
    if isinstance(val, bool):
        return val
    return default


@dataclass(slots=True)
class GameConfig:
    """Validated runtime settings for Mineria (CORE-004)."""

    # Video / Rendering
    render_distance: int = 4
    fov: float = 85.0
    vsync: bool = True
    fullscreen: bool = False
    mesh_budget_ms: float = 4.0
    show_debug_hud: bool = False

    # Controls
    mouse_sensitivity: float = 40.0
    invert_y: bool = False
    keybinds: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_KEYBINDS))

    # Audio
    master_volume: float = 0.8
    music_volume: float = 0.5
    sfx_volume: float = 0.9

    # Gameplay
    autosave_interval_s: float = 60.0
    difficulty: str = "normal"

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        """Clamps numeric ranges and normalizes enum/keybind fields in place."""
        self.render_distance = _clamp_int(self.render_distance, 2, 12, 4)
        self.fov = _clamp_float(self.fov, 60.0, 110.0, 85.0)
        self.vsync = _as_bool(self.vsync, True)
        self.fullscreen = _as_bool(self.fullscreen, False)
        self.mesh_budget_ms = _clamp_float(self.mesh_budget_ms, 1.0, 12.0, 4.0)
        self.show_debug_hud = _as_bool(self.show_debug_hud, False)

        self.mouse_sensitivity = _clamp_float(self.mouse_sensitivity, 5.0, 120.0, 40.0)
        self.invert_y = _as_bool(self.invert_y, False)

        merged_binds = dict(DEFAULT_KEYBINDS)
        if isinstance(self.keybinds, dict):
            for action, key in self.keybinds.items():
                if isinstance(action, str) and isinstance(key, str) and key.strip():
                    merged_binds[action] = key.strip().lower()
        self.keybinds = merged_binds

        self.master_volume = _clamp_float(self.master_volume, 0.0, 1.0, 0.8)
        self.music_volume = _clamp_float(self.music_volume, 0.0, 1.0, 0.5)
        self.sfx_volume = _clamp_float(self.sfx_volume, 0.0, 1.0, 0.9)

        self.autosave_interval_s = _clamp_float(self.autosave_interval_s, 10.0, 600.0, 60.0)
        if not isinstance(self.difficulty, str) or self.difficulty.lower() not in VALID_DIFFICULTIES:
            self.difficulty = "normal"
        else:
            self.difficulty = self.difficulty.lower()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": CONFIG_SCHEMA_VERSION,
            "render_distance": self.render_distance,
            "fov": self.fov,
            "vsync": self.vsync,
            "fullscreen": self.fullscreen,
            "mesh_budget_ms": self.mesh_budget_ms,
            "show_debug_hud": self.show_debug_hud,
            "mouse_sensitivity": self.mouse_sensitivity,
            "invert_y": self.invert_y,
            "keybinds": dict(self.keybinds),
            "master_volume": self.master_volume,
            "music_volume": self.music_volume,
            "sfx_volume": self.sfx_volume,
            "autosave_interval_s": self.autosave_interval_s,
            "difficulty": self.difficulty,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GameConfig":
        if not isinstance(data, dict):
            return cls()
        defaults = cls()
        return cls(
            render_distance=data.get("render_distance", defaults.render_distance),
            fov=data.get("fov", defaults.fov),
            vsync=data.get("vsync", defaults.vsync),
            fullscreen=data.get("fullscreen", defaults.fullscreen),
            mesh_budget_ms=data.get("mesh_budget_ms", defaults.mesh_budget_ms),
            show_debug_hud=data.get("show_debug_hud", defaults.show_debug_hud),
            mouse_sensitivity=data.get("mouse_sensitivity", defaults.mouse_sensitivity),
            invert_y=data.get("invert_y", defaults.invert_y),
            keybinds=data.get("keybinds", dict(DEFAULT_KEYBINDS)),
            master_volume=data.get("master_volume", defaults.master_volume),
            music_volume=data.get("music_volume", defaults.music_volume),
            sfx_volume=data.get("sfx_volume", defaults.sfx_volume),
            autosave_interval_s=data.get("autosave_interval_s", defaults.autosave_interval_s),
            difficulty=data.get("difficulty", defaults.difficulty),
        )


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            try:
                os.remove(tmp_name)
            except OSError:
                pass
        raise


class ConfigManager:
    """Manages loading, updating, validating, and atomically saving GameConfig."""

    __slots__ = ("path", "config", "_dirty")

    def __init__(self, path: Union[str, Path]) -> None:
        self.path: Path = Path(path)
        self.config: GameConfig = GameConfig()
        self._dirty: bool = False

    @property
    def is_dirty(self) -> bool:
        return self._dirty

    def load(self) -> GameConfig:
        """Loads config from disk; falls back to defaults if missing or corrupt."""
        if not self.path.exists():
            self.config = GameConfig()
            self._dirty = False
            return self.config
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.config = GameConfig.from_dict(raw)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            self.config = GameConfig()
        self._dirty = False
        return self.config

    def update(self, **kwargs: Any) -> Set[str]:
        """Updates known config fields, re-validates, and returns the set of changed fields."""
        before = self.config.to_dict()
        for key, value in kwargs.items():
            if hasattr(self.config, key):
                setattr(self.config, key, value)
        self.config.validate()
        after = self.config.to_dict()

        changed = {k for k in after if k != "schema_version" and after[k] != before[k]}
        if changed:
            self._dirty = True
        return changed

    def reset_defaults(self) -> GameConfig:
        self.config = GameConfig()
        self._dirty = True
        return self.config

    def save(self, *, force: bool = False) -> bool:
        """Writes config atomically to disk if dirty (or force=True). Returns True if written."""
        if not force and not self._dirty and self.path.exists():
            return False
        _atomic_write_json(self.path, self.config.to_dict())
        self._dirty = False
        return True