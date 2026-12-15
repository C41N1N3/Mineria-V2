"""
Mineria Explicit Chunk Lifecycle & Dirty Tracking
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (WORLD-003, WORLD-005, WORLD-006, MESH-014)

Pure-Python headless state machine for chunk streaming, save-dirty vs. mesh-dirty
tracking, seam-neighbor invalidation on block edits, and distance-based eviction.
"""

from enum import IntEnum
from typing import Dict, Iterable, List, Optional, Set, Tuple

from mineria.world.chunk_storage import CHUNK_SIZE
from mineria.world.coordinates import get_chunk_coord

ChunkCoord = Tuple[int, int]


class ChunkState(IntEnum):
    """Explicit lifecycle state for a single (cx, cz) chunk column (WORLD-003)."""

    UNLOADED = 0
    QUEUED = 1
    GENERATED = 2
    MESHED = 3
    DIRTY = 4


class ChunkRecord:
    """Compact per-chunk lifecycle and dirty-flag record."""

    __slots__ = (
        "coord",
        "state",
        "mesh_dirty",
        "save_dirty",
        "last_touched_tick",
        "mesh_version",
    )

    def __init__(
        self,
        coord: ChunkCoord,
        state: ChunkState = ChunkState.QUEUED,
        *,
        mesh_dirty: bool = False,
        save_dirty: bool = False,
        last_touched_tick: int = 0,
    ) -> None:
        self.coord: ChunkCoord = coord
        self.state: ChunkState = state
        self.mesh_dirty: bool = mesh_dirty
        self.save_dirty: bool = save_dirty
        self.last_touched_tick: int = last_touched_tick
        self.mesh_version: int = 0


