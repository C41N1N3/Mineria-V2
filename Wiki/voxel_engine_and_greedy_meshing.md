# Voxel Engine and Greedy Meshing

Mineria's rendering pipeline separates pure-CPU voxel storage and mesh synthesis from GPU buffer upload and shading, cutting vertex and quad counts by **69.2%** on generated terrain compared to naive per-face meshing.

## Compact 16×64×16 Chunk Storage

Implemented in `mineria/world/chunk_storage.py`, each `ChunkColumn` stores a **16 × 64 × 16** vertical slice (`16,384` voxels) in a flat `bytearray(16384)` of `uint8` block palette IDs:

- **Vertical range:** `CHUNK_MIN_Y = -16` to `CHUNK_MAX_Y = 48` (`CHUNK_HEIGHT = 64`).
- **Bit-shifted flat indexing:** Local coordinates `(lx, y_idx, lz)` map directly to `(y_idx << 8) | (lz << 4) | lx`, where `y_idx = y - CHUNK_MIN_Y`.
- **Palette mapping:** `AIR_ID = 0`; non-air block names map to IDs `1..255` via `BLOCK_TO_ID`, `ID_TO_BLOCK`, and dynamic `register_block_id(name)`.
- **Sparse vertical bounds:** Each column tracks `non_empty_count`, `min_y_idx`, and `max_y_idx` so empty columns and empty horizontal Y-layers (`blocks.count(b'\x00', y_off, y_off + 256) == 256`) are skipped in C speed.
- **Overflow fallback:** Rare blocks placed outside `[-16, 48)` are stored in a per-column `overflow: Dict[Tuple[int, int, int], int]` so build height is never artificially truncated.

## Meshing Architecture (`mineria/rendering/mesh_builder.py`)

The pure-CPU mesher exposes three progressive entry points while keeping all public APIs backward-compatible:

| Function | Return Type | Vertex Layout | Role |
| :--- | :--- | :--- | :--- |
| `build_chunk_mesh_data` | `ChunkMeshData` | Python tuples | Reference pure-CPU mesher for deterministic equivalence testing |
| `build_chunk_mesh_from_storage` | `PackedChunkMesh` | `p3f,c4f,t2f` (`array('f')`) | Direct `ChunkStore` per-face mesher with half-texel atlas UVs |
| `build_chunk_mesh_greedy` | `PackedChunkMesh` | `p3f,c4f,t3f` (`array('f')`) | Active production mesher using 2D-mask greedy merging + `Texture2DArray` layers |

### 2D-Mask Greedy Meshing Algorithm

`build_chunk_mesh_greedy(cx, cz, chunk_store)` processes each chunk in four stages:

1. **Cross-chunk neighbor prefetch:** Fetches the four horizontal neighbor columns (`cx - 1`, `cx + 1`, `cz - 1`, `cz + 1`) once up front so boundary face culling reads raw neighbor `bytearray` buffers directly.
2. **Six-direction visibility masks:**
   - **Top (`+Y`) and Bottom (`-Y`):** Iterates `min_y_idx..max_y_idx`, skipping all-zero Y-layers, and populates 16×16 `bytearray(256)` masks with exposed `b_id` values.
   - **Left (`-X`) and Right (`+X`):** Slices along `lx = 0..15` across `16 × y_span` masks (`Z × Y`).
   - **Front (`+Z`) and Back (`-Z`):** Slices along `lz = 0..15` across `16 × y_span` masks (`X × Y`).
3. **Maximal rectangle extraction (`_greedy_merge_2d`):** Scans each 2D mask row-by-row, expanding each non-zero `b_id` cell horizontally to maximal width `w` and vertically to maximal height `h` while all covered cells match `b_id`, then clears those cells to `0` and emits a single merged `w × h` quad.
4. **Overflow emission:** Any rare blocks in `col.overflow` emit standard 1×1 culled faces in the same `p3f,c4f,t3f` format.

### Interleaved Vertex Buffer & Zero-Copy Index Cache

- **Vertex stride:** `10` IEEE-754 floats per vertex (`p3f,c4f,t3f` = `x, y, z, r, g, b, a, u, v, layer`) appended into a single `array('f')`.
- **UV scaling for tiling:** A merged `w × h` quad writes UVs spanning `(0, 0)` to `(float(w), float(h))` with the 3rd texture coordinate set to the block face's `Texture2DArray` layer index.
- **Shared index cache:** `_get_quad_indices(visible_faces)` returns a zero-copy `uint32` `memoryview` slice of canonical quad triangulation `(0, 1, 2, 0, 2, 3)` from `_QUAD_INDEX_CACHE` (pre-allocated for 4,096 faces, doubling by replacement so existing `Mesh` views never raise `BufferError`).

### Measured Geometry Reduction

On procedural terrain chunks, 2D-mask greedy meshing reduces emitted faces, vertices, and triangles by **-69.2%** compared to naive per-face meshing while conserving total exposed surface area and preserving exact block-type boundaries and outward triangle winding (verified in `tests/test_mesh_builder.py::test_17_greedy_mesher_reduces_geometry_and_conserves_area`).

## `Texture2DArray` & GLSL Tiling Shader

Standard 2D texture atlases cannot hardware-tile greedy-merged `W × H` quads without sampling across neighboring atlas cells (bleeding). Mineria solves this in `mineria/rendering/atlas_shader.py`:

1. **Atlas slicing (`load_atlas_texture_array`):** Lazily imports `panda3d.core`, reads `mineria_atlas.png` (256×256, 4×4 grid), and copies each 64×64 cell into its own layer (`0..15`) of a `Texture2DArray` (`tile_layer_index(col, row) = float(row * 4 + col)`).
2. **Hardware pixel-art repeat:** Configures `FT_nearest` mag/min filtering and `WM_repeat` on both U and V axes so arbitrary `w × h` UVs tile crisply with zero seam bleeding.
3. **GLSL `#version 130` shader (`create_voxel_tiling_shader`):**
   - Vertex shader computes eye-space distance (`v_eye_dist = length((p3d_ModelViewMatrix * p3d_Vertex).xyz)`) and forwards `p3d_Color` and 3D texture coordinates `p3d_MultiTexCoord0` (`u, v, layer`).
   - Fragment shader samples `texture(p3d_Texture0, v_uv) * v_color` and blends linear fog using Panda3D's `p3d_Fog` uniform (`scene.fog_density = (45, 85)`).

### Directional Ambient Shading (`FACE_COLORS`)

To give blocky terrain clear depth cues without expensive shadow maps (`shadows=False`), `mineria/blocks/registry.py` precomputes per-axis vertex colors:

| Face Orientation | RGB Multiplier |
| :--- | :--- |
| Top (`+Y`) | `(1.00, 1.00, 1.00)` |
| Side Z (`+Z` / `-Z`) | `(0.85, 0.85, 0.85)` |
| Side X (`+X` / `-X`) | `(0.72, 0.72, 0.72)` |
| Bottom (`-Y`) | `(0.55, 0.55, 0.55)` |
