"""
Mineria Priority & Time-Sliced Chunk Mesh Scheduler
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (MESH-014, MESH-015, WORLD-003, WORLD-006)

Pure-Python frame-budgeted coordinator for chunk generation, prioritized remeshing,
and hysteresis-based chunk eviction to keep chunk work inside the 16.67 ms frame budget.
"""

from dataclasses import dataclass
from enum import IntEnum
import time
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from mineria.world.lifecycle import ChunkCoord, ChunkLifecycleManager, ChunkState

GenerateCallback = Callable[[int, int], Optional[Iterable[ChunkCoord]]]
MeshCallback = Callable[[int, int], None]
UnloadCallback = Callable[[int, int], None]


class MeshPriority(IntEnum):
    """Scheduling tiers for chunk mesh rebuilds (lower value = higher priority)."""

    IMMEDIATE = 0  # Player block edits and their seam neighbors
    NEAR = 1       # Chunks within immediate proximity ring around player
    STREAM = 2     # Horizon chunks streaming in as player moves


@dataclass(frozen=True, slots=True)
class FrameBudgetStats:
    """Telemetry returned by each ChunkMeshScheduler.step() call."""

    generated: int
    meshed: int
    evicted: int
    elapsed_ms: float
    remaining_gen_queue: int
    remaining_mesh_queue: int


