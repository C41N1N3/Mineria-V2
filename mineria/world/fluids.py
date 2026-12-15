"""
Mineria Voxel Fluid Simulation & Time-Sliced Propagation
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (FLUID-001 to FLUID-007)

Pure-Python packed fluid storage and cellular propagation engine:
- 1 byte per voxel (bytearray(16384)): high nibble = FluidKind (NONE/WATER/LAVA), low nibble = level (0..8)
- Water (level 8 source, 7-block horizontal reach, infinite 2-source rule)
- Lava (hazardous luminous fluid, 3-block reach, slower viscosity, contact DPS)
- Clean gravity waterfalls, horizontal spread, source-removal drainage, and water+lava solidification
- Time-sliced step() returning cross-chunk touched coordinates for ChunkMeshScheduler
- Fluid collision/buoyancy/hazard sampling for player & mob physics
"""

from collections import deque
from dataclasses import dataclass
from enum import IntEnum
import math
from typing import Deque, Dict, Optional, Set, Tuple

from mineria.world.chunk_storage import (
    AIR_ID,
    CHUNK_MAX_Y,
    CHUNK_MIN_Y,
    CHUNK_SIZE,
    CHUNK_VOLUME,
    ChunkStore,
)
from mineria.world.coordinates import get_chunk_coord

ChunkCoord = Tuple[int, int]
SOURCE_LEVEL: int = 8
FALLING_LEVEL: int = 7

_CARDINALS: Tuple[Tuple[int, int], ...] = ((1, 0), (-1, 0), (0, 1), (0, -1))
_NEIGHBORS_6: Tuple[Tuple[int, int, int], ...] = (
    (1, 0, 0), (-1, 0, 0),
    (0, 1, 0), (0, -1, 0),
    (0, 0, 1), (0, 0, -1),
)


class FluidKind(IntEnum):
    NONE = 0
    WATER = 1
    LAVA = 2


@dataclass(frozen=True, slots=True)
class FluidSpec:
    """Immutable physical and propagation constants for a fluid type."""

    kind: FluidKind
    name: str
    horizontal_decay: int
    tick_interval_s: float
    infinite_source: bool
    light_emission: int
    contact_dps: float
    drag: float
    buoyancy: float


FLUID_SPECS: Dict[FluidKind, FluidSpec] = {
    FluidKind.WATER: FluidSpec(
        kind=FluidKind.WATER,
        name="water",
        horizontal_decay=1,
        tick_interval_s=0.20,
        infinite_source=True,
        light_emission=0,
        contact_dps=0.0,
        drag=0.45,
        buoyancy=12.0,
    ),
    FluidKind.LAVA: FluidSpec(
        kind=FluidKind.LAVA,
        name="lava",
        horizontal_decay=2,
        tick_interval_s=0.60,
        infinite_source=False,
        light_emission=15,
        contact_dps=20.0,
        drag=0.70,
        buoyancy=6.0,
    ),
}


@dataclass(frozen=True, slots=True)
class FluidPhysicsSample:
    """Fluid physics modifiers at a world position (FLUID-006)."""

    in_fluid: bool
    kind: FluidKind
    level: int
    drag: float
    buoyancy: float
    contact_dps: float


_DRY_SAMPLE = FluidPhysicsSample(
    in_fluid=False,
    kind=FluidKind.NONE,
    level=0,
    drag=0.0,
    buoyancy=0.0,
    contact_dps=0.0,
)


class FluidColumn:
    """Packed 16x64x16 nibble-encoded fluid volume (16 KB per chunk)."""

    __slots__ = ("cx", "cz", "data")

    def __init__(self, cx: int, cz: int) -> None:
        self.cx: int = cx
        self.cz: int = cz
        self.data: bytearray = bytearray(CHUNK_VOLUME)

    @staticmethod
    def _index(lx: int, y: int, lz: int) -> int:
        return ((y - CHUNK_MIN_Y) << 8) | (lz << 4) | lx

    def get_cell(self, lx: int, y: int, lz: int) -> Tuple[FluidKind, int]:
        if y < CHUNK_MIN_Y or y >= CHUNK_MAX_Y:
            return (FluidKind.NONE, 0)
        raw = self.data[self._index(lx, y, lz)]
        if raw == 0:
            return (FluidKind.NONE, 0)
        return (FluidKind((raw >> 4) & 0x0F), raw & 0x0F)

    def set_cell(self, lx: int, y: int, lz: int, kind: FluidKind, level: int) -> None:
        if CHUNK_MIN_Y <= y < CHUNK_MAX_Y:
            idx = self._index(lx, y, lz)
            if kind == FluidKind.NONE or level <= 0:
                self.data[idx] = 0
            else:
                self.data[idx] = ((int(kind) & 0x0F) << 4) | (min(SOURCE_LEVEL, int(level)) & 0x0F)


