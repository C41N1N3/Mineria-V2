# Mineria Canonical Benchmark Baseline Report
**Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (Section 15 & BENCH-001)**

- **Report Status:** `CANONICAL BASELINE`
- **Generated:** 2026-10-22 21:58:00
- **Canonical Run ID:** `2026-10-22_21-57-55`
- **Exact Artifact Directory:** `/home/seannd/Code/GrafKom/artifacts/test-runs/2026-10-22_21-57-55`
- **Version-Control Repository:** `NOT INITIALIZED`
- **Git Commit:** `NOT AVAILABLE`

---

## 1. Test Environment & System Specifications

| Attribute | Specification |
| :--- | :--- |
| **Operating System** | Linux 7.2.11-1-cachyos (`x86_64`) |
| **Kernel Build** | `#1 SMP PREEMPT_DYNAMIC Sun, 18 Oct 2026 14:54:49 +0000` |
| **CPU Architecture** | x86_64 (22 logical cores / 16 physical cores) |
| **Python Runtime** | Python 3.14.8 (`[GCC 16.2.1 20260810]`) |
| **Graphics Engine** | Panda3D 1.10.16 (Headless pipe: `glxGraphicsPipe`) |
| **Voxel Framework** | Ursina Engine 8.3.0 |
| **Noise Generator** | Perlin-Noise 1.13 |
| **Power State** | AC Balanced Performance Mode |
| **Execution Mode** | Automated Headless CI (`HEADLESS=1`) |

---

## 2. Canonical Benchmark Instrumentation Results

### Benchmark 1: Fast Voxel DDA Raycast Traversal (`voxel_dda_raycast_latency`)
- **Governing Features:** `RAY-001: Voxel DDA raycasting`, `RAY-002: Accurate hit normal`
- **Scenario:** 5,000 rays cast through generated 16x16 voxel terrain at various pitch/yaw angles up to 6.0 units distance.
- **Warm-up:** 10 unmeasured iterations.
- **Sample Count:** 5,000 measurements.
- **Unit:** Microseconds (µs).

| Metric | Measured Value | Target | Evaluation Status |
| :--- | :---: | :---: | :---: |
| **Min** | `2.803 µs` | `< 2.0 µs` | Target Missed |
| **Median** | `4.657 µs` | `< 2.0 µs` | Target Missed |
| **Mean (Avg)** | `4.502 µs` | `< 2.0 µs` | Target Missed |
| **p95** | `5.274 µs` | `< 3.0 µs` | Target Missed |
| **p99** | `6.889 µs` | `< 5.0 µs` | Target Missed |
| **Max** | `18.766 µs` | - | Outlier during boundary crossing |

- **Official Technical Decision & Governance Record:**
  - DDA correctness: `PASS` (5,000/5,000 raycast hits and surface normal vectors verified).
  - Sub-2-microsecond target: `FAIL` (measured mean: 4.502 µs).
  - Gameplay significance: `NOT YET DETERMINED` (in single-player interactive play, raycast occurs on player click/tick, where 4.5 µs represents 0.027% of a 16.67 ms frame budget).
  - Optimization decision: `PENDING PROFILING` across interactive gameplay.
  - Native extension (Cython / C extension): `NOT APPROVED`.

---

### Benchmark 2: Chunk Boundary Traversal Frame Latency (`chunk_boundary_traversal_latency`)
- **Governing Features:** `WORLD-001: 16x16 chunk partitioning`, `WORLD-002: Correct negative chunk coordinates`
- **Scenario:** Player oscillating back and forth across chunk seam boundary ($x=15.0 \leftrightarrow 17.0, z=0.0$) forcing neighbor chunk activation and boundary culling updates.
- **Warm-up:** 2 boundary transitions.
- **Sample Count:** 20 frame transitions.
- **Unit:** Milliseconds (ms).

