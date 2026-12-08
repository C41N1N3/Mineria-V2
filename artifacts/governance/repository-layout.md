# Mineria Canonical Repository Layout & Migration Risk Assessment
**Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (Section 13, Appendices A & E)**

## 1. Overview
The previous progress reports referenced both `/home/seannd/Code/GrafKom` and `/home/seannd/Code/GrafKom/Finals` inconsistently as the workspace root. This document formally establishes the canonical directory hierarchy, defines the precise roles of all subdirectories, and outlines the migration path and risks for future refactoring phases.

**Governance Directive (Correction Pass):** Zero files are moved during this governance correction pass to avoid breaking legacy runtime asset lookups or ongoing gameplay stability.

---

## 2. Canonical Directory Structure

| Subsystem / Role | Canonical Path | Current Location / State | Rationale & Migration Strategy |
| :--- | :--- | :--- | :--- |
| **Git Repository Root** | `/home/seannd/Code/GrafKom` | `/home/seannd/Code/GrafKom` | Top-level repository encompassing academic course assignments (`Week3*`) and the final project. All CI, tooling, and governance scripts run relative to this root. |
| **Python Package Root** | `/home/seannd/Code/GrafKom` | `/home/seannd/Code/GrafKom/mineria` | The top-level package `mineria` resides directly in the root directory. Allows standard `import mineria.*` imports across all scripts and test suites. |
| **Legacy Entry Point** | `/home/seannd/Code/GrafKom/Finals/Mineria.py` | `/home/seannd/Code/GrafKom/Finals/Mineria.py` | Preserved monolithic prototype entry point. Maintained for backward compatibility and visual reference until `mineria/main.py` reaches feature parity in Milestone B. |
| **Runtime Asset Root** | `/home/seannd/Code/GrafKom/Finals` | `/home/seannd/Code/GrafKom/Finals` (`mineria_atlas.png`, `texture.png`) | Ursina's asset loader currently resolves texture paths relative to `Finals/`. Moving assets now risks breaking texture atlas loading in the prototype. Migration to `assets/` in root is scheduled for Milestone B. |
| **Tests Root** | `/home/seannd/Code/GrafKom` | `/home/seannd/Code/GrafKom/test.py` | Central test harness orchestrating unit, integration, worldgen, render, collision, persistence, benchmark, and release-gate execution. |
| **Documentation Root** | `/home/seannd/Code/GrafKom/docs` | `/home/seannd/Code/GrafKom/docs` | Contains architecture documentation, asset provenance logs (`docs/asset_provenance.md`), and academic report drafts. |
| **Reference Material Root** | `/home/seannd/Code/GrafKom/Finals/reference` | `/home/seannd/Code/GrafKom/Finals/reference` and `Mineria-*.txt` | Contains decompiled Minecraft 1.14.4 and Terraria reference sources, course notes, and context generation scripts. |
| **Artifacts Root** | `/home/seannd/Code/GrafKom/artifacts` | `/home/seannd/Code/GrafKom/artifacts` | Structured output directory for timestamped test runs (`artifacts/test-runs/`) and governance audits (`artifacts/governance/`). |

---

## 3. Directory Layout Diagram

```text
/home/seannd/Code/GrafKom/                   <-- CANONICAL GIT & PACKAGE ROOT
├── artifacts/                               <-- Generated test runs & governance audits
│   ├── governance/                          <-- Feature audit, layout spec, cycle reports
│   └── test-runs/                           <-- Timestamped JSON/MD test & benchmark logs
├── docs/                                    <-- Canonical architecture & provenance docs
│   └── asset_provenance.md
├── Finals/                                  <-- Legacy prototype directory & runtime assets
│   ├── Mineria.py                           <-- Legacy monolithic entry point
│   ├── mineria_atlas.png                    <-- Primary 4x4 procedural texture atlas
│   ├── texture.png                          <-- Fallback prototype texture (licensing debt)
│   └── reference/                           <-- Decompiled Minecraft & Terraria references
├── mineria/                                 <-- Modular Python package
│   ├── blocks/                              <-- Block registry & properties
│   ├── core/                                <-- Ledger, logging, coordinates
│   ├── entities/                            <-- Combat & entity math
│   ├── physics/                             <-- DDA raycast & collision
│   └── world/                               <-- Coordinates & chunk structures
├── feature_coverage.json                    <-- Central 301-feature machine-readable ledger
├── IMPLEMENTATION_QUEUE.md                  <-- Categorized implementation queue
├── MILESTONE_DASHBOARD.md                   <-- Executive milestone health dashboard
├── milestone_dashboard.json                 <-- Machine-readable dashboard metrics
├── dependency-validation.json               <-- 22-rule dependency graph validation
├── dependency-validation.md                 <-- Dependency validation report
├── critical-path.md                         <-- Milestone critical path analysis
├── blocker-report.md                        <-- Active blockers and risk register
├── LEDGER_CORRECTION_REPORT.md              <-- Governance audit & correction log
├── requirements.txt                         <-- Clean Python dependencies
├── test.py                                  <-- Central test runner & QA engine
└── version.py                               <-- Central semantic versioning & milestone metadata
```

---

## 4. Migration Risks & Mitigations

### Risk 1: Asset Path Resolution in Ursina / Panda3D
- **Description:** Ursina searches `application.asset_folder`, which defaults to the current working directory of the executing script. In `Finals/Mineria.py`, textures are loaded via `load_texture('mineria_atlas.png')`. If assets are moved to `assets/` in root, running `Finals/Mineria.py` from within `Finals/` or from root without configured search paths would fail with missing texture errors.
- **Mitigation:** Retain `Finals/` as the runtime asset directory for Milestone A. Add `Finals/` to Ursina's `application.asset_folder` search path in `test.py` and `mineria/` modules so tests run cleanly from root without moving files.

### Risk 2: Split Module Imports (`sys.path` Desynchronization)
- **Description:** `Finals/Mineria.py` contains monolithic definitions while `mineria/` contains decoupled modules. Running tests from root requires both `/home/seannd/Code/GrafKom` and `/home/seannd/Code/GrafKom/Finals` to be present on `sys.path`.
- **Mitigation:** `test.py` and all entry points explicitly prepend `REPO_ROOT` and `FINALS_DIR` to `sys.path` on startup:
  ```python
  REPO_ROOT = Path(__file__).resolve().parent
  FINALS_DIR = REPO_ROOT / "Finals"
  if str(REPO_ROOT) not in sys.path:
      sys.path.insert(0, str(REPO_ROOT))
  if str(FINALS_DIR) not in sys.path:
      sys.path.insert(0, str(FINALS_DIR))
  ```

### Risk 3: Premature File Relocation Breaking Git History & Working Prototype
- **Description:** Moving `Finals/Mineria.py` or moving `Finals/mineria_atlas.png` right now violates the core constraint of this governance pass: *"Move no files during this step unless required to repair a broken import."*
- **Mitigation:** Zero files are moved in this pass. File migration will occur as a controlled, dedicated refactoring batch in Milestone B only after `mineria/main.py` is fully operational and verified by regression tests.