class ChunkLifecycleManager:
    """
    Single source of truth for chunk lifecycle states and dirty flags.

    Separates `mesh_dirty` (needs GPU mesh rebuild) from `save_dirty` (has
    player/gameplay modifications that should be flushed by WorldSaveManager),
    so procedural terrain and seam-neighbor remeshes never trigger redundant saves.
    """

    __slots__ = ("_records", "_dirty_mesh", "_dirty_save")

    def __init__(self) -> None:
        self._records: Dict[ChunkCoord, ChunkRecord] = {}
        self._dirty_mesh: Set[ChunkCoord] = set()
        self._dirty_save: Set[ChunkCoord] = set()

    def __len__(self) -> int:
        return len(self._records)

    def __contains__(self, coord: ChunkCoord) -> bool:
        return coord in self._records

    def get_record(self, coord: ChunkCoord) -> Optional[ChunkRecord]:
        return self._records.get(coord)

    def get_state(self, coord: ChunkCoord) -> ChunkState:
        rec = self._records.get(coord)
        return rec.state if rec is not None else ChunkState.UNLOADED

    def loaded_coords(self) -> Set[ChunkCoord]:
        """Returns all chunks that have completed generation (GENERATED, MESHED, or DIRTY)."""
        return {
            coord
            for coord, rec in self._records.items()
            if rec.state >= ChunkState.GENERATED
        }

    def dirty_mesh_chunks(self) -> Set[ChunkCoord]:
        return set(self._dirty_mesh)

    def dirty_save_chunks(self) -> Set[ChunkCoord]:
        return set(self._dirty_save)

    def request_chunk(self, coord: ChunkCoord, tick: int = 0) -> ChunkRecord:
        """Transitions UNLOADED -> QUEUED; preserves existing state if already tracked."""
        rec = self._records.get(coord)
        if rec is None:
            rec = ChunkRecord(coord, ChunkState.QUEUED, last_touched_tick=tick)
            self._records[coord] = rec
        else:
            rec.last_touched_tick = tick
        return rec

    def mark_generated(
        self,
        coord: ChunkCoord,
        tick: int = 0,
        *,
        mark_mesh_dirty: bool = True,
    ) -> ChunkRecord:
        """Marks chunk voxel data as generated (ready to mesh)."""
        rec = self._records.get(coord)
        if rec is None:
            rec = ChunkRecord(coord, ChunkState.GENERATED, last_touched_tick=tick)
            self._records[coord] = rec
        else:
            if rec.state < ChunkState.GENERATED:
                rec.state = ChunkState.GENERATED
            rec.last_touched_tick = tick

        if mark_mesh_dirty:
            rec.mesh_dirty = True
            self._dirty_mesh.add(coord)
        return rec

    def mark_meshed(self, coord: ChunkCoord, tick: int = 0) -> ChunkRecord:
        """Marks chunk mesh as up to date and clears its mesh_dirty flag."""
        rec = self._records.get(coord)
        if rec is None:
            rec = ChunkRecord(coord, ChunkState.MESHED, last_touched_tick=tick)
            self._records[coord] = rec
        else:
            rec.state = ChunkState.MESHED
            rec.mesh_dirty = False
            rec.last_touched_tick = tick
        rec.mesh_version += 1
        self._dirty_mesh.discard(coord)
        return rec

    def mark_mesh_dirty(
        self,
        coord: ChunkCoord,
        tick: int = 0,
        *,
        only_if_loaded: bool = True,
    ) -> bool:
        """Flags a chunk for remeshing without marking it save-dirty."""
        rec = self._records.get(coord)
        if rec is None:
            if only_if_loaded:
                return False
            rec = ChunkRecord(coord, ChunkState.GENERATED, mesh_dirty=True, last_touched_tick=tick)
            self._records[coord] = rec
            self._dirty_mesh.add(coord)
            return True

        if only_if_loaded and rec.state < ChunkState.GENERATED:
            return False

        if rec.state == ChunkState.MESHED:
            rec.state = ChunkState.DIRTY
        rec.mesh_dirty = True
        rec.last_touched_tick = tick
        self._dirty_mesh.add(coord)
        return True

    def mark_neighbors_mesh_dirty(
        self,
        coords: Iterable[ChunkCoord],
        tick: int = 0,
    ) -> List[ChunkCoord]:
        """Marks already-loaded neighbor chunks (e.g. from cross-chunk tree canopies) mesh-dirty."""
        dirtied: List[ChunkCoord] = []
        for coord in coords:
            if self.mark_mesh_dirty(coord, tick=tick, only_if_loaded=True):
                dirtied.append(coord)
        return dirtied

    def mark_block_modified(
        self,
        wx: int,
        wy: int,
        wz: int,
        tick: int = 0,
    ) -> Tuple[ChunkCoord, ...]:
        """
        Records a block edit at world coordinates (wx, wy, wz) (WORLD-005, MESH-014).

        - Marks the owning chunk both `save_dirty` and `mesh_dirty`.
        - If the block lies on a chunk border (lx in {0, 15} or lz in {0, 15}),
          also marks adjacent loaded neighbor chunk(s) `mesh_dirty` ONLY.
        - Returns the tuple of chunk coords that require remeshing (owner first).
        """
        _ = wy  # Reserved for future vertical sub-chunk dirtying
        cx, cz = get_chunk_coord(wx, wz)
        owner = (cx, cz)
        rec = self._records.get(owner)
        if rec is None:
            rec = ChunkRecord(
                owner,
                ChunkState.DIRTY,
                mesh_dirty=True,
                save_dirty=True,
                last_touched_tick=tick,
            )
            self._records[owner] = rec
        else:
            if rec.state >= ChunkState.GENERATED:
                rec.state = ChunkState.DIRTY
            rec.mesh_dirty = True
            rec.save_dirty = True
            rec.last_touched_tick = tick

        self._dirty_mesh.add(owner)
        self._dirty_save.add(owner)

        dirtied: List[ChunkCoord] = [owner]
        lx = wx - cx * CHUNK_SIZE
        lz = wz - cz * CHUNK_SIZE

        if lx == 0:
            n = (cx - 1, cz)
            if self.mark_mesh_dirty(n, tick=tick, only_if_loaded=True):
                dirtied.append(n)
        elif lx == CHUNK_SIZE - 1:
            n = (cx + 1, cz)
            if self.mark_mesh_dirty(n, tick=tick, only_if_loaded=True):
                dirtied.append(n)

        if lz == 0:
            n = (cx, cz - 1)
            if self.mark_mesh_dirty(n, tick=tick, only_if_loaded=True):
                dirtied.append(n)
        elif lz == CHUNK_SIZE - 1:
            n = (cx, cz + 1)
            if self.mark_mesh_dirty(n, tick=tick, only_if_loaded=True):
                dirtied.append(n)

        return tuple(dirtied)

    def clear_save_dirty(self, coords: Optional[Iterable[ChunkCoord]] = None) -> None:
        """Clears save_dirty flags after WorldSaveManager flushes chunks to disk."""
        target = list(self._dirty_save) if coords is None else list(coords)
        for coord in target:
            rec = self._records.get(coord)
            if rec is not None:
                rec.save_dirty = False
            self._dirty_save.discard(coord)

    def compute_eviction_candidates(
        self,
        center_cx: int,
        center_cz: int,
        unload_radius: int,
    ) -> List[ChunkCoord]:
        """
        Returns tracked chunks outside Chebyshev distance `unload_radius`,
        sorted farthest-first (WORLD-006).
        """
        candidates: List[Tuple[int, ChunkCoord]] = []
        for coord in self._records:
            dx = coord[0] - center_cx
            dz = coord[1] - center_cz
            if max(abs(dx), abs(dz)) > unload_radius:
                candidates.append((dx * dx + dz * dz, coord))
        candidates.sort(key=lambda item: item[0], reverse=True)
        return [coord for _, coord in candidates]

    def unload_chunk(self, coord: ChunkCoord) -> bool:
        """Transitions a chunk back to UNLOADED and clears its tracking record."""
        rec = self._records.pop(coord, None)
        self._dirty_mesh.discard(coord)
        self._dirty_save.discard(coord)
        return rec is not None