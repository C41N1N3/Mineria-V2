# Mineria Safe Git Initialization Plan
**Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (Section 18 & CORE-001)**

- **Generated:** 2026-10-22
- **Current Repository State:** `NOT INITIALIZED`
- **Execution Policy:** Do not initialize or commit automatically. Wait for Project Owner approval or manual execution.

---

## 1. Overview & Cleanroom Rules

Git version control has not been initialized in this workspace (`fatal: not a git repository`). Initializing Git must be performed with surgical cleanliness to avoid committing:
1. Virtual environments or cached bytecodes.
2. Third-party reference codebases (`Finals/reference/`).
3. Ephemeral benchmark run outputs, crash reports, and local symlinks.
4. Unlicensed reference textures without provenance metadata.

---

## 2. File & Directory Inventory for Initial Commit

### A. Files Intended for First Commit
The following files constitute the canonical source, configuration, and documentation:
- **Core Runtime & Entry Points:**
  - `Finals/Mineria.py` (legacy working prototype, preserved without modification)
  - `Finals/mineria_atlas.png` (runtime texture atlas)
  - `Finals/texture.png` (fallback prototype texture with provenance notice)
  - `version.py` (project versioning specification)
  - `requirements.txt` (clean dependency declarations)
- **Modularized Python Package (`mineria/`):**
  - `mineria/__init__.py`
  - `mineria/core/__init__.py`, `mineria/core/logger.py`, `mineria/core/ledger.py`
  - `mineria/blocks/__init__.py`, `mineria/blocks/registry.py`
  - `mineria/entities/__init__.py`, `mineria/entities/combat.py`
  - `mineria/physics/__init__.py`, `mineria/physics/raycast.py`
  - `mineria/world/__init__.py`, `mineria/world/coordinates.py`
- **Quality Assurance & Test Framework:**
  - `test.py` (central headless test runner, quality gate evaluator, and benchmark suite)
- **Governance & Legal Documentation:**
  - `docs/asset_provenance.md` (licensing provenance ledger)
  - `docs/governance/FEATURE_REGISTRY_AMENDMENTS.md` (approved amendments MESH-017 & PHYS-011)
  - `docs/governance/GIT_INITIALIZATION_PLAN.md` (this document)
- **Project Ledgers & Master Tracking Artifacts:**
  - `feature_coverage.json` (canonical 303-feature coverage database)
  - `dependency-validation.json` & `dependency-validation.md`
  - `IMPLEMENTATION_QUEUE.md`
  - `MILESTONE_DASHBOARD.md` & `milestone_dashboard.json`
  - `critical-path.md` & `blocker-report.md`
  - `LEDGER_INTEGRITY_FINAL.md`

### B. Generated Artifacts to Retain
- `artifacts/benchmarks/CANONICAL_BASELINE.md` (canonical performance baseline)
- `artifacts/platform/portable_paths_audit.json` & `artifacts/platform/portable_paths_audit.md`
- `artifacts/governance/` (persistent mirror of governance validation reports)

### C. Files & Directories to Ignore (Must NEVER be Committed)
- **Virtual Environments & Toolchain:**
  - `Finals/venv/`, `.venv/`, `venv/`, `env/`, `ENV/`
  - `Finals/ursina`, `Finals/perlin_noise` (local developer symlinks)
- **Python Bytecode & Caches:**
  - `__pycache__/`, `*.py[cod]`, `*$py.class`
  - `.pytest_cache/`, `.mypy_cache/`
- **External Reference Materials (Cleanroom Separation):**
  - `Finals/reference/` (all external reference scripts, decompilations, and MinecraftSource symlinks)
  - `reference.txt`
- **Ephemeral Test Runs & Temporary Logs:**
  - `artifacts/test-runs/*/crash-reports/`
  - `artifacts/test-runs/*/screenshots/`
  - `artifacts/test-runs/*/saves/`
  - `artifacts/test-runs/*/failures.log`
  - `artifacts/test-runs/*/warnings.log`
  - `/tmp/` scratch files

---

## 3. Proposed `.gitignore`

The following `.gitignore` must be created in the repository root prior to running `git add`:

```gitignore
# Bytecode and build caches
__pycache__/
*.py[cod]
*$py.class
*.so
.pytest_cache/
.mypy_cache/

# Virtual environments
.venv/
venv/
env/
Finals/venv/
Finals/ursina
Finals/perlin_noise

# Reference materials & cleanroom exclusions (LEGAL-004)
Finals/reference/
reference.txt

# Ephemeral test artifacts (preserve CANONICAL_BASELINE.md and platform audit)
artifacts/test-runs/
artifacts/test-runs/*/crash-reports/
artifacts/test-runs/*/screenshots/
artifacts/test-runs/*/saves/
artifacts/test-runs/*/failures.log
artifacts/test-runs/*/warnings.log

# IDE & OS files
.DS_Store
Thumbs.db
.idea/
.vscode/
*.swp
*~
```

---

## 4. Proposed Initial Commit Message

```text
feat(core): initialize Mineria 0.2.0-dev repository and verified governance ledger

- Establish canonical repository layout at /home/seannd/Code/GrafKom
- Retain working single-file prototype Finals/Mineria.py without gameplay edits
- Add foundational modularized mineria/ package (coordinates, raycast, combat, blocks, ledger)
- Add central headless test runner test.py with 20 automated tests and benchmarks
- Add 303-feature coverage database feature_coverage.json with 0 HARD cycles
- Record approved amendments AMENDMENT-001 (MESH-017) and AMENDMENT-002 (PHYS-011)
- Add canonical performance baseline and portable paths audit reports
- Configure cleanroom exclusions for reference materials and local symlinks
```

---

## 5. Execution Instructions for Project Owner

When ready to initialize version control, execute:

```bash
cd /home/seannd/Code/GrafKom
git init
git checkout -b main
# Ensure .gitignore is staged first
git add .gitignore
git add Finals/Mineria.py Finals/*.png
git add mineria/ test.py version.py requirements.txt
git add docs/ feature_coverage.json dependency-validation.* IMPLEMENTATION_QUEUE.md
git add MILESTONE_DASHBOARD.md milestone_dashboard.json critical-path.md blocker-report.md
git add LEDGER_INTEGRITY_FINAL.md artifacts/benchmarks/ artifacts/platform/ artifacts/governance/
git commit -m "feat(core): initialize Mineria 0.2.0-dev repository and verified governance ledger"
```
