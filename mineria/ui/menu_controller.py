"""
Mineria Pause, Settings & World-Select Menu State Machine
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (UI-005, PAUSE-001)

Pure-Python headless menu controller with:
- Back-stack navigation across Title, World Select, World Create, In-Game, Pause, Settings, Inventory
- Explicit simulation_paused and mouse_locked gating flags for Mineria.py
- Transactional Settings draft editor wired to ConfigManager + optional SoundEventBus
- World discovery, creation, selection, and safe deletion via WorldSaveManager.list_worlds
- Dirty-flagged MenuSnapshot polling (zero work on idle frames) & declarative MenuAction queue
"""

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
import shutil
from typing import Any, Dict, List, Optional, Tuple

from mineria.core.config import ConfigManager, GameConfig, VALID_DIFFICULTIES
from mineria.persistence.world_save import WorldSaveManager


class MenuScreen(str, Enum):
    TITLE = "title"
    WORLD_SELECT = "world_select"
    WORLD_CREATE = "world_create"
    IN_GAME = "in_game"
    PAUSE = "pause"
    SETTINGS = "settings"
    INVENTORY = "inventory"


_PAUSED_SCREENS = frozenset({
    MenuScreen.TITLE,
    MenuScreen.WORLD_SELECT,
    MenuScreen.WORLD_CREATE,
    MenuScreen.PAUSE,
    MenuScreen.SETTINGS,
})

_EDITABLE_CONFIG_KEYS = frozenset({
    "render_distance",
    "fov",
    "vsync",
    "fullscreen",
    "mesh_budget_ms",
    "show_debug_hud",
    "mouse_sensitivity",
    "invert_y",
    "master_volume",
    "music_volume",
    "sfx_volume",
    "autosave_interval_s",
    "difficulty",
})


@dataclass(frozen=True, slots=True)
class WorldEntry:
    """Lightweight summary row for World Select screen."""

    world_dir: Path
    world_name: str
    seed: int
    updated_at: float
    game_version: str


@dataclass(frozen=True, slots=True)
class MenuAction:
    """Declarative command emitted by MenuController for the host runtime (Mineria.py)."""

    kind: str
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class MenuSnapshot:
    """Immutable dirty-flagged view-model snapshot for UI rendering."""

    screen: MenuScreen
    simulation_paused: bool
    mouse_locked: bool
    can_go_back: bool
    worlds: Tuple[WorldEntry, ...]
    selected_world_index: int
    settings_draft: Dict[str, Any]
    settings_dirty: bool
    status_message: str
    revision: int


def _sanitize_world_slug(name: str) -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in ("-", "_")) else "_" for ch in name.strip())
    cleaned = cleaned.strip("_")
    return cleaned or "world"


