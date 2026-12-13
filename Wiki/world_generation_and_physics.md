# World Generation and Physics

Mineria pairs deterministic, pure-Python procedural terrain generation with integer-stepped voxel raycasting and separated-axis AABB physics—operating directly on `ChunkStore` without physics mesh colliders.

## Deterministic 2D Gradient Noise (`FastPerlin2D`)

Implemented in `mineria/world/noise.py`, `FastPerlin2D` is a zero-allocation Ken Perlin improved 2D gradient noise generator:

- **Compact state:** Uses `__slots__ = ("octaves", "seed", "_perm")` with a 512-entry doubled permutation tuple shuffled deterministically from `random.Random(seed)`.
- **Unit-length gradients:** Evaluates dot products against 8 precomputed unit vectors (4 cardinal + 4 diagonal `±1/√2`) and blends with the quintic fade curve `t³(t(6t - 15) + 10)`.
- **Dual call interface:** Supports both fast scalar calls `noise.noise2d(x, z)` and callable `noise([x, z])` / `noise(x, z)`.

## Terrain, Strata, Ores & Trees

In `Mineria.py`, three seeded `FastPerlin2D` instances drive world generation (`noise_base` at `seed_val`, `noise_detail` at `seed_val + 1`, `tree_noise` at `seed_val + 2`):

- **Cached heightmap (`get_terrain_height(x, z)`):** Combines `noise_base.noise2d(x / 48.0, z / 48.0) * 8` and `noise_detail.noise2d(x / 18.0, z / 18.0) * 3`, floored and offset by `+6`.
- **Surface & underground strata (`generate_chunk_data(cx, cz)`):**
  - `y = h`: `grass`; `y = h - 1` and `y = h - 2`: `dirt`.
  - `y = -8`: indestructible `bedrock`.
  - `-7 <= y < h - 2`: solid `stone` infused with deterministic coordinate-hashed ores (`(x * 73856093 ^ y * 19349663 ^ z * 83492791) & 0xFFFFFF`, modulo `1000`):
    - **Diamond ore:** `y < -5`, roll `< 15`
    - **Gold ore:** `y < -2`, roll `< 35`
    - **Iron ore:** `y < h - 4`, roll `< 90`
    - **Coal ore:** roll `< 170`
- **Oak trees & cross-chunk canopies:** Sampled on a 6×6 grid at cell centers (`(x + 3.0) / 12.0, (z + 3.0) / 12.0`, threshold `> 0.16`) with a 4-block wood trunk and multi-layer leaf canopy. Leaves crossing into already-meshed neighbor chunks trigger targeted neighbor remeshing via `touched_neighbors`.

## Chunk Coordinates & Negative Space

`mineria/world/coordinates.py` uses strict `math.floor` division (`CHUNK_SIZE = 16`) so coordinates remain continuous across `0` without truncation bugs:

| Helper | Behavior |
| :--- | :--- |
| `get_chunk_coord(x, z)` | Maps `(-0.1, -0.1) -> (-1, -1)` and `(-16.1, 0) -> (-2, 0)` |
| `chunk_to_world_bounds(cx, cz)` | Returns inclusive-exclusive `(x_min, x_max, z_min, z_max)` |
| `world_to_local_coord(x, z)` | Returns `[0, 15]` local indices `(lx, lz)` |
| `get_neighbor_chunk_coords(cx, cz, radius)` | Returns Chebyshev neighborhood `(2r + 1)²` chunk keys |

## Fast Voxel DDA Raycasting (`mineria/physics/raycast.py`)

Mining, block placement, and melee wall-occlusion use `voxel_raycast(origin, direction, max_distance=6.0, world_dict=None)`, an implementation of **Amanatides & Woo (1987)** Fast Voxel Traversal:

- **Voxel-center alignment:** Shifts the ray origin by `+0.5` on each axis to match Mineria's integer-centered unit cubes (`[bx - 0.5, bx + 0.5]`).
- **O(N) integer stepping:** Advances along whichever axis (`t_max_x`, `t_max_y`, `t_max_z`) crosses the next voxel plane first, recording the outward unit face normal (`(-step_x, 0, 0)`, `(0, -step_y, 0)`, or `(0, 0, -step_z)`).
- **`ChunkStore` fast path:** When passed a `ChunkStore` or `WorldView`, queries `store.get_block_id(vx, vy, vz)` directly—eliminating per-step tuple allocation and dict hashing—while retaining a generic `Mapping` fallback.
- **Return payload:** `{'block': (vx, vy, vz), 'normal': (nx, ny, nz), 'distance': t}` or `None` if no solid voxel is intersected within `max_distance`.

## Player AABB Collision, Placement Clearance & Void Recovery

`VoxelPlayerController` in `Mineria.py` resolves player movement directly against `chunk_store.get_block_id`:

| Parameter | Value |
| :--- | :--- |
| Horizontal half-width (`radius`) | `0.28` blocks |
| Standing height (`height`) | `1.75` blocks |
| Camera eye height (`eye_height`) | `1.55` blocks |
| Walk speed (`speed`) | `5.2` blocks/s |
| Gravity / terminal velocity | `-22.0` blocks/s² / `-32.0` blocks/s |
| Jump impulse (`jump_impulse`) | `8.2` blocks/s |
| Frame delta clamp (`dt`) | `min(time.dt, 0.05)` |

- **Separated-axis horizontal movement & auto step-up:** Resolves `dx` and `dz` independently for clean wall sliding. If blocked while grounded with active movement input and `y + 1.05` is clear at both current and target positions, the player automatically steps up 1 block. Knockback velocity (`kb_vx`, `kb_vz`) decays smoothly (`max(0.0, 1.0 - 8.0 * dt)`).
- **Vertical sweep & head collision:** Downward motion sweeps all voxel columns overlapped by the player footprint from `start_by` to `end_by` and snaps to the highest solid top face (`by + 0.5`); upward motion zeroes `vy` on ceiling contact.
- **Placement clearance (`can_place_block_at`):** Blocks right-click placement if the target voxel is occupied or overlaps the player's AABB, preventing self-entrapment.
- **Safe spawn & void recovery:** `find_safe_spawn(start_x, start_z)` locates a surface column with at least 2 blocks of vertical headroom. In the main `update()` loop, if `player.y < -12`, the engine immediately restores the player to `find_safe_spawn(player.x, player.z)` with zeroed vertical and knockback velocities.
