# Mineria Asset Provenance & Legal Inventory

**Governing Policy:** MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (Section 7, LEGAL-003, LEGAL-005)  
**Date:** 2026-12-08  
**Status:** AUDITED  

---

## 1. Primary Game Visual Assets

| Asset Path | Type | Dimensions | Origin & Author | License / Status | Public Release Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `mineria_atlas.png` | PNG (RGBA) | 256x256 px | Independently authored for Mineria | Original / Approved | **APPROVED** | 4x4 grid of 64x64 pixel block textures (Grass, Dirt, Stone, Cobblestone, Wood, Leaves, Planks, Sand, Bricks, Ores, Bedrock), sliced at runtime into a 16-layer `Texture2DArray` for greedy meshing. |
| `texture.png` | PNG (RGBA) | 64x64 px | Legacy external reference texture | Unverified third-party | **REMOVED FROM RUNTIME & GIT (`LEGAL-005`)** | Runtime fallback removed from `Mineria.py` and excluded from Git via `.gitignore` (not distributed in `Mineria-V2`). Final `LEGAL-003` human signoff pending. |

---

## 2. Platform & Path Audit (PLATFORM-006)

| Target Path | Type | Destination | Portability Impact | Remediation Action |
| :--- | :--- | :--- | :--- | :--- |
| `perlin_noise` (removed) | Obsolete symlink | Formerly `/home/seannd/.local/lib/python3.14/site-packages/perlin_noise` | Machine-specific absolute path; broke portability | Removed in Step 0; packages resolve cleanly via `venv` and standard `sys.path`. |
| `ursina` (removed) | Obsolete symlink | Formerly `/home/seannd/.local/lib/python3.14/site-packages/ursina` | Machine-specific absolute path; broke portability | Removed in Step 0; packages resolve cleanly via `venv` and standard `sys.path`. |

---

## 3. Reference Material & Source Code Exclusion (LEGAL-001, LEGAL-002)

| Directory / File | Contents | Clean-Room Status | Distribution Restriction |
| :--- | :--- | :--- | :--- |
| `reference/DecompilerMC/` | Decompiled Java reference code | Conceptual study only | **EXCLUDED FROM DISTRIBUTION** — Excluded via `.gitignore`; never committed or packaged. |
| `reference/Minecraft-master/` | Reference source files | Conceptual study only | **EXCLUDED FROM DISTRIBUTION** — Excluded via `.gitignore`; never committed or packaged. |
| `reference/TerrariaSource/` | Decompiled Terraria C# reference code | Conceptual study only | **EXCLUDED FROM DISTRIBUTION** — Excluded via `.gitignore`; never committed or packaged. |
| `reference/reference.txt` | URLs & optimization literature | Educational / Literature | Excluded from Git distribution via `reference/` ignore rule. |

---

## 4. Verification & Sign-off

- [x] Initial asset inventory compiled.
- [x] Fallback `texture.png` removed from `Mineria.py` and excluded from `Mineria-V2` Git history (`LEGAL-005`).
- [x] Project `LICENSE` (MIT, `LEGAL-001`) and `THIRD_PARTY_NOTICES.md` (`LEGAL-002`) added to repository root.
- [x] Machine-specific symlinks (`ursina`, `perlin_noise`) removed (`PLATFORM-006`).
- [x] Reference directories excluded via `.gitignore` (`LEGAL-001`, `LEGAL-004`).
- [ ] Final human signoff recorded for `LEGAL-003`.
