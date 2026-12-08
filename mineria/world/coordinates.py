"""
Mineria World Coordinate & Chunk Partitioning Math
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (WORLD-001, CORE-003)

Provides robust chunk coordinate floor-division and boundary calculations
guaranteeing seamless positive and negative spatial index continuity.
"""

import math
from typing import Tuple, List

# Standard voxel chunk horizontal dimension (16x16 blocks)
CHUNK_SIZE: int = 16


def get_chunk_coord(x: float, z: float) -> Tuple[int, int]:
    """
    Converts continuous world space (x, z) coordinates to discrete chunk coordinates (cx, cz).
    Uses strict math.floor division to ensure symmetry and continuous indexing across negative space.
    
    Examples:
        get_chunk_coord(0, 0) -> (0, 0)
        get_chunk_coord(15.9, 15.9) -> (0, 0)
        get_chunk_coord(16.0, 0) -> (1, 0)
        get_chunk_coord(-0.1, -0.1) -> (-1, -1)
        get_chunk_coord(-16.0, -16.0) -> (-1, -1)
        get_chunk_coord(-16.1, 0) -> (-2, 0)
    """
    return (int(math.floor(x / CHUNK_SIZE)), int(math.floor(z / CHUNK_SIZE)))


def chunk_to_world_bounds(cx: int, cz: int) -> Tuple[int, int, int, int]:
    """
    Returns the inclusive-exclusive world coordinate bounds [x_min, x_max, z_min, z_max] for chunk (cx, cz).
    """
    x_min = cx * CHUNK_SIZE
    x_max = x_min + CHUNK_SIZE
    z_min = cz * CHUNK_SIZE
    z_max = z_min + CHUNK_SIZE
    return (x_min, x_max, z_min, z_max)


def world_to_local_coord(x: float, z: float) -> Tuple[int, int]:
    """
    Converts continuous world coordinate to local [0, CHUNK_SIZE - 1] voxel index within its chunk.
    """
    cx, cz = get_chunk_coord(x, z)
    lx = int(math.floor(x)) - (cx * CHUNK_SIZE)
    lz = int(math.floor(z)) - (cz * CHUNK_SIZE)
    return (lx, lz)


def get_neighbor_chunk_coords(cx: int, cz: int, radius: int = 1) -> List[Tuple[int, int]]:
    """
    Returns a list of chunk coordinates within the specified Chebyshev radius around (cx, cz).
    """
    neighbors = []
    for dx in range(-radius, radius + 1):
        for dz in range(-radius, radius + 1):
            neighbors.append((cx + dx, cz + dz))
    return neighbors
