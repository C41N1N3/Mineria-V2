# Mineria Blocker & Risk Register
**Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (Section 18 & Appendix E)**
- **Generated:** 2026-10-22 22:34:03
- **Overall Risk Level:** `MODERATE` (Headless stability verified; modularization in progress)

## Active Architectural & Performance Risks
| Risk ID | Severity | Subsystem | Description & Impact | Mitigation Strategy |
| :--- | :---: | :--- | :--- | :--- |
| **RISK-001** | `P1 HIGH` | Core Architecture | **Monolithic Single-File Debt (`Finals/Mineria.py`)**: Chunk meshing, worldgen, and mob AI remain tightly coupled in the 880-line prototype script. | Incremental extraction into `mineria/` package with zero gameplay edits per batch. |
| **RISK-002** | `P1 HIGH` | Rendering / Performance | **Synchronous Chunk Meshing Workload**: Meshing a 16x16 chunk consumes ~33.5 ms (avg), causing frame hitches during boundary crossing. | Separate pure CPU mesh-data construction (`MESH-017`: Pure CPU chunk mesh-data builder) from main-thread graphics creation and upload, then benchmark multiple scheduling alternatives. Threading remains a research option, not an approved requirement. |
| **RISK-003** | `P1 HIGH` | Physics Traversal | **Fast Voxel DDA Traversal Target**: Raycast avg=4.502 us vs <2.0 us target not met in pure Python. | DDA correctness: PASS | Sub-2-microsecond target: FAIL | Gameplay significance: NOT YET DETERMINED | Optimization decision: PENDING PROFILING | Native extension: NOT APPROVED. |
| **RISK-004** | `P2 MEDIUM` | Asset Licensing | **Prototype Texture Debt**: `texture.png` is retained as a fallback prototype texture. | Replace with original CC0/CC-BY voxel texture set before Milestone B release. Human licensing signoff required. |
| **RISK-005** | `P2 MEDIUM` | Platform Packaging | **Windows Execution Untested**: Clean installation and packaging verified only on Linux headless runner. | Establish Windows CI runner or local Windows verification for Milestone B. |

## Blocked Features Queue (`BLOCKED`)
Total features awaiting upstream dependencies: **224**.
| ID | Name | Priority | Effort | Hard Blockers |
| :--- | :--- | :---: | :---: | :--- |
| **SAVE-006** | Atomic writes | `P0 CRITICAL` | `M` | SAVE-001, SAVE-002 |
| **SAVE-008** | Corruption detection | `P0 CRITICAL` | `M` | SAVE-006 |
| **SAVE-007** | Save backups | `P0 CRITICAL` | `S` | SAVE-006 |
| **WORLD-003** | Explicit chunk lifecycle | `P1 HIGH` | `L` | CORE-003 |
| **REG-002** | Block registry | `P1 HIGH` | `L` | REG-001 |
| **SAVE-001** | World saves | `P1 HIGH` | `L` | WORLD-003, WORLD-011 |
| **CORE-003** | Modular project architecture | `P1 HIGH` | `XL` | CORE-001 |
| **INV-001** | Player inventory | `P1 HIGH` | `L` | ITEM-001, ITEM-002 |
| **ITEM-001** | Item definitions | `P1 HIGH` | `L` | REG-001 |
| **REG-001** | Namespaced identifiers | `P1 HIGH` | `M` | CORE-003 |
| **BLOCK-003** | Block state properties | `P1 HIGH` | `L` | REG-002 |
| **AI-001** | Base entity architecture | `P1 HIGH` | `L` | REG-004 |
| **SAVE-002** | Player saves | `P1 HIGH` | `L` | CORE-003 |
| **CRAFT-002** | Transactional ingredient use | `P1 HIGH` | `M` | CRAFT-001, INV-001, ITEM-002 |
| **ITEM-002** | Item stacks | `P1 HIGH` | `M` | ITEM-001 |

## External Dependency Waiting Queues
- **WAITING FOR ASSET (0 items):** Original voxel art and ambient audio.
- **WAITING FOR PLATFORM (3 items):** Windows native executable build and testing.
- **WAITING FOR HUMAN REVIEW (6 items):** Instructor / project owner signoff on legal provenance (`LEGAL-003`), license audit (`LEGAL-004`), and visual grading.

## Immediate Unblocking Path (Next Batch)
The following three items represent the immediate critical path to unblock the rendering and worldgen subsystems:
1. **`CORE-003`**: Modular project architecture.
2. **`MESH-001`**: Chunk mesh batching.
3. **`MESH-017`**: Pure CPU chunk mesh-data builder (decoupled pure CPU buffer synthesis).