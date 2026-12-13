# Roadmap

Mineria tracks **303 engineered features** through a machine-validated governance ledger (`mineria/core/ledger.py`, `feature_coverage.json`, `IMPLEMENTATION_QUEUE.md`, and `MILESTONE_DASHBOARD.md`). Development proceeds in small, self-contained atomic batches with full headless unit tests and minimal wiring into `Mineria.py`.

## Completed Foundation (`v0.2.0-dev`)

- Compact 16×64×16 `ChunkStore` (`bytearray(16384)` + overflow dict) and `WorldView` single source of truth
- Pure-Python `FastPerlin2D` terrain, strata, deterministic ores, and cross-chunk oak trees
- 2D-mask greedy mesher (`build_chunk_mesh_greedy`) with packed `p3f,c4f,t3f` buffers (`-69.2%` geometry)
- 16-layer `Texture2DArray` slicer + GLSL `#version 130` hardware tiling and linear fog shader (`mineria_atlas.png`)
- Amanatides & Woo DDA `voxel_raycast` with `ChunkStore` fast path
- Player AABB collision, 1-block step-up, placement clearance, and void recovery
- Terraria defense mitigation, knockback resistance, i-frames, `MobSpec`, and 3 active enemy archetypes (Slime, Demon Eye, Zombie)
- Import-safe `bootstrap()`, 32 headless unit tests, `test.py` QA runner, `--visual-smoke`, and Linux/Windows GitHub Actions CI

## Milestone B — Portfolio Release

Milestone B delivers a complete, replayable standalone survival sandbox with disk persistence, inventory, crafting, progression tiers, and clean cross-platform distribution.

| Track | Key Feature IDs | Scope |
| :--- | :--- | :--- |
| **World & Player Persistence** | `SAVE-001`, `SAVE-002`, `SAVE-006`, `SAVE-007`, `SAVE-008`, `WORLD-011`, `TEST-007` | World metadata & seed saves, player position/HP/inventory saves, atomic temp-file writes, rolling backups, checksum corruption detection & recovery tests |
| **Inventory & Item Stacks** | `ITEM-001`, `ITEM-002`, `ITEM-003`, `ITEM-004`, `INV-001`, `INV-002`, `INV-003`, `INV-007`, `UI-003`, `UI-004` | Item definitions, stack limits, 9-slot hotbar + full inventory grid, stack split/merge, overflow handling, pickup insertion, inventory & hotbar UI |
| **Crafting & Tool Tiers** | `REG-001`–`REG-005`, `CRAFT-001`–`CRAFT-004`, `CRAFT-007`, `TOOL-001`–`TOOL-004`, `PROG-003` | Namespaced registries, hand & crafting-table recipes, transactional ingredient consumption, mining categories, block hardness & pickaxe/axe/shovel tiers |
| **Combat, Loot & Progression** | `COMBAT-004`–`COMBAT-008`, `COMBAT-011`, `COMBAT-014`, `LOOT-001`–`LOOT-004`, `UI-012` | Formalized i-frames & crits, weapon attack timing, sword & armor tiers, loot tables with quantity/chance rolls, death/respawn screen |
| **Worldgen & Chunk Lifecycle** | `GEN-001`, `GEN-002`, `GEN-006`, `GEN-007`, `GEN-013`, `GEN-015`, `WORLD-003`, `WORLD-005`, `MESH-014`, `MESH-015` | Stable world seed & generator version metadata, explicit chunk lifecycle & dirty tracking, biome selection, cave carving, deterministic ore veins |
| **Menus & Cross-Platform Packaging** | `UI-007`, `UI-008`, `UI-009`, `UI-011`, `CORE-004`, `PLATFORM-004`, `PLATFORM-007`, `RELEASE-003` | Main/pause/settings/world-select menus, config persistence, native Windows verification, clean release archive |

## Milestone C — System-Complete Release

Milestone C expands Mineria into a full hybrid voxel/action-RPG sandbox with richer world geometry, dynamic lighting, fluids, audio, and multi-phase boss encounters.

| Track | Key Feature IDs | Scope |
| :--- | :--- | :--- |
| **Block States & Non-Cubic Geometry** | `BLOCK-003`–`BLOCK-011`, `BLOCK-014`, `BLOCK-015`, `MESH-010`, `MESH-011`, `MESH-013`, `PHYS-008` | Block state properties, slabs, stairs, doors, fences, cutout/transparent render passes, chests/storage & processing blocks |
| **Dynamic Voxel Lighting** | `LIGHT-003`–`LIGHT-008`, `PERF-009` | Sky light, block-emitted light (torches), light decay, cross-chunk propagation, time-sliced lighting updates |
| **Fluids & Biomes** | `FLUID-001`, `FLUID-003`, `GEN-009`–`GEN-011`, `GEN-017`, `GEN-018` | Water blocks & fluid levels, mountains/deserts/snow biomes, vegetation, procedural structures |
| **Advanced AI, Bosses & Gear** | `AI-002`, `AI-006`, `AI-007`, `AI-012`, `COMBAT-009`, `COMBAT-012`, `PROG-001`, `PROG-002`, `SAVE-005` | Formal AI state machines, ground/flying navigation, ranged weapons & accessories, world/player progression flags, persistent entities & multi-phase bosses |
| **Audio Subsystem** | `AUDIO-001`–`AUDIO-011`, `REG-008` | Audio abstraction with headless/disabled fallback, block/footstep/combat/creature/ambient audio, positional attenuation, volume categories |
| **Persistence & Memory Scaling** | `SAVE-003`, `SAVE-004`, `WORLD-006`, `WORLD-008`, `CULL-003` | Procedural chunk delta compression, container persistence, chunk eviction, strict memory budget, full frustum plane culling |
