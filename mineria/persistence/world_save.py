"""
Mineria World Metadata & Compressed Chunk Persistence
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (WORLD-011, SAVE-001, SAVE-006..008)

Serializes world metadata (world.json) and 16x64x16 ChunkColumn instances
(chunks/c_<cx>_<cz>.mchk) using zlib compression, portable block-name palettes,
atomic writes, rolling backups, and SHA-256 corruption detection.
"""

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import struct
import time
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple
import zlib

from mineria.persistence.io_utils import (
    SaveCorruptionError,
    atomic_write_bytes,
    backup_path_for,
    read_envelope_json,
    write_envelope_json,
)
from mineria.world.chunk_storage import (
    AIR_ID,
    CHUNK_HEIGHT,
    CHUNK_VOLUME,
    ChunkColumn,
    ChunkStore,
    ID_TO_BLOCK,
    register_block_id,
)

try:
    from version import VERSION as _GAME_VERSION
except ImportError:
    _GAME_VERSION = "0.2.0-dev"

WORLD_SCHEMA_VERSION: int = 1
CHUNK_MAGIC: bytes = b"MCHK"
CHUNK_FORMAT_VERSION: int = 1
_CHUNK_HEADER_STRUCT = struct.Struct(">4sB32s")
_CHUNK_BODY_LEN_STRUCT = struct.Struct(">II")


@dataclass(slots=True)
class WorldMetadata:
    """Persistent metadata for a Mineria world save (WORLD-011)."""

    world_name: str
    seed: int
    time_of_day: float = 0.25
    spawn_position: Tuple[float, float, float] = (0.0, 8.0, 0.0)
    generator_version: str = "1.0"
    game_version: str = _GAME_VERSION
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "world_name": str(self.world_name),
            "seed": int(self.seed),
            "time_of_day": float(self.time_of_day),
            "spawn_position": [float(self.spawn_position[0]), float(self.spawn_position[1]), float(self.spawn_position[2])],
            "generator_version": str(self.generator_version),
            "game_version": str(self.game_version),
            "created_at": float(self.created_at),
            "updated_at": float(self.updated_at),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "WorldMetadata":
        sp = data.get("spawn_position", (0.0, 8.0, 0.0))
        if not isinstance(sp, (list, tuple)) or len(sp) != 3:
            raise SaveCorruptionError(f"Invalid spawn_position in world metadata: {sp!r}")
        now = time.time()
        return cls(
            world_name=str(data["world_name"]),
            seed=int(data["seed"]),
            time_of_day=float(data.get("time_of_day", 0.25)) % 1.0,
            spawn_position=(float(sp[0]), float(sp[1]), float(sp[2])),
            generator_version=str(data.get("generator_version", "1.0")),
            game_version=str(data.get("game_version", _GAME_VERSION)),
            created_at=float(data.get("created_at", now)),
            updated_at=float(data.get("updated_at", now)),
        )


def chunk_filename(cx: int, cz: int) -> str:
    return f"c_{cx}_{cz}.mchk"


def parse_chunk_filename(name: str) -> Optional[Tuple[int, int]]:
    if not (name.startswith("c_") and name.endswith(".mchk")):
        return None
    parts = name[2:-5].split("_")
    if len(parts) != 2:
        return None
    try:
        return (int(parts[0]), int(parts[1]))
    except ValueError:
        return None


def serialize_chunk_column(col: ChunkColumn) -> bytes:
    """
    Serializes a ChunkColumn into a checksummed, zlib-compressed MCHK binary frame.
    Uses a local palette table so saved chunks remain independent of runtime block-ID ordering.
    """
    used_ids = sorted(set(col.blocks) - {AIR_ID})
    local_palette: List[str] = []
    runtime_to_local = bytearray(256)
    for local_idx, runtime_id in enumerate(used_ids, start=1):
        if runtime_id >= len(ID_TO_BLOCK) or ID_TO_BLOCK[runtime_id] is None:
            raise ValueError(f"Unmapped runtime block_id {runtime_id} in chunk ({col.cx}, {col.cz})")
        local_palette.append(ID_TO_BLOCK[runtime_id])  # type: ignore[arg-type]
        runtime_to_local[runtime_id] = local_idx

    remapped_blocks = col.blocks.translate(runtime_to_local)

    overflow_records: List[List[Any]] = []
    for (wx, wy, wz), runtime_id in col.overflow.items():
        if runtime_id == AIR_ID:
            continue
        b_name = ID_TO_BLOCK[runtime_id] if runtime_id < len(ID_TO_BLOCK) else None
        if b_name is not None:
            overflow_records.append([int(wx), int(wy), int(wz), b_name])

    palette_bytes = json.dumps(local_palette, separators=(",", ":")).encode("utf-8")
    overflow_bytes = json.dumps(overflow_records, separators=(",", ":")).encode("utf-8")
    raw_body = (
        _CHUNK_BODY_LEN_STRUCT.pack(len(palette_bytes), len(overflow_bytes))
        + palette_bytes
        + bytes(remapped_blocks)
        + overflow_bytes
    )
    compressed = zlib.compress(raw_body, level=6)
    digest = hashlib.sha256(compressed).digest()
    return _CHUNK_HEADER_STRUCT.pack(CHUNK_MAGIC, CHUNK_FORMAT_VERSION, digest) + compressed


