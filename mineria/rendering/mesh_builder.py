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
from mineria.world.chunk_storage import (
    CHUNK_HEIGHT,
    CHUNK_MAX_Y,
    CHUNK_MIN_Y,
    ChunkStore,
    ID_TO_BLOCK,
)
from mineria.blocks.registry import BLOCK_TEXTURES, BLOCK_UVS, DEFAULT_BLOCK_UVS, FACE_COLORS
from mineria.rendering.atlas_shader import tile_layer_index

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

_CT_R, _CT_G, _CT_B, _CT_A = NORMALIZED_FACE_COLORS['top'][0]
_CB_R, _CB_G, _CB_B, _CB_A = NORMALIZED_FACE_COLORS['bottom'][0]
_CX_R, _CX_G, _CX_B, _CX_A = NORMALIZED_FACE_COLORS['side_x'][0]
_CZ_R, _CZ_G, _CZ_B, _CZ_A = NORMALIZED_FACE_COLORS['side_z'][0]


def _uv_bounds_from_faces(
    norm_faces: Dict[str, Tuple[Tuple[float, float], ...]]
) -> Tuple[Tuple[float, float, float, float], Tuple[float, float, float, float], Tuple[float, float, float, float]]:
    t = norm_faces['top']
    b = norm_faces['bottom']
    s = norm_faces['side']
    return (
        (t[0][0], t[0][1], t[2][0], t[2][1]),
        (b[0][0], b[0][1], b[2][0], b[2][1]),
        (s[0][0], s[0][1], s[2][0], s[2][1]),
    )


_DEFAULT_UV_BOUNDS = _uv_bounds_from_faces(DEFAULT_NORMALIZED_UVS)
_PACKED_UV_BOUNDS_BY_ID: List[
    Tuple[Tuple[float, float, float, float], Tuple[float, float, float, float], Tuple[float, float, float, float]]
] = []


def _sync_uv_bounds_table() -> List[
    Tuple[Tuple[float, float, float, float], Tuple[float, float, float, float], Tuple[float, float, float, float]]
]:
    while len(_PACKED_UV_BOUNDS_BY_ID) < len(ID_TO_BLOCK):
        b_name = ID_TO_BLOCK[len(_PACKED_UV_BOUNDS_BY_ID)]
        norm_faces = NORMALIZED_BLOCK_UVS.get(b_name, DEFAULT_NORMALIZED_UVS) if b_name else DEFAULT_NORMALIZED_UVS
        _PACKED_UV_BOUNDS_BY_ID.append(_uv_bounds_from_faces(norm_faces))
    return _PACKED_UV_BOUNDS_BY_ID


_sync_uv_bounds_table()

_DEFAULT_TILE_LAYERS: Tuple[float, float, float] = (
    tile_layer_index(*BLOCK_TEXTURES['stone']['top']),
    tile_layer_index(*BLOCK_TEXTURES['stone']['bottom']),
    tile_layer_index(*BLOCK_TEXTURES['stone']['side']),
)
_TILE_LAYERS_BY_ID: List[Tuple[float, float, float]] = []


def _sync_tile_layers_table() -> List[Tuple[float, float, float]]:
    while len(_TILE_LAYERS_BY_ID) < len(ID_TO_BLOCK):
        b_name = ID_TO_BLOCK[len(_TILE_LAYERS_BY_ID)]
        tex = BLOCK_TEXTURES.get(b_name) if b_name else None
        if tex is None:
            _TILE_LAYERS_BY_ID.append(_DEFAULT_TILE_LAYERS)
        else:
            _TILE_LAYERS_BY_ID.append((
                tile_layer_index(*tex['top']),
                tile_layer_index(*tex['bottom']),
                tile_layer_index(*tex['side']),
            ))
    return _TILE_LAYERS_BY_ID


_sync_tile_layers_table()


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
    """Lightweight sequence wrapper exposing (x, y, z) positions from an interleaved vertex buffer."""

    __slots__ = ("_buf", "_count", "_stride")

    def __init__(self, vertex_buffer: array, vertex_count: int, stride: int = 9) -> None:
        self._buf = vertex_buffer
        self._count = vertex_count
        self._stride = stride

    def __len__(self) -> int:
        return self._count

    def __getitem__(self, idx: Any) -> Any:
        buf = self._buf
        s = self._stride
        if isinstance(idx, slice):
            return [(buf[i * s], buf[i * s + 1], buf[i * s + 2]) for i in range(*idx.indices(self._count))]
        if idx < 0:
            idx += self._count
        if idx < 0 or idx >= self._count:
            raise IndexError("PackedVertexView index out of range")
        off = idx * s
        return (buf[off], buf[off + 1], buf[off + 2])


