# Architecture

Mineria enforces a strict split between **pure-Python headless subsystems** (`mineria/`) and the **interactive Ursina/Panda3D runtime** (`Mineria.py`). This boundary keeps core simulation, meshing, raycasting, and combat logic fast to test without a display server or GPU context.

## Repository & Package Layout

| Path | Role | Graphics Imports |
| :--- | :--- | :--- |
| `mineria/world/chunk_storage.py` | `ChunkColumn`, `ChunkStore`, `WorldView` voxel storage & uint8 palette | None |
| `mineria/world/coordinates.py` | Floor-division 16×16 chunk & seam math | None |
| `mineria/world/noise.py` | `FastPerlin2D` deterministic 2D gradient noise | None |
| `mineria/blocks/registry.py` | `BLOCK_TEXTURES`, `BLOCK_LIST`, `BLOCK_PROPERTIES`, `BLOCK_UVS`, `FACE_COLORS` | None |
| `mineria/physics/raycast.py` | Amanatides & Woo DDA `voxel_raycast` with `ChunkStore` fast path | None |
| `mineria/entities/combat.py` | `CombatStats`, `calculate_damage_mitigation`, `calculate_knockback` | None |
| `mineria/rendering/mesh_builder.py` | Pure-CPU chunk meshers (`ChunkMeshData`, `PackedChunkMesh`, greedy mesher) | None (optional lazy converters) |
| `mineria/rendering/atlas_shader.py` | `tile_layer_index`, `Texture2DArray` slicer, GLSL `#version 130` tiling shader | Lazy `panda3d.core` inside GPU helpers only |
| `mineria/core/logger.py` | Structured logging (`setup_logging`, `get_logger`) | None |
| `mineria/core/ledger.py` | 303-feature governance ledger, dependency validator & report generators | None |
| `Mineria.py` | Interactive Ursina runtime, chunk streaming, entities, HUD & `bootstrap()` | Top-level `ursina` |
| `mineria_atlas.png` | Sole runtime 256×256 (4×4 grid of 64×64 tiles) original block texture atlas | Asset |
| `tests/` | Pure-Python `unittest` suite (32 tests, zero GPU required) | None |
| `test.py` | Headless engine QA, benchmarks, release gates & `--visual-smoke` | Headless or windowed Panda3D |

## Headless Boundary & Dependency Rules

1. **Zero top-level graphics imports in `mineria/`:** Importing any module in `mineria/` never loads `ursina` or `panda3d` and never opens a window. This invariant is verified automatically in `tests/test_core_unit.py`, `tests/test_chunk_storage.py`, `tests/test_mesh_builder.py`, and `tests/test_noise.py`.
2. **Pure Python runtime stack:** Core subsystems rely exclusively on the Python standard library (`array`, `bytearray`, `dataclasses`, `math`, `random`, `logging`, `json`). Native extensions (Cython, C/C++) and `numpy` are intentionally excluded for zero-friction cross-platform builds.
3. **Single asset contract:** `mineria_atlas.png` is the only block texture atlas loaded at runtime.

## `ChunkStore` as the Single Source of Truth

All voxel reads and writes flow through a single `ChunkStore` instance (`chunk_store` in `Mineria.py`):

- **No duplicate world dictionaries:** Legacy `world = {}` dictionaries and `chunk_blocks` sets have been eliminated.
- **`WorldView` compatibility adapter:** `world = WorldView(chunk_store)` implements `collections.abc.Mapping`, exposing read-only `(x, y, z) -> block_name` semantics for callers and tests without duplicating memory.
- **Direct fast paths:** Hot subsystems (`voxel_raycast`, `build_chunk_mesh_greedy`, `VoxelPlayerController.is_colliding`, `TerrariaMob._hits_solid`) query `chunk_store.get_block_id(x, y, z)` or slice `ChunkColumn.blocks` directly, avoiding tuple allocations and dictionary hashing.

## Import-Safe `bootstrap()` & Runtime Lifecycle

`Mineria.py` is designed to be **import-safe**: executing `import Mineria` defines classes, registries, and helpers without creating an `Ursina()` window, loading textures, or generating chunks.

```python
def bootstrap() -> None:
    """Initialize the Ursina runtime, atmosphere, HUD, and starting world once."""
    if _bootstrapped:
        return
    # 1. Create Ursina() app and bind asset_folder = PROJECT_DIR
    # 2. Load mineria_atlas.png (nearest filtering) + 16-layer Texture2DArray + GLSL shader
    # 3. _init_hud_and_atmosphere() -> skybox, fog (45..85), lights, hearts, HUD text
    # 4. _init_initial_world() -> 9x9 chunks (RENDER_DISTANCE = 4), safe spawn, initial slimes
    # 5. Mark _bootstrapped = True

def main() -> None:
    bootstrap()
    app.run()
```

- **Idempotency:** Repeated calls to `bootstrap()` return immediately once `_bootstrapped` is `True`.
- **Headless QA integration:** `test.py` imports `Mineria` safely, configures Panda3D headless pipes when `HEADLESS=1`, and invokes `bootstrap()` explicitly only when running integration, render, or smoke suites.

## Frame-Budget Engineering (16.67 ms / 60 FPS)

| Mechanism | Implementation | Purpose |
| :--- | :--- | :--- |
| Compact voxel storage | `bytearray(16384)` per chunk + `__slots__` | Cuts memory overhead and accelerates cache-friendly scans |
| Packed vertex buffers | `array('f')` (`p3f,c4f,t3f`) + shared `uint32` `memoryview` indices | Avoids per-vertex Python object allocation during meshing |
| Time-sliced chunk queue | `process_chunk_queue(max_per_frame=1)` | Spreads background chunk generation/meshing across frames |
| Horizontal frustum culling | `update_frustum_culling()` | Toggles out-of-view chunk entities to reduce GPU draw load |
| Dirty-flag HUD & sky updates | `_last_coord_text`, `_last_time_hud_text`, `_last_sky_rgb` | Skips redundant Panda3D text/color rebuilds on unchanged frames |
| Delta-time clamping | `dt = min(time.dt, 0.05)` | Prevents physics tunneling during OS or GC frame spikes |
