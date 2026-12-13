# Mineria (`v0.2.0-dev.grafkom`)

A 3D voxel sandbox and action-survival hybrid combining **Minecraft Java 1.14.4**-style chunked voxel worlds with **Terraria 1.4.0.5**-inspired melee combat, knockback physics, and enemy AI in **Python / Ursina / Panda3D**.

---

## Architecture Overview

```text
Mineria-Project/
├── Mineria.py                 # Main engine runtime, chunk streaming, entities & HUD
├── mineria_atlas.png          # Original 64x64 (4x4 tile) voxel block texture atlas
├── version.py                 # Semantic version and milestone metadata (CORE-006)
├── requirements.txt           # Minimal runtime dependencies (ursina, perlin-noise)
├── test.py                    # Headless integration/benchmark runner & release gates
├── mineria/                   # Modular pure-Python engine subsystems
│   ├── blocks/registry.py     # Block definitions, textures, shading & half-texel UVs
│   ├── core/logger.py         # Structured logging setup (CORE-005)
│   ├── core/ledger.py         # 303-feature governance ledger & dependency validator
│   ├── entities/combat.py     # Terraria defense mitigation & directional knockback
│   ├── physics/raycast.py     # Amanatides & Woo (1987) Fast Voxel DDA raycaster
│   ├── rendering/mesh_builder.py  # Pure-CPU chunk mesh-data builder (MESH-017)
│   └── world/coordinates.py   # Floor-division 16x16 chunk & seam math (WORLD-001/002)
├── tests/                     # Pure-Python unittest suite (zero GPU context needed)
│   └── test_mesh_builder.py   # 14 verification tests for MESH-017 mesh builder
├── docs/                      # Provenance records & architectural governance docs
└── artifacts/                 # Canonical benchmark baselines, platform & ledger reports
```

---

## Controls

| Input | Action |
| :--- | :--- |
| `W` / `A` / `S` / `D` | Move horizontally |
| `Space` | Jump |
| `1`–`9` or `Scroll` | Select block type from hotbar |
| `Left Click` | Melee attack enemy (wall-occluded) or mine target block |
| `Right Click` | Place selected block (with player AABB clearance check) |
| `ESC` | Quit game |

---

## Setup & Running

Requirements: Python 3.11+ (tested on Python 3.14.8 with Ursina 8.3.0 & Panda3D 1.10.16).

### Standard POSIX shell (`bash` / `zsh`)

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python Mineria.py
```

### Fish shell

```fish
python3 -m venv venv
source venv/bin/activate.fish
pip install -r requirements.txt
python Mineria.py
```

---

## Verification & Benchmarking

Run the pure-Python `unittest` suite (headless, no Panda3D window):

```bash
python -m unittest discover -s tests -v
```

Run the full headless engine QA suite, benchmarks, and release gate evaluation:

```fish
# fish
env HEADLESS=1 python -B test.py --smoke --unit --worldgen --render --collision --integration --benchmark --release-gate
```

```bash
# bash / zsh
HEADLESS=1 python -B test.py --smoke --unit --worldgen --render --collision --integration --benchmark --release-gate
```

Run the windowed visual smoke test (captures day/night PNG screenshots and verifies non-blank luminance/color variance):

```fish
python -B test.py --visual-smoke
```

---

## Cleanroom, CI & License

- **License:** MIT License ([LICENSE](LICENSE)); third-party dependency notices in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **CI:** GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs the pure-Python `unittest` suite on both `ubuntu-latest` and `windows-latest`, plus the full headless QA suite on Ubuntu.
- **Asset Provenance:** `mineria_atlas.png` is the sole runtime block texture atlas (author-created). Any external study materials and unverified legacy fallback assets are excluded via `.gitignore`. See [docs/asset_provenance.md](docs/asset_provenance.md).
