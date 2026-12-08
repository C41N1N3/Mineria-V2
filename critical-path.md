# Mineria Critical Path Analysis
**Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (Section 19)**
- **Generated:** 2026-10-22 22:34:03
- **Milestone A Target:** Academic Final Project Release

## Milestone A Primary Critical Path
The longest sequence of dependent uncompleted features governing the completion of Milestone A:

```mermaid
graph TD
    CORE001["CORE-001: Clean project installation (PARTIAL)"] --> CORE003["CORE-003: Modular project architecture (PARTIAL)"]
    CORE003 --> MESH001["MESH-001: Chunk mesh batching (READY NOW)"]
    MESH001 --> MESH017["MESH-017: Pure CPU chunk mesh-data builder (READY AFTER)"]
    MESH017 --> GEN001["GEN-001: Stable world seed"]
    GEN001 --> WORLD002["WORLD-002: Correct negative chunk coordinates"]
    WORLD002 --> MILESTONE_A["Milestone A: Academic Final-Project Gate"]
    style CORE001 fill:#FF9800,stroke:#F57C00,color:#fff
    style CORE003 fill:#FF9800,stroke:#F57C00,color:#fff
    style MESH001 fill:#2196F3,stroke:#1976D2,color:#fff
    style MESH017 fill:#03A9F4,stroke:#0288D1,color:#fff
    style MILESTONE_A fill:#9C27B0,stroke:#7B1FA2,color:#fff
```

## Critical Path Steps Detail
| Sequence | Feature ID | Canonical Name | Priority | Effort | Status | Unblocking Power |
| :---: | :--- | :--- | :---: | :---: | :---: | :--- |
| 1 | **`CORE-003`** | Modular project architecture | `P1 HIGH` | `XL` | `PARTIAL` | Unblocks core architecture across all subsystems |
| 2 | **`MESH-001`** | Chunk mesh batching | `P1 HIGH` | `M` | `READY NOW` | Unblocks MESH-002, MESH-017, CULL-001 |
| 3 | **`MESH-017`** | Pure CPU chunk mesh-data builder | `P1 HIGH` | `M` | `NOT STARTED` | Unblocks MESH-015, MESH-016, GEN-001, PERF-001 |
| 4 | **`GEN-001`** | Stable world seed | `P1 HIGH` | `M` | `PARTIAL` | Unblocks GEN-004, GEN-007, GEN-015 |
| 5 | **`WORLD-002`** | Correct negative chunk coordinates | `P1 HIGH` | `S` | `PARTIAL` | Unblocks world exploration and dynamic boundary crossing |

## Parallel Secondary Tracks
1. **Collision & Movement Track:**
   - `PHYS-001` (First-person movement) --> `PHYS-003` (Wall sliding) --> `PHYS-006` (Head collision).
2. **Combat & Entity Track:**
   - `COMBAT-001/002` (Melee damage, Defense mitigation) --> `COMBAT-004` (Invulnerability frames) --> `AI-001` (Base entity architecture) --> `AI-008` (Spawn tables).