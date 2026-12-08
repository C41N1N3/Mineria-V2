# Mineria Master Implementation Queue
**Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (Section 20 & Appendix G)**
- **Generated:** 2026-10-22 22:34:03
- **Total Tracked Features:** 303

## Queue Status Summary
| Category | Count | Primary Focus / Action Required |
| :--- | :---: | :--- |
| **READY NOW** | 24 | Immediate engineering focus; zero blockers |
| **READY AFTER CURRENT WORK** | 23 | Unblocks as soon as the current batch lands |
| **BLOCKED** | 224 | Awaiting upstream foundations or architecture |
| **WAITING FOR ASSET** | 0 | Awaiting original/licensed art and sound assets |
| **WAITING FOR PLATFORM** | 3 | Requires target OS environment (Windows / clean-install) |
| **WAITING FOR HUMAN REVIEW** | 6 | Requires human signoff (legal provenance, visual grading) |
| **DEFERRED** | 4 | Scheduled for Milestone B (Portfolio) or C (System-Complete) |

## READY NOW (24 items)
| ID | Name | Priority | Effort | Owner | Hard Dependencies | Reason / Unblocks |
| :--- | :--- | :---: | :---: | :--- | :--- | :--- |
| **PLATFORM-006** | Portable paths | `P0 CRITICAL` | `XS` | Release Manager | None | All HARD dependencies satisfied; ready for immediate execution (Unblocks 2 features) |
| **LEGAL-005** | Reference texture replacement | `P0 CRITICAL` | `S` | Asset and Licensing Owner | None | All HARD dependencies satisfied; ready for immediate execution (Unblocks 1 features) |
| **DOC-014** | Production readiness report | `P0 CRITICAL` | `M` | Documentation Owner | TEST-009 | All HARD dependencies satisfied; ready for immediate execution (Unblocks 1 features) |
| **PERF-001** | Frame time collection | `P1 HIGH` | `M` | Performance Owner | TEST-001 | All HARD dependencies satisfied; ready for immediate execution (Unblocks 11 features) |
| **MESH-001** | Chunk mesh batching | `P1 HIGH` | `M` | Rendering Systems Owner | WORLD-001 | All HARD dependencies satisfied; ready for immediate execution (Unblocks 4 features) |
| **RAY-001** | Voxel DDA raycasting | `P1 HIGH` | `M` | Physics Systems Owner | None | All HARD dependencies satisfied; ready for immediate execution (Unblocks 4 features) |
| **TEST-006** | Rendering test scenes | `P1 HIGH` | `M` | QA and Tooling Owner | TEST-001 | All HARD dependencies satisfied; ready for immediate execution (Unblocks 3 features) |
| **RELEASE-007** | Original screenshots | `P1 HIGH` | `M` | Release Manager | None | All HARD dependencies satisfied; ready for immediate execution (Unblocks 2 features) |
| **TEST-005** | Collision test scenes | `P1 HIGH` | `M` | QA and Tooling Owner | TEST-001 | All HARD dependencies satisfied; ready for immediate execution (Unblocks 2 features) |
| **WORLD-011** | World metadata | `P1 HIGH` | `M` | World Systems Owner | CORE-006 | All HARD dependencies satisfied; ready for immediate execution (Unblocks 2 features) |
| **TEST-003** | Integration tests | `P1 HIGH` | `L` | QA and Tooling Owner | TEST-001 | All HARD dependencies satisfied; ready for immediate execution (Unblocks 2 features) |
| **LIGHT-001** | Directional scene lighting | `P1 HIGH` | `S` | Rendering Systems Owner | None | All HARD dependencies satisfied; ready for immediate execution (Unblocks 1 features) |
| **CORE-008** | Error recovery | `P1 HIGH` | `M` | Core Systems Owner | CORE-005 | All HARD dependencies satisfied; ready for immediate execution (Unblocks 1 features) |
| **DOC-011** | Test methodology | `P1 HIGH` | `M` | Documentation Owner | TEST-001 | All HARD dependencies satisfied; ready for immediate execution (Unblocks 1 features) |
| **TEST-004** | Fixed seed world tests | `P1 HIGH` | `M` | QA and Tooling Owner | TEST-001 | All HARD dependencies satisfied; ready for immediate execution (Unblocks 1 features) |
| **DOC-015** | Known limitations | `P1 HIGH` | `S` | Documentation Owner | CORE-007 | All HARD dependencies satisfied; ready for immediate execution (Leaf node) |
| **GEN-008** | Hills and plains | `P1 HIGH` | `S` | World Generation Owner | GEN-003 | All HARD dependencies satisfied; ready for immediate execution (Leaf node) |
| **RELEASE-001** | Versioning policy | `P1 HIGH` | `S` | Release Manager | CORE-006 | All HARD dependencies satisfied; ready for immediate execution (Leaf node) |
| **RELEASE-002** | Changelog | `P1 HIGH` | `S` | Release Manager | CORE-006 | All HARD dependencies satisfied; ready for immediate execution (Leaf node) |
| **WORLD-002** | Correct negative chunk coordinates | `P1 HIGH` | `S` | World Systems Owner | TEST-002 | All HARD dependencies satisfied; ready for immediate execution (Leaf node) |
| **COMBAT-004** | Invulnerability frames | `P1 HIGH` | `M` | Combat Systems Owner | COMBAT-001 | All HARD dependencies satisfied; ready for immediate execution (Leaf node) |
| **COMBAT-005** | Critical hits | `P1 HIGH` | `M` | Combat Systems Owner | COMBAT-001 | All HARD dependencies satisfied; ready for immediate execution (Leaf node) |
| **TEST-008** | Visual test mode | `P1 HIGH` | `M` | QA and Tooling Owner | TEST-001 | All HARD dependencies satisfied; ready for immediate execution (Leaf node) |
| **LEGAL-006** | Original public branding | `P2 MEDIUM` | `L` | Asset and Licensing Owner | None | All HARD dependencies satisfied; ready for immediate execution (Leaf node) |

