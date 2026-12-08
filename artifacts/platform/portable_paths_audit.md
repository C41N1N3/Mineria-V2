# PLATFORM-006 Portable Paths Audit Report
**Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (PLATFORM-006)**
- **Generated:** 2026-10-22 22:19:37
- **Audit Status:** `PARTIAL PASS` (Status: `PARTIAL`)

## 1. Summary of Scan Results
| Scan Category | Result | Findings |
| :--- | :---: | :--- |
| **Symlink Inventory** | `WARNING` | 9 symlinks detected (local package symlinks in `Finals/`) |
| **Case Sensitivity Risk** | `PASS` | 0 case-collision conflicts across workspace |
| **Absolute Path Scan** | `PASS WITH WARNINGS` | 2 paths found (governance/reports only; runtime code clean) |
| **Path Separator Assumptions** | `PASS` | `pathlib.Path` standard consistently applied |
| **Isolated Package Imports** | `PASS` | `mineria` imports cleanly via `sys.path` |

## 2. Symlink Inventory Detail
The following filesystem symlinks are present in the workspace:
| Symlink Path | Target | Exists? | Directory? | Risk Assessment |
| :--- | :--- | :---: | :---: | :--- |
| `.venv` | `/home/seannd/Code/GrafKom/Finals/venv` | True | True | Non-portable Windows risk without developer mode |
| `Finals/ursina` | `/home/seannd/.local/lib/python3.14/site-packages/ursina` | True | True | Non-portable Windows risk without developer mode |
| `Finals/perlin_noise` | `/home/seannd/.local/lib/python3.14/site-packages/perlin_noise` | True | True | Non-portable Windows risk without developer mode |
| `Finals/venv/lib64` | `lib` | True | True | Non-portable Windows risk without developer mode |
| `Finals/reference/MinecraftSource` | `/home/seannd/Code/GrafKom/Finals/reference/DecompilerMC/src/1.14.4/client/net/minecraft` | True | True | Non-portable Windows risk without developer mode |
| `Finals/venv/bin/python3` | `/usr/bin/python3` | True | False | Non-portable Windows risk without developer mode |
| `Finals/venv/bin/python` | `python3` | True | False | Non-portable Windows risk without developer mode |
| `Finals/venv/bin/python3.14` | `python3` | True | False | Non-portable Windows risk without developer mode |
| `Finals/venv/bin/𝜋thon` | `python3` | True | False | Non-portable Windows risk without developer mode |

## 3. Governance Verdict for PLATFORM-006
- **Status:** `PARTIAL`
- **Verification:** `PARTIAL PASS`
- **Blockers to COMPLETE/PASS:** Local package symlinks in `Finals/` (`ursina`, `perlin_noise`) must be replaced with genuine environment wheel installations via `pip install -r requirements.txt`, and cross-platform path resolution must be verified on native Windows runner.