class FluidEngine:
    """
    Time-sliced, cross-chunk voxel fluid simulation engine bound to ChunkStore
    (FLUID-001 to FLUID-007).
    """

    __slots__ = (
        "store",
        "columns",
        "_water_queue",
        "_water_queued",
        "_lava_queue",
        "_lava_queued",
        "_water_accum",
        "_lava_accum",
    )

    def __init__(self, store: ChunkStore) -> None:
        self.store: ChunkStore = store
        self.columns: Dict[ChunkCoord, FluidColumn] = {}
        self._water_queue: Deque[Tuple[int, int, int]] = deque()
        self._water_queued: Set[Tuple[int, int, int]] = set()
        self._lava_queue: Deque[Tuple[int, int, int]] = deque()
        self._lava_queued: Set[Tuple[int, int, int]] = set()
        self._water_accum: float = 0.0
        self._lava_accum: float = 0.0

    @property
    def pending_updates(self) -> int:
        return len(self._water_queue) + len(self._lava_queue)

    def get_or_create_column(self, cx: int, cz: int) -> FluidColumn:
        coord = (cx, cz)
        col = self.columns.get(coord)
        if col is None:
            col = FluidColumn(cx, cz)
            self.columns[coord] = col
        return col

    def pop_column(self, cx: int, cz: int) -> None:
        self.columns.pop((cx, cz), None)

    def get_fluid(self, wx: int, wy: int, wz: int) -> Tuple[FluidKind, int]:
        if wy < CHUNK_MIN_Y or wy >= CHUNK_MAX_Y:
            return (FluidKind.NONE, 0)
        cx, cz = get_chunk_coord(wx, wz)
        col = self.columns.get((cx, cz))
        if col is None:
            return (FluidKind.NONE, 0)
        return col.get_cell(wx - cx * CHUNK_SIZE, wy, wz - cz * CHUNK_SIZE)

    def _set_fluid(
        self,
        wx: int,
        wy: int,
        wz: int,
        kind: FluidKind,
        level: int,
    ) -> ChunkCoord:
        cx, cz = get_chunk_coord(wx, wz)
        col = self.get_or_create_column(cx, cz)
        col.set_cell(wx - cx * CHUNK_SIZE, wy, wz - cz * CHUNK_SIZE, kind, level)
        return (cx, cz)

    def _is_solid(self, wx: int, wy: int, wz: int) -> bool:
        if wy < CHUNK_MIN_Y:
            return True
        return self.store.get_block_id(wx, wy, wz) != AIR_ID

    def _enqueue(self, wx: int, wy: int, wz: int, kind: FluidKind) -> None:
        if not (CHUNK_MIN_Y <= wy < CHUNK_MAX_Y):
            return
        pos = (wx, wy, wz)
        if kind == FluidKind.LAVA:
            if pos not in self._lava_queued:
                self._lava_queued.add(pos)
                self._lava_queue.append(pos)
        else:
            if pos not in self._water_queued:
                self._water_queued.add(pos)
                self._water_queue.append(pos)

    def _enqueue_neighbors(self, wx: int, wy: int, wz: int, kind: FluidKind) -> None:
        for dx, dy, dz in _NEIGHBORS_6:
            self._enqueue(wx + dx, wy + dy, wz + dz, kind)

    def place_source(self, wx: int, wy: int, wz: int, kind: FluidKind = FluidKind.WATER) -> bool:
        """Places a fluid source block (level 8) into air and schedules propagation."""
        if kind == FluidKind.NONE or not (CHUNK_MIN_Y <= wy < CHUNK_MAX_Y):
            return False
        if self._is_solid(wx, wy, wz):
            return False
        self._set_fluid(wx, wy, wz, kind, SOURCE_LEVEL)
        self._enqueue(wx, wy, wz, kind)
        self._enqueue_neighbors(wx, wy, wz, kind)
        return True

    def remove_fluid(self, wx: int, wy: int, wz: int) -> bool:
        """Clears fluid at (wx, wy, wz) and wakes neighbors to drain or refill."""
        old_kind, old_level = self.get_fluid(wx, wy, wz)
        if old_kind == FluidKind.NONE or old_level == 0:
            return False
        self._set_fluid(wx, wy, wz, FluidKind.NONE, 0)
        self._enqueue(wx, wy, wz, old_kind)
        self._enqueue_neighbors(wx, wy, wz, old_kind)
        return True

    def on_solid_block_changed(self, wx: int, wy: int, wz: int) -> None:
        """Call when a solid voxel is placed or broken to displace or release adjacent fluid."""
        if self._is_solid(wx, wy, wz):
            self.remove_fluid(wx, wy, wz)
        else:
            for dx, dy, dz in _NEIGHBORS_6:
                nkind, nlevel = self.get_fluid(wx + dx, wy + dy, wz + dz)
                if nkind != FluidKind.NONE and nlevel > 0:
                    self._enqueue(wx + dx, wy + dy, wz + dz, nkind)
                    self._enqueue(wx, wy, wz, nkind)

    def sample_physics(self, x: float, y: float, z: float) -> FluidPhysicsSample:
        """Samples fluid drag, buoyancy, and hazard DPS at floating-point world coords (FLUID-006)."""
        kind, level = self.get_fluid(int(math.floor(x)), int(math.floor(y)), int(math.floor(z)))
        if kind == FluidKind.NONE or level <= 0:
            return _DRY_SAMPLE
        spec = FLUID_SPECS[kind]
        return FluidPhysicsSample(
            in_fluid=True,
            kind=kind,
            level=level,
            drag=spec.drag,
            buoyancy=spec.buoyancy,
            contact_dps=spec.contact_dps,
        )

    def _compute_supported_level(self, wx: int, wy: int, wz: int, kind: FluidKind) -> int:
        """Computes the equilibrium fluid level at (wx, wy, wz) from surrounding cells."""
        spec = FLUID_SPECS[kind]
        above_kind, above_level = self.get_fluid(wx, wy + 1, wz)
        if above_kind == kind and above_level > 0:
            return FALLING_LEVEL

        max_cardinal = 0
        source_neighbors = 0
        for dx, dz in _CARDINALS:
            nkind, nlevel = self.get_fluid(wx + dx, wy, wz + dz)
            if nkind == kind:
                if nlevel > max_cardinal:
                    max_cardinal = nlevel
                if nlevel == SOURCE_LEVEL:
                    source_neighbors += 1

        # Infinite water source formation (FLUID-005)
        if spec.infinite_source and source_neighbors >= 2:
            below_solid = self._is_solid(wx, wy - 1, wz)
            below_kind, below_level = self.get_fluid(wx, wy - 1, wz)
            if below_solid or (below_kind == kind and below_level == SOURCE_LEVEL):
                return SOURCE_LEVEL

        if max_cardinal <= spec.horizontal_decay:
            return 0
        return max_cardinal - spec.horizontal_decay

    def _process_cell(
        self,
        wx: int,
        wy: int,
        wz: int,
        kind: FluidKind,
        touched: Set[ChunkCoord],
    ) -> None:
        if self._is_solid(wx, wy, wz):
            return

        spec = FLUID_SPECS[kind]
        cur_kind, cur_level = self.get_fluid(wx, wy, wz)

        # Water + Lava reaction -> cobblestone / stone
        if cur_kind != FluidKind.NONE and cur_kind != kind:
            result_block = "stone" if cur_level == SOURCE_LEVEL else "cobblestone"
            self._set_fluid(wx, wy, wz, FluidKind.NONE, 0)
            self.store.set_block(wx, wy, wz, result_block)
            touched.add(get_chunk_coord(wx, wz))
            self._enqueue_neighbors(wx, wy, wz, cur_kind)
            return

        # Re-evaluate flowing / empty cells (source blocks stay at level 8 unless removed)
        if cur_kind != kind or cur_level < SOURCE_LEVEL:
            new_level = self._compute_supported_level(wx, wy, wz, kind)
            if new_level == 0:
                if cur_kind == kind and cur_level > 0:
                    touched.add(self._set_fluid(wx, wy, wz, FluidKind.NONE, 0))
                    self._enqueue_neighbors(wx, wy, wz, kind)
                return
            if cur_kind != kind or new_level != cur_level:
                touched.add(self._set_fluid(wx, wy, wz, kind, new_level))
                cur_kind = kind
                cur_level = new_level
                self._enqueue_neighbors(wx, wy, wz, kind)

        # Active fluid cell: try gravity flow downward first
        below_y = wy - 1
        if below_y >= CHUNK_MIN_Y and not self._is_solid(wx, below_y, wz):
            bkind, blevel = self.get_fluid(wx, below_y, wz)
            if bkind != kind or blevel < FALLING_LEVEL:
                self._enqueue(wx, below_y, wz, kind)
            # Only spread sideways if this is a source block or resting on solid/fluid
            if cur_level < SOURCE_LEVEL and bkind == FluidKind.NONE:
                return

        # Horizontal spread to 4 cardinal neighbors
        if cur_level > spec.horizontal_decay:
            spread_level = cur_level - spec.horizontal_decay
            for dx, dz in _CARDINALS:
                nx, nz = wx + dx, wz + dz
                if self._is_solid(nx, wy, nz):
                    continue
                nkind, nlevel = self.get_fluid(nx, wy, nz)
                if nkind != kind or nlevel < spread_level:
                    self._enqueue(nx, wy, nz, kind)

    def _drain_kind(
        self,
        kind: FluidKind,
        queue: Deque[Tuple[int, int, int]],
        queued: Set[Tuple[int, int, int]],
        budget: int,
        touched: Set[ChunkCoord],
    ) -> int:
        # Process only the snapshot of currently queued cells for this tick wave
        wave_count = min(len(queue), budget)
        done = 0
        while done < wave_count and queue:
            pos = queue.popleft()
            queued.discard(pos)
            self._process_cell(pos[0], pos[1], pos[2], kind, touched)
            done += 1
        return done

    def step(
        self,
        dt: float,
        *,
        max_updates: int = 256,
    ) -> Tuple[int, Set[ChunkCoord]]:
        """
        Advances scheduled water & lava propagation waves within `max_updates`
        per frame (FLUID-004, FLUID-007). Returns (processed_count, touched_chunks).
        """
        processed = 0
        touched: Set[ChunkCoord] = set()
        if dt <= 0.0 or max_updates <= 0:
            return (0, touched)

        self._water_accum += dt
        self._lava_accum += dt

        water_iv = FLUID_SPECS[FluidKind.WATER].tick_interval_s
        if self._water_accum >= water_iv and self._water_queue:
            self._water_accum %= water_iv
            processed += self._drain_kind(
                FluidKind.WATER,
                self._water_queue,
                self._water_queued,
                max_updates - processed,
                touched,
            )

        lava_iv = FLUID_SPECS[FluidKind.LAVA].tick_interval_s
        if self._lava_accum >= lava_iv and self._lava_queue and processed < max_updates:
            self._lava_accum %= lava_iv
            processed += self._drain_kind(
                FluidKind.LAVA,
                self._lava_queue,
                self._lava_queued,
                max_updates - processed,
                touched,
            )

        return (processed, touched)

    def flush(self, max_waves: int = 64, max_updates_per_wave: int = 1024) -> Set[ChunkCoord]:
        """Advances fluid waves until equilibrium or `max_waves` is reached."""
        all_touched: Set[ChunkCoord] = set()
        for _ in range(max_waves):
            if self.pending_updates == 0:
                break
            _, touched = self.step(1.0, max_updates=max_updates_per_wave)
            all_touched.update(touched)
        return all_touched