## READY AFTER CURRENT WORK (23 items)
| ID | Name | Priority | Effort | Owner | Hard Dependencies | Reason / Unblocks |
| :--- | :--- | :---: | :---: | :--- | :--- | :--- |
| **CORE-001** | Clean project installation | `P0 CRITICAL` | `S` | Core Systems Owner | CORE-002, PLATFORM-006 | Unblocked immediately after current batch: PLATFORM-006 (Unblocks 6 features) |
| **RELEASE-006** | Production readiness evaluation | `P0 CRITICAL` | `L` | Release Manager | TEST-009, DOC-014 | Unblocked immediately after current batch: DOC-014 (Leaf node) |
| **GEN-001** | Stable world seed | `P1 HIGH` | `M` | World Generation Owner | WORLD-011 | Unblocked immediately after current batch: WORLD-011 (Unblocks 10 features) |
| **PHYS-001** | First-person movement | `P1 HIGH` | `M` | Physics Systems Owner | TEST-005 | Unblocked immediately after current batch: TEST-005 (Unblocks 7 features) |
| **MESH-006** | Texture atlas mapping | `P1 HIGH` | `M` | Rendering Systems Owner | LEGAL-005 | Unblocked immediately after current batch: LEGAL-005 (Unblocks 5 features) |
| **UI-001** | HUD | `P1 HIGH` | `M` | UI and UX Owner | TEST-006 | Unblocked immediately after current batch: TEST-006 (Unblocks 3 features) |
| **EVENT-001** | Day-night cycle | `P1 HIGH` | `M` | Progression Systems Owner | TEST-003 | Unblocked immediately after current batch: TEST-003 (Unblocks 2 features) |
| **DOC-012** | Benchmark methodology | `P1 HIGH` | `M` | Documentation Owner | PERF-001 | Unblocked immediately after current batch: PERF-001 (Unblocks 1 features) |
| **MESH-003** | Correct triangle winding | `P1 HIGH` | `S` | Rendering Systems Owner | TEST-006 | Unblocked immediately after current batch: TEST-006 (Leaf node) |
| **PERF-002** | Percentile frame times | `P1 HIGH` | `S` | Performance Owner | PERF-001 | Unblocked immediately after current batch: PERF-001 (Leaf node) |
| **DOC-008** | DDA explanation | `P1 HIGH` | `M` | Documentation Owner | RAY-001 | Unblocked immediately after current batch: RAY-001 (Leaf node) |
| **MESH-009** | Opaque render pass | `P1 HIGH` | `M` | Rendering Systems Owner | MESH-001 | Unblocked immediately after current batch: MESH-001 (Leaf node) |
| **PERF-003** | Chunk generation timing | `P1 HIGH` | `M` | Performance Owner | PERF-001 | Unblocked immediately after current batch: PERF-001 (Leaf node) |
| **PERF-004** | Chunk meshing timing | `P1 HIGH` | `M` | Performance Owner | PERF-001 | Unblocked immediately after current batch: PERF-001 (Leaf node) |
| **PERF-005** | Mesh upload timing | `P1 HIGH` | `M` | Performance Owner | PERF-001 | Unblocked immediately after current batch: PERF-001 (Leaf node) |
| **PERF-006** | DDA benchmark | `P1 HIGH` | `M` | Performance Owner | PERF-001, RAY-001 | Unblocked immediately after current batch: PERF-001, RAY-001 (Leaf node) |
| **PERF-007** | Exploration memory benchmark | `P1 HIGH` | `L` | Performance Owner | PERF-001 | Unblocked immediately after current batch: PERF-001 (Leaf node) |
| **TEST-011** | Regression suite | `P1 HIGH` | `L` | QA and Tooling Owner | TEST-002, TEST-003, TEST-004, TEST-005, TEST-006 | Unblocked immediately after current batch: TEST-003, TEST-004, TEST-005, TEST-006 (Leaf node) |
| **PERF-008** | Entity update benchmark | `P2 MEDIUM` | `M` | Performance Owner | PERF-001 | Unblocked immediately after current batch: PERF-001 (Leaf node) |
| **PERF-012** | Hardware profiles | `P2 MEDIUM` | `M` | Performance Owner | PERF-001 | Unblocked immediately after current batch: PERF-001 (Leaf node) |
| **RELEASE-004** | Crash report collection | `P2 MEDIUM` | `M` | Release Manager | CORE-005, CORE-008 | Unblocked immediately after current batch: CORE-008 (Leaf node) |
| **RELEASE-008** | Portfolio page material | `P2 MEDIUM` | `M` | Release Manager | RELEASE-007 | Unblocked immediately after current batch: RELEASE-007 (Leaf node) |
| **RELEASE-009** | Trailer capture plan | `P2 MEDIUM` | `M` | Release Manager | RELEASE-007 | Unblocked immediately after current batch: RELEASE-007 (Leaf node) |