def deserialize_chunk_column(data: bytes, cx: int, cz: int) -> ChunkColumn:
    """Deserializes and verifies an MCHK binary frame into a fresh ChunkColumn."""
    if len(data) < _CHUNK_HEADER_STRUCT.size:
        raise SaveCorruptionError(f"Truncated MCHK header for chunk ({cx}, {cz})")

    magic, version, expected_digest = _CHUNK_HEADER_STRUCT.unpack_from(data, 0)
    if magic != CHUNK_MAGIC:
        raise SaveCorruptionError(f"Invalid MCHK magic {magic!r} for chunk ({cx}, {cz})")
    if version != CHUNK_FORMAT_VERSION:
        raise SaveCorruptionError(f"Unsupported MCHK version {version} for chunk ({cx}, {cz})")

    compressed = data[_CHUNK_HEADER_STRUCT.size :]
    actual_digest = hashlib.sha256(compressed).digest()
    if actual_digest != expected_digest:
        raise SaveCorruptionError(f"SHA-256 checksum mismatch in chunk ({cx}, {cz})")

    try:
        raw_body = zlib.decompress(compressed)
    except zlib.error as exc:
        raise SaveCorruptionError(f"Failed to decompress chunk ({cx}, {cz}): {exc}") from exc

    if len(raw_body) < _CHUNK_BODY_LEN_STRUCT.size:
        raise SaveCorruptionError(f"Truncated MCHK body lengths for chunk ({cx}, {cz})")

    palette_len, overflow_len = _CHUNK_BODY_LEN_STRUCT.unpack_from(raw_body, 0)
    offset = _CHUNK_BODY_LEN_STRUCT.size
    expected_total = offset + palette_len + CHUNK_VOLUME + overflow_len
    if len(raw_body) != expected_total:
        raise SaveCorruptionError(
            f"Corrupt MCHK body size for chunk ({cx}, {cz}): expected {expected_total}, got {len(raw_body)}"
        )

    try:
        local_palette = json.loads(raw_body[offset : offset + palette_len].decode("utf-8"))
        offset += palette_len
        block_bytes = raw_body[offset : offset + CHUNK_VOLUME]
        offset += CHUNK_VOLUME
        overflow_records = json.loads(raw_body[offset : offset + overflow_len].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SaveCorruptionError(f"Corrupt JSON payload in chunk ({cx}, {cz}): {exc}") from exc

    local_to_runtime = bytearray(256)
    for local_idx, b_name in enumerate(local_palette, start=1):
        local_to_runtime[local_idx] = register_block_id(str(b_name))

    col = ChunkColumn(cx, cz)
    col.blocks = bytearray(block_bytes.translate(local_to_runtime))

    # Recompute sparse vertical bounds and non-empty block count
    non_empty = 0
    min_y = CHUNK_HEIGHT
    max_y = -1
    blocks = col.blocks
    for y_idx in range(CHUNK_HEIGHT):
        y_off = y_idx << 8
        zeros = blocks.count(b"\x00", y_off, y_off + 256)
        if zeros < 256:
            non_empty += 256 - zeros
            if y_idx < min_y:
                min_y = y_idx
            max_y = y_idx
    col.non_empty_count = non_empty
    col.min_y_idx = min_y
    col.max_y_idx = max_y

    for rec in overflow_records:
        if not isinstance(rec, list) or len(rec) != 4:
            raise SaveCorruptionError(f"Malformed overflow record in chunk ({cx}, {cz})")
        wx, wy, wz, b_name = int(rec[0]), int(rec[1]), int(rec[2]), str(rec[3])
        col.overflow[(wx, wy, wz)] = register_block_id(b_name)

    return col


class WorldSaveManager:
    """Manages persistent world.json metadata and chunks/*.mchk files for a single world directory."""

    __slots__ = ("world_dir", "chunks_dir", "metadata_path")

    def __init__(self, world_dir: Path) -> None:
        self.world_dir: Path = Path(world_dir)
        self.chunks_dir: Path = self.world_dir / "chunks"
        self.metadata_path: Path = self.world_dir / "world.json"

    def save_metadata(self, meta: WorldMetadata, *, backup: bool = True) -> Path:
        meta.updated_at = time.time()
        write_envelope_json(
            self.metadata_path,
            meta.to_dict(),
            schema_version=WORLD_SCHEMA_VERSION,
            backup=backup,
        )
        return self.metadata_path

    def load_metadata(self, *, fallback_to_backup: bool = True) -> WorldMetadata:
        payload = read_envelope_json(
            self.metadata_path,
            expected_schema_version=WORLD_SCHEMA_VERSION,
            fallback_to_backup=fallback_to_backup,
        )
        return WorldMetadata.from_dict(payload)

    def chunk_path(self, cx: int, cz: int) -> Path:
        return self.chunks_dir / chunk_filename(cx, cz)

    def save_chunk(self, col: ChunkColumn, *, backup: bool = True) -> Path:
        target = self.chunk_path(col.cx, col.cz)
        frame = serialize_chunk_column(col)
        atomic_write_bytes(target, frame, backup=backup)
        return target

    def load_chunk(
        self,
        cx: int,
        cz: int,
        store: ChunkStore,
        *,
        fallback_to_backup: bool = True,
    ) -> bool:
        """
        Loads chunk (cx, cz) into `store`.
        Returns True if the chunk existed on disk and was loaded, False if not saved yet.
        Raises SaveCorruptionError if the chunk file (and backup, if enabled) is corrupt.
        """
        target = self.chunk_path(cx, cz)
        bak = backup_path_for(target)
        if not target.exists() and not (fallback_to_backup and bak.exists()):
            return False

        primary_error: Optional[SaveCorruptionError] = None
        if target.exists():
            try:
                col = deserialize_chunk_column(target.read_bytes(), cx, cz)
                store.columns[(cx, cz)] = col
                return True
            except (OSError, SaveCorruptionError) as exc:
                primary_error = exc if isinstance(exc, SaveCorruptionError) else SaveCorruptionError(str(exc))

        if fallback_to_backup and bak.exists():
            try:
                col = deserialize_chunk_column(bak.read_bytes(), cx, cz)
                store.columns[(cx, cz)] = col
                return True
            except (OSError, SaveCorruptionError) as bak_exc:
                raise SaveCorruptionError(
                    f"Both primary ({primary_error}) and backup ({bak_exc}) failed for chunk ({cx}, {cz})"
                ) from bak_exc

        raise primary_error or SaveCorruptionError(f"Chunk ({cx}, {cz}) could not be loaded")

    def list_saved_chunk_coords(self) -> List[Tuple[int, int]]:
        if not self.chunks_dir.exists():
            return []
        coords: List[Tuple[int, int]] = []
        for entry in self.chunks_dir.iterdir():
            parsed = parse_chunk_filename(entry.name)
            if parsed is not None:
                coords.append(parsed)
        coords.sort()
        return coords

    def save_world(
        self,
        meta: WorldMetadata,
        store: ChunkStore,
        dirty_chunks: Optional[Iterable[Tuple[int, int]]] = None,
        *,
        backup: bool = True,
    ) -> int:
        """
        Saves world metadata and either all loaded chunks or only `dirty_chunks`.
        Returns the number of chunk files written.
        """
        self.save_metadata(meta, backup=backup)
        targets = list(dirty_chunks) if dirty_chunks is not None else list(store.columns.keys())
        written = 0
        for cx, cz in targets:
            col = store.get_column(cx, cz)
            if col is not None:
                self.save_chunk(col, backup=backup)
                written += 1
        return written

    def load_world(
        self,
        store: ChunkStore,
        *,
        fallback_to_backup: bool = True,
    ) -> Tuple[WorldMetadata, int]:
        """Loads world metadata and all persisted chunk columns into `store`."""
        meta = self.load_metadata(fallback_to_backup=fallback_to_backup)
        loaded = 0
        for cx, cz in self.list_saved_chunk_coords():
            if self.load_chunk(cx, cz, store, fallback_to_backup=fallback_to_backup):
                loaded += 1
        return meta, loaded

    @staticmethod
    def list_worlds(saves_root: Path) -> List[Tuple[Path, WorldMetadata]]:
        """Discovers valid worlds under `saves_root`, sorted by most recently updated."""
        root = Path(saves_root)
        if not root.exists():
            return []
        found: List[Tuple[Path, WorldMetadata]] = []
        for entry in root.iterdir():
            if not entry.is_dir():
                continue
            mgr = WorldSaveManager(entry)
            if mgr.metadata_path.exists() or backup_path_for(mgr.metadata_path).exists():
                try:
                    found.append((entry, mgr.load_metadata()))
                except SaveCorruptionError:
                    continue
        found.sort(key=lambda pair: pair[1].updated_at, reverse=True)
        return found