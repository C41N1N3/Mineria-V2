"""
Mineria Pure CPU Chunk Mesh-Data Builder
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (MESH-001, MESH-017, AMENDMENT-001)

Architectural Boundary:
- Pure CPU mesh data preparation independent of Panda3D GeomNode creation,
  Ursina Entity creation, GPU upload, or scene-graph attachment.
- Consumes read-only block lookup, coordinate bounds, block registries, and UV caches.
- Returns immutable, deterministic ChunkMeshData containing primitive coordinate,
  index, UV, color, and normal tuples.
"""

from dataclasses import dataclass
from typing import Dict, List, Tuple, Any, Optional, Set, Mapping, Iterable, Union


from mineria.world.coordinates import CHUNK_SIZE, chunk_to_world_bounds
from mineria.blocks.registry import BLOCK_UVS, DEFAULT_BLOCK_UVS, FACE_COLORS


# Pre-normalized fallback color tuples (r, g, b, a) for pure CPU execution
def _normalize_color(c: Any) -> Tuple[float, float, float, float]:
    """Extracts (r, g, b, a) float tuple from an Ursina Color or primitive sequence."""
    if hasattr(c, 'r') and hasattr(c, 'g') and hasattr(c, 'b'):
        a = getattr(c, 'a', 1.0)
        return (float(c.r), float(c.g), float(c.b), float(a))
    if isinstance(c, (tuple, list)):
        if len(c) == 3:
            return (float(c[0]), float(c[1]), float(c[2]), 1.0)
        elif len(c) >= 4:
            return (float(c[0]), float(c[1]), float(c[2]), float(c[3]))
    return (1.0, 1.0, 1.0, 1.0)


def _normalize_uv(uv: Any) -> Tuple[float, float]:
    """Extracts (u, v) float tuple from an Ursina Vec2 or primitive sequence."""
    if hasattr(uv, 'x') and hasattr(uv, 'y'):
        return (float(uv.x), float(uv.y))
    if isinstance(uv, (tuple, list)) and len(uv) >= 2:
        return (float(uv[0]), float(uv[1]))
    return (0.0, 0.0)


# Precomputed normalized color tables
NORMALIZED_FACE_COLORS: Dict[str, Tuple[Tuple[float, float, float, float], ...]] = {
    face: tuple(_normalize_color(c) for c in colors)
    for face, colors in FACE_COLORS.items()
}

# Precomputed normalized block UV tables
NORMALIZED_BLOCK_UVS: Dict[str, Dict[str, Tuple[Tuple[float, float], ...]]] = {
    b_name: {
        face: tuple(_normalize_uv(u) for u in uvs)
        for face, uvs in faces.items()
    }
    for b_name, faces in BLOCK_UVS.items()
}
DEFAULT_NORMALIZED_UVS = NORMALIZED_BLOCK_UVS.get('stone', {
    'top': ((0.0, 0.0), (0.0, 0.0), (0.0, 0.0), (0.0, 0.0)),
    'bottom': ((0.0, 0.0), (0.0, 0.0), (0.0, 0.0), (0.0, 0.0)),
    'side': ((0.0, 0.0), (0.0, 0.0), (0.0, 0.0), (0.0, 0.0)),
})

# Unit normal vectors for each of the 6 canonical cube faces
FACE_NORMALS: Dict[str, Tuple[float, float, float]] = {
    'top':    (0.0, 1.0, 0.0),
    'bottom': (0.0, -1.0, 0.0),
    'left':   (-1.0, 0.0, 0.0),
    'right':  (1.0, 0.0, 0.0),
    'front':  (0.0, 0.0, 1.0),
    'back':   (0.0, 0.0, -1.0),
}



@dataclass(frozen=True)
class ChunkMeshData:
    """
    Immutable plain mesh-data container produced by the pure CPU mesh-data builder.
    Completely decoupled from Panda3D, Ursina, OpenGL, or display hardware.
    Contains strictly deterministic geometry buffers and topological diagnostics.
    """
    cx: int
    cz: int
    vertices: Tuple[Tuple[float, float, float], ...]
    triangles: Tuple[Tuple[int, int, int], ...]
    uvs: Tuple[Tuple[float, float], ...]
    colors: Tuple[Tuple[float, float, float, float], ...]
    normals: Tuple[Tuple[float, float, float], ...]
    visible_face_count: int
    source_block_count: int

    @property
    def vertex_count(self) -> int:
        return len(self.vertices)


    @property
    def triangle_count(self) -> int:
        return len(self.triangles)

    @property
    def is_empty(self) -> bool:
        return len(self.vertices) == 0

    def to_engine_vertices(self) -> List[Any]:
        """Optionally converts vertices to Ursina Vec3 if imported by an engine caller."""
        try:
            from ursina import Vec3
            return [Vec3(x, y, z) for x, y, z in self.vertices]
        except ImportError:
            return list(self.vertices)

    def to_engine_uvs(self) -> List[Any]:
        """Optionally converts UVs to Ursina Vec2 if imported by an engine caller."""
        try:
            from ursina import Vec2
            return [Vec2(u, v) for u, v in self.uvs]
        except ImportError:
            return list(self.uvs)

    def to_engine_colors(self) -> List[Any]:
        """Optionally converts colors to Ursina Color if imported by an engine caller."""
        try:
            from ursina import color
            return [color.rgba(r, g, b, a) for r, g, b, a in self.colors]
        except ImportError:
            return list(self.colors)