## BLOCKED (224 items)
| ID | Name | Priority | Effort | Owner | Hard Dependencies | Reason / Unblocks |
| :--- | :--- | :---: | :---: | :--- | :--- | :--- |
| **SAVE-006** | Atomic writes | `P0 CRITICAL` | `M` | Persistence Owner | SAVE-001, SAVE-002 | Hard dependencies unresolved: SAVE-001, SAVE-002 (Unblocks 2 features) |
| **SAVE-008** | Corruption detection | `P0 CRITICAL` | `M` | Persistence Owner | SAVE-006 | Hard dependencies unresolved: SAVE-006 (Unblocks 1 features) |
| **SAVE-007** | Save backups | `P0 CRITICAL` | `S` | Persistence Owner | SAVE-006 | Hard dependencies unresolved: SAVE-006 (Leaf node) |
| **WORLD-003** | Explicit chunk lifecycle | `P1 HIGH` | `L` | World Systems Owner | CORE-003, WORLD-001 | Hard dependencies unresolved: CORE-003 (Unblocks 17 features) |
| **REG-002** | Block registry | `P1 HIGH` | `L` | Content Systems Owner | REG-001 | Hard dependencies unresolved: REG-001 (Unblocks 16 features) |
| **SAVE-001** | World saves | `P1 HIGH` | `L` | Persistence Owner | WORLD-003, WORLD-011 | Hard dependencies unresolved: WORLD-003, WORLD-011 (Unblocks 12 features) |
| **CORE-003** | Modular project architecture | `P1 HIGH` | `XL` | Core Systems Owner | CORE-001 | Hard dependencies unresolved: CORE-001 (Unblocks 11 features) |
| **INV-001** | Player inventory | `P1 HIGH` | `L` | Gameplay Systems Owner | ITEM-001, ITEM-002 | Hard dependencies unresolved: ITEM-001, ITEM-002 (Unblocks 10 features) |
| **ITEM-001** | Item definitions | `P1 HIGH` | `L` | Gameplay Systems Owner | REG-001 | Hard dependencies unresolved: REG-001 (Unblocks 10 features) |
| **REG-001** | Namespaced identifiers | `P1 HIGH` | `M` | Content Systems Owner | CORE-003 | Hard dependencies unresolved: CORE-003 (Unblocks 9 features) |
| **BLOCK-003** | Block state properties | `P1 HIGH` | `L` | Content Systems Owner | REG-002 | Hard dependencies unresolved: REG-002 (Unblocks 9 features) |
| **AI-001** | Base entity architecture | `P1 HIGH` | `L` | Gameplay Systems Owner | REG-004 | Hard dependencies unresolved: REG-004 (Unblocks 6 features) |
| **SAVE-002** | Player saves | `P1 HIGH` | `L` | Persistence Owner | CORE-003 | Hard dependencies unresolved: CORE-003 (Unblocks 6 features) |
| **CRAFT-002** | Transactional ingredient use | `P1 HIGH` | `M` | Progression Systems Owner | CRAFT-001, INV-001, ITEM-002 | Hard dependencies unresolved: CRAFT-001, INV-001, ITEM-002 (Unblocks 5 features) |
| **ITEM-002** | Item stacks | `P1 HIGH` | `M` | Gameplay Systems Owner | ITEM-001 | Hard dependencies unresolved: ITEM-001 (Unblocks 4 features) |
| **TOOL-001** | Mining categories | `P1 HIGH` | `M` | Gameplay Systems Owner | REG-002, ITEM-001 | Hard dependencies unresolved: REG-002, ITEM-001 (Unblocks 3 features) |
| **WORLD-005** | Dirty tracking | `P1 HIGH` | `M` | World Systems Owner | WORLD-003 | Hard dependencies unresolved: WORLD-003 (Unblocks 3 features) |
| **MESH-015** | Mesh scheduling | `P1 HIGH` | `L` | Rendering Systems Owner | WORLD-003 | Hard dependencies unresolved: WORLD-003 (Unblocks 3 features) |
| **GEN-002** | Generation version metadata | `P1 HIGH` | `S` | World Generation Owner | CORE-006, GEN-001 | Hard dependencies unresolved: GEN-001 (Unblocks 2 features) |
| **COMBAT-007** | Weapon attack timing | `P1 HIGH` | `M` | Combat Systems Owner | ITEM-001 | Hard dependencies unresolved: ITEM-001 (Unblocks 2 features) |
| **COMBAT-008** | Sword tiers | `P1 HIGH` | `M` | Combat Systems Owner | COMBAT-007 | Hard dependencies unresolved: COMBAT-007 (Unblocks 2 features) |
| **COMBAT-014** | Death and respawn flow | `P1 HIGH` | `M` | Combat Systems Owner | SAVE-002 | Hard dependencies unresolved: SAVE-002 (Unblocks 2 features) |
| **GEN-004** | Heightmaps | `P1 HIGH` | `M` | World Generation Owner | GEN-001, WORLD-003 | Hard dependencies unresolved: GEN-001, WORLD-003 (Unblocks 2 features) |
| **PHYS-002** | Gravity and jumping | `P1 HIGH` | `M` | Physics Systems Owner | PHYS-001 | Hard dependencies unresolved: PHYS-001 (Unblocks 2 features) |
| **CRAFT-008** | Progression graph | `P1 HIGH` | `L` | Progression Systems Owner | CRAFT-003, CRAFT-004, TOOL-004, COMBAT-008 | Hard dependencies unresolved: CRAFT-003, CRAFT-004, TOOL-004, COMBAT-008 (Unblocks 2 features) |
| **GEN-020** | Order-independent generation | `P1 HIGH` | `L` | World Generation Owner | GEN-004, GEN-007, GEN-013, GEN-015, GEN-019 | Hard dependencies unresolved: GEN-004, GEN-007, GEN-013, GEN-015, GEN-019 (Unblocks 2 features) |
| **TOOL-004** | Pickaxe tiers | `P1 HIGH` | `L` | Gameplay Systems Owner | TOOL-002, TOOL-003 | Hard dependencies unresolved: TOOL-002, TOOL-003 (Unblocks 2 features) |
| **UI-004** | Inventory UI | `P1 HIGH` | `L` | UI and UX Owner | INV-001 | Hard dependencies unresolved: INV-001 (Unblocks 2 features) |
| **SAVE-003** | Procedural chunk deltas | `P1 HIGH` | `XL` | Persistence Owner | SAVE-001, WORLD-005, GEN-001, GEN-002 | Hard dependencies unresolved: SAVE-001, WORLD-005, GEN-001, GEN-002 (Unblocks 2 features) |
| **CULL-001** | Render-distance culling | `P1 HIGH` | `S` | Rendering Systems Owner | WORLD-003 | Hard dependencies unresolved: WORLD-003 (Unblocks 1 features) |
| **PLATFORM-001** | Linux installation | `P1 HIGH` | `S` | Release Manager | CORE-001 | Hard dependencies unresolved: CORE-001 (Unblocks 1 features) |
| **AI-008** | Spawn tables | `P1 HIGH` | `M` | Gameplay Systems Owner | REG-004 | Hard dependencies unresolved: REG-004 (Unblocks 1 features) |
| **AUDIO-002** | Disabled audio fallback | `P1 HIGH` | `M` | Audio Systems Owner | AUDIO-001 | Hard dependencies unresolved: AUDIO-001 (Unblocks 1 features) |
| **BLOCK-001** | Full cube blocks | `P1 HIGH` | `M` | Content Systems Owner | REG-002 | Hard dependencies unresolved: REG-002 (Unblocks 1 features) |
| **CORE-004** | Configuration management | `P1 HIGH` | `M` | Core Systems Owner | CORE-003 | Hard dependencies unresolved: CORE-003 (Unblocks 1 features) |
| **CRAFT-001** | Recipe definitions | `P1 HIGH` | `M` | Progression Systems Owner | REG-005 | Hard dependencies unresolved: REG-005 (Unblocks 1 features) |
| **CRAFT-003** | Hand crafting | `P1 HIGH` | `M` | Progression Systems Owner | CRAFT-002 | Hard dependencies unresolved: CRAFT-002 (Unblocks 1 features) |
| **CRAFT-004** | Crafting table | `P1 HIGH` | `M` | Progression Systems Owner | CRAFT-002 | Hard dependencies unresolved: CRAFT-002 (Unblocks 1 features) |
| **GEN-016** | Trees | `P1 HIGH` | `M` | World Generation Owner | GEN-001, REG-002 | Hard dependencies unresolved: GEN-001, REG-002 (Unblocks 1 features) |
| **GEN-021** | Spawn preparation | `P1 HIGH` | `M` | World Generation Owner | GEN-020 | Hard dependencies unresolved: GEN-020 (Unblocks 1 features) |
| **INV-002** | Nine-slot hotbar | `P1 HIGH` | `M` | Gameplay Systems Owner | INV-001 | Hard dependencies unresolved: INV-001 (Unblocks 1 features) |
| **INV-003** | Stack split and merge | `P1 HIGH` | `M` | Gameplay Systems Owner | INV-001 | Hard dependencies unresolved: INV-001 (Unblocks 1 features) |
| **ITEM-003** | World item drops | `P1 HIGH` | `M` | Gameplay Systems Owner | ITEM-002 | Hard dependencies unresolved: ITEM-002 (Unblocks 1 features) |
| **ITEM-004** | Pickup insertion | `P1 HIGH` | `M` | Gameplay Systems Owner | ITEM-003, INV-001 | Hard dependencies unresolved: ITEM-003, INV-001 (Unblocks 1 features) |
| **PLATFORM-004** | Windows installation | `P1 HIGH` | `M` | Release Manager | CORE-001, PLATFORM-006 | Hard dependencies unresolved: CORE-001, PLATFORM-006 (Unblocks 1 features) |
| **REG-003** | Item registry | `P1 HIGH` | `M` | Content Systems Owner | REG-001, ITEM-001 | Hard dependencies unresolved: REG-001, ITEM-001 (Unblocks 1 features) |
| **REG-005** | Recipe registry | `P1 HIGH` | `M` | Content Systems Owner | REG-001, ITEM-001 | Hard dependencies unresolved: REG-001, ITEM-001 (Unblocks 1 features) |
| **TOOL-002** | Mining speed | `P1 HIGH` | `M` | Gameplay Systems Owner | TOOL-001 | Hard dependencies unresolved: TOOL-001 (Unblocks 1 features) |
| **TOOL-003** | Block hardness | `P1 HIGH` | `M` | Gameplay Systems Owner | REG-002 | Hard dependencies unresolved: REG-002 (Unblocks 1 features) |
| **CRAFT-007** | Crafting UI | `P1 HIGH` | `L` | Progression Systems Owner | CRAFT-002, UI-004 | Hard dependencies unresolved: CRAFT-002, UI-004 (Unblocks 1 features) |
| **DOC-004** | Architecture overview | `P1 HIGH` | `L` | Documentation Owner | CORE-003 | Hard dependencies unresolved: CORE-003 (Unblocks 1 features) |
| **GEN-019** | Cross-chunk features | `P1 HIGH` | `L` | World Generation Owner | GEN-016, GEN-017, GEN-018 | Hard dependencies unresolved: GEN-016, GEN-017, GEN-018 (Unblocks 1 features) |
| **PLATFORM-007** | Clean packaging | `P1 HIGH` | `L` | Release Manager | PLATFORM-002, PLATFORM-005, LEGAL-003 | Hard dependencies unresolved: PLATFORM-002, PLATFORM-005, LEGAL-003 (Unblocks 1 features) |
| **AI-009** | Despawning | `P1 HIGH` | `S` | Gameplay Systems Owner | AI-001 | Hard dependencies unresolved: AI-001 (Leaf node) |
| **AUDIO-011** | Missing asset fallback | `P1 HIGH` | `S` | Audio Systems Owner | AUDIO-001 | Hard dependencies unresolved: AUDIO-001 (Leaf node) |
| **BLOCK-002** | Separate top side and bottom textures | `P1 HIGH` | `S` | Content Systems Owner | MESH-006 | Hard dependencies unresolved: MESH-006 (Leaf node) |
| **DOC-002** | Installation guide | `P1 HIGH` | `S` | Documentation Owner | CORE-001 | Hard dependencies unresolved: CORE-001 (Leaf node) |
| **DOC-003** | Controls | `P1 HIGH` | `S` | Documentation Owner | UI-001 | Hard dependencies unresolved: UI-001 (Leaf node) |
| **INV-007** | Overflow behavior | `P1 HIGH` | `S` | Gameplay Systems Owner | INV-001 | Hard dependencies unresolved: INV-001 (Leaf node) |
| **LOOT-003** | Quantity ranges | `P1 HIGH` | `S` | Progression Systems Owner | LOOT-001 | Hard dependencies unresolved: LOOT-001 (Leaf node) |
| **MESH-008** | Missing texture handling | `P1 HIGH` | `S` | Rendering Systems Owner | MESH-006 | Hard dependencies unresolved: MESH-006 (Leaf node) |
| **PHYS-006** | Head collision | `P1 HIGH` | `S` | Physics Systems Owner | PHYS-002 | Hard dependencies unresolved: PHYS-002 (Leaf node) |
| **UI-002** | Health display | `P1 HIGH` | `S` | UI and UX Owner | UI-001 | Hard dependencies unresolved: UI-001 (Leaf node) |
| **AI-003** | Slime behavior | `P1 HIGH` | `M` | Gameplay Systems Owner | AI-001 | Hard dependencies unresolved: AI-001 (Leaf node) |
| **AI-004** | Demon Eye behavior | `P1 HIGH` | `M` | Gameplay Systems Owner | AI-001 | Hard dependencies unresolved: AI-001 (Leaf node) |
| **AI-005** | Zombie behavior | `P1 HIGH` | `M` | Gameplay Systems Owner | AI-001 | Hard dependencies unresolved: AI-001 (Leaf node) |
| **CORE-010** | Content validation | `P1 HIGH` | `M` | Core Systems Owner | CORE-003, REG-001 | Hard dependencies unresolved: CORE-003, REG-001 (Leaf node) |
| **CULL-002** | Horizontal FOV culling | `P1 HIGH` | `M` | Rendering Systems Owner | CULL-001 | Hard dependencies unresolved: CULL-001 (Leaf node) |
| **CULL-004** | Popping prevention | `P1 HIGH` | `M` | Rendering Systems Owner | CULL-003 | Hard dependencies unresolved: CULL-003 (Leaf node) |
| **DOC-001** | README | `P1 HIGH` | `M` | Documentation Owner | CORE-001 | Hard dependencies unresolved: CORE-001 (Leaf node) |
| **DOC-006** | World generation pipeline | `P1 HIGH` | `M` | Documentation Owner | GEN-020 | Hard dependencies unresolved: GEN-020 (Leaf node) |
| **DOC-009** | Collision explanation | `P1 HIGH` | `M` | Documentation Owner | PHYS-001 | Hard dependencies unresolved: PHYS-001 (Leaf node) |
| **DOC-010** | Persistence specification | `P1 HIGH` | `M` | Documentation Owner | SAVE-003 | Hard dependencies unresolved: SAVE-003 (Leaf node) |
| **DOC-013** | Academic demo guide | `P1 HIGH` | `M` | Documentation Owner | DOC-004, DOC-011, DOC-012 | Hard dependencies unresolved: DOC-004, DOC-011, DOC-012 (Leaf node) |
| **EVENT-002** | Day-night spawn rules | `P1 HIGH` | `M` | Progression Systems Owner | EVENT-001, AI-008 | Hard dependencies unresolved: EVENT-001, AI-008 (Leaf node) |
| **LIGHT-002** | Day-night light synchronization | `P1 HIGH` | `M` | Rendering Systems Owner | LIGHT-001, EVENT-001 | Hard dependencies unresolved: LIGHT-001, EVENT-001 (Leaf node) |
| **LOOT-004** | Chance drops | `P1 HIGH` | `M` | Progression Systems Owner | LOOT-001 | Hard dependencies unresolved: LOOT-001 (Leaf node) |
| **LOOT-007** | Persistent pickup | `P1 HIGH` | `M` | Progression Systems Owner | ITEM-004, SAVE-002 | Hard dependencies unresolved: ITEM-004, SAVE-002 (Leaf node) |
| **MESH-014** | Chunk-border remeshing | `P1 HIGH` | `M` | Rendering Systems Owner | WORLD-005 | Hard dependencies unresolved: WORLD-005 (Leaf node) |
| **MESH-016** | Graphics upload measurement | `P1 HIGH` | `M` | Rendering Systems Owner | PERF-001, MESH-015 | Hard dependencies unresolved: PERF-001, MESH-015 (Leaf node) |
| **MESH-017** | Pure CPU chunk mesh-data builder | `P1 HIGH` | `M` | Rendering Systems Owner | CORE-003, MESH-001 | Hard dependencies unresolved: CORE-003, MESH-001 (Leaf node) |
| **PERF-011** | Save load benchmark | `P1 HIGH` | `M` | Performance Owner | SAVE-001, SAVE-002 | Hard dependencies unresolved: SAVE-001, SAVE-002 (Leaf node) |
| **PHYS-003** | Wall sliding | `P1 HIGH` | `M` | Physics Systems Owner | PHYS-001 | Hard dependencies unresolved: PHYS-001 (Leaf node) |
| **PHYS-004** | One-block step-up | `P1 HIGH` | `M` | Physics Systems Owner | PHYS-001 | Hard dependencies unresolved: PHYS-001 (Leaf node) |
| **PHYS-005** | Ground clamping | `P1 HIGH` | `M` | Physics Systems Owner | PHYS-002 | Hard dependencies unresolved: PHYS-002 (Leaf node) |
| **PHYS-007** | Frame-spike resilience | `P1 HIGH` | `M` | Physics Systems Owner | PHYS-001 | Hard dependencies unresolved: PHYS-001 (Leaf node) |
| **SAVE-010** | Generation version handling | `P1 HIGH` | `M` | Persistence Owner | GEN-002, SAVE-001 | Hard dependencies unresolved: GEN-002, SAVE-001 (Leaf node) |
| **TEST-007** | Save corruption tests | `P1 HIGH` | `M` | QA and Tooling Owner | SAVE-008 | Hard dependencies unresolved: SAVE-008 (Leaf node) |
| **UI-003** | Hotbar UI | `P1 HIGH` | `M` | UI and UX Owner | INV-002 | Hard dependencies unresolved: INV-002 (Leaf node) |
| **UI-008** | Pause menu | `P1 HIGH` | `M` | UI and UX Owner | UI-007 | Hard dependencies unresolved: UI-007 (Leaf node) |
| **WORLD-004** | Chunk caching | `P1 HIGH` | `M` | World Systems Owner | WORLD-003 | Hard dependencies unresolved: WORLD-003 (Leaf node) |
| **WORLD-012** | Safe player spawn | `P1 HIGH` | `M` | World Systems Owner | GEN-021 | Hard dependencies unresolved: GEN-021 (Leaf node) |
| **PROG-003** | Resource tier progression | `P1 HIGH` | `L` | Progression Systems Owner | CRAFT-008, TOOL-004 | Hard dependencies unresolved: CRAFT-008, TOOL-004 (Leaf node) |
| **PROG-005** | Crafting progression | `P1 HIGH` | `L` | Progression Systems Owner | CRAFT-008 | Hard dependencies unresolved: CRAFT-008 (Leaf node) |
| **RELEASE-003** | Release archive | `P1 HIGH` | `L` | Release Manager | PLATFORM-007, LEGAL-001, LEGAL-002, LEGAL-004 | Hard dependencies unresolved: PLATFORM-007, LEGAL-001, LEGAL-002, LEGAL-004 (Leaf node) |
| **UI-005** | Crafting UI | `P1 HIGH` | `L` | UI and UX Owner | CRAFT-007 | Hard dependencies unresolved: CRAFT-007 (Leaf node) |
| **WORLD-009** | Procedurally extensible world | `P1 HIGH` | `L` | World Systems Owner | WORLD-003 | Hard dependencies unresolved: WORLD-003 (Leaf node) |
| **AUDIO-001** | Audio abstraction | `P2 MEDIUM` | `L` | Audio Systems Owner | CORE-003 | Hard dependencies unresolved: CORE-003 (Unblocks 11 features) |
| **REG-004** | Entity registry | `P2 MEDIUM` | `M` | Content Systems Owner | REG-001 | Hard dependencies unresolved: REG-001 (Unblocks 6 features) |
| **GEN-006** | Biome selection | `P2 MEDIUM` | `L` | World Generation Owner | REG-006, GEN-005 | Hard dependencies unresolved: REG-006, GEN-005 (Unblocks 6 features) |
| **PHYS-008** | Non-cubic collision | `P2 MEDIUM` | `L` | Physics Systems Owner | PHYS-001, BLOCK-001 | Hard dependencies unresolved: PHYS-001, BLOCK-001 (Unblocks 6 features) |
| **REG-008** | Audio event registry | `P2 MEDIUM` | `S` | Content Systems Owner | REG-001, AUDIO-001 | Hard dependencies unresolved: REG-001, AUDIO-001 (Unblocks 5 features) |
| **LOOT-001** | Loot tables | `P2 MEDIUM` | `M` | Progression Systems Owner | REG-007 | Hard dependencies unresolved: REG-007 (Unblocks 5 features) |
| **PROG-002** | World progression flags | `P2 MEDIUM` | `M` | Progression Systems Owner | SAVE-001 | Hard dependencies unresolved: SAVE-001 (Unblocks 5 features) |
| **AI-002** | Formal AI states | `P2 MEDIUM` | `L` | Gameplay Systems Owner | AI-001 | Hard dependencies unresolved: AI-001 (Unblocks 5 features) |
| **MESH-013** | Non-cubic models | `P2 MEDIUM` | `L` | Rendering Systems Owner | BLOCK-003 | Hard dependencies unresolved: BLOCK-003 (Unblocks 5 features) |
| **CORE-009** | Event system | `P2 MEDIUM` | `M` | Core Systems Owner | CORE-003 | Hard dependencies unresolved: CORE-003 (Unblocks 4 features) |
| **LIGHT-004** | Block emitted light | `P2 MEDIUM` | `XL` | Rendering Systems Owner | WORLD-003, REG-002 | Hard dependencies unresolved: WORLD-003, REG-002 (Unblocks 4 features) |
| **PROG-001** | Player progression flags | `P2 MEDIUM` | `M` | Progression Systems Owner | SAVE-002 | Hard dependencies unresolved: SAVE-002 (Unblocks 3 features) |
| **GEN-007** | Biome surface rules | `P2 MEDIUM` | `L` | World Generation Owner | GEN-006, REG-002 | Hard dependencies unresolved: GEN-006, REG-002 (Unblocks 3 features) |
| **INV-005** | Container storage | `P2 MEDIUM` | `L` | Gameplay Systems Owner | INV-001 | Hard dependencies unresolved: INV-001 (Unblocks 3 features) |
| **UI-007** | Main menu | `P2 MEDIUM` | `L` | UI and UX Owner | CORE-003 | Hard dependencies unresolved: CORE-003 (Unblocks 3 features) |
| **UI-009** | Settings menu | `P2 MEDIUM` | `L` | UI and UX Owner | CORE-004, UI-007 | Hard dependencies unresolved: CORE-004, UI-007 (Unblocks 3 features) |
| **FLUID-003** | Fluid levels | `P2 MEDIUM` | `M` | World Systems Owner | FLUID-001 | Hard dependencies unresolved: FLUID-001 (Unblocks 2 features) |
| **INV-004** | Equipment slots | `P2 MEDIUM` | `M` | Gameplay Systems Owner | INV-001 | Hard dependencies unresolved: INV-001 (Unblocks 2 features) |
| **LOOT-002** | Conditional drops | `P2 MEDIUM` | `M` | Progression Systems Owner | LOOT-001 | Hard dependencies unresolved: LOOT-001 (Unblocks 2 features) |
| **FLUID-001** | Water blocks | `P2 MEDIUM` | `L` | World Systems Owner | REG-002, WORLD-003 | Hard dependencies unresolved: REG-002, WORLD-003 (Unblocks 2 features) |
| **MESH-011** | Transparent render pass | `P2 MEDIUM` | `L` | Rendering Systems Owner | MESH-006 | Hard dependencies unresolved: MESH-006 (Unblocks 2 features) |
| **WORLD-006** | Chunk eviction | `P2 MEDIUM` | `L` | World Systems Owner | WORLD-003, WORLD-005 | Hard dependencies unresolved: WORLD-003, WORLD-005 (Unblocks 2 features) |
| **GEN-013** | Cave carving | `P2 MEDIUM` | `XL` | World Generation Owner | GEN-001, WORLD-003 | Hard dependencies unresolved: GEN-001, WORLD-003 (Unblocks 2 features) |
| **COMBAT-006** | Damage types | `P2 MEDIUM` | `M` | Combat Systems Owner | ITEM-001 | Hard dependencies unresolved: ITEM-001 (Unblocks 1 features) |
| **CULL-003** | Full frustum plane culling | `P2 MEDIUM` | `M` | Rendering Systems Owner | CORE-003 | Hard dependencies unresolved: CORE-003 (Unblocks 1 features) |
| **GEN-017** | Vegetation | `P2 MEDIUM` | `M` | World Generation Owner | GEN-006 | Hard dependencies unresolved: GEN-006 (Unblocks 1 features) |
| **ITEM-005** | Durability | `P2 MEDIUM` | `M` | Gameplay Systems Owner | ITEM-001 | Hard dependencies unresolved: ITEM-001 (Unblocks 1 features) |
| **LIGHT-005** | Light decay | `P2 MEDIUM` | `M` | Rendering Systems Owner | LIGHT-003, LIGHT-004 | Hard dependencies unresolved: LIGHT-003, LIGHT-004 (Unblocks 1 features) |
| **MESH-010** | Cutout render pass | `P2 MEDIUM` | `M` | Rendering Systems Owner | MESH-006 | Hard dependencies unresolved: MESH-006 (Unblocks 1 features) |
| **REG-006** | Biome registry | `P2 MEDIUM` | `M` | Content Systems Owner | REG-001 | Hard dependencies unresolved: REG-001 (Unblocks 1 features) |
| **REG-007** | Loot table registry | `P2 MEDIUM` | `M` | Content Systems Owner | REG-001, ITEM-001 | Hard dependencies unresolved: REG-001, ITEM-001 (Unblocks 1 features) |
| **SAVE-004** | Container persistence | `P2 MEDIUM` | `M` | Persistence Owner | SAVE-001, INV-005 | Hard dependencies unresolved: SAVE-001, INV-005 (Unblocks 1 features) |
| **TOOL-007** | Tool durability | `P2 MEDIUM` | `M` | Gameplay Systems Owner | ITEM-005 | Hard dependencies unresolved: ITEM-005 (Unblocks 1 features) |
| **BLOCK-005** | State dependent collision | `P2 MEDIUM` | `L` | Content Systems Owner | BLOCK-003, PHYS-008 | Hard dependencies unresolved: BLOCK-003, PHYS-008 (Unblocks 1 features) |
| **BLOCK-014** | Storage block entities | `P2 MEDIUM` | `L` | Content Systems Owner | INV-005, SAVE-004 | Hard dependencies unresolved: INV-005, SAVE-004 (Unblocks 1 features) |
| **COMBAT-009** | Ranged weapons | `P2 MEDIUM` | `L` | Combat Systems Owner | COMBAT-007 | Hard dependencies unresolved: COMBAT-007 (Unblocks 1 features) |
| **COMBAT-011** | Armor | `P2 MEDIUM` | `L` | Combat Systems Owner | INV-004 | Hard dependencies unresolved: INV-004 (Unblocks 1 features) |
| **GEN-005** | Climate fields | `P2 MEDIUM` | `L` | World Generation Owner | GEN-001 | Hard dependencies unresolved: GEN-001 (Unblocks 1 features) |
| **GEN-015** | Deterministic ore veins | `P2 MEDIUM` | `L` | World Generation Owner | GEN-001, REG-002 | Hard dependencies unresolved: GEN-001, REG-002 (Unblocks 1 features) |
| **LIGHT-006** | Cross-chunk light propagation | `P2 MEDIUM` | `L` | Rendering Systems Owner | LIGHT-005, WORLD-003 | Hard dependencies unresolved: LIGHT-005, WORLD-003 (Unblocks 1 features) |
| **LIGHT-007** | Time-sliced lighting updates | `P2 MEDIUM` | `L` | Rendering Systems Owner | LIGHT-006, MESH-015 | Hard dependencies unresolved: LIGHT-006, MESH-015 (Unblocks 1 features) |
| **PROG-004** | Combat progression | `P2 MEDIUM` | `L` | Progression Systems Owner | COMBAT-008, COMBAT-011 | Hard dependencies unresolved: COMBAT-008, COMBAT-011 (Unblocks 1 features) |
| **SAVE-005** | Entity persistence | `P2 MEDIUM` | `L` | Persistence Owner | SAVE-001, REG-004 | Hard dependencies unresolved: SAVE-001, REG-004 (Unblocks 1 features) |
| **UI-011** | World selection menu | `P2 MEDIUM` | `L` | UI and UX Owner | SAVE-001, UI-007 | Hard dependencies unresolved: SAVE-001, UI-007 (Unblocks 1 features) |
| **WORLD-010** | Multiple world saves | `P2 MEDIUM` | `L` | World Systems Owner | SAVE-001, UI-011 | Hard dependencies unresolved: SAVE-001, UI-011 (Unblocks 1 features) |
| **BLOCK-015** | Processing blocks | `P2 MEDIUM` | `XL` | Content Systems Owner | BLOCK-014, CRAFT-002 | Hard dependencies unresolved: BLOCK-014, CRAFT-002 (Unblocks 1 features) |
| **GEN-018** | Structures | `P2 MEDIUM` | `XL` | World Generation Owner | GEN-001, WORLD-003, REG-002 | Hard dependencies unresolved: GEN-001, WORLD-003, REG-002 (Unblocks 1 features) |
| **LIGHT-003** | Sky light | `P2 MEDIUM` | `XL` | Rendering Systems Owner | WORLD-003, GEN-004 | Hard dependencies unresolved: WORLD-003, GEN-004 (Unblocks 1 features) |
| **AUDIO-003** | Block sounds | `P2 MEDIUM` | `M` | Audio Systems Owner | AUDIO-001, REG-008 | Hard dependencies unresolved: AUDIO-001, REG-008 (Leaf node) |
| **AUDIO-004** | Footsteps | `P2 MEDIUM` | `M` | Audio Systems Owner | AUDIO-001, REG-008 | Hard dependencies unresolved: AUDIO-001, REG-008 (Leaf node) |
| **AUDIO-005** | Combat sounds | `P2 MEDIUM` | `M` | Audio Systems Owner | AUDIO-001, REG-008 | Hard dependencies unresolved: AUDIO-001, REG-008 (Leaf node) |
| **AUDIO-006** | Creature sounds | `P2 MEDIUM` | `M` | Audio Systems Owner | AUDIO-001, REG-008 | Hard dependencies unresolved: AUDIO-001, REG-008 (Leaf node) |
| **AUDIO-009** | Volume categories | `P2 MEDIUM` | `M` | Audio Systems Owner | AUDIO-001, UI-009 | Hard dependencies unresolved: AUDIO-001, UI-009 (Leaf node) |
| **AUDIO-010** | Positional attenuation | `P2 MEDIUM` | `M` | Audio Systems Owner | AUDIO-001 | Hard dependencies unresolved: AUDIO-001 (Leaf node) |
| **BLOCK-006** | Slabs | `P2 MEDIUM` | `M` | Content Systems Owner | BLOCK-003, MESH-013, PHYS-008 | Hard dependencies unresolved: BLOCK-003, MESH-013, PHYS-008 (Leaf node) |
| **BLOCK-010** | Plants and cutout blocks | `P2 MEDIUM` | `M` | Content Systems Owner | MESH-010, REG-002 | Hard dependencies unresolved: MESH-010, REG-002 (Leaf node) |
| **BLOCK-011** | Glass and transparent blocks | `P2 MEDIUM` | `M` | Content Systems Owner | MESH-011, REG-002 | Hard dependencies unresolved: MESH-011, REG-002 (Leaf node) |
| **GEN-009** | Mountains | `P2 MEDIUM` | `M` | World Generation Owner | GEN-006 | Hard dependencies unresolved: GEN-006 (Leaf node) |
| **GEN-010** | Deserts | `P2 MEDIUM` | `M` | World Generation Owner | GEN-006, GEN-007 | Hard dependencies unresolved: GEN-006, GEN-007 (Leaf node) |
| **GEN-011** | Snow biomes | `P2 MEDIUM` | `M` | World Generation Owner | GEN-006, GEN-007 | Hard dependencies unresolved: GEN-006, GEN-007 (Leaf node) |
| **ITEM-006** | Item metadata | `P2 MEDIUM` | `M` | Gameplay Systems Owner | ITEM-002 | Hard dependencies unresolved: ITEM-002 (Leaf node) |
| **ITEM-007** | Currency | `P2 MEDIUM` | `M` | Gameplay Systems Owner | ITEM-001, INV-001 | Hard dependencies unresolved: ITEM-001, INV-001 (Leaf node) |
| **LIGHT-008** | Torches | `P2 MEDIUM` | `M` | Rendering Systems Owner | LIGHT-004, REG-002 | Hard dependencies unresolved: LIGHT-004, REG-002 (Leaf node) |
| **LOOT-006** | Progression-dependent drops | `P2 MEDIUM` | `M` | Progression Systems Owner | LOOT-002, PROG-002 | Hard dependencies unresolved: LOOT-002, PROG-002 (Leaf node) |
| **PERF-009** | Lighting benchmark | `P2 MEDIUM` | `M` | Performance Owner | LIGHT-007 | Hard dependencies unresolved: LIGHT-007 (Leaf node) |
| **RELEASE-005** | Settings persistence | `P2 MEDIUM` | `M` | Release Manager | UI-009, SAVE-002 | Hard dependencies unresolved: UI-009, SAVE-002 (Leaf node) |
| **TOOL-005** | Axe tiers | `P2 MEDIUM` | `M` | Gameplay Systems Owner | TOOL-001 | Hard dependencies unresolved: TOOL-001 (Leaf node) |
| **TOOL-006** | Shovel tiers | `P2 MEDIUM` | `M` | Gameplay Systems Owner | TOOL-001 | Hard dependencies unresolved: TOOL-001 (Leaf node) |
| **UI-012** | Death screen | `P2 MEDIUM` | `M` | UI and UX Owner | COMBAT-014 | Hard dependencies unresolved: COMBAT-014 (Leaf node) |
| **WORLD-008** | Memory budget | `P2 MEDIUM` | `M` | World Systems Owner | WORLD-006 | Hard dependencies unresolved: WORLD-006 (Leaf node) |
| **AI-006** | Ground navigation | `P2 MEDIUM` | `L` | Gameplay Systems Owner | AI-002 | Hard dependencies unresolved: AI-002 (Leaf node) |
| **AI-007** | Flying navigation | `P2 MEDIUM` | `L` | Gameplay Systems Owner | AI-002 | Hard dependencies unresolved: AI-002 (Leaf node) |
| **AI-012** | Persistent entities | `P2 MEDIUM` | `L` | Gameplay Systems Owner | SAVE-005, AI-001 | Hard dependencies unresolved: SAVE-005, AI-001 (Leaf node) |
| **AUDIO-007** | Ambient audio | `P2 MEDIUM` | `L` | Audio Systems Owner | AUDIO-001, REG-008 | Hard dependencies unresolved: AUDIO-001, REG-008 (Leaf node) |
| **BLOCK-004** | State dependent models | `P2 MEDIUM` | `L` | Content Systems Owner | BLOCK-003, MESH-013 | Hard dependencies unresolved: BLOCK-003, MESH-013 (Leaf node) |
| **BLOCK-007** | Stairs | `P2 MEDIUM` | `L` | Content Systems Owner | BLOCK-003, MESH-013, PHYS-008 | Hard dependencies unresolved: BLOCK-003, MESH-013, PHYS-008 (Leaf node) |
| **BLOCK-008** | Doors and trapdoors | `P2 MEDIUM` | `L` | Content Systems Owner | BLOCK-003, PHYS-008 | Hard dependencies unresolved: BLOCK-003, PHYS-008 (Leaf node) |
| **BLOCK-009** | Fences and walls | `P2 MEDIUM` | `L` | Content Systems Owner | BLOCK-003, MESH-013 | Hard dependencies unresolved: BLOCK-003, MESH-013 (Leaf node) |
| **COMBAT-012** | Accessories | `P2 MEDIUM` | `L` | Combat Systems Owner | INV-004 | Hard dependencies unresolved: INV-004 (Leaf node) |
| **CRAFT-005** | Processing stations | `P2 MEDIUM` | `L` | Progression Systems Owner | BLOCK-015, CRAFT-002 | Hard dependencies unresolved: BLOCK-015, CRAFT-002 (Leaf node) |
| **INV-006** | Drag and drop UI | `P2 MEDIUM` | `L` | Gameplay Systems Owner | UI-004, INV-003 | Hard dependencies unresolved: UI-004, INV-003 (Leaf node) |
| **MESH-007** | Atlas scaling and packing | `P2 MEDIUM` | `L` | Rendering Systems Owner | MESH-006 | Hard dependencies unresolved: MESH-006 (Leaf node) |
| **MESH-012** | Fluid rendering | `P2 MEDIUM` | `L` | Rendering Systems Owner | FLUID-003, MESH-011 | Hard dependencies unresolved: FLUID-003, MESH-011 (Leaf node) |
| **PHYS-010** | Entity interaction collision | `P2 MEDIUM` | `L` | Physics Systems Owner | REG-004 | Hard dependencies unresolved: REG-004 (Leaf node) |
| **RAY-005** | Non-cubic ray interaction | `P2 MEDIUM` | `L` | Physics Systems Owner | BLOCK-005, PHYS-008 | Hard dependencies unresolved: BLOCK-005, PHYS-008 (Leaf node) |
| **SAVE-009** | Save migrations | `P2 MEDIUM` | `L` | Persistence Owner | CORE-006, SAVE-001 | Hard dependencies unresolved: SAVE-001 (Leaf node) |
| **SAVE-011** | Multiple worlds | `P2 MEDIUM` | `L` | Persistence Owner | WORLD-010 | Hard dependencies unresolved: WORLD-010 (Leaf node) |
| **UI-006** | Container UI | `P2 MEDIUM` | `L` | UI and UX Owner | INV-005 | Hard dependencies unresolved: INV-005 (Leaf node) |
| **UI-010** | World creation menu | `P2 MEDIUM` | `L` | UI and UX Owner | GEN-001, SAVE-001 | Hard dependencies unresolved: GEN-001, SAVE-001 (Leaf node) |
| **UI-015** | Scalable layouts | `P2 MEDIUM` | `L` | UI and UX Owner | UI-001 | Hard dependencies unresolved: UI-001 (Leaf node) |
| **WORLD-007** | Chunk reload | `P2 MEDIUM` | `L` | World Systems Owner | WORLD-006, SAVE-003 | Hard dependencies unresolved: WORLD-006, SAVE-003 (Leaf node) |
| **COMBAT-010** | Projectiles | `P2 MEDIUM` | `XL` | Combat Systems Owner | COMBAT-009, REG-004 | Hard dependencies unresolved: COMBAT-009, REG-004 (Leaf node) |
| **COMBAT-013** | Buffs and debuffs | `P2 MEDIUM` | `XL` | Combat Systems Owner | REG-004 | Hard dependencies unresolved: REG-004 (Leaf node) |
| **GEN-012** | Oceans and rivers | `P2 MEDIUM` | `XL` | World Generation Owner | GEN-006, FLUID-001 | Hard dependencies unresolved: GEN-006, FLUID-001 (Leaf node) |
| **FLUID-004** | Scheduled fluid propagation | `P3 NORMAL` | `XL` | World Systems Owner | FLUID-003, WORLD-003 | Hard dependencies unresolved: FLUID-003, WORLD-003 (Unblocks 5 features) |
| **BOSS-001** | Boss framework | `P3 NORMAL` | `XL` | Progression Systems Owner | AI-002, COMBAT-006 | Hard dependencies unresolved: AI-002, COMBAT-006 (Unblocks 3 features) |
| **EVENT-005** | World events | `P3 NORMAL` | `XL` | Progression Systems Owner | EVENT-004 | Hard dependencies unresolved: EVENT-004 (Unblocks 3 features) |
| **BOSS-003** | Boss health UI | `P3 NORMAL` | `M` | Progression Systems Owner | BOSS-001 | Hard dependencies unresolved: BOSS-001 (Unblocks 1 features) |
| **PROG-007** | Boss unlock conditions | `P3 NORMAL` | `M` | Progression Systems Owner | PROG-001, PROG-002, PROG-004 | Hard dependencies unresolved: PROG-001, PROG-002, PROG-004 (Unblocks 1 features) |
| **BOSS-005** | Boss loot and progression | `P3 NORMAL` | `L` | Progression Systems Owner | BOSS-002, LOOT-001, PROG-002 | Hard dependencies unresolved: BOSS-002, LOOT-001, PROG-002 (Unblocks 1 features) |
| **EVENT-004** | Special night events | `P3 NORMAL` | `L` | Progression Systems Owner | CORE-009, PROG-002 | Hard dependencies unresolved: CORE-009, PROG-002 (Unblocks 1 features) |
| **FLUID-006** | Fluid collision and movement | `P3 NORMAL` | `L` | World Systems Owner | FLUID-004, PHYS-008 | Hard dependencies unresolved: FLUID-004, PHYS-008 (Unblocks 1 features) |
| **BOSS-002** | Multi-phase AI | `P3 NORMAL` | `XL` | Progression Systems Owner | BOSS-001 | Hard dependencies unresolved: BOSS-001 (Unblocks 1 features) |
| **BOSS-004** | Boss event trigger | `P3 NORMAL` | `M` | Progression Systems Owner | BOSS-001, PROG-007 | Hard dependencies unresolved: BOSS-001, PROG-007 (Leaf node) |
| **CRAFT-006** | Recipe discovery | `P3 NORMAL` | `M` | Progression Systems Owner | PROG-001 | Hard dependencies unresolved: PROG-001 (Leaf node) |
| **EVENT-006** | Event persistence | `P3 NORMAL` | `M` | Progression Systems Owner | EVENT-005, SAVE-001 | Hard dependencies unresolved: EVENT-005, SAVE-001 (Leaf node) |
| **FLUID-005** | Fluid source behavior | `P3 NORMAL` | `M` | World Systems Owner | FLUID-004 | Hard dependencies unresolved: FLUID-004 (Leaf node) |
| **INV-008** | Death drop rules | `P3 NORMAL` | `M` | Gameplay Systems Owner | INV-001, COMBAT-014 | Hard dependencies unresolved: INV-001, COMBAT-014 (Leaf node) |
| **LIGHT-009** | Glowing blocks and ores | `P3 NORMAL` | `M` | Rendering Systems Owner | LIGHT-004, REG-002 | Hard dependencies unresolved: LIGHT-004, REG-002 (Leaf node) |
| **LOOT-005** | Event-dependent drops | `P3 NORMAL` | `M` | Progression Systems Owner | LOOT-002, EVENT-005 | Hard dependencies unresolved: LOOT-002, EVENT-005 (Leaf node) |
| **PERF-010** | Fluid benchmark | `P3 NORMAL` | `M` | Performance Owner | FLUID-004 | Hard dependencies unresolved: FLUID-004 (Leaf node) |
| **PHYS-009** | Fluid movement | `P3 NORMAL` | `M` | Physics Systems Owner | FLUID-006 | Hard dependencies unresolved: FLUID-006 (Leaf node) |
| **UI-013** | Boss UI | `P3 NORMAL` | `M` | UI and UX Owner | BOSS-003 | Hard dependencies unresolved: BOSS-003 (Leaf node) |
| **AI-011** | Passive creatures | `P3 NORMAL` | `L` | Gameplay Systems Owner | AI-002 | Hard dependencies unresolved: AI-002 (Leaf node) |
| **AUDIO-008** | Music | `P3 NORMAL` | `L` | Audio Systems Owner | AUDIO-001 | Hard dependencies unresolved: AUDIO-001 (Leaf node) |
| **BLOCK-012** | Falling blocks | `P3 NORMAL` | `L` | Content Systems Owner | CORE-009, REG-002 | Hard dependencies unresolved: CORE-009, REG-002 (Leaf node) |
| **BLOCK-013** | Crops and growth states | `P3 NORMAL` | `L` | Content Systems Owner | BLOCK-003, CORE-009 | Hard dependencies unresolved: BLOCK-003, CORE-009 (Leaf node) |
| **EVENT-003** | Weather | `P3 NORMAL` | `L` | Progression Systems Owner | CORE-009 | Hard dependencies unresolved: CORE-009 (Leaf node) |
| **FLUID-002** | Hazardous luminous fluid | `P3 NORMAL` | `L` | World Systems Owner | FLUID-004, LIGHT-004 | Hard dependencies unresolved: FLUID-004, LIGHT-004 (Leaf node) |
| **FLUID-007** | Cross-chunk fluid updates | `P3 NORMAL` | `L` | World Systems Owner | FLUID-004, WORLD-003 | Hard dependencies unresolved: FLUID-004, WORLD-003 (Leaf node) |
| **GEN-014** | Ravines | `P3 NORMAL` | `L` | World Generation Owner | GEN-013 | Hard dependencies unresolved: GEN-013 (Leaf node) |
| **MESH-005** | Voxel ambient occlusion | `P3 NORMAL` | `L` | Rendering Systems Owner | MESH-013 | Hard dependencies unresolved: MESH-013 (Leaf node) |
| **PROG-006** | Difficulty scaling | `P3 NORMAL` | `L` | Progression Systems Owner | PROG-001, PROG-002 | Hard dependencies unresolved: PROG-001, PROG-002 (Leaf node) |
| **UI-014** | Accessibility settings | `P3 NORMAL` | `L` | UI and UX Owner | UI-009 | Hard dependencies unresolved: UI-009 (Leaf node) |
| **AI-010** | Expanded enemy families | `P3 NORMAL` | `XXL` | Gameplay Systems Owner | AI-002, LOOT-001 | Hard dependencies unresolved: AI-002, LOOT-001 (Leaf node) |
| **BLOCK-016** | Broad original block catalog | `P3 NORMAL` | `XXL` | Content Systems Owner | REG-002, BLOCK-003 | Hard dependencies unresolved: REG-002, BLOCK-003 (Leaf node) |
| **ITEM-008** | Broad original item catalog | `P3 NORMAL` | `XXL` | Gameplay Systems Owner | REG-003 | Hard dependencies unresolved: REG-003 (Leaf node) |

