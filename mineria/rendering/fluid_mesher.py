"""
Mineria Transparent Water & Lava Fluid Mesh Builder
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (MESH-011, FLUID-001 to FLUID-003)

Pure-Python interleaved GPU-ready fluid mesher producing PackedChunkMesh
(p3f, c4f, t2f; vertex_stride=9) for a dedicated transparent render pass:
- Culls internal same-fluid faces and faces hidden by opaque solid terrain
- Cross-chunk seam culling via FluidEngine + ChunkStore
- Level-based surface heights (recessed source top, sloped flowing levels, full waterfalls)
- Translucent water RGBA (with optional LightEngine shading) & self-lit lava RGBA
- Optional back-to-front transparent quad sorting by camera distance
"""

from array import array
from typing import Dict, List, Optional, Tuple

from mineria.blocks.registry import FACE_COLORS
from mineria.rendering.mesh_builder import PackedChunkMesh, _get_quad_indices
from mineria.world.chunk_storage import (
    AIR_ID,
    CHUNK_MAX_Y,
    CHUNK_MIN_Y,
    CHUNK_SIZE,
    ChunkStore,
)
from mineria.world.fluids import SOURCE_LEVEL, FluidEngine, FluidKind
from mineria.world.lighting import LightEngine

FLUID_BASE_RGBA: Dict[FluidKind, Tuple[float, float, float, float]] = {
    FluidKind.WATER: (0.18, 0.56, 0.88, 0.68),
    FluidKind.LAVA: (0.98, 0.42, 0.08, 0.92),
}

def _face_shade(key: str) -> float:
    entry = FACE_COLORS[key]
    first = entry[0]
    return float(first.r if hasattr(first, "r") else first)

_FACE_SHADE: Dict[str, float] = {
    "top": _face_shade("top"),
    "bottom": _face_shade("bottom"),
    "east": _face_shade("side_x"),
    "west": _face_shade("side_x"),
    "north": _face_shade("side_z"),
    "south": _face_shade("side_z"),
}

_EMPTY_INDICES = memoryview(array("I"))


def fluid_surface_height(level: int, *, submerged: bool = False) -> float:
    """Returns local voxel top height in (0.0, 1.0] for a fluid level (1..8)."""
    if submerged:
        return 1.0
    if level >= SOURCE_LEVEL:
        return 0.88
    clamped = max(1, min(SOURCE_LEVEL - 1, int(level)))
    return round(0.12 + (clamped / float(SOURCE_LEVEL)) * 0.76, 4)


def _append_quad(
    buf: array,
    p0: Tuple[float, float, float],
    p1: Tuple[float, float, float],
    p2: Tuple[float, float, float],
    p3: Tuple[float, float, float],
    r: float,
    g: float,
    b: float,
    a: float,
) -> None:
    """Appends 4 interleaved vertices (p3f, c4f, t2f -> 9 floats each) in CCW outward order."""
    buf.extend((
        p0[0], p0[1], p0[2], r, g, b, a, 0.0, 0.0,
        p1[0], p1[1], p1[2], r, g, b, a, 1.0, 0.0,
        p2[0], p2[1], p2[2], r, g, b, a, 1.0, 1.0,
        p3[0], p3[1], p3[2], r, g, b, a, 0.0, 1.0,
    ))