@dataclass(frozen=True)
class PackedChunkMesh:
    """Zero-copy interleaved GPU-ready chunk buffer + uint32 indices."""

    cx: int
    cz: int
    vertex_buffer: array
    indices: memoryview
    vertex_count: int
    visible_face_count: int
    source_block_count: int
    vertex_stride: int = 9

    @property
    def is_empty(self) -> bool:
        return self.vertex_count == 0

    @property
    def triangle_count(self) -> int:
        return self.visible_face_count * 2

    @property
    def vertex_view(self) -> PackedVertexView:
        return PackedVertexView(self.vertex_buffer, self.vertex_count, self.vertex_stride)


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


def _emit_storage_block_faces(
    v_extend: Any,
    wx: int,
    wy: int,
    wz: int,
    uv_bounds: Tuple[Tuple[float, float, float, float], Tuple[float, float, float, float], Tuple[float, float, float, float]],
    vis_top: bool,
    vis_bot: bool,
    vis_left: bool,
    vis_right: bool,
    vis_front: bool,
    vis_back: bool,
) -> int:
    """Emits visible cube faces for a single storage block into v_extend, returning face count."""
    x0 = wx - 0.5
    x1 = wx + 0.5
    y0 = wy - 0.5
    y1 = wy + 0.5
    z0 = wz - 0.5
    z1 = wz + 0.5
    faces = 0

    if vis_top:
        u0, v0, u1, v1 = uv_bounds[0]
        v_extend((
            x0, y1, z0, _CT_R, _CT_G, _CT_B, _CT_A, u0, v0,
            x1, y1, z0, _CT_R, _CT_G, _CT_B, _CT_A, u1, v0,
            x1, y1, z1, _CT_R, _CT_G, _CT_B, _CT_A, u1, v1,
            x0, y1, z1, _CT_R, _CT_G, _CT_B, _CT_A, u0, v1,
        ))
        faces += 1

    if vis_bot:
        u0, v0, u1, v1 = uv_bounds[1]
        v_extend((
            x0, y0, z1, _CB_R, _CB_G, _CB_B, _CB_A, u0, v0,
            x1, y0, z1, _CB_R, _CB_G, _CB_B, _CB_A, u1, v0,
            x1, y0, z0, _CB_R, _CB_G, _CB_B, _CB_A, u1, v1,
            x0, y0, z0, _CB_R, _CB_G, _CB_B, _CB_A, u0, v1,
        ))
        faces += 1

    su0, sv0, su1, sv1 = uv_bounds[2]
    if vis_left:
        v_extend((
            x0, y0, z1, _CX_R, _CX_G, _CX_B, _CX_A, su0, sv0,
            x0, y0, z0, _CX_R, _CX_G, _CX_B, _CX_A, su1, sv0,
            x0, y1, z0, _CX_R, _CX_G, _CX_B, _CX_A, su1, sv1,
            x0, y1, z1, _CX_R, _CX_G, _CX_B, _CX_A, su0, sv1,
        ))
        faces += 1

    if vis_right:
        v_extend((
            x1, y0, z0, _CX_R, _CX_G, _CX_B, _CX_A, su0, sv0,
            x1, y0, z1, _CX_R, _CX_G, _CX_B, _CX_A, su1, sv0,
            x1, y1, z1, _CX_R, _CX_G, _CX_B, _CX_A, su1, sv1,
            x1, y1, z0, _CX_R, _CX_G, _CX_B, _CX_A, su0, sv1,
        ))
        faces += 1

    if vis_front:
        v_extend((
            x1, y0, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su0, sv0,
            x0, y0, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su1, sv0,
            x0, y1, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su1, sv1,
            x1, y1, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su0, sv1,
        ))
        faces += 1

    if vis_back:
        v_extend((
            x0, y0, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su0, sv0,
            x1, y0, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su1, sv0,
            x1, y1, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su1, sv1,
            x0, y1, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su0, sv1,
        ))
        faces += 1

    return faces


