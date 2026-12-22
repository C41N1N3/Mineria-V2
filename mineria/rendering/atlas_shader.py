"""
Mineria Texture2DArray Loader & GLSL Tiling Shader for Greedy Voxel Meshes
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (MESH-001, MESH-006, MESH-017)

Slices the 4x4 block texture atlas into a 16-layer Texture2DArray with hardware
WM_repeat so greedy-merged W x H quads tile cleanly with zero atlas bleeding.
Supports optional live ``u_sky_ambient`` uniform for smooth day/night/weather
tinting without re-meshing chunks (defaults safely to 1.0 when unset).
"""

from pathlib import Path
from typing import Any

ATLAS_COLS = 4
ATLAS_ROWS = 4

VOXEL_TILING_VERT_GLSL = """#version 130
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelViewMatrix;
in vec4 p3d_Vertex;
in vec4 p3d_Color;
in vec3 p3d_MultiTexCoord0;
out vec4 v_color;
out vec3 v_uv;
out float v_eye_dist;

void main() {
    vec4 eye_pos = p3d_ModelViewMatrix * p3d_Vertex;
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
    v_color = p3d_Color;
    v_uv = p3d_MultiTexCoord0;
    v_eye_dist = length(eye_pos.xyz);
}
"""

VOXEL_TILING_FRAG_GLSL = """#version 130
uniform sampler2DArray p3d_Texture0;
uniform float u_sky_ambient;
uniform struct {
    vec4 color;
    float density;
    float start;
    float end;
    float scale;
} p3d_Fog;

in vec4 v_color;
in vec3 v_uv;
in float v_eye_dist;
out vec4 fragColor;

void main() {
    float amb = (u_sky_ambient > 0.001) ? u_sky_ambient : 1.0;
    vec4 texel = texture(p3d_Texture0, v_uv) * vec4(v_color.rgb * amb, v_color.a);
    float fog_factor = clamp((p3d_Fog.end - v_eye_dist) * p3d_Fog.scale, 0.0, 1.0);
    vec3 final_rgb = mix(p3d_Fog.color.rgb, texel.rgb, fog_factor);
    fragColor = vec4(final_rgb, texel.a);
}
"""


def tile_layer_index(col: int, row: int) -> float:
    """Maps a (col, row) cell in the 4x4 atlas to its 2D texture array layer index."""
    return float(row * ATLAS_COLS + col)


def load_atlas_texture_array(atlas_path: Path) -> Any:
    """Slices a 4x4 grid atlas PNG into a 16-layer Panda3D Texture2DArray."""
    import panda3d.core as p3d

    img = p3d.PNMImage()
    if not img.read(p3d.Filename.from_os_specific(str(atlas_path))):
        return None

    tile_w = img.get_x_size() // ATLAS_COLS
    tile_h = img.get_y_size() // ATLAS_ROWS
    layer_count = ATLAS_COLS * ATLAS_ROWS

    tex = p3d.Texture("mineria_tile_array")
    tex.setup_2d_texture_array(
        tile_w,
        tile_h,
        layer_count,
        p3d.Texture.T_unsigned_byte,
        p3d.Texture.F_rgba,
    )
    for row in range(ATLAS_ROWS):
        src_y = (ATLAS_ROWS - 1 - row) * tile_h
        for col in range(ATLAS_COLS):
            tile = p3d.PNMImage(tile_w, tile_h, 4)
            tile.copy_sub_image(img, 0, 0, col * tile_w, src_y, tile_w, tile_h)
            tex.load(tile, row * ATLAS_COLS + col, 0)

    tex.set_magfilter(p3d.SamplerState.FT_nearest)
    tex.set_minfilter(p3d.SamplerState.FT_nearest)
    tex.set_wrap_u(p3d.SamplerState.WM_repeat)
    tex.set_wrap_v(p3d.SamplerState.WM_repeat)
    return tex


def create_voxel_tiling_shader() -> Any:
    """Compiles the GLSL 2D-texture-array tiling + linear fog + live ambient shader."""
    import panda3d.core as p3d

    return p3d.Shader.make(
        p3d.Shader.SL_GLSL,
        VOXEL_TILING_VERT_GLSL,
        VOXEL_TILING_FRAG_GLSL,
    )