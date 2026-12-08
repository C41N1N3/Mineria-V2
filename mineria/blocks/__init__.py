"""
Mineria Block Registry Subsystem Package
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (BLOCK-001, MESH-006, CORE-003)
"""

from mineria.blocks.registry import (
    BLOCK_TEXTURES,
    BLOCK_LIST,
    BLOCK_PROPERTIES,
    BLOCK_UVS,
    DEFAULT_BLOCK_UVS,
    FACE_COLORS,
    get_face_uvs,
)

__all__ = [
    "BLOCK_TEXTURES",
    "BLOCK_LIST",
    "BLOCK_PROPERTIES",
    "BLOCK_UVS",
    "DEFAULT_BLOCK_UVS",
    "FACE_COLORS",
    "get_face_uvs",
]
