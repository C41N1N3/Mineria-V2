"""
Mineria BFS Voxel Sky & Block Lighting Engine
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md
(LIGHT-002, LIGHT-003, LIGHT-004, LIGHT-005, LIGHT-006, LIGHT-007, LIGHT-008, LIGHT-009)

Pure-Python, zero-allocation-friendly voxel lighting storage & BFS propagator:
- 1 byte per voxel (bytearray(16384)): high nibble = sky light (0..15), low nibble = block light (0..15)
- Top-down sun-column skylight + horizontal cave-mouth BFS decay
- Dual-queue BFS block-light propagation & removal (torches, glowing ores)
- Seamless cross-chunk light propagation returning touched chunk coords for remeshing
- Node-budgeted time-sliced step() to stay inside the 16.67 ms (60 FPS) frame budget
"""

from collections import deque
from typing import Deque, Dict, FrozenSet, Optional, Set, Tuple

from mineria.world.chunk_storage import (
    AIR_ID,
    CHUNK_HEIGHT,
    CHUNK_MAX_Y,
    CHUNK_MIN_Y,
    CHUNK_SIZE,
    CHUNK_VOLUME,
    ChunkStore,
)
from mineria.world.coordinates import get_chunk_coord

ChunkCoord = Tuple[int, int]
MAX_LIGHT: int = 15

# Emissive blocks (LIGHT-004, LIGHT-008, LIGHT-009)
BLOCK_LIGHT_EMISSION: Dict[str, int] = {
    "torch": 14,
    "diamond_ore": 4,
    "gold_ore": 3,
}

# Light-transmitting blocks (extra attenuation when passing through)
BLOCK_LIGHT_ATTENUATION: Dict[str, int] = {
    "torch": 1,
    "leaves": 2,
}

TRANSPARENT_BLOCKS: FrozenSet[str] = frozenset(BLOCK_LIGHT_ATTENUATION.keys())

_NEIGHBORS_6: Tuple[Tuple[int, int, int], ...] = (
    (1, 0, 0), (-1, 0, 0),
    (0, 1, 0), (0, -1, 0),
    (0, 0, 1), (0, 0, -1),
)


class LightColumn:
    """Packed 16x64x16 nibble-encoded light map (16 KB per chunk)."""

    __slots__ = ("cx", "cz", "data")

    def __init__(self, cx: int, cz: int) -> None:
        self.cx: int = cx
        self.cz: int = cz
        self.data: bytearray = bytearray(CHUNK_VOLUME)

    @staticmethod
    def _index(lx: int, y: int, lz: int) -> int:
        return ((y - CHUNK_MIN_Y) << 8) | (lz << 4) | lx

    def get_sky(self, lx: int, y: int, lz: int) -> int:
        if y < CHUNK_MIN_Y:
            return 0
        if y >= CHUNK_MAX_Y:
            return MAX_LIGHT
        return (self.data[self._index(lx, y, lz)] >> 4) & 0x0F

    def set_sky(self, lx: int, y: int, lz: int, level: int) -> None:
        if CHUNK_MIN_Y <= y < CHUNK_MAX_Y:
            idx = self._index(lx, y, lz)
            self.data[idx] = ((level & 0x0F) << 4) | (self.data[idx] & 0x0F)

    def get_block(self, lx: int, y: int, lz: int) -> int:
        if y < CHUNK_MIN_Y or y >= CHUNK_MAX_Y:
            return 0
        return self.data[self._index(lx, y, lz)] & 0x0F

    def set_block(self, lx: int, y: int, lz: int, level: int) -> None:
        if CHUNK_MIN_Y <= y < CHUNK_MAX_Y:
            idx = self._index(lx, y, lz)
            self.data[idx] = (self.data[idx] & 0xF0) | (level & 0x0F)