## WAITING FOR ASSET (0 items)
*No items currently in this category.*

## WAITING FOR PLATFORM (3 items)
| ID | Name | Priority | Effort | Owner | Hard Dependencies | Reason / Unblocks |
| :--- | :--- | :---: | :---: | :--- | :--- | :--- |
| **PLATFORM-002** | Linux runtime and headless execution | `P1 HIGH` | `M` | Release Manager | PLATFORM-001 | Requires native Windows environment (Current: linux) (Unblocks 1 features) |
| **PLATFORM-005** | Windows runtime | `P1 HIGH` | `M` | Release Manager | PLATFORM-004 | Requires native Windows environment (Current: linux) (Unblocks 1 features) |
| **PLATFORM-003** | Linux audio fallback | `P1 HIGH` | `M` | Release Manager | AUDIO-002 | Requires native Windows environment (Current: linux) (Leaf node) |

## WAITING FOR HUMAN REVIEW (6 items)
| ID | Name | Priority | Effort | Owner | Hard Dependencies | Reason / Unblocks |
| :--- | :--- | :---: | :---: | :--- | :--- | :--- |
| **LEGAL-003** | Asset provenance records | `P0 CRITICAL` | `S` | Asset and Licensing Owner | None | Requires project owner / instructor explicit signoff (Unblocks 3 features) |
| **LEGAL-004** | Reference source excluded | `P0 CRITICAL` | `S` | Asset and Licensing Owner | LEGAL-003 | Requires project owner / instructor explicit signoff (Unblocks 1 features) |
| **LEGAL-001** | Mineria license | `P1 HIGH` | `S` | Asset and Licensing Owner | None | Requires project owner / instructor explicit signoff (Unblocks 1 features) |
| **LEGAL-002** | Third party notices | `P1 HIGH` | `M` | Asset and Licensing Owner | LEGAL-003 | Requires project owner / instructor explicit signoff (Unblocks 1 features) |
| **DOC-005** | Chunk lifecycle | `P1 HIGH` | `M` | Documentation Owner | WORLD-003 | Requires project owner / instructor explicit signoff (Leaf node) |
| **DOC-007** | Rendering pipeline | `P1 HIGH` | `M` | Documentation Owner | MESH-015 | Requires project owner / instructor explicit signoff (Leaf node) |

## DEFERRED (4 items)
| ID | Name | Priority | Effort | Owner | Hard Dependencies | Reason / Unblocks |
| :--- | :--- | :---: | :---: | :--- | :--- | :--- |
| **BOSS-006** | Multiple original bosses | `P3 NORMAL` | `XXL` | Progression Systems Owner | BOSS-005 | Deferred beyond Milestone A (Academic Release) (Unblocks 1 features) |
| **TOOL-008** | Tool repair | `P3 NORMAL` | `M` | Gameplay Systems Owner | TOOL-007 | Deferred beyond Milestone A (Academic Release) (Leaf node) |
| **PROG-008** | Original endgame objectives | `P3 NORMAL` | `XXL` | Progression Systems Owner | BOSS-006, EVENT-005 | Deferred beyond Milestone A (Academic Release) (Leaf node) |
| **CULL-005** | Occlusion culling | `P5 RESEARCH` | `XL` | Rendering Systems Owner | PERF-001 | Deferred beyond Milestone A (Academic Release) (Leaf node) |
