"""
Mineria Compact 16x64x16 Chunk Storage Subsystem
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (WORLD-001, WORLD-002, WORLD-004)

Stores per-chunk voxel occupancy as flat uint8 palette IDs in a bytearray(16384),
with vertical sparse bounds tracking and overflow dict fallback outside [-16, 48).
"""

from collections.abc import Mapping
from typing import Dict, Iterator, List, Optional, Tuple

from mineria.blocks.registry import BLOCK_TEXTURES

CHUNK_SIZE: int = 16
CHUNK_MIN_Y: int = -16
CHUNK_HEIGHT: int = 64
CHUNK_MAX_Y: int = CHUNK_MIN_Y + CHUNK_HEIGHT
CHUNK_VOLUME: int = CHUNK_SIZE * CHUNK_HEIGHT * CHUNK_SIZE

AIR_ID: int = 0
BLOCK_TO_ID: Dict[str, int] = {}
ID_TO_BLOCK: List[Optional[str]] = [None]

for _b_name in BLOCK_TEXTURES:
    BLOCK_TO_ID[_b_name] = len(ID_TO_BLOCK)
    ID_TO_BLOCK.append(_b_name)


def register_block_id(name: str) -> int:
    """Returns the palette ID (1..255) for block name, registering it if needed."""
    existing = BLOCK_TO_ID.get(name)
    if existing is not None:
        return existing
    if len(ID_TO_BLOCK) >= 256:
        raise ValueError("Block palette limit (255 non-air types) exceeded")
    new_id = len(ID_TO_BLOCK)
    BLOCK_TO_ID[name] = new_id
    ID_TO_BLOCK.append(name)
    return new_id


class ChunkColumn:
    """Compact 16x64x16 voxel column backed by a flat bytearray plus overflow dict."""

    __slots__ = (
        "cx",
        "cz",
        "blocks",
        "non_empty_count",
        "min_y_idx",
        "max_y_idx",
        "overflow",
    )

    def __init__(self, cx: int, cz: int) -> None:
        self.cx = cx
        self.cz = cz
        self.blocks = bytearray(CHUNK_VOLUME)
        self.non_empty_count = 0
        self.min_y_idx = CHUNK_HEIGHT
        self.max_y_idx = -1
        self.overflow: Dict[Tuple[int, int, int], int] = {}

    def set_local(self, lx: int, y: int, lz: int, block_id: int) -> None:
        """Sets palette ID at chunk-local (lx, y, lz); 0 removes any existing block."""
        if block_id == AIR_ID:
            self.delete_local(lx, y, lz)
            return
        y_idx = y - CHUNK_MIN_Y
        if 0 <= y_idx < CHUNK_HEIGHT:
            idx = (y_idx << 8) | (lz << 4) | lx
            if self.blocks[idx] == AIR_ID:
                self.non_empty_count += 1
            self.blocks[idx] = block_id
            if y_idx < self.min_y_idx:
                self.min_y_idx = y_idx
            if y_idx > self.max_y_idx:
                self.max_y_idx = y_idx
            return
        self.overflow[((self.cx << 4) + lx, y, (self.cz << 4) + lz)] = block_id

    def get_local(self, lx: int, y: int, lz: int) -> int:
        """Returns palette ID at chunk-local (lx, y, lz), or 0 for air."""
        y_idx = y - CHUNK_MIN_Y
        if 0 <= y_idx < CHUNK_HEIGHT:
            return self.blocks[(y_idx << 8) | (lz << 4) | lx]
        return self.overflow.get(((self.cx << 4) + lx, y, (self.cz << 4) + lz), AIR_ID)

    def delete_local(self, lx: int, y: int, lz: int) -> None:
        """Clears block at chunk-local (lx, y, lz) if non-air."""
        y_idx = y - CHUNK_MIN_Y
        if 0 <= y_idx < CHUNK_HEIGHT:
            idx = (y_idx << 8) | (lz << 4) | lx
            if self.blocks[idx] != AIR_ID:
                self.blocks[idx] = AIR_ID
                self.non_empty_count -= 1
                if self.non_empty_count == 0:
                    self.min_y_idx = CHUNK_HEIGHT
                    self.max_y_idx = -1
            return
        self.overflow.pop(((self.cx << 4) + lx, y, (self.cz << 4) + lz), None)