class ChunkMeshScheduler:
    """
    Time-sliced, priority-aware scheduler for chunk generation, meshing, and eviction.

    Zero Panda3D/Ursina imports: rendering and storage side effects are injected via
    callbacks so the entire streaming pipeline is deterministic and unit-testable.
    """

    __slots__ = (
        "lifecycle",
        "render_distance",
        "unload_radius",
        "_gen_queue",
        "_mesh_priorities",
        "_evict_queue",
        "_evict_set",
        "_tick",
    )

    def __init__(
        self,
        lifecycle: ChunkLifecycleManager,
        *,
        render_distance: int = 4,
        unload_radius: Optional[int] = None,
    ) -> None:
        if render_distance < 0:
            raise ValueError("render_distance must be >= 0")
        self.lifecycle: ChunkLifecycleManager = lifecycle
        self.render_distance: int = render_distance
        # Default +2 hysteresis buffer prevents load/unload thrashing across chunk borders
        self.unload_radius: int = (
            render_distance + 2 if unload_radius is None else max(render_distance, unload_radius)
        )
        self._gen_queue: Set[ChunkCoord] = set()
        self._mesh_priorities: Dict[ChunkCoord, MeshPriority] = {}
        self._evict_queue: List[ChunkCoord] = []
        self._evict_set: Set[ChunkCoord] = set()
        self._tick: int = 0

    @property
    def pending_generation_count(self) -> int:
        return len(self._gen_queue)

    @property
    def pending_mesh_count(self) -> int:
        return len(self._mesh_priorities)

    def enqueue_generation(self, coord: ChunkCoord) -> None:
        """Queues a chunk for terrain generation if not already generated."""
        state = self.lifecycle.get_state(coord)
        if state < ChunkState.GENERATED:
            self.lifecycle.request_chunk(coord, tick=self._tick)
            self._gen_queue.add(coord)

    def enqueue_mesh(
        self,
        coord: ChunkCoord,
        priority: MeshPriority = MeshPriority.STREAM,
    ) -> None:
        """Queues a chunk for meshing, promoting its priority if already queued."""
        existing = self._mesh_priorities.get(coord)
        if existing is None or priority < existing:
            self._mesh_priorities[coord] = priority

    def notify_block_modified(self, wx: int, wy: int, wz: int) -> Tuple[ChunkCoord, ...]:
        """
        Marks owning chunk + seam neighbors dirty via ChunkLifecycleManager and
        schedules immediate remeshes so block edits have zero perceived lag (MESH-014).
        """
        self._tick += 1
        dirtied = self.lifecycle.mark_block_modified(wx, wy, wz, tick=self._tick)
        for coord in dirtied:
            self.enqueue_mesh(coord, priority=MeshPriority.IMMEDIATE)
        return dirtied

    def update_window(
        self,
        center_cx: int,
        center_cz: int,
        *,
        render_distance: Optional[int] = None,
        unload_radius: Optional[int] = None,
    ) -> int:
        """
        Reconciles the active chunk window around (center_cx, center_cz).
        Enqueues missing/unmeshed chunks and stages distant chunks for eviction.
        Returns the number of chunks newly queued for generation or meshing.
        """
        self._tick += 1
        if render_distance is not None:
            self.render_distance = max(0, render_distance)
        if unload_radius is not None:
            self.unload_radius = max(self.render_distance, unload_radius)

        rd = self.render_distance
        queued_now = 0

        for dz in range(-rd, rd + 1):
            for dx in range(-rd, rd + 1):
                coord = (center_cx + dx, center_cz + dz)
                state = self.lifecycle.get_state(coord)
                if state == ChunkState.UNLOADED:
                    self.lifecycle.request_chunk(coord, tick=self._tick)
                    self._gen_queue.add(coord)
                    queued_now += 1
                elif state == ChunkState.QUEUED:
                    if coord not in self._gen_queue:
                        self._gen_queue.add(coord)
                        queued_now += 1
                elif state in (ChunkState.GENERATED, ChunkState.DIRTY):
                    prio = MeshPriority.NEAR if max(abs(dx), abs(dz)) <= 1 else MeshPriority.STREAM
                    if coord not in self._mesh_priorities:
                        queued_now += 1
                    self.enqueue_mesh(coord, priority=prio)

        # Stage distant chunks outside unload_radius for incremental eviction
        for coord in self.lifecycle.compute_eviction_candidates(
            center_cx, center_cz, self.unload_radius
        ):
            self._gen_queue.discard(coord)
            self._mesh_priorities.pop(coord, None)
            if coord not in self._evict_set:
                self._evict_set.add(coord)
                self._evict_queue.append(coord)

        return queued_now

    def step(
        self,
        center_cx: int,
        center_cz: int,
        *,
        generate_fn: GenerateCallback,
        mesh_fn: MeshCallback,
        unload_fn: Optional[UnloadCallback] = None,
        budget_ms: float = 4.0,
        max_gen: int = 2,
        max_mesh: int = 4,
        max_evict: int = 4,
        now_fn: Callable[[], float] = time.perf_counter,
    ) -> FrameBudgetStats:
        """
        Executes one frame's time-sliced chunk work (MESH-015):
          1. Prioritized mesh rebuilds (IMMEDIATE > NEAR > STREAM, closest-first)
          2. Closest-first chunk generation (feeding into the mesh queue)
          3. Incremental eviction of chunks outside unload_radius

        Guarantees at least 1 IMMEDIATE mesh rebuild if queued, then strictly
        enforces both `budget_ms` and per-category item caps.
        """
        self._tick += 1
        start_s = now_fn()
        budget_s = max(0.0, budget_ms) / 1000.0

        generated = 0
        meshed = 0
        evicted = 0

        # 1. Prioritized mesh builds (IMMEDIATE edits run first)
        if self._mesh_priorities and max_mesh > 0:
            mesh_order = sorted(
                self._mesh_priorities.items(),
                key=lambda item: (
                    int(item[1]),
                    (item[0][0] - center_cx) ** 2 + (item[0][1] - center_cz) ** 2,
                ),
            )
            for coord, prio in mesh_order:
                if meshed >= max_mesh:
                    break
                if (now_fn() - start_s) >= budget_s and not (
                    prio == MeshPriority.IMMEDIATE and meshed == 0
                ):
                    break

                self._mesh_priorities.pop(coord, None)
                if (
                    prio != MeshPriority.IMMEDIATE
                    and max(abs(coord[0] - center_cx), abs(coord[1] - center_cz)) > self.unload_radius
                ):
                    continue

                # Ensure voxel data exists before meshing
                if self.lifecycle.get_state(coord) < ChunkState.GENERATED:
                    self._gen_queue.discard(coord)
                    touched = generate_fn(coord[0], coord[1])
                    self.lifecycle.mark_generated(coord, tick=self._tick, mark_mesh_dirty=True)
                    generated += 1
                    if touched:
                        for ncoord in self.lifecycle.mark_neighbors_mesh_dirty(
                            touched, tick=self._tick
                        ):
                            self.enqueue_mesh(ncoord, priority=MeshPriority.STREAM)

                mesh_fn(coord[0], coord[1])
                self.lifecycle.mark_meshed(coord, tick=self._tick)
                meshed += 1

        # 2. Closest-first chunk generation within remaining frame budget
        if self._gen_queue and generated < max_gen and (now_fn() - start_s) < budget_s:
            gen_order = sorted(
                self._gen_queue,
                key=lambda c: (c[0] - center_cx) ** 2 + (c[1] - center_cz) ** 2,
            )
            for coord in gen_order:
                if generated >= max_gen or (now_fn() - start_s) >= budget_s:
                    break
                self._gen_queue.discard(coord)
                if max(abs(coord[0] - center_cx), abs(coord[1] - center_cz)) > self.unload_radius:
                    self.lifecycle.unload_chunk(coord)
                    continue
                if self.lifecycle.get_state(coord) >= ChunkState.GENERATED:
                    continue

                touched = generate_fn(coord[0], coord[1])
                self.lifecycle.mark_generated(coord, tick=self._tick, mark_mesh_dirty=True)
                generated += 1

                prio = (
                    MeshPriority.NEAR
                    if max(abs(coord[0] - center_cx), abs(coord[1] - center_cz)) <= 1
                    else MeshPriority.STREAM
                )
                self.enqueue_mesh(coord, priority=prio)

                if touched:
                    for ncoord in self.lifecycle.mark_neighbors_mesh_dirty(
                        touched, tick=self._tick
                    ):
                        self.enqueue_mesh(ncoord, priority=MeshPriority.STREAM)

        # 3. Incremental eviction of distant chunks within remaining budget
        if self._evict_queue and unload_fn is not None and max_evict > 0:
            while (
                self._evict_queue
                and evicted < max_evict
                and (now_fn() - start_s) < budget_s
            ):
                coord = self._evict_queue.pop(0)
                self._evict_set.discard(coord)
                # Player may have walked back toward this chunk before eviction ran
                if max(abs(coord[0] - center_cx), abs(coord[1] - center_cz)) <= self.unload_radius:
                    continue
                state = self.lifecycle.get_state(coord)
                if state >= ChunkState.GENERATED:
                    unload_fn(coord[0], coord[1])
                    self.lifecycle.unload_chunk(coord)
                    evicted += 1
                elif state == ChunkState.QUEUED:
                    self.lifecycle.unload_chunk(coord)

        elapsed_ms = (now_fn() - start_s) * 1000.0
        return FrameBudgetStats(
            generated=generated,
            meshed=meshed,
            evicted=evicted,
            elapsed_ms=elapsed_ms,
            remaining_gen_queue=len(self._gen_queue),
            remaining_mesh_queue=len(self._mesh_priorities),
        )