class LightEngine:
    """
    Pure-Python BFS voxel lighting engine bound to a ChunkStore.
    """

    __slots__ = (
        "store",
        "columns",
        "_block_add",
        "_block_rem",
        "_sky_add",
        "_sky_rem",
    )

    def __init__(self, store: ChunkStore) -> None:
        self.store: ChunkStore = store
        self.columns: Dict[ChunkCoord, LightColumn] = {}
        self._block_add: Deque[Tuple[int, int, int]] = deque()
        self._block_rem: Deque[Tuple[int, int, int, int]] = deque()
        self._sky_add: Deque[Tuple[int, int, int]] = deque()
        self._sky_rem: Deque[Tuple[int, int, int, int]] = deque()

    @property
    def pending_updates(self) -> int:
        return (
            len(self._block_add)
            + len(self._block_rem)
            + len(self._sky_add)
            + len(self._sky_rem)
        )

    def get_or_create_column(self, cx: int, cz: int) -> LightColumn:
        coord = (cx, cz)
        col = self.columns.get(coord)
        if col is None:
            col = LightColumn(cx, cz)
            self.columns[coord] = col
        return col

    def pop_column(self, cx: int, cz: int) -> None:
        self.columns.pop((cx, cz), None)

    def _attenuation(self, wx: int, wy: int, wz: int) -> int:
        """Returns light decay cost to enter (wx, wy, wz), or 16 if fully opaque."""
        bid = self.store.get_block_id(wx, wy, wz)
        if bid == AIR_ID:
            return 1
        name = self.store.get_block_name(wx, wy, wz)
        if name in BLOCK_LIGHT_ATTENUATION:
            return BLOCK_LIGHT_ATTENUATION[name]
        return MAX_LIGHT + 1  # Opaque solid block

    def get_sky_light(self, wx: int, wy: int, wz: int) -> int:
        if wy >= CHUNK_MAX_Y:
            return MAX_LIGHT
        if wy < CHUNK_MIN_Y:
            return 0
        cx, cz = get_chunk_coord(wx, wz)
        col = self.columns.get((cx, cz))
        if col is None:
            return MAX_LIGHT if self.store.get_block_id(wx, wy, wz) == AIR_ID else 0
        return col.get_sky(wx - cx * CHUNK_SIZE, wy, wz - cz * CHUNK_SIZE)

    def _set_sky_light(self, wx: int, wy: int, wz: int, level: int) -> ChunkCoord:
        cx, cz = get_chunk_coord(wx, wz)
        col = self.get_or_create_column(cx, cz)
        col.set_sky(wx - cx * CHUNK_SIZE, wy, wz - cz * CHUNK_SIZE, level)
        return (cx, cz)

    def get_block_light(self, wx: int, wy: int, wz: int) -> int:
        if wy < CHUNK_MIN_Y or wy >= CHUNK_MAX_Y:
            return 0
        cx, cz = get_chunk_coord(wx, wz)
        col = self.columns.get((cx, cz))
        if col is None:
            return 0
        return col.get_block(wx - cx * CHUNK_SIZE, wy, wz - cz * CHUNK_SIZE)

    def _set_block_light(self, wx: int, wy: int, wz: int, level: int) -> ChunkCoord:
        cx, cz = get_chunk_coord(wx, wz)
        col = self.get_or_create_column(cx, cz)
        col.set_block(wx - cx * CHUNK_SIZE, wy, wz - cz * CHUNK_SIZE, level)
        return (cx, cz)

    def get_effective_light(
        self,
        wx: int,
        wy: int,
        wz: int,
        *,
        sky_ambient: float = 1.0,
    ) -> float:
        """
        Combines sky light (scaled by DayNightCycle.ambient_light) with block light
        into a perceptual brightness multiplier in [0.12, 1.0] (LIGHT-002).
        """
        sky = self.get_sky_light(wx, wy, wz) * max(0.0, min(1.0, sky_ambient))
        blk = float(self.get_block_light(wx, wy, wz))
        norm = max(sky, blk) / float(MAX_LIGHT)
        return round(0.12 + 0.88 * (norm ** 1.35), 4)

    def sample_face_brightness(
        self,
        wx: int,
        wy: int,
        wz: int,
        normal: Tuple[int, int, int],
        *,
        sky_ambient: float = 1.0,
    ) -> float:
        """Samples lighting from the neighbor voxel facing `normal` for mesh vertex shading."""
        return self.get_effective_light(
            wx + normal[0],
            wy + normal[1],
            wz + normal[2],
            sky_ambient=sky_ambient,
        )

    # ------------------------------------------------------------------
    # Initial Chunk Illumination (LIGHT-003, LIGHT-009)
    # ------------------------------------------------------------------
    def initialize_chunk(self, cx: int, cz: int) -> None:
        """
        Computes initial top-down sky light columns and seeds emissive blocks
        (torches, glowing ores) inside chunk (cx, cz), queuing BFS spread.
        """
        lcol = self.get_or_create_column(cx, cz)
        col = self.store.get_column(cx, cz)
        max_solid_y = (
            (col.max_y_idx + CHUNK_MIN_Y)
            if (col is not None and col.non_empty_count > 0)
            else CHUNK_MIN_Y
        )
        if col is not None and col.overflow:
            max_solid_y = max(max_solid_y, max(wy for _, wy, _ in col.overflow))
        x0 = cx * CHUNK_SIZE
        z0 = cz * CHUNK_SIZE

        for lz in range(CHUNK_SIZE):
            wz = z0 + lz
            for lx in range(CHUNK_SIZE):
                wx = x0 + lx
                sky_val = MAX_LIGHT
                for y in range(CHUNK_MAX_Y - 1, CHUNK_MIN_Y - 1, -1):
                    bid = self.store.get_block_id(wx, y, wz)
                    if bid == AIR_ID:
                        lcol.set_sky(lx, y, lz, sky_val)
                        if sky_val > 1 and y <= max_solid_y:
                            self._sky_add.append((wx, y, wz))
                    else:
                        bname = self.store.get_block_name(wx, y, wz)
                        if bname in BLOCK_LIGHT_ATTENUATION:
                            sky_val = max(0, sky_val - BLOCK_LIGHT_ATTENUATION[bname])
                            lcol.set_sky(lx, y, lz, sky_val)
                            if sky_val > 1 and y <= max_solid_y:
                                self._sky_add.append((wx, y, wz))
                        else:
                            sky_val = 0
                            lcol.set_sky(lx, y, lz, 0)

                        emit = BLOCK_LIGHT_EMISSION.get(bname, 0) if bname else 0
                        if emit > 0:
                            lcol.set_block(lx, y, lz, emit)
                            self._block_add.append((wx, y, wz))

    # ------------------------------------------------------------------
    # Dynamic Light Sources & Block Edits (LIGHT-004, LIGHT-006, LIGHT-008)
    # ------------------------------------------------------------------
    def add_block_light(self, wx: int, wy: int, wz: int, level: int) -> None:
        level = max(0, min(MAX_LIGHT, int(level)))
        if level <= 0 or not (CHUNK_MIN_Y <= wy < CHUNK_MAX_Y):
            return
        if level > self.get_block_light(wx, wy, wz):
            self._set_block_light(wx, wy, wz, level)
            self._block_add.append((wx, wy, wz))

    def remove_block_light(self, wx: int, wy: int, wz: int) -> None:
        if not (CHUNK_MIN_Y <= wy < CHUNK_MAX_Y):
            return
        old_val = self.get_block_light(wx, wy, wz)
        if old_val > 0:
            self._set_block_light(wx, wy, wz, 0)
            self._block_rem.append((wx, wy, wz, old_val))

    def on_block_changed(
        self,
        wx: int,
        wy: int,
        wz: int,
        old_block: Optional[str],
        new_block: Optional[str],
    ) -> None:
        """Queues incremental sky and block light updates for a single voxel edit."""
        if not (CHUNK_MIN_Y <= wy < CHUNK_MAX_Y):
            return

        old_emit = BLOCK_LIGHT_EMISSION.get(old_block, 0) if old_block else 0
        new_emit = BLOCK_LIGHT_EMISSION.get(new_block, 0) if new_block else 0

        # Block light update
        if old_emit > new_emit:
            self.remove_block_light(wx, wy, wz)
        elif new_emit > 0:
            self.add_block_light(wx, wy, wz, new_emit)
        elif new_block is not None and new_block not in TRANSPARENT_BLOCKS:
            # Placed opaque block occludes existing block light here
            self.remove_block_light(wx, wy, wz)
        else:
            # Broke opaque block: let neighboring block lights flood into this voxel
            for dx, dy, dz in _NEIGHBORS_6:
                nx, ny, nz = wx + dx, wy + dy, wz + dz
                if self.get_block_light(nx, ny, nz) > 1:
                    self._block_add.appendleft((nx, ny, nz))

        # Sky light update
        if new_block is not None and new_block not in TRANSPARENT_BLOCKS:
            old_sky = self.get_sky_light(wx, wy, wz)
            if old_sky > 0:
                self._set_sky_light(wx, wy, wz, 0)
                self._sky_rem.appendleft((wx, wy, wz, old_sky))
        else:
            # Re-check vertical skylight column from above
            above_sky = self.get_sky_light(wx, wy + 1, wz)
            atten = 0 if new_block is None else BLOCK_LIGHT_ATTENUATION.get(new_block, 1)
            new_sky = max(0, above_sky - atten) if above_sky == MAX_LIGHT and atten == 0 else max(0, above_sky - max(1, atten))
            if new_sky > self.get_sky_light(wx, wy, wz):
                self._set_sky_light(wx, wy, wz, new_sky)
                self._sky_add.appendleft((wx, wy, wz))
            for dx, dy, dz in _NEIGHBORS_6:
                nx, ny, nz = wx + dx, wy + dy, wz + dz
                if self.get_sky_light(nx, ny, nz) > 1:
                    self._sky_add.appendleft((nx, ny, nz))

    # ------------------------------------------------------------------
    # Time-Sliced BFS Stepping (LIGHT-005, LIGHT-006, LIGHT-007)
    # ------------------------------------------------------------------
    def step(self, max_nodes: int = 2048) -> Tuple[int, Set[ChunkCoord]]:
        """
        Processes up to `max_nodes` BFS light updates (removals before additions).
        Returns (processed_nodes, touched_chunk_coords).
        """
        processed = 0
        touched: Set[ChunkCoord] = set()

        # 1. Block-light removal pass
        while self._block_rem and processed < max_nodes:
            x, y, z, old_val = self._block_rem.popleft()
            processed += 1
            touched.add(get_chunk_coord(x, z))
            for dx, dy, dz in _NEIGHBORS_6:
                nx, ny, nz = x + dx, y + dy, z + dz
                if not (CHUNK_MIN_Y <= ny < CHUNK_MAX_Y):
                    continue
                nval = self.get_block_light(nx, ny, nz)
                if nval == 0:
                    continue
                if nval < old_val:
                    # Preserve emissive sources inside the dark pocket
                    bname = self.store.get_block_name(nx, ny, nz)
                    emit = BLOCK_LIGHT_EMISSION.get(bname, 0) if bname else 0
                    if emit > 0:
                        self._block_add.append((nx, ny, nz))
                    else:
                        touched.add(self._set_block_light(nx, ny, nz, 0))
                        self._block_rem.append((nx, ny, nz, nval))
                else:
                    self._block_add.append((nx, ny, nz))

        # 2. Sky-light removal pass
        while self._sky_rem and processed < max_nodes:
            x, y, z, old_val = self._sky_rem.popleft()
            processed += 1
            touched.add(get_chunk_coord(x, z))
            for dx, dy, dz in _NEIGHBORS_6:
                nx, ny, nz = x + dx, y + dy, z + dz
                if not (CHUNK_MIN_Y <= ny < CHUNK_MAX_Y):
                    continue
                nval = self.get_sky_light(nx, ny, nz)
                if nval == 0:
                    continue
                # Vertical downward sunbeam (old_val == 15 and dy == -1) also clears 15
                if nval < old_val or (dy == -1 and old_val == MAX_LIGHT and nval == MAX_LIGHT):
                    touched.add(self._set_sky_light(nx, ny, nz, 0))
                    self._sky_rem.append((nx, ny, nz, nval))
                else:
                    self._sky_add.append((nx, ny, nz))

        # 3. Block-light propagation pass
        while self._block_add and processed < max_nodes:
            x, y, z = self._block_add.popleft()
            processed += 1
            val = self.get_block_light(x, y, z)
            if val <= 1:
                continue
            for dx, dy, dz in _NEIGHBORS_6:
                nx, ny, nz = x + dx, y + dy, z + dz
                if not (CHUNK_MIN_Y <= ny < CHUNK_MAX_Y):
                    continue
                cost = self._attenuation(nx, ny, nz)
                if cost > MAX_LIGHT:
                    continue
                n_next = val - cost
                if n_next > self.get_block_light(nx, ny, nz):
                    touched.add(self._set_block_light(nx, ny, nz, n_next))
                    self._block_add.append((nx, ny, nz))

        # 4. Sky-light propagation pass
        while self._sky_add and processed < max_nodes:
            x, y, z = self._sky_add.popleft()
            processed += 1
            val = self.get_sky_light(x, y, z)
            if val <= 1:
                continue
            for dx, dy, dz in _NEIGHBORS_6:
                nx, ny, nz = x + dx, y + dy, z + dz
                if not (CHUNK_MIN_Y <= ny < CHUNK_MAX_Y):
                    continue
                cost = self._attenuation(nx, ny, nz)
                if cost > MAX_LIGHT:
                    continue
                # Full sunlight travels straight down through air without decay
                n_next = MAX_LIGHT if (dy == -1 and val == MAX_LIGHT and cost == 1) else val - cost
                if n_next > self.get_sky_light(nx, ny, nz):
                    touched.add(self._set_sky_light(nx, ny, nz, n_next))
                    self._sky_add.append((nx, ny, nz))

        return (processed, touched)

    def flush(self, max_total_nodes: int = 200_000) -> Set[ChunkCoord]:
        """Drains all queued BFS lighting updates (for initial chunk load or tests)."""
        all_touched: Set[ChunkCoord] = set()
        remaining = max_total_nodes
        while self.pending_updates > 0 and remaining > 0:
            done, touched = self.step(max_nodes=min(4096, remaining))
            all_touched.update(touched)
            remaining -= done
            if done == 0:
                break
        return all_touched