def build_chunk_mesh_from_storage(cx: int, cz: int, chunk_store: ChunkStore) -> PackedChunkMesh:
    """
    Zero-dict-lookup chunk mesher backed by compact 16x64x16 bytearray ChunkColumns.
    Emits canonical CCW quad vertices directly into an interleaved p3f,c4f,t2f buffer.
    """
    col = chunk_store.get_column(cx, cz)
    if col is None or (col.non_empty_count == 0 and not col.overflow):
        return PackedChunkMesh(
            cx=cx,
            cz=cz,
            vertex_buffer=array('f'),
            indices=memoryview(_QUAD_INDEX_CACHE)[:0],
            vertex_count=0,
            visible_face_count=0,
            source_block_count=0,
        )

    uv_by_id = _sync_uv_bounds_table()
    uv_len = len(uv_by_id)
    default_uv = _DEFAULT_UV_BOUNDS

    blocks = col.blocks
    xm_col = chunk_store.get_column(cx - 1, cz)
    xp_col = chunk_store.get_column(cx + 1, cz)
    zm_col = chunk_store.get_column(cx, cz - 1)
    zp_col = chunk_store.get_column(cx, cz + 1)
    xm_b = xm_col.blocks if xm_col is not None else None
    xp_b = xp_col.blocks if xp_col is not None else None
    zm_b = zm_col.blocks if zm_col is not None else None
    zp_b = zp_col.blocks if zp_col is not None else None

    vbuf = array('f')
    v_extend = vbuf.extend
    visible_faces = 0

    col_overflow = col.overflow if col.overflow else None
    wx_base = cx << 4
    wz_base = cz << 4
    min_y_idx = max(0, col.min_y_idx)
    max_y_idx = min(CHUNK_HEIGHT - 1, col.max_y_idx)

    b_count = blocks.count
    for y_idx in range(min_y_idx, max_y_idx + 1):
        y_off = y_idx << 8
        air_in_slice = b_count(b'\x00', y_off, y_off + 256)
        if air_in_slice == 256:
            continue
        slice_full_interior = (
            air_in_slice == 0
            and 0 < y_idx < CHUNK_HEIGHT - 1
            and b_count(b'\x00', y_off - 256, y_off) == 0
            and b_count(b'\x00', y_off + 256, y_off + 512) == 0
        )
        wy = y_idx + CHUNK_MIN_Y
        check_top_ov = (y_idx == CHUNK_HEIGHT - 1)
        check_bot_ov = (y_idx == 0)
        for lz in range(16):
            wz = wz_base + lz
            yz_off = y_off | (lz << 4)
            lx_iter = (0, 15) if (slice_full_interior and 0 < lz < 15) else range(16)
            for lx in lx_iter:
                idx = yz_off | lx
                b_id = blocks[idx]
                if not b_id:
                    continue

                wx = wx_base + lx
                vis_top = (
                    (col_overflow is None or (wx, CHUNK_MAX_Y, wz) not in col_overflow)
                    if check_top_ov
                    else (blocks[idx + 256] == 0)
                )
                vis_bot = (
                    (col_overflow is None or (wx, CHUNK_MIN_Y - 1, wz) not in col_overflow)
                    if check_bot_ov
                    else (blocks[idx - 256] == 0)
                )
                vis_left = (blocks[idx - 1] == 0) if lx > 0 else (xm_b is None or xm_b[idx + 15] == 0)
                vis_right = (blocks[idx + 1] == 0) if lx < 15 else (xp_b is None or xp_b[idx - 15] == 0)
                vis_front = (blocks[idx + 16] == 0) if lz < 15 else (zp_b is None or zp_b[idx - 240] == 0)
                vis_back = (blocks[idx - 16] == 0) if lz > 0 else (zm_b is None or zm_b[idx + 240] == 0)

                if not (vis_top or vis_bot or vis_left or vis_right or vis_front or vis_back):
                    continue

                uv_bounds = uv_by_id[b_id] if b_id < uv_len else default_uv
                x0 = wx - 0.5
                x1 = wx + 0.5
                y0 = wy - 0.5
                y1 = wy + 0.5
                z0 = wz - 0.5
                z1 = wz + 0.5

                if vis_top:
                    u0, v0, u1, v1 = uv_bounds[0]
                    v_extend((
                        x0, y1, z0, _CT_R, _CT_G, _CT_B, _CT_A, u0, v0,
                        x1, y1, z0, _CT_R, _CT_G, _CT_B, _CT_A, u1, v0,
                        x1, y1, z1, _CT_R, _CT_G, _CT_B, _CT_A, u1, v1,
                        x0, y1, z1, _CT_R, _CT_G, _CT_B, _CT_A, u0, v1,
                    ))
                    visible_faces += 1

                if vis_bot:
                    u0, v0, u1, v1 = uv_bounds[1]
                    v_extend((
                        x0, y0, z1, _CB_R, _CB_G, _CB_B, _CB_A, u0, v0,
                        x1, y0, z1, _CB_R, _CB_G, _CB_B, _CB_A, u1, v0,
                        x1, y0, z0, _CB_R, _CB_G, _CB_B, _CB_A, u1, v1,
                        x0, y0, z0, _CB_R, _CB_G, _CB_B, _CB_A, u0, v1,
                    ))
                    visible_faces += 1

                su0, sv0, su1, sv1 = uv_bounds[2]
                if vis_left:
                    v_extend((
                        x0, y0, z1, _CX_R, _CX_G, _CX_B, _CX_A, su0, sv0,
                        x0, y0, z0, _CX_R, _CX_G, _CX_B, _CX_A, su1, sv0,
                        x0, y1, z0, _CX_R, _CX_G, _CX_B, _CX_A, su1, sv1,
                        x0, y1, z1, _CX_R, _CX_G, _CX_B, _CX_A, su0, sv1,
                    ))
                    visible_faces += 1

                if vis_right:
                    v_extend((
                        x1, y0, z0, _CX_R, _CX_G, _CX_B, _CX_A, su0, sv0,
                        x1, y0, z1, _CX_R, _CX_G, _CX_B, _CX_A, su1, sv0,
                        x1, y1, z1, _CX_R, _CX_G, _CX_B, _CX_A, su1, sv1,
                        x1, y1, z0, _CX_R, _CX_G, _CX_B, _CX_A, su0, sv1,
                    ))
                    visible_faces += 1

                if vis_front:
                    v_extend((
                        x1, y0, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su0, sv0,
                        x0, y0, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su1, sv0,
                        x0, y1, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su1, sv1,
                        x1, y1, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su0, sv1,
                    ))
                    visible_faces += 1

                if vis_back:
                    v_extend((
                        x0, y0, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su0, sv0,
                        x1, y0, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su1, sv0,
                        x1, y1, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su1, sv1,
                        x0, y1, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, su0, sv1,
                    ))
                    visible_faces += 1

    if col_overflow is not None:
        get_bid = chunk_store.get_block_id
        for (wx, wy, wz), b_id in col_overflow.items():
            if not b_id:
                continue
            vis_top = get_bid(wx, wy + 1, wz) == 0
            vis_bot = get_bid(wx, wy - 1, wz) == 0
            vis_left = get_bid(wx - 1, wy, wz) == 0
            vis_right = get_bid(wx + 1, wy, wz) == 0
            vis_front = get_bid(wx, wy, wz + 1) == 0
            vis_back = get_bid(wx, wy, wz - 1) == 0
            if not (vis_top or vis_bot or vis_left or vis_right or vis_front or vis_back):
                continue
            uv_bounds = uv_by_id[b_id] if b_id < uv_len else default_uv
            visible_faces += _emit_storage_block_faces(
                v_extend, wx, wy, wz, uv_bounds,
                vis_top, vis_bot, vis_left, vis_right, vis_front, vis_back,
            )

    return PackedChunkMesh(
        cx=cx,
        cz=cz,
        vertex_buffer=vbuf,
        indices=_get_quad_indices(visible_faces),
        vertex_count=visible_faces * 4,
        visible_face_count=visible_faces,
        source_block_count=col.non_empty_count + len(col.overflow),
    )