class ChunkStore:
    """Spatial registry mapping (cx, cz) chunk coordinates to ChunkColumn instances."""

    __slots__ = ("columns",)

    def __init__(self) -> None:
        self.columns: Dict[Tuple[int, int], ChunkColumn] = {}

    def get_column(self, cx: int, cz: int) -> Optional[ChunkColumn]:
        return self.columns.get((cx, cz))

    def get_or_create_column(self, cx: int, cz: int) -> ChunkColumn:
        key = (cx, cz)
        col = self.columns.get(key)
        if col is None:
            col = ChunkColumn(cx, cz)
            self.columns[key] = col
        return col

    def set_block(self, x: int, y: int, z: int, block_name: str) -> None:
        block_id = BLOCK_TO_ID.get(block_name)
        if block_id is None:
            block_id = register_block_id(block_name)
        col = self.get_or_create_column(x >> 4, z >> 4)
        col.set_local(x & 15, y, z & 15, block_id)

    def del_block(self, x: int, y: int, z: int) -> None:
        col = self.columns.get((x >> 4, z >> 4))
        if col is not None:
            col.delete_local(x & 15, y, z & 15)

    def get_block_id(self, x: int, y: int, z: int) -> int:
        col = self.columns.get((x >> 4, z >> 4))
        if col is None:
            return AIR_ID
        return col.get_local(x & 15, y, z & 15)

    def get_block_name(self, x: int, y: int, z: int) -> Optional[str]:
        b_id = self.get_block_id(x, y, z)
        if b_id == AIR_ID or b_id >= len(ID_TO_BLOCK):
            return None
        return ID_TO_BLOCK[b_id]

    def pop_column(self, cx: int, cz: int) -> None:
        self.columns.pop((cx, cz), None)

    def iter_column_coords(self, cx: int, cz: int) -> Iterator[Tuple[int, int, int]]:
        """Yields (x, y, z) world coordinates for all non-air blocks in chunk (cx, cz)."""
        col = self.columns.get((cx, cz))
        if col is None:
            return
        if col.non_empty_count > 0:
            blocks = col.blocks
            wx_base = cx << 4
            wz_base = cz << 4
            for y_idx in range(max(0, col.min_y_idx), min(CHUNK_HEIGHT, col.max_y_idx + 1)):
                y_off = y_idx << 8
                if blocks.count(b'\x00', y_off, y_off + 256) == 256:
                    continue
                wy = y_idx + CHUNK_MIN_Y
                for lz in range(CHUNK_SIZE):
                    wz = wz_base + lz
                    yz_off = y_off | (lz << 4)
                    for lx in range(CHUNK_SIZE):
                        if blocks[yz_off | lx]:
                            yield (wx_base + lx, wy, wz)
        for pos in col.overflow:
            yield pos


class WorldView(Mapping):
    """Read-only Mapping adapter exposing ChunkStore as a (x, y, z) -> block_name mapping."""

    __slots__ = ("_store",)

    def __init__(self, store: ChunkStore) -> None:
        self._store = store

    def __contains__(self, pos: object) -> bool:
        if not isinstance(pos, tuple) or len(pos) != 3:
            return False
        return self._store.get_block_id(pos[0], pos[1], pos[2]) != AIR_ID

    def __getitem__(self, pos: Tuple[int, int, int]) -> str:
        name = self._store.get_block_name(pos[0], pos[1], pos[2])
        if name is None:
            raise KeyError(pos)
        return name

    def get(self, pos: Tuple[int, int, int], default: Optional[str] = None) -> Optional[str]:
        name = self._store.get_block_name(pos[0], pos[1], pos[2])
        return default if name is None else name

    def __len__(self) -> int:
        return sum(col.non_empty_count + len(col.overflow) for col in self._store.columns.values())

    def __iter__(self) -> Iterator[Tuple[int, int, int]]:
        for cx, cz in list(self._store.columns.keys()):
            yield from self._store.iter_column_coords(cx, cz)

    def items(self):
        id_to_block = ID_TO_BLOCK
        for (cx, cz), col in self._store.columns.items():
            if col.non_empty_count > 0:
                blocks = col.blocks
                wx_base = cx << 4
                wz_base = cz << 4
                for y_idx in range(max(0, col.min_y_idx), min(CHUNK_HEIGHT, col.max_y_idx + 1)):
                    y_off = y_idx << 8
                    if blocks.count(b'\x00', y_off, y_off + 256) == 256:
                        continue
                    wy = y_idx + CHUNK_MIN_Y
                    for lz in range(CHUNK_SIZE):
                        wz = wz_base + lz
                        yz_off = y_off | (lz << 4)
                        for lx in range(CHUNK_SIZE):
                            b_id = blocks[yz_off | lx]
                            if b_id:
                                yield ((wx_base + lx, wy, wz), id_to_block[b_id])
            for pos, b_id in col.overflow.items():
                if b_id:
                    yield (pos, id_to_block[b_id])
