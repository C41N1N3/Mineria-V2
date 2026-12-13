"""
Mineria Compact 16x64x16 Chunk Storage Subsystem
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (WORLD-001, WORLD-002, WORLD-004)

Stores per-chunk voxel occupancy as flat uint8 palette IDs in a bytearray(16384),
with vertical sparse bounds tracking and overflow dict fallback outside [-16, 48).
"""

from typing import Dict, List, Optional, Tuple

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