def build_chunk_mesh_data(
    cx: int,
    cz: int,
    world: Mapping[Tuple[int, int, int], str],
    chunk_blocks: Optional[Iterable[Tuple[int, int, int]]] = None,
    block_uvs: Optional[Mapping[str, Dict[str, List[Any]]]] = None,
    face_colors: Optional[Mapping[str, Iterable[Any]]] = None,
    default_uvs: Optional[Dict[str, List[Any]]] = None,
    deterministic_sort: bool = True
) -> ChunkMeshData:
    """
    Pure CPU Chunk Mesh-Data Builder (MESH-017).

    Performs 6-directional hidden face elimination, quad vertex placement with canonical
    counter-clockwise (CCW) winding, half-texel padded UV assignment, and directional
    shading modulation.

    Parameters:
        cx, cz: Chunk coordinates.
        world: Read-only mapping of (x, y, z) -> block_type for the entire world.
        chunk_blocks: Optional pre-indexed iterable of (x, y, z) coordinates inside this chunk.
                      If None, coordinates will be discovered by checking world entries
                      within [cx * 16, cx * 16 + 16) x [cz * 16, cz * 16 + 16).
        block_uvs: Optional override of block UV tables. Defaults to registry BLOCK_UVS.
        face_colors: Optional override of face shading colors. Defaults to NORMALIZED_FACE_COLORS.
        default_uvs: Optional fallback UV dictionary for unknown block types.
        deterministic_sort: If True, coordinates are sorted deterministically before building
                            to guarantee bit-identical buffer output regardless of set hash seed.

    Returns:
        Immutable ChunkMeshData containing plain tuple buffers.
    """
    uv_table = block_uvs if block_uvs is not None else BLOCK_UVS
    fallback_uvs = default_uvs if default_uvs is not None else DEFAULT_BLOCK_UVS

    # Resolve blocks in this chunk
    if chunk_blocks is not None:
        block_coords = list(chunk_blocks)
    else:
        x_min, x_max, z_min, z_max = chunk_to_world_bounds(cx, cz)
        block_coords = [
            pos for pos in world
            if x_min <= pos[0] < x_max and z_min <= pos[2] < z_max
        ]

    source_block_count = len(block_coords)
    if source_block_count == 0:
        return ChunkMeshData(
            cx=cx,
            cz=cz,
            vertices=(),
            triangles=(),
            uvs=(),
            colors=(),
            normals=(),
            visible_face_count=0,
            source_block_count=0
        )


    if deterministic_sort:
        block_coords.sort(key=lambda p: (p[1], p[0], p[2]))

    # Prepare color buffers
    if face_colors is not None:
        c_top = tuple(_normalize_color(c) for c in face_colors['top'])
        c_bot = tuple(_normalize_color(c) for c in face_colors['bottom'])
        c_side_x = tuple(_normalize_color(c) for c in face_colors['side_x'])
        c_side_z = tuple(_normalize_color(c) for c in face_colors['side_z'])
    else:
        c_top = NORMALIZED_FACE_COLORS['top']
        c_bot = NORMALIZED_FACE_COLORS['bottom']
        c_side_x = NORMALIZED_FACE_COLORS['side_x']
        c_side_z = NORMALIZED_FACE_COLORS['side_z']

    n_top = FACE_NORMALS['top']
    n_bot = FACE_NORMALS['bottom']
    n_left = FACE_NORMALS['left']
    n_right = FACE_NORMALS['right']
    n_front = FACE_NORMALS['front']
    n_back = FACE_NORMALS['back']

    verts: List[Tuple[float, float, float]] = []
    tris: List[Tuple[int, int, int]] = []
    uvs: List[Tuple[float, float]] = []
    colors: List[Tuple[float, float, float, float]] = []
    normals: List[Tuple[float, float, float]] = []

    idx = 0
    visible_faces = 0

    # Build mesh quads with 6-directional face culling
    for (x, y, z) in block_coords:
        b_type = world.get((x, y, z))
        if not b_type:
            continue

        if uv_table is BLOCK_UVS:
            cached_uvs = NORMALIZED_BLOCK_UVS.get(b_type)
            if cached_uvs is None:
                cached_uvs = DEFAULT_NORMALIZED_UVS
            uv_top = cached_uvs['top']
            uv_bot = cached_uvs['bottom']
            uv_side = cached_uvs['side']
        else:
            buvs = uv_table.get(b_type)
            if buvs is None:
                buvs = fallback_uvs
            uv_top = [_normalize_uv(u) for u in buvs['top']]
            uv_bot = [_normalize_uv(u) for u in buvs['bottom']]
            uv_side = [_normalize_uv(u) for u in buvs['side']]


        # 1. Top (+Y) - Normal (0, 1, 0), CCW winding, 100% brightness
        if (x, y + 1, z) not in world:
            verts.append((x - 0.5, y + 0.5, z - 0.5))
            verts.append((x + 0.5, y + 0.5, z - 0.5))
            verts.append((x + 0.5, y + 0.5, z + 0.5))
            verts.append((x - 0.5, y + 0.5, z + 0.5))
            tris.append((idx, idx + 1, idx + 2))
            tris.append((idx, idx + 2, idx + 3))
            uvs.extend(uv_top)
            colors.extend(c_top)
            normals.extend([n_top, n_top, n_top, n_top])
            idx += 4
            visible_faces += 1

        # 2. Bottom (-Y) - Normal (0, -1, 0), CCW winding, 55% brightness
        if (x, y - 1, z) not in world:
            verts.append((x - 0.5, y - 0.5, z + 0.5))
            verts.append((x + 0.5, y - 0.5, z + 0.5))
            verts.append((x + 0.5, y - 0.5, z - 0.5))
            verts.append((x - 0.5, y - 0.5, z - 0.5))
            tris.append((idx, idx + 1, idx + 2))
            tris.append((idx, idx + 2, idx + 3))
            uvs.extend(uv_bot)
            colors.extend(c_bot)
            normals.extend([n_bot, n_bot, n_bot, n_bot])
            idx += 4
            visible_faces += 1

        # 3. Left (-X): Canonical CCW, 72% brightness
        if (x - 1, y, z) not in world:
            verts.append((x - 0.5, y - 0.5, z + 0.5))
            verts.append((x - 0.5, y - 0.5, z - 0.5))
            verts.append((x - 0.5, y + 0.5, z - 0.5))
            verts.append((x - 0.5, y + 0.5, z + 0.5))
            tris.append((idx, idx + 1, idx + 2))
            tris.append((idx, idx + 2, idx + 3))
            uvs.extend(uv_side)
            colors.extend(c_side_x)
            normals.extend([n_left, n_left, n_left, n_left])
            idx += 4
            visible_faces += 1

        # 4. Right (+X): Canonical CCW, 72% brightness
        if (x + 1, y, z) not in world:
            verts.append((x + 0.5, y - 0.5, z - 0.5))
            verts.append((x + 0.5, y - 0.5, z + 0.5))
            verts.append((x + 0.5, y + 0.5, z + 0.5))
            verts.append((x + 0.5, y + 0.5, z - 0.5))
            tris.append((idx, idx + 1, idx + 2))
            tris.append((idx, idx + 2, idx + 3))
            uvs.extend(uv_side)
            colors.extend(c_side_x)
            normals.extend([n_right, n_right, n_right, n_right])
            idx += 4
            visible_faces += 1

        # 5. Front (+Z): Canonical CCW, 85% brightness
        if (x, y, z + 1) not in world:
            verts.append((x + 0.5, y - 0.5, z + 0.5))
            verts.append((x - 0.5, y - 0.5, z + 0.5))
            verts.append((x - 0.5, y + 0.5, z + 0.5))
            verts.append((x + 0.5, y + 0.5, z + 0.5))
            tris.append((idx, idx + 1, idx + 2))
            tris.append((idx, idx + 2, idx + 3))
            uvs.extend(uv_side)
            colors.extend(c_side_z)
            normals.extend([n_front, n_front, n_front, n_front])
            idx += 4
            visible_faces += 1

        # 6. Back (-Z): Canonical CCW, 85% brightness
        if (x, y, z - 1) not in world:
            verts.append((x - 0.5, y - 0.5, z - 0.5))
            verts.append((x + 0.5, y - 0.5, z - 0.5))
            verts.append((x + 0.5, y + 0.5, z - 0.5))
            verts.append((x - 0.5, y + 0.5, z - 0.5))
            tris.append((idx, idx + 1, idx + 2))
            tris.append((idx, idx + 2, idx + 3))
            uvs.extend(uv_side)
            colors.extend(c_side_z)
            normals.extend([n_back, n_back, n_back, n_back])
            idx += 4
            visible_faces += 1

    return ChunkMeshData(
        cx=cx,
        cz=cz,
        vertices=tuple(verts),
        triangles=tuple(tris),
        uvs=tuple(uvs),
        colors=tuple(colors),
        normals=tuple(normals),
        visible_face_count=visible_faces,
        source_block_count=source_block_count
    )


def extract_mesh_buffers(mesh_data: ChunkMeshData) -> Dict[str, Any]:
    """Convenience converter extracting primitive buffers as a standard dictionary."""
    return {
        "cx": mesh_data.cx,
        "cz": mesh_data.cz,
        "vertices": mesh_data.vertices,
        "triangles": mesh_data.triangles,
        "uvs": mesh_data.uvs,
        "colors": mesh_data.colors,
        "normals": mesh_data.normals,
        "visible_faces": mesh_data.visible_face_count,
        "source_blocks": mesh_data.source_block_count,
    }

