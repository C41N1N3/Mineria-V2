"""
Mineria Entities & Combat Subsystem Package
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (ENTITY-001, COMBAT-001, CORE-003)
"""

from mineria.entities.combat import (
    calculate_damage_mitigation,
    calculate_knockback,
    CombatStats,
)

__all__ = [
    "calculate_damage_mitigation",
    "calculate_knockback",
    "CombatStats",
]