class MenuController:
    """
    Headless state machine governing Title, World Select, Pause, Settings,
    and Inventory overlays with dirty-flagged snapshots and action queueing.
    """

    def __init__(
        self,
        config_manager: Optional[ConfigManager] = None,
        *,
        initial_screen: MenuScreen = MenuScreen.TITLE,
        audio_bus: Optional[Any] = None,
    ) -> None:
        self._config_manager = config_manager
        self._audio_bus = audio_bus
        self._stack: List[MenuScreen] = [initial_screen]
        self._worlds: List[WorldEntry] = []
        self._selected_world_index: int = -1
        self._settings_draft: Dict[str, Any] = {}
        self._settings_dirty: bool = False
        self._status_message: str = ""
        self._actions: List[MenuAction] = []
        self._world_active: bool = (initial_screen not in (MenuScreen.TITLE, MenuScreen.WORLD_SELECT, MenuScreen.WORLD_CREATE))
        self._revision: int = 1
        self._dirty: bool = True

    @property
    def screen(self) -> MenuScreen:
        return self._stack[-1]

    @property
    def simulation_paused(self) -> bool:
        return self.screen in _PAUSED_SCREENS

    @property
    def mouse_locked(self) -> bool:
        return self.screen == MenuScreen.IN_GAME

    @property
    def world_active(self) -> bool:
        """True when a playable world instance is currently loaded."""
        return self._world_active

    def _mark_dirty(self) -> None:
        self._revision += 1
        self._dirty = True

    def _play_click(self) -> None:
        if self._audio_bus is not None and hasattr(self._audio_bus, "emit"):
            try:
                self._audio_bus.emit("ui.click")
            except KeyError:
                pass

    def _live_config(self) -> GameConfig:
        if self._config_manager is not None:
            return self._config_manager.config
        return GameConfig()

    def _reset_to(self, screen: MenuScreen) -> None:
        self._stack = [screen]
        self._mark_dirty()

    def _push(self, screen: MenuScreen) -> None:
        if self.screen != screen:
            self._stack.append(screen)
            self._mark_dirty()

    def _pop(self) -> bool:
        if len(self._stack) <= 1:
            return False
        self._stack.pop()
        self._mark_dirty()
        return True

    # ---- Navigation & Pause Gating ----

    def handle_escape(self) -> MenuScreen:
        """Standard Escape-key state transition across all screens."""
        cur = self.screen
        if cur == MenuScreen.IN_GAME:
            self._play_click()
            self._push(MenuScreen.PAUSE)
        elif cur == MenuScreen.INVENTORY:
            self._play_click()
            self._pop()
        elif cur == MenuScreen.PAUSE:
            self._play_click()
            self._pop()
        elif cur == MenuScreen.SETTINGS:
            self.discard_settings()
            self._play_click()
            self._pop()
        elif cur in (MenuScreen.WORLD_SELECT, MenuScreen.WORLD_CREATE):
            self._play_click()
            self._pop()
        return self.screen

    def toggle_inventory(self) -> bool:
        """Toggles INVENTORY overlay when in-game; returns True if inventory is now open."""
        if self.screen == MenuScreen.IN_GAME:
            self._play_click()
            self._push(MenuScreen.INVENTORY)
            return True
        if self.screen == MenuScreen.INVENTORY:
            self._play_click()
            self._pop()
            return False
        return False

    def resume(self) -> bool:
        """Resumes active gameplay from PAUSE or INVENTORY."""
        if self.screen in (MenuScreen.PAUSE, MenuScreen.INVENTORY):
            self._play_click()
            self._reset_to(MenuScreen.IN_GAME)
            return True
        return False

    def open_world_select(self, saves_root: Optional[Path] = None) -> None:
        self._play_click()
        if saves_root is not None:
            self.refresh_worlds(saves_root)
        self._push(MenuScreen.WORLD_SELECT)

    def open_world_create(self) -> None:
        self._play_click()
        self._push(MenuScreen.WORLD_CREATE)

    def go_back(self) -> bool:
        if self.screen == MenuScreen.SETTINGS:
            self.discard_settings()
        if self._pop():
            self._play_click()
            return True
        return False

    # ---- World Select & Lifecycle Actions ----

    def refresh_worlds(self, saves_root: Path) -> List[WorldEntry]:
        """Scans saves_root via WorldSaveManager.list_worlds (newest first)."""
        discovered = WorldSaveManager.list_worlds(Path(saves_root))
        entries = [
            WorldEntry(
                world_dir=wdir,
                world_name=meta.world_name,
                seed=meta.seed,
                updated_at=meta.updated_at,
                game_version=meta.game_version,
            )
            for wdir, meta in discovered
        ]
        entries.sort(key=lambda e: e.updated_at, reverse=True)
        self._worlds = entries
        if not entries:
            self._selected_world_index = -1
        else:
            self._selected_world_index = max(0, min(self._selected_world_index, len(entries) - 1))
        self._mark_dirty()
        return list(self._worlds)

    def select_world(self, index: int) -> Optional[WorldEntry]:
        if not self._worlds:
            self._selected_world_index = -1
            return None
        clamped = max(0, min(int(index), len(self._worlds) - 1))
        if clamped != self._selected_world_index:
            self._selected_world_index = clamped
            self._play_click()
            self._mark_dirty()
        return self._worlds[self._selected_world_index]

    def launch_selected_world(self) -> Optional[MenuAction]:
        if not self._worlds or not (0 <= self._selected_world_index < len(self._worlds)):
            self._status_message = "No world selected."
            self._mark_dirty()
            return None
        entry = self._worlds[self._selected_world_index]
        self._play_click()
        action = MenuAction(
            kind="launch_world",
            payload={
                "world_dir": str(entry.world_dir),
                "world_name": entry.world_name,
                "seed": entry.seed,
            },
        )
        self._actions.append(action)
        self._world_active = True
        self._status_message = f"Loading {entry.world_name}..."
        self._reset_to(MenuScreen.IN_GAME)
        return action

    def create_world(
        self,
        world_name: str,
        *,
        seed: int = 1337,
        difficulty: str = "normal",
        saves_root: Optional[Path] = None,
    ) -> Optional[MenuAction]:
        cleaned_name = world_name.strip()
        if not cleaned_name:
            self._status_message = "World name cannot be empty."
            self._mark_dirty()
            return None

        diff = difficulty.lower() if isinstance(difficulty, str) and difficulty.lower() in VALID_DIFFICULTIES else "normal"
        slug = _sanitize_world_slug(cleaned_name)
        world_dir = str((Path(saves_root) / slug)) if saves_root is not None else slug

        self._play_click()
        action = MenuAction(
            kind="create_world",
            payload={
                "world_name": cleaned_name,
                "world_dir": world_dir,
                "seed": int(seed),
                "difficulty": diff,
            },
        )
        self._actions.append(action)
        self._world_active = True
        self._status_message = f"Creating {cleaned_name}..."
        self._reset_to(MenuScreen.IN_GAME)
        return action

    def play_default_or_new(
        self,
        saves_root: Path,
        *,
        default_name: str = "Default World",
        fallback_seed: int = 1337,
        difficulty: Optional[str] = None,
    ) -> MenuAction:
        """Single-click Title 'Play / Continue': loads newest saved world or creates a new one."""
        worlds = self.refresh_worlds(saves_root)
        if worlds:
            self._selected_world_index = 0
            action = self.launch_selected_world()
            assert action is not None
            return action
        diff = difficulty or self._live_config().difficulty
        action = self.create_world(
            default_name,
            seed=fallback_seed,
            difficulty=diff,
            saves_root=saves_root,
        )
        assert action is not None
        return action

    def delete_selected_world(self, saves_root: Path) -> bool:
        """Safely deletes the selected world directory if it resides under saves_root."""
        if not self._worlds or not (0 <= self._selected_world_index < len(self._worlds)):
            return False
        entry = self._worlds[self._selected_world_index]
        root_resolved = Path(saves_root).resolve()
        target_resolved = entry.world_dir.resolve()
        if root_resolved not in target_resolved.parents:
            self._status_message = "Refused to delete path outside saves directory."
            self._mark_dirty()
            return False
        if target_resolved.exists():
            shutil.rmtree(target_resolved)
        self._play_click()
        self._status_message = f"Deleted {entry.world_name}."
        self.refresh_worlds(saves_root)
        return True

    # ---- Transactional Settings Editor ----

    def open_settings(self) -> Dict[str, Any]:
        """Opens Settings and snapshots current live config into a staging draft."""
        self._play_click()
        cfg = self._live_config().to_dict()
        self._settings_draft = {k: cfg[k] for k in _EDITABLE_CONFIG_KEYS if k in cfg}
        self._settings_dirty = False
        self._push(MenuScreen.SETTINGS)
        return dict(self._settings_draft)

    def set_setting(self, key: str, value: Any) -> None:
        if key not in _EDITABLE_CONFIG_KEYS:
            raise KeyError(f"Unsupported setting key: {key!r}")
        if self._settings_draft.get(key) != value:
            self._settings_draft[key] = value
            self._settings_dirty = True
            self._mark_dirty()

    def apply_settings(self) -> List[str]:
        """Commits staged draft settings to ConfigManager, persists to disk, and syncs audio."""
        if not self._settings_draft:
            return []
        changed: List[str] = []
        if self._config_manager is not None:
            changed = sorted(self._config_manager.update(**self._settings_draft))
            self._config_manager.save()
            cfg = self._config_manager.config
        else:
            cfg = GameConfig(**self._settings_draft)
            changed = sorted(self._settings_draft.keys())

        if self._audio_bus is not None and hasattr(self._audio_bus, "sync_from_config"):
            self._audio_bus.sync_from_config(cfg)

        # Refresh draft with clamped/validated values from GameConfig
        live = cfg.to_dict()
        self._settings_draft = {k: live[k] for k in _EDITABLE_CONFIG_KEYS if k in live}
        self._settings_dirty = False
        self._play_click()
        self._status_message = "Settings saved."
        self._actions.append(MenuAction("apply_config", {"changed": changed}))
        self._mark_dirty()
        return changed

    def apply_settings_and_back(self) -> List[str]:
        """Commits settings and pops back to the parent screen (TITLE or PAUSE)."""
        changed = self.apply_settings()
        self._pop()
        return changed

    def discard_settings(self) -> None:
        live = self._live_config().to_dict()
        self._settings_draft = {k: live[k] for k in _EDITABLE_CONFIG_KEYS if k in live}
        self._settings_dirty = False
        self._mark_dirty()

    def reset_settings_to_defaults(self) -> None:
        if self._config_manager is not None:
            cfg = self._config_manager.reset_defaults()
            self._config_manager.save(force=True)
        else:
            cfg = GameConfig()
        if self._audio_bus is not None and hasattr(self._audio_bus, "sync_from_config"):
            self._audio_bus.sync_from_config(cfg)
        live = cfg.to_dict()
        self._settings_draft = {k: live[k] for k in _EDITABLE_CONFIG_KEYS if k in live}
        self._settings_dirty = False
        self._play_click()
        self._status_message = "Settings reset to defaults."
        self._actions.append(MenuAction("apply_config", {"changed": sorted(_EDITABLE_CONFIG_KEYS)}))
        self._mark_dirty()

    # ---- Pause & App Lifecycle Actions ----

    def quick_save(self) -> MenuAction:
        self._play_click()
        action = MenuAction("save_world", {})
        self._actions.append(action)
        self._status_message = "World saved."
        self._mark_dirty()
        return action

    def save_and_quit_to_title(self) -> MenuAction:
        self._play_click()
        action = MenuAction("save_and_quit_to_title", {"save": self._world_active})
        self._world_active = False
        self._actions.append(action)
        self._status_message = ""
        self._reset_to(MenuScreen.TITLE)
        return action

    def quit_app(self) -> MenuAction:
        self._play_click()
        action = MenuAction("quit_app", {"save": self._world_active})
        self._actions.append(action)
        self._mark_dirty()
        return action

    # ---- Dirty-Flagged Snapshot & Action Polling ----

    def poll_snapshot(self, *, force: bool = False) -> Optional[MenuSnapshot]:
        """Returns a new immutable MenuSnapshot only when dirty (zero work on idle frames)."""
        if not self._dirty and not force:
            return None
        self._dirty = False
        return MenuSnapshot(
            screen=self.screen,
            simulation_paused=self.simulation_paused,
            mouse_locked=self.mouse_locked,
            can_go_back=len(self._stack) > 1,
            worlds=tuple(self._worlds),
            selected_world_index=self._selected_world_index,
            settings_draft=dict(self._settings_draft),
            settings_dirty=self._settings_dirty,
            status_message=self._status_message,
            revision=self._revision,
        )

    def drain_actions(self) -> List[MenuAction]:
        """Consumes and returns all queued host actions in FIFO order."""
        out = self._actions
        self._actions = []
        return out