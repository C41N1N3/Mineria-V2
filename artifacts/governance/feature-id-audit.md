# Mineria Feature ID and Ledger Audit
**Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md**

## Overview
This audit examines all feature IDs used in `test.py`, `feature_coverage.json`, and project ledgers. It identifies invalid, misplaced, or conflated feature IDs, resolves them to their canonical definitions in the 301-feature Master Coverage Table (Section 17), and documents the precise test and ledger corrections applied.

---

## Feature ID Audit Matrix

| Used ID | Intended Behavior | Canonical Existing ID | New ID Needed? | Ledger Correction Performed | Test Correction Performed |
| :--- | :--- | :--- | :---: | :--- | :--- |
| **`GEN-012`** | Diamond ore elevation limit ($y < -5$) and strata confinement | **`GEN-015`** (*Deterministic ore veins: Distribution, connectivity, depth tests*) | **No** | Reverted `GEN-012` (*Oceans and rivers*) to `status: NOT STARTED`, `verification: NOT TESTED`. Mapped depth constraint test to `GEN-015` with `status: PARTIAL`, `verification: PARTIAL PASS`. | Renamed test ID in `test.py` from `GEN-012` to `GEN-015`. Documented that connected vein synthesis remains unverified. |
| **`GEN-008`** | Continuous impenetrable bedrock stratum floor at $y = -8$ | **`GEN-007`** (*Biome surface rules: Layer composition tests*) | **No** | Reverted `GEN-008` (*Hills and plains*) to `status: PARTIAL`, `verification: NOT TESTED`. Mapped stratum composition to `GEN-007` with `status: PARTIAL`, `verification: PARTIAL PASS`. | Renamed test ID in `test.py` from `GEN-008` to `GEN-007` (*Continuous bedrock floor at $y=-8$*). |
| **`RENDER-005`** | Directional occlusion face shading contrast ratios (top 1.0, bottom 0.55, side 0.72/0.85) | **`MESH-004`** (*Directional face shading: Brightness orientation tests*) | **No** | `RENDER-005` was unregistered. Updated `MESH-004` in `feature_coverage.json` to `status: IMPLEMENTED`, `verification: PASS`. | Renamed test ID in `test.py` from `RENDER-005` to `MESH-004`. |
| **`INT-001`** | Raycast hit $\to$ Block destruction $\to$ Chunk border seam remeshing | **`RAY-003`** (*Mining reach*) & **`MESH-014`** (*Chunk-border remeshing*) | **No** | `INT-001` was unregistered. Mapped reach/destruction to `RAY-003` (`status: IMPLEMENTED`, `verification: PASS`) and border remesh to `MESH-014` (`status: PARTIAL`, `verification: PARTIAL PASS`). | Renamed test ID in `test.py` from `INT-001` to `RAY-003`. |
| **`INT-002`** | Face-normal block placement bounding clearance and world insertion | **`RAY-004`** (*Placement target: Face-normal placement tests*) | **No** | `INT-002` was unregistered. Mapped placement targeting and clearance to `RAY-004` (`status: IMPLEMENTED`, `verification: PASS`). | Renamed test ID in `test.py` from `INT-002` to `RAY-004`. |
| **`PHYS-002`** | Player AABB vs Voxel world collision detection | **`PHYS-001`** (*First-person movement / player collision box*) & **`TEST-005`** (*Collision test scenes*) | **No** | In master prompt, `PHYS-002` is *Gravity and jumping (Variable frame-time tests)*. Updated `PHYS-001` and `TEST-005` to `status: PARTIAL`, `verification: PARTIAL PASS`. Retained `PHYS-002` as `status: PARTIAL`, `verification: NOT TESTED`. | Renamed collision unit test in `test.py` to `TEST-005` (*Player AABB vs Voxel world collision detection*). |
| **`SMOKE-001`** | 60-frame headless engine simulation smoke test | **`PLATFORM-002`** (*Linux runtime: Playtest logs*) & **`CORE-001`** (*Clean project installation & startup*) | **No** | `SMOKE-001` was a test harness label. Mapped to `PLATFORM-002` runtime smoke evidence. | Labeled `TEST-SMOKE-001` as a test case under `PLATFORM-002` verification. |
| **`VIS-001`** | Visual screenshot and culling verification | **`TEST-006`** (*Rendering test scenes*) & **`TEST-008`** (*Visual test mode*) | **No** | `VIS-001` was a test harness label. Mapped to `TEST-006` with `status: PARTIAL`, `verification: PARTIAL PASS` (automated checks passed; human visual review required). | Labeled `TEST-VIS-001` under `TEST-006`. |
| **`GATE-001`** | Milestone A Academic Final-Project Release criteria evaluation | **`TEST-009`** (*Release gate command: Gate report*) | **No** | `GATE-001` was an ad-hoc label. The canonical release gate command feature is `TEST-009`. | Labeled `TEST-GATE-001` under `TEST-009`. Corrected gate status evaluation from `PASS` to `IN PROGRESS` (Milestone A has 112 required features unverified). |

---

## Detailed Findings

### 1. `GEN-012` vs `GEN-015`
- **Error:** `GEN-012` was marked `PASS` in `feature_coverage.json` using the diamond ore depth test (`diamond y < -5`).
- **Master Table Definition:** `GEN-012` is *Oceans and rivers* (Priority: P2, Verification: *Water level and continuity tests*).
- **Resolution:** Reverted `GEN-012` to `NOT STARTED` / `NOT TESTED`. The diamond ore depth restriction is part of `GEN-015` (*Deterministic ore veins: Distribution, connectivity, depth tests*).
- **Semantics:** Per user directive, the existing prototype uses a coordinate-hash distribution that confines diamonds below $y < -5$, but does not synthesize connected 3D ore veins. Therefore, `GEN-015` is marked `status: PARTIAL`, `verification: PARTIAL PASS`.

### 2. `GEN-008` vs `GEN-007`
- **Error:** `GEN-008` was marked `PASS` using the continuous bedrock floor test (`bedrock at y=-8`).
- **Master Table Definition:** `GEN-008` is *Hills and plains* (Priority: P1, Verification: *Fixed-seed shape tests*).
- **Resolution:** Reverted `GEN-008` to `status: PARTIAL`, `verification: NOT TESTED`. The bedrock stratum floor is part of `GEN-007` (*Biome surface rules: Layer composition tests*).
- **Semantics:** Stratum generation in `generate_chunk_data` generates surface grass, subsurface dirt, stone, and an impenetrable bedrock floor. This satisfies layer composition, but biome-specific rules remain partial. Marked `status: PARTIAL`, `verification: PARTIAL PASS`.

### 3. Unregistered `RENDER-005`, `INT-001`, `INT-002`
- **Error:** Temporary test IDs (`RENDER-005`, `INT-001`, `INT-002`) were used during initial runner drafting.
- **Resolution:** All mapped directly to canonical features (`MESH-004`, `RAY-003`, `RAY-004`). No new feature IDs are required because existing master features fully specify the behavior.

---

## Summary of Ledger Actions
1. **Zero New Features Added:** All behaviors cleanly map to existing rows in the 301-feature Master Table.
2. **Reversions Applied:** `GEN-008` and `GEN-012` reverted to master baseline states.
3. **Partial Passes Clarified:** `GEN-007`, `GEN-015`, `CORE-003`, `BLOCK-001`, `TEST-002`, `TEST-005`, `TEST-006`, and `RAY-001` accurately reflect partial implementation or partial verification.
