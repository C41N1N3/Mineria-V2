"""
Pure-Python Swept AABB Voxel Collision & Movement Physics (PHYS-001).

Shared by VoxelPlayerController and TerrariaMob so player wall-snapping,
mob ledge-drop traversal, sneak ledge-guard, fluid drag/buoyancy, and
fall damage all run from a single deterministic, zero-Ursina solver.

Coordinate convention:
- Integer voxel (bx, by, bz) occupies the unit cube:
    X in [bx - 0.5, bx + 0.5]
    Y in [by - 0.5, by + 0.5]
    Z in [bz - 0.5, bz + 0.5]
- Entity positions passed to this module are feet-based:
    X in [x - radius, x + radius]
    Y in [foot_y, foot_y + height]
    Z in [z - radius, z + radius]
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Tuple

_SKIN: float = 1e-4
_EPS: float = 1e-4
_EDGE_TOL: float = 1e-3

DEFAULT_GRAVITY: float = 22.0
DEFAULT_TERMINAL_VY: float = -32.0
FLUID_GRAVITY_SCALE: float = 0.25
FLUID_MAX_FALL_VY: float = -4.2
FLUID_SWIM_IMPULSE: float = 4.6
FALL_DAMAGE_SAFE_BLOCKS: float = 3.0


@dataclass(frozen=True, slots=True)
class VoxelBodyStepResult:
    """Resolved kinematics and contact flags after stepping a voxel AABB body."""

    x: float
    foot_y: float
    z: float
    vx: float
    vy: float
    vz: float
    grounded: bool
    hit_x: bool
    hit_z: bool
    hit_ceiling: bool
    fall_distance: float
    fall_damage: int


def _span_indices(lo: float, hi: float, eps: float = _EPS) -> Tuple[int, int]:
    """Return inclusive integer voxel index range overlapping [lo + eps, hi - eps]."""
    min_i = int(math.floor(lo + 0.5 + eps))
    max_i = int(math.floor(hi + 0.5 - eps))
    return min_i, max_i


def is_aabb_colliding(
    chunk_store: Any,
    x: float,
    foot_y: float,
    z: float,
    radius: float,
    height: float,
) -> bool:
    """Return True if the feet-based AABB overlaps any non-air voxel."""
    min_bx, max_bx = _span_indices(x - radius, x + radius)
    min_bz, max_bz = _span_indices(z - radius, z + radius)
    min_by, max_by = _span_indices(foot_y, foot_y + height)
    if min_bx > max_bx or min_bz > max_bz or min_by > max_by:
        return False

    get_bid = chunk_store.get_block_id
    for bx in range(min_bx, max_bx + 1):
        for bz in range(min_bz, max_bz + 1):
            for by in range(min_by, max_by + 1):
                if get_bid(bx, by, bz) != 0:
                    return True
    return False


def has_ground_support(
    chunk_store: Any,
    x: float,
    foot_y: float,
    z: float,
    radius: float,
    probe_depth: float = 0.08,
) -> bool:
    """Return True if any solid voxel supports the full [x +/- radius, z +/- radius] footprint."""
    min_bx, max_bx = _span_indices(x - radius, x + radius)
    min_bz, max_bz = _span_indices(z - radius, z + radius)
    if min_bx > max_bx or min_bz > max_bz:
        return False

    probe_by = int(math.floor(foot_y - probe_depth + 0.5))
    get_bid = chunk_store.get_block_id
    for bx in range(min_bx, max_bx + 1):
        for bz in range(min_bz, max_bz + 1):
            if get_bid(bx, probe_by, bz) != 0:
                if (probe_by + 0.5) <= foot_y + _EDGE_TOL:
                    return True
    return False


def sweep_axis_x(
    chunk_store: Any,
    x: float,
    foot_y: float,
    z: float,
    dx: float,
    radius: float,
    height: float,
) -> Tuple[float, bool]:
    """
    Sweep the AABB along X by ``dx`` and clamp flush against the first solid face.
    Returns ``(resolved_x, hit_x)``.
    """
    if abs(dx) <= 1e-9:
        return x, False

    min_by, max_by = _span_indices(foot_y, foot_y + height)
    min_bz, max_bz = _span_indices(z - radius, z + radius)
    if min_by > max_by or min_bz > max_bz:
        return x + dx, False

    get_bid = chunk_store.get_block_id
    if dx > 0.0:
        lead_start = x + radius
        lead_end = lead_start + dx
        start_bx = int(math.floor(lead_start + 0.5 - _EPS))
        end_bx = int(math.floor(lead_end + 0.5 - _EPS))
        for bx in range(start_bx, end_bx + 1):
            face_x = bx - 0.5
            if face_x < lead_start - _EDGE_TOL:
                continue
            for bz in range(min_bz, max_bz + 1):
                for by in range(min_by, max_by + 1):
                    if get_bid(bx, by, bz) != 0:
                        return face_x - radius - _SKIN, True
        return x + dx, False
    else:
        lead_start = x - radius
        lead_end = lead_start + dx
        start_bx = int(math.floor(lead_start + 0.5 + _EPS))
        end_bx = int(math.floor(lead_end + 0.5 + _EPS))
        for bx in range(start_bx, end_bx - 1, -1):
            face_x = bx + 0.5
            if face_x > lead_start + _EDGE_TOL:
                continue
            for bz in range(min_bz, max_bz + 1):
                for by in range(min_by, max_by + 1):
                    if get_bid(bx, by, bz) != 0:
                        return face_x + radius + _SKIN, True
        return x + dx, False


def sweep_axis_z(
    chunk_store: Any,
    x: float,
    foot_y: float,
    z: float,
    dz: float,
    radius: float,
    height: float,
) -> Tuple[float, bool]:
    """
    Sweep the AABB along Z by ``dz`` and clamp flush against the first solid face.
    Returns ``(resolved_z, hit_z)``.
    """
    if abs(dz) <= 1e-9:
        return z, False

    min_by, max_by = _span_indices(foot_y, foot_y + height)
    min_bx, max_bx = _span_indices(x - radius, x + radius)
    if min_by > max_by or min_bx > max_bx:
        return z + dz, False

    get_bid = chunk_store.get_block_id
    if dz > 0.0:
        lead_start = z + radius
        lead_end = lead_start + dz
        start_bz = int(math.floor(lead_start + 0.5 - _EPS))
        end_bz = int(math.floor(lead_end + 0.5 - _EPS))
        for bz in range(start_bz, end_bz + 1):
            face_z = bz - 0.5
            if face_z < lead_start - _EDGE_TOL:
                continue
            for bx in range(min_bx, max_bx + 1):
                for by in range(min_by, max_by + 1):
                    if get_bid(bx, by, bz) != 0:
                        return face_z - radius - _SKIN, True
        return z + dz, False
    else:
        lead_start = z - radius
        lead_end = lead_start + dz
        start_bz = int(math.floor(lead_start + 0.5 + _EPS))
        end_bz = int(math.floor(lead_end + 0.5 + _EPS))
        for bz in range(start_bz, end_bz - 1, -1):
            face_z = bz + 0.5
            if face_z > lead_start + _EDGE_TOL:
                continue
            for bx in range(min_bx, max_bx + 1):
                for by in range(min_by, max_by + 1):
                    if get_bid(bx, by, bz) != 0:
                        return face_z + radius + _SKIN, True
        return z + dz, False


def sweep_axis_y(
    chunk_store: Any,
    x: float,
    foot_y: float,
    z: float,
    dy: float,
    radius: float,
    height: float,
) -> Tuple[float, bool, bool]:
    """
    Sweep the AABB vertically by ``dy`` over its full horizontal footprint.
    Returns ``(resolved_foot_y, grounded, hit_ceiling)``.
    """
    min_bx, max_bx = _span_indices(x - radius, x + radius)
    min_bz, max_bz = _span_indices(z - radius, z + radius)
    if min_bx > max_bx or min_bz > max_bz:
        return foot_y + dy, False, False

    get_bid = chunk_store.get_block_id
    if dy <= 0.0:
        new_y = foot_y + dy
        start_by = int(math.floor(foot_y + 0.5))
        end_by = int(math.floor(new_y + 0.5)) - 1
        highest_surface: float | None = None
        for bx in range(min_bx, max_bx + 1):
            for bz in range(min_bz, max_bz + 1):
                for by in range(start_by, end_by - 1, -1):
                    if get_bid(bx, by, bz) != 0:
                        surf = by + 0.5
                        if surf <= foot_y + _EDGE_TOL and new_y <= surf + 1e-5:
                            if highest_surface is None or surf > highest_surface:
                                highest_surface = surf
                        break
        if highest_surface is not None:
            return highest_surface, True, False
        return new_y, False, False
    else:
        head_start = foot_y + height
        head_end = head_start + dy
        start_by = int(math.floor(head_start + 0.5 - _EPS))
        end_by = int(math.floor(head_end + 0.5 - _EPS))
        lowest_ceil: float | None = None
        for bx in range(min_bx, max_bx + 1):
            for bz in range(min_bz, max_bz + 1):
                for by in range(start_by, end_by + 1):
                    if get_bid(bx, by, bz) != 0:
                        ceil_y = by - 0.5
                        if ceil_y >= head_start - _EDGE_TOL and head_end >= ceil_y:
                            if lowest_ceil is None or ceil_y < lowest_ceil:
                                lowest_ceil = ceil_y
                        break
        if lowest_ceil is not None:
            return lowest_ceil - height - _SKIN, False, True
        return foot_y + dy, False, False


def compute_fall_damage(fall_distance: float, *, in_fluid: bool = False) -> int:
    """Compute integer fall damage from vertical drop distance (Minecraft-style 3-block safe threshold)."""
    if in_fluid or fall_distance <= FALL_DAMAGE_SAFE_BLOCKS:
        return 0
    return max(0, int(math.floor(fall_distance - FALL_DAMAGE_SAFE_BLOCKS)))


def should_mob_jump_obstacle(
    chunk_store: Any,
    x: float,
    foot_y: float,
    z: float,
    dir_x: float,
    dir_z: float,
    radius: float,
    height: float,
    *,
    grounded: bool,
    hit_horizontal: bool,
) -> bool:
    """
    Return True when a grounded mob hit a 1-block obstacle along ``(dir_x, dir_z)``
    and has clear headroom 1 block higher to jump onto it.
    """
    if not grounded or not hit_horizontal:
        return False
    mag = math.hypot(dir_x, dir_z)
    if mag <= 1e-6:
        return False
    probe_x = x + (dir_x / mag) * (radius + 0.25)
    probe_z = z + (dir_z / mag) * (radius + 0.25)
    return (
        not is_aabb_colliding(chunk_store, x, foot_y + 1.02, z, radius, height)
        and not is_aabb_colliding(chunk_store, probe_x, foot_y + 1.02, probe_z, radius, height)
    )


def step_voxel_body(
    chunk_store: Any,
    *,
    x: float,
    foot_y: float,
    z: float,
    vx: float,
    vy: float,
    vz: float,
    dt: float,
    radius: float,
    height: float,
    grounded: bool = False,
    gravity: float = DEFAULT_GRAVITY,
    terminal_vy: float = DEFAULT_TERMINAL_VY,
    prevent_ledge_fall: bool = False,
    in_fluid: bool = False,
    fluid_drag: float = 0.0,
    swim_up: bool = False,
    fall_start_y: float | None = None,
) -> VoxelBodyStepResult:
    """
    Advance a voxel AABB body by ``dt`` seconds with:
    - Axis-separated swept X/Z face clamping (no wall gap, no auto-teleport).
    - Optional sneak ledge-guard (``prevent_ledge_fall=True`` while grounded).
    - Full-footprint swept Y floor/ceiling resolution (prevents mob ledge-edge snagging).
    - Fluid drag & swimming buoyancy when ``in_fluid=True``.
    - Fall distance & fall damage calculation upon landing.
    """
    dt = max(0.0, min(float(dt), 0.05))

    eff_vx = vx
    eff_vz = vz
    eff_vy = vy

    if in_fluid:
        drag_scale = max(0.15, 1.0 - max(0.0, min(0.95, fluid_drag)))
        eff_vx *= drag_scale
        eff_vz *= drag_scale
        if swim_up:
            eff_vy = min(FLUID_SWIM_IMPULSE, eff_vy + 18.0 * dt)
        else:
            eff_vy -= gravity * FLUID_GRAVITY_SCALE * dt
            if eff_vy < FLUID_MAX_FALL_VY:
                eff_vy = FLUID_MAX_FALL_VY
    else:
        eff_vy -= gravity * dt
        if eff_vy < terminal_vy:
            eff_vy = terminal_vy

    dx = eff_vx * dt
    dz = eff_vz * dt

    # 1. Horizontal X sweep (+ optional sneak ledge-guard)
    new_x, hit_x = sweep_axis_x(chunk_store, x, foot_y, z, dx, radius, height)
    if prevent_ledge_fall and grounded and not in_fluid and abs(new_x - x) > 1e-6:
        if not has_ground_support(chunk_store, new_x, foot_y, z, radius):
            new_x = x
            hit_x = True
    if hit_x:
        eff_vx = 0.0

    # 2. Horizontal Z sweep (+ optional sneak ledge-guard)
    new_z, hit_z = sweep_axis_z(chunk_store, new_x, foot_y, z, dz, radius, height)
    if prevent_ledge_fall and grounded and not in_fluid and abs(new_z - z) > 1e-6:
        if not has_ground_support(chunk_store, new_x, foot_y, new_z, radius):
            new_z = z
            hit_z = True
    if hit_z:
        eff_vz = 0.0

    # 3. Vertical Y sweep across full horizontal footprint
    dy = eff_vy * dt
    new_foot_y, now_grounded, hit_ceiling = sweep_axis_y(
        chunk_store, new_x, foot_y, new_z, dy, radius, height
    )
    if now_grounded or hit_ceiling:
        eff_vy = 0.0

    # 4. Fall distance & damage on landing
    fall_dist = 0.0
    fall_dmg = 0
    if now_grounded and not grounded and fall_start_y is not None:
        fall_dist = max(0.0, float(fall_start_y) - new_foot_y)
        fall_dmg = compute_fall_damage(fall_dist, in_fluid=in_fluid)

    return VoxelBodyStepResult(
        x=new_x,
        foot_y=new_foot_y,
        z=new_z,
        vx=eff_vx,
        vy=eff_vy,
        vz=eff_vz,
        grounded=now_grounded,
        hit_x=hit_x,
        hit_z=hit_z,
        hit_ceiling=hit_ceiling,
        fall_distance=fall_dist,
        fall_damage=fall_dmg,
    )