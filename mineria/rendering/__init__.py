"""
Mineria Rendering & Mesh Construction Package
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (MESH-001, MESH-017)
"""

from mineria.rendering.mesh_builder import (
    ChunkMeshData,
    PackedChunkMesh,
    PackedVertexView,
    build_chunk_mesh_buffers,
    build_chunk_mesh_data,
    build_chunk_mesh_from_storage,
    build_chunk_mesh_greedy,
    extract_mesh_buffers,
)
from mineria.rendering.atlas_shader import (
    create_voxel_tiling_shader,
    load_atlas_texture_array,
    tile_layer_index,
)

__all__ = [
    "ChunkMeshData",
    "PackedChunkMesh",
    "PackedVertexView",
    "build_chunk_mesh_buffers",
    "build_chunk_mesh_data",
    "build_chunk_mesh_from_storage",
    "build_chunk_mesh_greedy",
    "extract_mesh_buffers",
    "create_voxel_tiling_shader",
    "load_atlas_texture_array",
    "tile_layer_index",
]
