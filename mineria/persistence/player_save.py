"""
Mineria Player State Persistence
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (SAVE-002, SAVE-006..008)

Serializes player position, look orientation, health/defense stats, and full
Inventory / hotbar state to an atomic, SHA-256-verified player.json file.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping, Tuple

from mineria.inventory import Inventory, create_starter_inventory
from mineria.persistence.io_utils import (
    SaveCorruptionError,
    read_envelope_json,
    write_envelope_json,
)

PLAYER_SCHEMA_VERSION: int = 1
PLAYER_FILENAME: str = "player.json"


@dataclass(slots=True)
class PlayerState:
    """Serializable snapshot of the player's runtime state and inventory (SAVE-002)."""

    position: Tuple[float, float, float] = (0.0, 8.0, 0.0)
    rotation_y: float = 0.0
    camera_pitch: float = 0.0
    hp: int = 100
    max_hp: int = 100
    defense: int = 4
    inventory: Inventory = field(default_factory=create_starter_inventory)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "position": [
                float(self.position[0]),
                float(self.position[1]),
                float(self.position[2]),
            ],
            "rotation_y": float(self.rotation_y),
            "camera_pitch": float(self.camera_pitch),
            "hp": int(self.hp),
            "max_hp": int(self.max_hp),
            "defense": int(self.defense),
            "inventory": self.inventory.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PlayerState":
        pos = data.get("position")
        if not isinstance(pos, (list, tuple)) or len(pos) != 3:
            raise SaveCorruptionError(f"Invalid player position in player save: {pos!r}")

        max_hp = max(1, int(data.get("max_hp", 100)))
        hp = max(0, min(max_hp, int(data.get("hp", max_hp))))
        defense = max(0, int(data.get("defense", 4)))

        inv_raw = data.get("inventory")
        if not isinstance(inv_raw, Mapping):
            raise SaveCorruptionError("Missing or invalid inventory object in player save")
        try:
            inv = Inventory.from_dict(inv_raw)
        except (KeyError, ValueError, TypeError, IndexError) as exc:
            raise SaveCorruptionError(f"Corrupt inventory in player save: {exc}") from exc

        return cls(
            position=(float(pos[0]), float(pos[1]), float(pos[2])),
            rotation_y=float(data.get("rotation_y", 0.0)),
            camera_pitch=float(data.get("camera_pitch", 0.0)),
            hp=hp,
            max_hp=max_hp,
            defense=defense,
            inventory=inv,
        )


def save_player_state(world_dir: Path, state: PlayerState, *, backup: bool = True) -> Path:
    """Atomically writes PlayerState to `<world_dir>/player.json` with SHA-256 verification."""
    target = Path(world_dir) / PLAYER_FILENAME
    write_envelope_json(
        target,
        state.to_dict(),
        schema_version=PLAYER_SCHEMA_VERSION,
        backup=backup,
    )
    return target


def load_player_state(world_dir: Path, *, fallback_to_backup: bool = True) -> PlayerState:
    """Loads and verifies PlayerState from `<world_dir>/player.json` (falling back to `.bak`)."""
    target = Path(world_dir) / PLAYER_FILENAME
    payload = read_envelope_json(
        target,
        expected_schema_version=PLAYER_SCHEMA_VERSION,
        fallback_to_backup=fallback_to_backup,
    )
    return PlayerState.from_dict(payload)