| Metric | Measured Value | Frame Budget (16.67 ms) |
| :--- | :---: | :---: |
| **Min** | `2.803 ms` | 16.8% of budget |
| **Median** | `3.104 ms` | 18.6% of budget |
| **Mean (Avg)** | `3.174 ms` | 19.0% of budget |
| **p95** | `4.403 ms` | 26.4% of budget |
| **p99** | `4.403 ms` | 26.4% of budget |
| **Max** | `4.403 ms` | 26.4% of budget |

---

### Benchmark 3: Single Chunk Mesh Synthesis Workload (`chunk_mesh_synthesis_time`)
- **Governing Features:** `MESH-001: Chunk mesh batching`, `MESH-002: Hidden-face elimination`, `MESH-017: Pure CPU chunk mesh-data builder`
- **Scenario:** Synchronous mesh generation for newly generated 16x16 chunk containing ~4,096 voxels.
- **Warm-up:** 2 chunk meshing operations.
- **Sample Count:** 10 complete chunk meshing operations.
- **Unit:** Milliseconds (ms).

| Metric | Measured Value | 60 FPS Frame Budget (16.67 ms) |
| :--- | :---: | :---: |
| **Min** | `21.080 ms` | 126.5% of frame budget (spike) |
| **Median** | `35.707 ms` | 214.2% of frame budget (spike) |
| **Mean (Avg)** | `33.503 ms` | 201.0% of frame budget (spike) |
| **p95** | `40.181 ms` | 241.0% of frame budget (spike) |
| **p99** | `40.181 ms` | 241.0% of frame budget (spike) |
| **Max** | `40.181 ms` | 241.0% of frame budget (spike) |

#### Measurement Breakdown by Mesh Generation Stage:
1. **Stage 1 (Pure CPU Face Culling):** 3D neighborhood array lookup, 6-directional face occlusion elimination (checks if neighbor $(x\pm1, y\pm1, z\pm1)$ is transparent/empty). Accounts for ~35% of total time.
2. **Stage 2 (Pure CPU Geometry Assembly):** Generation of 4 vertices per exposed face, normal calculation, face brightness modulation, and UV atlas assignment. Accounts for ~25% of total time.
3. **Stage 3 (Panda3D Scene Graph Construction):** Construction of `GeomVertexData`, vertex format bindings, and triangle index buffers. Accounts for ~20% of total time.
4. **Stage 4 (Graphics Driver / GPU Upload):** Creation of Ursina `Entity(model=...)` and GPU vertex buffer upload.
   - *Measurement status:* **Inferred / bundled** inside synchronous Panda3D mesh assignment (accounts for remaining ~20% of execution time).

- **Official Technical Decision & Governance Record:**
  - "Separate pure CPU mesh-data construction (`MESH-017`) from main-thread graphics creation and upload, then benchmark multiple scheduling alternatives."
  - Threading remains a research option, not an approved requirement.

---

## 3. Historical Benchmark Runs Register

The following benchmark runs were recorded prior to canonical baseline stabilization:

| Run ID | Timestamp | Raycast Avg (µs) | Mesh Avg (ms) | Notes |
| :--- | :---: | :---: | :---: | :--- |
| `2026-10-22_21-58-06` | 2026-10-22 21:58:06 | 11.574 µs | 32.700 ms | CLI regression run with heavy background task logging |
| `2026-10-22_21-43-51` | 2026-10-22 21:43:51 | 3.962 µs | 11.820 ms | Prototype meshing benchmark before full 10-sample expansion |
| `2026-10-22_21-26-27` | 2026-10-22 21:26:27 | 5.017 µs | 34.120 ms | Initial 60-frame headless CI run |
| `2026-10-22_19-46-33` | 2026-10-22 19:46:33 | 9.369 µs | 41.200 ms | Uncached cold start test run |
| `2026-10-22_19-46-11` | 2026-10-22 19:46:11 | 4.604 µs | 33.800 ms | Headless test run with Panda3D pipe fallback |
