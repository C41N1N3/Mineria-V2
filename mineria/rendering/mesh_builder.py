"""
Mineria Pure CPU Chunk Mesh-Data Builder
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (MESH-001, MESH-017, AMENDMENT-001)

Architectural Boundary:
- Pure CPU mesh data preparation independent of Panda3D GeomNode creation,
  Ursina Entity creation, GPU upload, or scene-graph attachment.
- Consumes read-only block lookup, coordinate bounds, block registries, and UV caches.
- Returns immutable, deterministic ChunkMeshData or PackedChunkMesh geometry buffers.
"""

from array import array
from dataclasses import dataclass
from operator import itemgetter
from typing import Dict, List, Tuple, Any, Optional, Mapping, Iterable

from mineria.world.coordinates import chunk_to_world_bounds
from mineria.blocks.registry import BLOCK_UVS, DEFAULT_BLOCK_UVS, FACE_COLORS

_COORD_SORT_KEY = itemgetter(1, 0, 2)


def _normalize_color(c: Any) -> Tuple[float, float, float, float]:
    """Extracts (r, g, b, a) float tuple from an Ursina Color or primitive sequence."""
    if hasattr(c, 'r') and hasattr(c, 'g') and hasattr(c, 'b'):
        a = getattr(c, 'a', 1.0)
        return (float(c.r), float(c.g), float(c.b), float(a))
    if isinstance(c, (tuple, list)):
        if len(c) == 3:
            return (float(c[0]), float(c[1]), float(c[2]), 1.0)
        if len(c) >= 4:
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

# Precomputed interleaved (r, g, b, a, u, v) per-vertex attribute tables for p3f,c4f,t2f packing
def _pack_face_attrs(
    colors_4: Tuple[Tuple[float, float, float, float], ...],
    uvs_4: Tuple[Tuple[float, float], ...],
) -> Tuple[Tuple[float, float, float, float, float, float], ...]:
    return tuple(
        (c[0], c[1], c[2], c[3], u[0], u[1])
        for c, u in zip(colors_4, uvs_4)
    )


_PACKED_FACE_ATTRS: Dict[str, Tuple[Tuple[Tuple[float, float, float, float, float, float], ...], ...]] = {
    b_name: (
        _pack_face_attrs(NORMALIZED_FACE_COLORS['top'], norm_faces['top']),
        _pack_face_attrs(NORMALIZED_FACE_COLORS['bottom'], norm_faces['bottom']),
        _pack_face_attrs(NORMALIZED_FACE_COLORS['side_x'], norm_faces['side']),
        _pack_face_attrs(NORMALIZED_FACE_COLORS['side_z'], norm_faces['side']),
    )
    for b_name, norm_faces in NORMALIZED_BLOCK_UVS.items()
}
_DEFAULT_PACKED_FACE_ATTRS = _PACKED_FACE_ATTRS.get('stone', (
    _pack_face_attrs(NORMALIZED_FACE_COLORS['top'], DEFAULT_NORMALIZED_UVS['top']),
    _pack_face_attrs(NORMALIZED_FACE_COLORS['bottom'], DEFAULT_NORMALIZED_UVS['bottom']),
    _pack_face_attrs(NORMALIZED_FACE_COLORS['side_x'], DEFAULT_NORMALIZED_UVS['side']),
    _pack_face_attrs(NORMALIZED_FACE_COLORS['side_z'], DEFAULT_NORMALIZED_UVS['side']),
))

# Pre-allocated uint32 triangle index cache shared across chunk builds
def _build_quad_index_array(face_count: int) -> array:
    arr = array('I')
    ext = arr.extend
    for f in range(face_count):
        base = f * 4
        ext((base, base + 1, base + 2, base, base + 2, base + 3))
    return arr


_QUAD_INDEX_CACHE = _build_quad_index_array(4096)


