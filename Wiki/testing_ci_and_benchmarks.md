# Testing, CI, and Benchmarks

Mineria uses a two-layer verification strategy: a fast, zero-GPU **pure-Python `unittest` suite** for core subsystems, and a **central QA and benchmark runner (`test.py`)** for engine integration, headless rendering, visual smoke verification, and release-gate auditing.

## Pure-Python Unit Test Suite (`tests/`)

Run locally with zero graphics context:

```bash
python -B -m unittest discover -s tests -v
```

| Test Module | Tests | Coverage |
| :--- | :---: | :--- |
| `tests/test_chunk_storage.py` | 4 | `ChunkColumn` vertical bounds, negative coordinates & overflow Y, dynamic palette registration, `WorldView` & `ChunkStore` DDA raycast |
| `tests/test_core_unit.py` | 7 | Chunk math, Terraria combat mitigation & knockback, DDA faces/boundaries, block registry & headless imports, logger file handler, ledger validation & version metadata, import-safe `Mineria.py` check |
| `tests/test_mesh_builder.py` | 17 | Empty/isolated/adjacent/3×3×3 culling, cross-chunk boundary culling, grass UVs, directional face colors, outward triangle winding, negative chunks, unknown-block fallback, determinism, immutability, headless import, legacy equivalence, packed buffer parity, storage mesher parity, greedy mesher geometry reduction & area conservation |
| `tests/test_noise.py` | 4 | `FastPerlin2D` determinism & seed separation, value bounds & continuity, terrain height bounds & tree spawns, headless import |

Total: **32 pure-Python unit tests**.

## Central Engine QA Runner (`test.py`)

`test.py` executes subsystem suites, records timestamped artifacts, and evaluates milestone release gates:

```bash
# Full headless engine QA suite (bash / zsh)
HEADLESS=1 python -B test.py --smoke --unit --worldgen --render --collision --integration --benchmark --release-gate

# Full headless engine QA suite (fish)
env HEADLESS=1 python -B test.py --smoke --unit --worldgen --render --collision --integration --benchmark --release-gate
```

### Supported CLI Flags

| Flag | Purpose |
| :--- | :--- |
| `--smoke` | 60-frame headless engine stability check |
| `--unit` | Core subsystem unit verification |
| `--worldgen` | Fixed-seed procedural terrain and strata tests |
| `--render` | Chunk meshing, culling, and render-pipeline verification |
| `--collision` | Player AABB, step-up, placement clearance, and void recovery checks |
| `--integration` | End-to-end world, entity, and combat loop tests |
| `--persistence` | Save/load verification hooks |
| `--benchmark` | Microsecond/millisecond performance instrumentation |
| `--visual-smoke` | Windowed render capturing day & night PNG screenshots |
| `--dashboard` / `--queue` | Regenerates `MILESTONE_DASHBOARD.md` and `IMPLEMENTATION_QUEUE.md` from `mineria/core/ledger.py` |
| `--release-gate` | Evaluates current regression and milestone readiness gates |
| `--all` | Runs all headless suites and release gates |

### Windowed Visual Smoke Verification (`--visual-smoke`)

```bash
python -B test.py --visual-smoke
```

Launches a real Panda3D window, captures daytime and nighttime PNG screenshots, and asserts:
- Non-blank, non-flat output (`> 20` distinct pixel colors in both captures).
- Valid lighting contrast (`day_lum > 10.0` and `day_lum > night_lum`).

## GitHub Actions CI (`.github/workflows/ci.yml`)

Triggered on every push and pull request targeting `main` (Python 3.12):

1. **`unit-tests` (Matrix: `ubuntu-latest`, `windows-latest`):** Installs `requirements.txt` and runs `python -B -m unittest discover -s tests -v` on both Linux and Windows.
2. **`headless-qa` (`ubuntu-latest`):** Installs `xvfb`, `libgl1`, `libglu1-mesa`, and `libopenal1`, then executes the full `test.py` headless QA, benchmark, and release-gate suite under `xvfb-run -a`.

## Canonical Benchmark Baseline

Recorded in `artifacts/benchmarks/CANONICAL_BASELINE.md` under headless CI (`HEADLESS=1`) prior to the greedy-meshing optimization:

| Benchmark | Samples | Median | Mean | p95 | 16.67 ms Budget Share |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **DDA Raycast (`voxel_dda_raycast_latency`)** | 5,000 rays | `4.657 µs` | `4.502 µs` | `5.274 µs` | `0.027%` (mean) |
| **Chunk Boundary Traversal (`chunk_boundary_traversal_latency`)** | 20 transitions | `3.104 ms` | `3.174 ms` | `4.403 ms` | `19.0%` (mean) |
| **Pre-Greedy Synchronous Chunk Mesh (`chunk_mesh_synthesis_time`)** | 10 chunks | `35.707 ms` | `33.503 ms` | `40.181 ms` | `201.0%` (spike) |

### Engineering Outcomes Driven by the Baseline

- **DDA Raycast:** 5,000/5,000 hits and normals verified (`PASS`). At `4.5 µs` mean (`0.027%` of a 60 FPS frame), native C/Cython extensions remain unapproved and unnecessary.
- **Chunk Meshing:** The `33.5 ms` synchronous baseline directly motivated extracting pure-CPU mesh building (`MESH-017`), replacing dict lookups with `ChunkStore` `bytearray` scans, packing interleaved `array('f')` vertex buffers, and introducing 2D-mask greedy meshing with `Texture2DArray` tiling (**-69.2% geometry reduction**).
