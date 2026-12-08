# Mineria Feature Registry Amendments
**Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (Section 18 & CORE-007)**

- **Generated:** 2026-10-22
- **Approval Status:** `APPROVED BY PROJECT OWNER`
- **Total Registered Amendments:** 2

---

## Overview

The Mineria Master Coverage Table (Appendix A of `MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md`) defines 301 foundational features. As architectural decoupling and evidence mapping progressed, two distinct architectural capabilities were identified that could not be conflated with existing reserved IDs:
1. Pure CPU chunk mesh data buffer construction (distinct from `MESH-003: Correct triangle winding` and `MESH-011: Transparent render pass`).
2. Void fall recovery safeguard (distinct from `PHYS-005: Ground clamping`).

Both amendments were formally reviewed and are officially approved by the Project Owner.

---

## AMENDMENT-001: MESH-017 Pure CPU Chunk Mesh-Data Builder

- **Feature ID:** `MESH-017`
- **Category:** `Rendering`
- **Canonical Feature Name:** `Pure CPU chunk mesh-data builder`
- **Approval Status:** `APPROVED BY PROJECT OWNER`
- **Architectural Rationale:** The master specification defines `MESH-001` as chunk-level mesh batching, `MESH-002` as hidden-face elimination, `MESH-003` as correct triangle winding, and `MESH-015` as mesh scheduling. In monolithic `Finals/Mineria.py`, CPU visible-face culling, vertex packing, and Panda3D GPU `GeomNode` creation were conflated into a single synchronous ~11.8 ms method. `MESH-017` introduces a clean architectural boundary: a pure, headless Python function that produces raw vertex/normal/color/UV arrays and index buffers without touching Panda3D or Ursina scene graphs.
- **Priority:** `P1 HIGH`
- **Effort:** `M` (5 points)
- **Owner:** `Rendering Systems Owner`
- **Dependencies:** `HARD: CORE-003, MESH-001`
- **Current Status:** `NOT STARTED`
- **Verification Status:** `NOT TESTED`
- **Current Baseline:** `Planned`
- **Milestone Requirements:**
  - `academic_requirement`: `REQUIRED`
  - `portfolio_requirement`: `REQUIRED`
  - `system_complete_requirement`: `REQUIRED`
- **Verification Required:** Decoupled mesh buffer synthesis unit tests
- **Acceptance Criteria:** A pure function `build_chunk_mesh_data(chunk_data, neighbor_blocks)` returns raw coordinate, normal, color, and UV buffers without Panda3D GeomNode or Ursina Entity creation.
- **Tests:** `test_mesh_data_builder_decoupled`
- **Dependent Features:** `MESH-015, MESH-016`
- **Governance Notes:** Pure CPU mesh generation decoupled from main-thread Panda3D graphics upload. Enables benchmarking of scheduling alternatives (worker threads, cooperative generators, or time-sliced main thread) without graphics context coupling.

---

## AMENDMENT-002: PHYS-011 Void Recovery Safeguard

- **Feature ID:** `PHYS-011`
- **Category:** `Physics`
- **Canonical Feature Name:** `Void recovery safeguard`
- **Approval Status:** `APPROVED BY PROJECT OWNER`
- **Architectural Rationale:** The master specification defines `PHYS-005` as `Ground clamping` (resolving player landing on surface voxels). In previous prototype reports, an automated test verifying player teleportation back to surface elevation when falling into the void below $y < -10$ was incorrectly mapped to `PHYS-005`. Because void recovery is a world-floor safety boundary mechanism rather than ground clamping, `PHYS-011` is formally defined to host this evidence truthfully.
- **Priority:** `P1 HIGH`
- **Effort:** `XS` (2 points)
- **Owner:** `Physics Systems Owner`
- **Dependencies:** `HARD: PHYS-001, WORLD-001`
- **Current Status:** `IMPLEMENTED`
- **Verification Status:** `PASS`
- **Current Baseline:** `Implemented`
- **Milestone Requirements:**
  - `academic_requirement`: `REQUIRED`
  - `portfolio_requirement`: `REQUIRED`
  - `system_complete_requirement`: `REQUIRED`
- **Verification Required:** World floor recovery tests
- **Acceptance Criteria:** Player falling below $y < -10$ is safely recovered to the highest valid surface elevation $(x, y_{surface}, z)$ without crash or infinite descent.
- **Tests:** `test.py (PHYS-011)`
- **Dependent Features:** None
- **Governance Notes:** Implemented in `Finals/Mineria.py` update loop; automated recovery verification passes in `test.py`.