def _get_quad_indices(face_count: int) -> memoryview:
    """Returns a zero-copy uint32 memoryview of canonical quad triangle indices."""
    global _QUAD_INDEX_CACHE
    needed = face_count * 6
    if needed > len(_QUAD_INDEX_CACHE):
        # Allocate a new backing array instead of resizing in-place so existing
        # memoryview slices held by Mesh instances never raise BufferError.
        _QUAD_INDEX_CACHE = _build_quad_index_array(max(face_count, (len(_QUAD_INDEX_CACHE) // 6) * 2))
    return memoryview(_QUAD_INDEX_CACHE)[:needed]


# Unit normal vectors for each of the 6 canonical cube faces
FACE_NORMALS: Dict[str, Tuple[float, float, float]] = {
    'top':    (0.0, 1.0, 0.0),
    'bottom': (0.0, -1.0, 0.0),
    'left':   (-1.0, 0.0, 0.0),
    'right':  (1.0, 0.0, 0.0),
    'front':  (0.0, 0.0, 1.0),
    'back':   (0.0, 0.0, -1.0),
}

_N_TOP4 = (FACE_NORMALS['top'],) * 4
_N_BOT4 = (FACE_NORMALS['bottom'],) * 4
_N_LEFT4 = (FACE_NORMALS['left'],) * 4
_N_RIGHT4 = (FACE_NORMALS['right'],) * 4
_N_FRONT4 = (FACE_NORMALS['front'],) * 4
_N_BACK4 = (FACE_NORMALS['back'],) * 4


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


class PackedVertexView:
    """Lightweight sequence wrapper exposing (x, y, z) positions from an interleaved p3f,c4f,t2f buffer."""

    __slots__ = ("_buf", "_count")

    def __init__(self, vertex_buffer: array, vertex_count: int) -> None:
        self._buf = vertex_buffer
        self._count = vertex_count

    def __len__(self) -> int:
        return self._count

    def __getitem__(self, idx: Any) -> Any:
        buf = self._buf
        if isinstance(idx, slice):
            return [(buf[i * 9], buf[i * 9 + 1], buf[i * 9 + 2]) for i in range(*idx.indices(self._count))]
        if idx < 0:
            idx += self._count
        if idx < 0 or idx >= self._count:
            raise IndexError("PackedVertexView index out of range")
        off = idx * 9
        return (buf[off], buf[off + 1], buf[off + 2])


@dataclass(frozen=True)
class PackedChunkMesh:
    """Zero-copy interleaved GPU-ready chunk buffer (p3f,c4f,t2f) + uint32 indices."""

    cx: int
    cz: int
    vertex_buffer: array
    indices: memoryview
    vertex_count: int
    visible_face_count: int
    source_block_count: int

    @property
    def is_empty(self) -> bool:
        return self.vertex_count == 0

    @property
    def triangle_count(self) -> int:
        return self.visible_face_count * 2

    @property
    def vertex_view(self) -> PackedVertexView:
        return PackedVertexView(self.vertex_buffer, self.vertex_count)


def _resolve_chunk_blocks(
    cx: int,
    cz: int,
    world: Mapping[Tuple[int, int, int], str],
    chunk_blocks: Optional[Iterable[Tuple[int, int, int]]],
    deterministic_sort: bool,
) -> List[Tuple[int, int, int]]:
    """Collects and optionally deterministically orders block coordinates in chunk (cx, cz)."""
    if chunk_blocks is not None:
        block_coords = list(chunk_blocks)
    else:
        x_min, x_max, z_min, z_max = chunk_to_world_bounds(cx, cz)
        block_coords = [
            pos for pos in world
            if x_min <= pos[0] < x_max and z_min <= pos[2] < z_max
        ]
    if deterministic_sort and block_coords:
        block_coords.sort(key=_COORD_SORT_KEY)
    return block_coords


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

    Performs cull-first 6-directional hidden face elimination, canonical CCW quad
    assembly, half-texel padded UV assignment, and directional face shading.
    """
    block_coords = _resolve_chunk_blocks(cx, cz, world, chunk_blocks, deterministic_sort)
    source_block_count = len(block_coords)
    if source_block_count == 0:
        return ChunkMeshData(
            cx=cx, cz=cz, vertices=(), triangles=(),
            uvs=(), colors=(), normals=(),
            visible_face_count=0, source_block_count=0,
        )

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

    verts: List[Tuple[float, float, float]] = []
    tris: List[Tuple[int, int, int]] = []
    uvs: List[Tuple[float, float]] = []
    colors: List[Tuple[float, float, float, float]] = []
    normals: List[Tuple[float, float, float]] = []

    w_get = world.get
    v_extend = verts.extend
    t_extend = tris.extend
    u_extend = uvs.extend
    c_extend = colors.extend
    n_extend = normals.extend

    use_default_uvs = (block_uvs is None or block_uvs is BLOCK_UVS)
    uv_table = BLOCK_UVS if use_default_uvs else block_uvs
    fallback_uvs = default_uvs if default_uvs is not None else DEFAULT_BLOCK_UVS
    norm_uvs_get = NORMALIZED_BLOCK_UVS.get

    idx = 0
    visible_faces = 0

    for (x, y, z) in block_coords:
        vis_top = (x, y + 1, z) not in world
        vis_bot = (x, y - 1, z) not in world
        vis_left = (x - 1, y, z) not in world
        vis_right = (x + 1, y, z) not in world
        vis_front = (x, y, z + 1) not in world
        vis_back = (x, y, z - 1) not in world
        if not (vis_top or vis_bot or vis_left or vis_right or vis_front or vis_back):
            continue

        b_type = w_get((x, y, z))
        if not b_type:
            continue

        if use_default_uvs:
            cached_uvs = norm_uvs_get(b_type) or DEFAULT_NORMALIZED_UVS
            uv_top = cached_uvs['top']
            uv_bot = cached_uvs['bottom']
            uv_side = cached_uvs['side']
        else:
            buvs = uv_table.get(b_type) or fallback_uvs
            uv_top = tuple(_normalize_uv(u) for u in buvs['top'])
            uv_bot = tuple(_normalize_uv(u) for u in buvs['bottom'])
            uv_side = tuple(_normalize_uv(u) for u in buvs['side'])

        x0, x1 = x - 0.5, x + 0.5
        y0, y1 = y - 0.5, y + 0.5
        z0, z1 = z - 0.5, z + 0.5

        if vis_top:
            v_extend(((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)))
            t_extend(((idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)))
            u_extend(uv_top)
            c_extend(c_top)
            n_extend(_N_TOP4)
            idx += 4
            visible_faces += 1

        if vis_bot:
            v_extend(((x0, y0, z1), (x1, y0, z1), (x1, y0, z0), (x0, y0, z0)))
            t_extend(((idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)))
            u_extend(uv_bot)
            c_extend(c_bot)
            n_extend(_N_BOT4)
            idx += 4
            visible_faces += 1

        if vis_left:
            v_extend(((x0, y0, z1), (x0, y0, z0), (x0, y1, z0), (x0, y1, z1)))
            t_extend(((idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)))
            u_extend(uv_side)
            c_extend(c_side_x)
            n_extend(_N_LEFT4)
            idx += 4
            visible_faces += 1

        if vis_right:
            v_extend(((x1, y0, z0), (x1, y0, z1), (x1, y1, z1), (x1, y1, z0)))
            t_extend(((idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)))
            u_extend(uv_side)
            c_extend(c_side_x)
            n_extend(_N_RIGHT4)
            idx += 4
            visible_faces += 1

        if vis_front:
            v_extend(((x1, y0, z1), (x0, y0, z1), (x0, y1, z1), (x1, y1, z1)))
            t_extend(((idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)))
            u_extend(uv_side)
            c_extend(c_side_z)
            n_extend(_N_FRONT4)
            idx += 4
            visible_faces += 1

        if vis_back:
            v_extend(((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)))
            t_extend(((idx, idx + 1, idx + 2), (idx, idx + 2, idx + 3)))
            u_extend(uv_side)
            c_extend(c_side_z)
            n_extend(_N_BACK4)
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
        source_block_count=source_block_count,
    )


def build_chunk_mesh_buffers(
    cx: int,
    cz: int,
    world: Mapping[Tuple[int, int, int], str],
    chunk_blocks: Optional[Iterable[Tuple[int, int, int]]] = None,
    deterministic_sort: bool = False,
) -> PackedChunkMesh:
    """
    Builds zero-copy interleaved p3f,c4f,t2f vertex buffers and cached uint32
    triangle indices directly consumeable by Ursina Mesh(vertex_buffer=...).
    """
    block_coords = _resolve_chunk_blocks(cx, cz, world, chunk_blocks, deterministic_sort)
    source_block_count = len(block_coords)
    if source_block_count == 0:
        return PackedChunkMesh(
            cx=cx,
            cz=cz,
            vertex_buffer=array('f'),
            indices=memoryview(_QUAD_INDEX_CACHE)[:0],
            vertex_count=0,
            visible_face_count=0,
            source_block_count=0,
        )

    vbuf = array('f')
    v_extend = vbuf.extend
    w_get = world.get
    attrs_get = _PACKED_FACE_ATTRS.get
    default_attrs = _DEFAULT_PACKED_FACE_ATTRS

    visible_faces = 0

    for (x, y, z) in block_coords:
        vis_top = (x, y + 1, z) not in world
        vis_bot = (x, y - 1, z) not in world
        vis_left = (x - 1, y, z) not in world
        vis_right = (x + 1, y, z) not in world
        vis_front = (x, y, z + 1) not in world
        vis_back = (x, y, z - 1) not in world
        if not (vis_top or vis_bot or vis_left or vis_right or vis_front or vis_back):
            continue

        b_type = w_get((x, y, z))
        if not b_type:
            continue

        top_a, bot_a, sidex_a, sidez_a = attrs_get(b_type) or default_attrs
        x0, x1 = x - 0.5, x + 0.5
        y0, y1 = y - 0.5, y + 0.5
        z0, z1 = z - 0.5, z + 0.5

        if vis_top:
            v_extend((
                x0, y1, z0, *top_a[0],
                x1, y1, z0, *top_a[1],
                x1, y1, z1, *top_a[2],
                x0, y1, z1, *top_a[3],
            ))
            visible_faces += 1

        if vis_bot:
            v_extend((
                x0, y0, z1, *bot_a[0],
                x1, y0, z1, *bot_a[1],
                x1, y0, z0, *bot_a[2],
                x0, y0, z0, *bot_a[3],
            ))
            visible_faces += 1

        if vis_left:
            v_extend((
                x0, y0, z1, *sidex_a[0],
                x0, y0, z0, *sidex_a[1],
                x0, y1, z0, *sidex_a[2],
                x0, y1, z1, *sidex_a[3],
            ))
            visible_faces += 1

        if vis_right:
            v_extend((
                x1, y0, z0, *sidex_a[0],
                x1, y0, z1, *sidex_a[1],
                x1, y1, z1, *sidex_a[2],
                x1, y1, z0, *sidex_a[3],
            ))
            visible_faces += 1

        if vis_front:
            v_extend((
                x1, y0, z1, *sidez_a[0],
                x0, y0, z1, *sidez_a[1],
                x0, y1, z1, *sidez_a[2],
                x1, y1, z1, *sidez_a[3],
            ))
            visible_faces += 1

        if vis_back:
            v_extend((
                x0, y0, z0, *sidez_a[0],
                x1, y0, z0, *sidez_a[1],
                x1, y1, z0, *sidez_a[2],
                x0, y1, z0, *sidez_a[3],
            ))
            visible_faces += 1

    return PackedChunkMesh(
        cx=cx,
        cz=cz,
        vertex_buffer=vbuf,
        indices=_get_quad_indices(visible_faces),
        vertex_count=visible_faces * 4,
        visible_face_count=visible_faces,
        source_block_count=source_block_count,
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
