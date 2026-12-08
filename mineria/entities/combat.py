"""
Mineria Terraria-Style Combat & Damage Mechanics
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (COMBAT-001, COMBAT-002, COMBAT-003, CORE-003)

Implements canonical Terraria defense mitigation formulas, invincibility ticks, and knockback vector physics.
"""

import math
from dataclasses import dataclass
from typing import Tuple

@dataclass
class CombatStats:
    max_hp: int
    current_hp: int
    defense: int
    base_damage: int
    knockback_resist: float = 0.0  # [0.0 = no resistance, 1.0 = completely immune]
    invincible_frames: int = 0


def calculate_damage_mitigation(raw_damage: int, defense: int, defense_factor: float = 0.5, minimum_damage: int = 1) -> int:
    """
    Standard Terraria Damage Mitigation Formula:
        mitigated = max(minimum_damage, raw_damage - floor(defense * defense_factor))
        
    In Normal mode, defense_factor is 0.5 (1 point of defense mitigates 0.5 damage).
    In Expert mode, defense_factor is 0.75; in Master mode, 1.0.
    """
    reduction = math.floor(defense * defense_factor)
    return max(minimum_damage, int(raw_damage - reduction))


def calculate_knockback(
    direction: Tuple[float, float, float],
    force: float,
    knockback_resist: float
) -> Tuple[float, float, float]:
    """
    Calculates 3D impulse vector factoring in target knockback resistance.
    """
    effective_factor = max(0.0, 1.0 - knockback_resist)
    dx, dy, dz = direction
    mag = math.sqrt(dx * dx + dy * dy + dz * dz)
    if mag == 0:
        return (0.0, 0.0, 0.0)
    scale = (force * effective_factor) / mag
    return (dx * scale, dy * scale, dz * scale)