def _greedy_merge_2d(mask: Any, width: int, height: int) -> List[Tuple[int, int, int, int, int]]:
    """Merges identical non-zero IDs in a row-major (height x width) mask into (u, v, w, h, key) rects."""
    is_bytes = isinstance(mask, bytearray)
    rects: List[Tuple[int, int, int, int, int]] = []
    for v in range(height):
        row_off = v * width
        u = 0
        while u < width:
            b_id = mask[row_off + u]
            if not b_id:
                u += 1
                continue
            w = 1
            while u + w < width and mask[row_off + u + w] == b_id:
                w += 1
            h = 1
            while v + h < height:
                next_off = (v + h) * width + u
                all_match = True
                for k in range(w):
                    if mask[next_off + k] != b_id:
                        all_match = False
                        break
                if not all_match:
                    break
                h += 1
            rects.append((u, v, w, h, b_id))
            for dv in range(h):
                clear_off = (v + dv) * width + u
                mask[clear_off:clear_off + w] = (b'\x00' * w) if is_bytes else ([0] * w)
            u += w
    return rects


_BYTE_TO_LIGHT_LEVEL = tuple(max(b >> 4, b & 0x0F) for b in range(256))
_LIGHT_LEVEL_BRIGHTNESS = tuple(
    round(max(0.18, 0.12 + 0.88 * ((lvl / 15.0) ** 1.35)), 4) for lvl in range(16)
)


