"""
Mineria Physics & Spatial Traversal Subsystem Package
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (PHYS-001, RAY-001, CORE-003)
"""

from mineria.physics.collision import (
    VoxelBodyStepResult,
    compute_fall_damage,
    has_ground_support,
    is_aabb_colliding,
    should_mob_jump_obstacle,
    step_voxel_body,
    sweep_axis_x,
    sweep_axis_y,
    sweep_axis_z,
)
from mineria.physics.raycast import set_default_world, voxel_raycast

__all__ = [
    "VoxelBodyStepResult",
    "compute_fall_damage",
    "has_ground_support",
    "is_aabb_colliding",
    "set_default_world",
    "should_mob_jump_obstacle",
    "step_voxel_body",
    "sweep_axis_x",
    "sweep_axis_y",
    "sweep_axis_z",
    "voxel_raycast",
]