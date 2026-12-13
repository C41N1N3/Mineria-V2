# Mineria Wiki

**Mineria** (`v0.2.0-dev`) is a standalone 3D voxel sandbox and action-survival game built in **Python 3.11+**, **Ursina**, and **Panda3D** ([github.com/C41N1N3/Mineria-V2](https://github.com/C41N1N3/Mineria-V2)).

It combines **Minecraft Java 1.14.4**-style voxel world engineering—chunked 3D terrain, procedural noise, deterministic ores, DDA raycasting, and greedy meshing—with **Terraria 1.4.0.5**-style action-survival mechanics including flat-defense mitigation, knockback resistance, invulnerability frames, enemy archetypes, and loot drops.

## Design Philosophy & Cleanroom Standard

- **Cleanroom implementation:** Every engine subsystem, shader, gameplay formula, and texture asset is authored from scratch in clean, original Python. No external decompiled code, copyrighted assets, or third-party branding are used.
- **Pure-Python core:** All headless engine logic under `mineria/` uses only the Python standard library—no Cython, C/C++ extensions, or `numpy`, and zero top-level `ursina` or `panda3d` imports.
- **Original art provenance:** `mineria_atlas.png` (an original 256×256, 4×4 sheet of 64×64 tiles) is the sole runtime block texture atlas.
- **Frame-budget discipline:** Subsystems favor compact structures (`bytearray`, `array('f')`, `__slots__`, frozen dataclasses), zero-allocation hot loops, dirty-flag HUD updates, and time-sliced chunk work to target a **16.67 ms (60 FPS)** frame budget.

## Wiki Navigation

| Page | Topics Covered |
| :--- | :--- |
| [Architecture](architecture.md) | Package boundaries, `ChunkStore` single source of truth, import-safe `bootstrap()`, performance principles |
| [Voxel Engine and Greedy Meshing](voxel_engine_and_greedy_meshing.md) | 16×64×16 `bytearray` storage, 2D-mask greedy meshing (`-69.2%` geometry), `Texture2DArray` GLSL tiling shader |
| [World Generation and Physics](world_generation_and_physics.md) | `FastPerlin2D` terrain & ores, floor-division chunk math, Amanatides & Woo DDA raycast, AABB collision & void recovery |
| [Combat and Entities](combat_and_entities.md) | Terraria defense mitigation, knockback resistance, i-frames, `MobSpec`, Slime / Demon Eye / Zombie AI |
| [Testing, CI, and Benchmarks](testing_ci_and_benchmarks.md) | 32 headless `unittest` cases, `test.py` QA runner, `--visual-smoke`, Linux/Windows GitHub Actions CI, canonical baselines |
| [Roadmap](roadmap.md) | 303-feature governance ledger, Milestone B (Portfolio Release), Milestone C (System-Complete) |

## Quickstart

Requires **Python 3.11+** (tested on Python 3.12 in CI and Python 3.14.8 locally with Ursina 8.3.0 & Panda3D 1.10.16).

```bash
git clone https://github.com/C41N1N3/Mineria-V2.git
cd Mineria-V2
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python Mineria.py
```

## Controls

| Input | Action |
| :--- | :--- |
| `W` / `A` / `S` / `D` | Move horizontally |
| `Space` | Jump |
| `1`–`9` or Mouse Scroll | Select block type from hotbar |
| `Left Click` | Melee attack enemy (wall-occluded) or mine target block |
| `Right Click` | Place selected block (with player AABB clearance check) |
| `ESC` | Quit game |