def build_fluid_chunk_mesh(
    cx: int,
    cz: int,
    fluid_engine: FluidEngine,
    chunk_store: ChunkStore,
    *,
    light_engine: Optional[LightEngine] = None,
    sky_ambient: float = 1.0,
    include_underside: bool = True,
) -> PackedChunkMesh:
    """
    Builds a GPU-ready PackedChunkMesh (p3f, c4f, t2f) for all water & lava
    volumes inside chunk (cx, cz) for Panda3D's transparent render bin (MESH-011).
    """
    fcol = fluid_engine.columns.get((cx, cz))
    if fcol is None:
        return PackedChunkMesh(
            cx=cx,
            cz=cz,
            vertex_buffer=array("f"),
            indices=_EMPTY_INDICES,
            vertex_count=0,
            visible_face_count=0,
            source_block_count=0,
            vertex_stride=9,
        )

    buf = array("f")
    face_count = 0
    source_cells = 0

    x0 = cx * CHUNK_SIZE
    z0 = cz * CHUNK_SIZE
    data = fcol.data
    get_fluid = fluid_engine.get_fluid
    get_solid = chunk_store.get_block_id

    for y in range(CHUNK_MIN_Y, CHUNK_MAX_Y):
        y_base = (y - CHUNK_MIN_Y) << 8
        for lz in range(CHUNK_SIZE):
            row_base = y_base | (lz << 4)
            wz = z0 + lz
            for lx in range(CHUNK_SIZE):
                raw = data[row_base | lx]
                if raw == 0:
                    continue

                kind = FluidKind((raw >> 4) & 0x0F)
                level = raw & 0x0F
                if kind == FluidKind.NONE or level <= 0:
                    continue

                source_cells += 1
                wx = x0 + lx

                above_kind, _ = get_fluid(wx, y + 1, wz)
                submerged = above_kind == kind
                h = fluid_surface_height(level, submerged=submerged)

                base_r, base_g, base_b, base_a = FLUID_BASE_RGBA[kind]
                is_self_lit = kind == FluidKind.LAVA

                def _rgba(face_key: str, nx: int, ny: int, nz: int) -> Tuple[float, float, float, float]:
                    shade = _FACE_SHADE[face_key]
                    if is_self_lit:
                        lit = 1.0
                    elif light_engine is not None:
                        lit = light_engine.sample_face_brightness(
                            wx, y, wz, (nx, ny, nz), sky_ambient=sky_ambient
                        )
                    else:
                        lit = 0.25 + 0.75 * max(0.0, min(1.0, sky_ambient))
                    s = shade * lit
                    return (base_r * s, base_g * s, base_b * s, base_a)

                # Local chunk coordinates centered on voxel bounds [wx, wx+1] x [y, y+h] x [wz, wz+1]
                fx0, fx1 = float(wx), float(wx + 1)
                fy0, fy1 = float(y), float(y) + h
                fz0, fz1 = float(wz), float(wz + 1)

                # +Y Top surface (visible whenever above is not the same fluid)
                if not submerged:
                    r, g, b, a = _rgba("top", 0, 1, 0)
                    _append_quad(
                        buf,
                        (fx0, fy1, fz0),
                        (fx1, fy1, fz0),
                        (fx1, fy1, fz1),
                        (fx0, fy1, fz1),
                        r, g, b, a,
                    )
                    face_count += 1
                    if include_underside:
                        # Reverse winding so water surface is visible when swimming underneath
                        _append_quad(
                            buf,
                            (fx0, fy1, fz1),
                            (fx1, fy1, fz1),
                            (fx1, fy1, fz0),
                            (fx0, fy1, fz0),
                            r, g, b, a,
                        )
                        face_count += 1

                # -Y Bottom face (only if below is air / non-solid and not same fluid)
                below_kind, _ = get_fluid(wx, y - 1, wz)
                if below_kind != kind and get_solid(wx, y - 1, wz) == AIR_ID:
                    r, g, b, a = _rgba("bottom", 0, -1, 0)
                    _append_quad(
                        buf,
                        (fx0, fy0, fz1),
                        (fx1, fy0, fz1),
                        (fx1, fy0, fz0),
                        (fx0, fy0, fz0),
                        r, g, b, a,
                    )
                    face_count += 1

                # +X East face
                ek, _ = get_fluid(wx + 1, y, wz)
                if ek != kind and get_solid(wx + 1, y, wz) == AIR_ID:
                    r, g, b, a = _rgba("east", 1, 0, 0)
                    _append_quad(
                        buf,
                        (fx1, fy0, fz0),
                        (fx1, fy0, fz1),
                        (fx1, fy1, fz1),
                        (fx1, fy1, fz0),
                        r, g, b, a,
                    )
                    face_count += 1

                # -X West face
                wk, _ = get_fluid(wx - 1, y, wz)
                if wk != kind and get_solid(wx - 1, y, wz) == AIR_ID:
                    r, g, b, a = _rgba("west", -1, 0, 0)
                    _append_quad(
                        buf,
                        (fx0, fy0, fz1),
                        (fx0, fy0, fz0),
                        (fx0, fy1, fz0),
                        (fx0, fy1, fz1),
                        r, g, b, a,
                    )
                    face_count += 1

                # +Z South face
                sk, _ = get_fluid(wx, y, wz + 1)
                if sk != kind and get_solid(wx, y, wz + 1) == AIR_ID:
                    r, g, b, a = _rgba("south", 0, 0, 1)
                    _append_quad(
                        buf,
                        (fx1, fy0, fz1),
                        (fx0, fy0, fz1),
                        (fx0, fy1, fz1),
                        (fx1, fy1, fz1),
                        r, g, b, a,
                    )
                    face_count += 1

                # -Z North face
                nk, _ = get_fluid(wx, y, wz - 1)
                if nk != kind and get_solid(wx, y, wz - 1) == AIR_ID:
                    r, g, b, a = _rgba("north", 0, 0, -1)
                    _append_quad(
                        buf,
                        (fx0, fy0, fz0),
                        (fx1, fy0, fz0),
                        (fx1, fy1, fz0),
                        (fx0, fy1, fz0),
                        r, g, b, a,
                    )
                    face_count += 1

    return PackedChunkMesh(
        cx=cx,
        cz=cz,
        vertex_buffer=buf,
        indices=_get_quad_indices(face_count) if face_count > 0 else _EMPTY_INDICES,
        vertex_count=face_count * 4,
        visible_face_count=face_count,
        source_block_count=source_cells,
        vertex_stride=9,
    )


def sort_transparent_indices(
    mesh: PackedChunkMesh,
    camera_pos: Tuple[float, float, float],
) -> memoryview:
    """
    Returns a back-to-front sorted uint32 index memoryview (farthest quad first)
    for correct alpha blending of overlapping transparent fluid quads (MESH-011).
    """
    n_faces = mesh.visible_face_count
    if n_faces <= 1:
        return mesh.indices

    cam_x, cam_y, cam_z = camera_pos
    vbuf = mesh.vertex_buffer
    stride = mesh.vertex_stride
    quad_stride = stride * 4

    order: List[Tuple[float, int]] = []
    for f in range(n_faces):
        base = f * quad_stride
        cx = (vbuf[base] + vbuf[base + stride] + vbuf[base + stride * 2] + vbuf[base + stride * 3]) * 0.25
        cy = (vbuf[base + 1] + vbuf[base + stride + 1] + vbuf[base + stride * 2 + 1] + vbuf[base + stride * 3 + 1]) * 0.25
        cz = (vbuf[base + 2] + vbuf[base + stride + 2] + vbuf[base + stride * 2 + 2] + vbuf[base + stride * 3 + 2]) * 0.25
        dx = cx - cam_x
        dy = cy - cam_y
        dz = cz - cam_z
        order.append((dx * dx + dy * dy + dz * dz, f))

    order.sort(key=lambda item: item[0], reverse=True)

    sorted_idx = array("I")
    for _, f in order:
        v0 = f * 4
        sorted_idx.extend((v0, v0 + 1, v0 + 2, v0, v0 + 2, v0 + 3))
    return memoryview(sorted_idx)