def build_chunk_mesh_greedy(
    cx: int,
    cz: int,
    chunk_store: ChunkStore,
    *,
    light_engine: Optional[Any] = None,
    sky_ambient: float = 1.0,
) -> PackedChunkMesh:
    """
    2D-mask greedy chunk mesher backed by compact 16x64x16 bytearray ChunkColumns.
    Emits merged quads into an interleaved p3f,c4f,t3f buffer for Texture2DArray tiling.
    Optionally modulates directional face vertex colors via ``light_engine``
    using a direct LightColumn bytearray fast path with a precomputed LUT.
    """
    use_light = light_engine is not None
    l_cols = getattr(light_engine, "columns", None) if use_light else None
    sample_light = (
        light_engine.sample_face_brightness
        if (use_light and l_cols is None)
        else None
    )
    byte_to_q: Optional[Tuple[int, ...]] = None
    l_data = xm_l = xp_l = zm_l = zp_l = None
    if l_cols is not None:
        lc = l_cols.get((cx, cz))
        l_data = lc.data if lc is not None else None
        xm_lc = l_cols.get((cx - 1, cz))
        xp_lc = l_cols.get((cx + 1, cz))
        zm_lc = l_cols.get((cx, cz - 1))
        zp_lc = l_cols.get((cx, cz + 1))
        xm_l = xm_lc.data if xm_lc is not None else None
        xp_l = xp_lc.data if xp_lc is not None else None
        zm_l = zm_lc.data if zm_lc is not None else None
        zp_l = zp_lc.data if zp_lc is not None else None
        if abs(sky_ambient - 1.0) < 1e-4:
            byte_to_q = _BYTE_TO_LIGHT_LEVEL
        else:
            sa = max(0.0, min(1.0, float(sky_ambient)))
            byte_to_q = tuple(
                min(15, max(0, int(round(max((b >> 4) * sa, b & 0x0F)))))
                for b in range(256)
            )
    col = chunk_store.get_column(cx, cz)
    if col is None or (col.non_empty_count == 0 and not col.overflow):
        return PackedChunkMesh(
            cx=cx,
            cz=cz,
            vertex_buffer=array('f'),
            indices=memoryview(_QUAD_INDEX_CACHE)[:0],
            vertex_count=0,
            visible_face_count=0,
            source_block_count=0,
            vertex_stride=10,
        )

    layers_by_id = _sync_tile_layers_table()
    layers_len = len(layers_by_id)
    default_layers = _DEFAULT_TILE_LAYERS

    blocks = col.blocks
    b_count = blocks.count
    xm_col = chunk_store.get_column(cx - 1, cz)
    xp_col = chunk_store.get_column(cx + 1, cz)
    zm_col = chunk_store.get_column(cx, cz - 1)
    zp_col = chunk_store.get_column(cx, cz + 1)
    xm_b = xm_col.blocks if xm_col is not None else None
    xp_b = xp_col.blocks if xp_col is not None else None
    zm_b = zm_col.blocks if zm_col is not None else None
    zp_b = zp_col.blocks if zp_col is not None else None

    vbuf = array('f')
    v_extend = vbuf.extend
    visible_faces = 0

    col_overflow = col.overflow if col.overflow else None
    wx_base = cx << 4
    wz_base = cz << 4
    min_y_idx = max(0, col.min_y_idx)
    max_y_idx = min(CHUNK_HEIGHT - 1, col.max_y_idx)
    y_span = max_y_idx - min_y_idx + 1
    br_lut = _LIGHT_LEVEL_BRIGHTNESS
    fast_light = byte_to_q is not None
    sky_default_q = 15 if abs(sky_ambient - 1.0) < 1e-4 else min(15, max(0, int(round(15.0 * max(0.0, min(1.0, float(sky_ambient)))))))

    # 1. Top (+Y) and Bottom (-Y) slices
    mask_top: Any = [0] * 256 if use_light else bytearray(256)
    mask_bot: Any = [0] * 256 if use_light else bytearray(256)
    for y_idx in range(min_y_idx, max_y_idx + 1):
        y_off = y_idx << 8
        if b_count(b'\x00', y_off, y_off + 256) == 256:
            continue
        wy = y_idx + CHUNK_MIN_Y
        y0 = wy - 0.5
        y1 = wy + 0.5
        check_top_ov = (y_idx == CHUNK_HEIGHT - 1)
        check_bot_ov = (y_idx == 0)
        any_top = False
        any_bot = False

        for lz in range(16):
            wz = wz_base + lz
            row_off = lz << 4
            yz_off = y_off | row_off
            for lx in range(16):
                idx = yz_off | lx
                b_id = blocks[idx]
                if not b_id:
                    continue
                wx = wx_base + lx
                if (col_overflow is None or (wx, CHUNK_MAX_Y, wz) not in col_overflow) if check_top_ov else (blocks[idx + 256] == 0):
                    if fast_light:
                        q = sky_default_q if (check_top_ov or l_data is None) else byte_to_q[l_data[idx + 256]]
                        mask_top[row_off | lx] = (b_id << 4) | q
                    elif sample_light is not None:
                        q = min(15, max(0, int(round(sample_light(wx, wy, wz, (0, 1, 0), sky_ambient=sky_ambient) * 15.0))))
                        mask_top[row_off | lx] = (b_id << 4) | q
                    else:
                        mask_top[row_off | lx] = b_id
                    any_top = True
                if (col_overflow is None or (wx, CHUNK_MIN_Y - 1, wz) not in col_overflow) if check_bot_ov else (blocks[idx - 256] == 0):
                    if fast_light:
                        q = 0 if check_bot_ov else (sky_default_q if l_data is None else byte_to_q[l_data[idx - 256]])
                        mask_bot[row_off | lx] = (b_id << 4) | q
                    elif sample_light is not None:
                        q = min(15, max(0, int(round(sample_light(wx, wy, wz, (0, -1, 0), sky_ambient=sky_ambient) * 15.0))))
                        mask_bot[row_off | lx] = (b_id << 4) | q
                    else:
                        mask_bot[row_off | lx] = b_id
                    any_bot = True

        if any_top:
            for u, v, w, h, key in _greedy_merge_2d(mask_top, 16, 16):
                if use_light:
                    b_id = key >> 4
                    br = br_lut[key & 0xF]
                    cr, cg, cb = _CT_R * br, _CT_G * br, _CT_B * br
                else:
                    b_id = key
                    cr, cg, cb = _CT_R, _CT_G, _CT_B
                layer = (layers_by_id[b_id] if b_id < layers_len else default_layers)[0]
                x0 = wx_base + u - 0.5
                x1 = x0 + w
                z0 = wz_base + v - 0.5
                z1 = z0 + h
                wf = float(w)
                hf = float(h)
                v_extend((
                    x0, y1, z0, cr, cg, cb, _CT_A, 0.0, 0.0, layer,
                    x1, y1, z0, cr, cg, cb, _CT_A, wf,  0.0, layer,
                    x1, y1, z1, cr, cg, cb, _CT_A, wf,  hf,  layer,
                    x0, y1, z1, cr, cg, cb, _CT_A, 0.0, hf,  layer,
                ))
                visible_faces += 1

        if any_bot:
            for u, v, w, h, key in _greedy_merge_2d(mask_bot, 16, 16):
                if use_light:
                    b_id = key >> 4
                    br = br_lut[key & 0xF]
                    cr, cg, cb = _CB_R * br, _CB_G * br, _CB_B * br
                else:
                    b_id = key
                    cr, cg, cb = _CB_R, _CB_G, _CB_B
                layer = (layers_by_id[b_id] if b_id < layers_len else default_layers)[1]
                x0 = wx_base + u - 0.5
                x1 = x0 + w
                z0 = wz_base + v - 0.5
                z1 = z0 + h
                wf = float(w)
                hf = float(h)
                v_extend((
                    x0, y0, z1, cr, cg, cb, _CB_A, 0.0, 0.0, layer,
                    x1, y0, z1, cr, cg, cb, _CB_A, wf,  0.0, layer,
                    x1, y0, z0, cr, cg, cb, _CB_A, wf,  hf,  layer,
                    x0, y0, z0, cr, cg, cb, _CB_A, 0.0, hf,  layer,
                ))
                visible_faces += 1

    # 2. Left (-X) and Right (+X) slices (width=16 along Z, height=y_span along Y)
    mask_x_size = 16 * y_span
    mask_left: Any = [0] * mask_x_size if use_light else bytearray(mask_x_size)
    mask_right: Any = [0] * mask_x_size if use_light else bytearray(mask_x_size)
    for lx in range(16):
        wx = wx_base + lx
        x0 = wx - 0.5
        x1 = x0 + 1.0
        any_left = False
        any_right = False
        for dy in range(y_span):
            y_idx = min_y_idx + dy
            wy = y_idx + CHUNK_MIN_Y
            y_off = y_idx << 8
            row_off = dy << 4
            for lz in range(16):
                idx = y_off | (lz << 4) | lx
                b_id = blocks[idx]
                if not b_id:
                    continue
                if (blocks[idx - 1] == 0) if lx > 0 else (xm_b is None or xm_b[idx + 15] == 0):
                    if fast_light:
                        if lx > 0:
                            q = sky_default_q if l_data is None else byte_to_q[l_data[idx - 1]]
                        else:
                            q = sky_default_q if xm_l is None else byte_to_q[xm_l[idx + 15]]
                        mask_left[row_off | lz] = (b_id << 4) | q
                    elif sample_light is not None:
                        q = min(15, max(0, int(round(sample_light(wx, wy, wz_base + lz, (-1, 0, 0), sky_ambient=sky_ambient) * 15.0))))
                        mask_left[row_off | lz] = (b_id << 4) | q
                    else:
                        mask_left[row_off | lz] = b_id
                    any_left = True
                if (blocks[idx + 1] == 0) if lx < 15 else (xp_b is None or xp_b[idx - 15] == 0):
                    if fast_light:
                        if lx < 15:
                            q = sky_default_q if l_data is None else byte_to_q[l_data[idx + 1]]
                        else:
                            q = sky_default_q if xp_l is None else byte_to_q[xp_l[idx - 15]]
                        mask_right[row_off | lz] = (b_id << 4) | q
                    elif sample_light is not None:
                        q = min(15, max(0, int(round(sample_light(wx, wy, wz_base + lz, (1, 0, 0), sky_ambient=sky_ambient) * 15.0))))
                        mask_right[row_off | lz] = (b_id << 4) | q
                    else:
                        mask_right[row_off | lz] = b_id
                    any_right = True

        if any_left:
            for u, v, w, h, key in _greedy_merge_2d(mask_left, 16, y_span):
                if use_light:
                    b_id = key >> 4
                    br = br_lut[key & 0xF]
                    cr, cg, cb = _CX_R * br, _CX_G * br, _CX_B * br
                else:
                    b_id = key
                    cr, cg, cb = _CX_R, _CX_G, _CX_B
                layer = (layers_by_id[b_id] if b_id < layers_len else default_layers)[2]
                z0 = wz_base + u - 0.5
                z1 = z0 + w
                y0 = (min_y_idx + v + CHUNK_MIN_Y) - 0.5
                y1 = y0 + h
                wf = float(w)
                hf = float(h)
                v_extend((
                    x0, y0, z1, cr, cg, cb, _CX_A, 0.0, 0.0, layer,
                    x0, y0, z0, cr, cg, cb, _CX_A, wf,  0.0, layer,
                    x0, y1, z0, cr, cg, cb, _CX_A, wf,  hf,  layer,
                    x0, y1, z1, cr, cg, cb, _CX_A, 0.0, hf,  layer,
                ))
                visible_faces += 1

        if any_right:
            for u, v, w, h, key in _greedy_merge_2d(mask_right, 16, y_span):
                if use_light:
                    b_id = key >> 4
                    br = br_lut[key & 0xF]
                    cr, cg, cb = _CX_R * br, _CX_G * br, _CX_B * br
                else:
                    b_id = key
                    cr, cg, cb = _CX_R, _CX_G, _CX_B
                layer = (layers_by_id[b_id] if b_id < layers_len else default_layers)[2]
                z0 = wz_base + u - 0.5
                z1 = z0 + w
                y0 = (min_y_idx + v + CHUNK_MIN_Y) - 0.5
                y1 = y0 + h
                wf = float(w)
                hf = float(h)
                v_extend((
                    x1, y0, z0, cr, cg, cb, _CX_A, 0.0, 0.0, layer,
                    x1, y0, z1, cr, cg, cb, _CX_A, wf,  0.0, layer,
                    x1, y1, z1, cr, cg, cb, _CX_A, wf,  hf,  layer,
                    x1, y1, z0, cr, cg, cb, _CX_A, 0.0, hf,  layer,
                ))
                visible_faces += 1

    # 3. Front (+Z) and Back (-Z) slices (width=16 along X, height=y_span along Y)
    mask_front: Any = [0] * mask_x_size if use_light else bytearray(mask_x_size)
    mask_back: Any = [0] * mask_x_size if use_light else bytearray(mask_x_size)
    for lz in range(16):
        wz = wz_base + lz
        z0 = wz - 0.5
        z1 = z0 + 1.0
        any_front = False
        any_back = False
        for dy in range(y_span):
            y_idx = min_y_idx + dy
            wy = y_idx + CHUNK_MIN_Y
            yz_off = (y_idx << 8) | (lz << 4)
            row_off = dy << 4
            for lx in range(16):
                idx = yz_off | lx
                b_id = blocks[idx]
                if not b_id:
                    continue
                if (blocks[idx + 16] == 0) if lz < 15 else (zp_b is None or zp_b[idx - 240] == 0):
                    if fast_light:
                        if lz < 15:
                            q = sky_default_q if l_data is None else byte_to_q[l_data[idx + 16]]
                        else:
                            q = sky_default_q if zp_l is None else byte_to_q[zp_l[idx - 240]]
                        mask_front[row_off | lx] = (b_id << 4) | q
                    elif sample_light is not None:
                        q = min(15, max(0, int(round(sample_light(wx_base + lx, wy, wz, (0, 0, 1), sky_ambient=sky_ambient) * 15.0))))
                        mask_front[row_off | lx] = (b_id << 4) | q
                    else:
                        mask_front[row_off | lx] = b_id
                    any_front = True
                if (blocks[idx - 16] == 0) if lz > 0 else (zm_b is None or zm_b[idx + 240] == 0):
                    if fast_light:
                        if lz > 0:
                            q = sky_default_q if l_data is None else byte_to_q[l_data[idx - 16]]
                        else:
                            q = sky_default_q if zm_l is None else byte_to_q[zm_l[idx + 240]]
                        mask_back[row_off | lx] = (b_id << 4) | q
                    elif sample_light is not None:
                        q = min(15, max(0, int(round(sample_light(wx_base + lx, wy, wz, (0, 0, -1), sky_ambient=sky_ambient) * 15.0))))
                        mask_back[row_off | lx] = (b_id << 4) | q
                    else:
                        mask_back[row_off | lx] = b_id
                    any_back = True

        if any_front:
            for u, v, w, h, key in _greedy_merge_2d(mask_front, 16, y_span):
                if use_light:
                    b_id = key >> 4
                    br = br_lut[key & 0xF]
                    cr, cg, cb = _CZ_R * br, _CZ_G * br, _CZ_B * br
                else:
                    b_id = key
                    cr, cg, cb = _CZ_R, _CZ_G, _CZ_B
                layer = (layers_by_id[b_id] if b_id < layers_len else default_layers)[2]
                x0 = wx_base + u - 0.5
                x1 = x0 + w
                y0 = (min_y_idx + v + CHUNK_MIN_Y) - 0.5
                y1 = y0 + h
                wf = float(w)
                hf = float(h)
                v_extend((
                    x1, y0, z1, cr, cg, cb, _CZ_A, 0.0, 0.0, layer,
                    x0, y0, z1, cr, cg, cb, _CZ_A, wf,  0.0, layer,
                    x0, y1, z1, cr, cg, cb, _CZ_A, wf,  hf,  layer,
                    x1, y1, z1, cr, cg, cb, _CZ_A, 0.0, hf,  layer,
                ))
                visible_faces += 1

        if any_back:
            for u, v, w, h, key in _greedy_merge_2d(mask_back, 16, y_span):
                if use_light:
                    b_id = key >> 4
                    br = br_lut[key & 0xF]
                    cr, cg, cb = _CZ_R * br, _CZ_G * br, _CZ_B * br
                else:
                    b_id = key
                    cr, cg, cb = _CZ_R, _CZ_G, _CZ_B
                layer = (layers_by_id[b_id] if b_id < layers_len else default_layers)[2]
                x0 = wx_base + u - 0.5
                x1 = x0 + w
                y0 = (min_y_idx + v + CHUNK_MIN_Y) - 0.5
                y1 = y0 + h
                wf = float(w)
                hf = float(h)
                v_extend((
                    x0, y0, z0, cr, cg, cb, _CZ_A, 0.0, 0.0, layer,
                    x1, y0, z0, cr, cg, cb, _CZ_A, wf,  0.0, layer,
                    x1, y1, z0, cr, cg, cb, _CZ_A, wf,  hf,  layer,
                    x0, y1, z0, cr, cg, cb, _CZ_A, 0.0, hf,  layer,
                ))
                visible_faces += 1

    # 4. Rare overflow blocks outside [-16, 48)
    if col_overflow is not None:
        get_bid = chunk_store.get_block_id
        for (wx, wy, wz), b_id in col_overflow.items():
            if not b_id:
                continue
            tl, bl, sl = layers_by_id[b_id] if b_id < layers_len else default_layers
            x0, x1 = wx - 0.5, wx + 0.5
            y0, y1 = wy - 0.5, wy + 0.5
            z0, z1 = wz - 0.5, wz + 0.5
            if get_bid(wx, wy + 1, wz) == 0:
                v_extend((x0, y1, z0, _CT_R, _CT_G, _CT_B, _CT_A, 0.0, 0.0, tl, x1, y1, z0, _CT_R, _CT_G, _CT_B, _CT_A, 1.0, 0.0, tl, x1, y1, z1, _CT_R, _CT_G, _CT_B, _CT_A, 1.0, 1.0, tl, x0, y1, z1, _CT_R, _CT_G, _CT_B, _CT_A, 0.0, 1.0, tl))
                visible_faces += 1
            if get_bid(wx, wy - 1, wz) == 0:
                v_extend((x0, y0, z1, _CB_R, _CB_G, _CB_B, _CB_A, 0.0, 0.0, bl, x1, y0, z1, _CB_R, _CB_G, _CB_B, _CB_A, 1.0, 0.0, bl, x1, y0, z0, _CB_R, _CB_G, _CB_B, _CB_A, 1.0, 1.0, bl, x0, y0, z0, _CB_R, _CB_G, _CB_B, _CB_A, 0.0, 1.0, bl))
                visible_faces += 1
            if get_bid(wx - 1, wy, wz) == 0:
                v_extend((x0, y0, z1, _CX_R, _CX_G, _CX_B, _CX_A, 0.0, 0.0, sl, x0, y0, z0, _CX_R, _CX_G, _CX_B, _CX_A, 1.0, 0.0, sl, x0, y1, z0, _CX_R, _CX_G, _CX_B, _CX_A, 1.0, 1.0, sl, x0, y1, z1, _CX_R, _CX_G, _CX_B, _CX_A, 0.0, 1.0, sl))
                visible_faces += 1
            if get_bid(wx + 1, wy, wz) == 0:
                v_extend((x1, y0, z0, _CX_R, _CX_G, _CX_B, _CX_A, 0.0, 0.0, sl, x1, y0, z1, _CX_R, _CX_G, _CX_B, _CX_A, 1.0, 0.0, sl, x1, y1, z1, _CX_R, _CX_G, _CX_B, _CX_A, 1.0, 1.0, sl, x1, y1, z0, _CX_R, _CX_G, _CX_B, _CX_A, 0.0, 1.0, sl))
                visible_faces += 1
            if get_bid(wx, wy, wz + 1) == 0:
                v_extend((x1, y0, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, 0.0, 0.0, sl, x0, y0, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, 1.0, 0.0, sl, x0, y1, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, 1.0, 1.0, sl, x1, y1, z1, _CZ_R, _CZ_G, _CZ_B, _CZ_A, 0.0, 1.0, sl))
                visible_faces += 1
            if get_bid(wx, wy, wz - 1) == 0:
                v_extend((x0, y0, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, 0.0, 0.0, sl, x1, y0, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, 1.0, 0.0, sl, x1, y1, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, 1.0, 1.0, sl, x0, y1, z0, _CZ_R, _CZ_G, _CZ_B, _CZ_A, 0.0, 1.0, sl))
                visible_faces += 1

    return PackedChunkMesh(
        cx=cx,
        cz=cz,
        vertex_buffer=vbuf,
        indices=_get_quad_indices(visible_faces),
        vertex_count=visible_faces * 4,
        visible_face_count=visible_faces,
        source_block_count=col.non_empty_count + len(col.overflow),
        vertex_stride=10,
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
