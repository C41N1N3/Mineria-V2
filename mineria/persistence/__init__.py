"""
Mineria Pure-Python World & Player Persistence Subsystem
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (WORLD-011, SAVE-001, SAVE-002, SAVE-006..008)
"""

from mineria.persistence.io_utils import (
    SaveCorruptionError,
    atomic_write_bytes,
    backup_path_for,
    compute_sha256,
    read_envelope_json,
    write_envelope_json,
)
from mineria.persistence.player_save import (
    PLAYER_FILENAME,
    PLAYER_SCHEMA_VERSION,
    PlayerState,
    load_player_state,
    save_player_state,
)
from mineria.persistence.world_save import (
    CHUNK_FORMAT_VERSION,
    CHUNK_MAGIC,
    WORLD_SCHEMA_VERSION,
    WorldMetadata,
    WorldSaveManager,
    chunk_filename,
    deserialize_chunk_column,
    parse_chunk_filename,
    serialize_chunk_column,
)

__all__ = [
    "CHUNK_FORMAT_VERSION",
    "CHUNK_MAGIC",
    "PLAYER_FILENAME",
    "PLAYER_SCHEMA_VERSION",
    "SaveCorruptionError",
    "WORLD_SCHEMA_VERSION",
    "PlayerState",
    "WorldMetadata",
    "WorldSaveManager",
    "atomic_write_bytes",
    "backup_path_for",
    "chunk_filename",
    "compute_sha256",
    "deserialize_chunk_column",
    "load_player_state",
    "parse_chunk_filename",
    "read_envelope_json",
    "save_player_state",
    "serialize_chunk_column",
    "write_envelope_json",
]