"""
Mineria Block Registry & Texture Atlas Mapping Subsystem
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (BLOCK-001, MESH-004, MESH-006, CORE-003)

Defines canonical block types, texture atlas coordinates, precomputed UV caches with
half-texel bleed padding, and directional face occlusion shading tables.
"""

from typing import Dict, List, Tuple, Any

# Pure Python lightweight data types for headless, offline, and pure CPU operations
class Vec2:
    __slots__ = ('x', 'y')
    def __init__(self, x=0.0, y=0.0):
        self.x = float(x)
        self.y = float(y)
    def __getitem__(self, idx):
        return (self.x, self.y)[idx]
    def __len__(self):
        return 2
    def __repr__(self):
        return f"Vec2({self.x}, {self.y})"
    def __eq__(self, other):
        if hasattr(other, '__getitem__') and len(other) == 2:
            return self.x == other[0] and self.y == other[1]
        return False

class Color:
    __slots__ = ('r', 'g', 'b', 'a')
    def __init__(self, r=1.0, g=1.0, b=1.0, a=1.0):
        self.r = float(r)
        self.g = float(g)
        self.b = float(b)
        self.a = float(a)
    def __getitem__(self, idx):
        return (self.r, self.g, self.b, self.a)[idx]
    def __len__(self):
        return 4
    def __repr__(self):
        return f"Color({self.r}, {self.g}, {self.b}, {self.a})"
    def __eq__(self, other):
        if hasattr(other, '__getitem__') and len(other) >= 4:
            return self.r == other[0] and self.g == other[1] and self.b == other[2] and self.a == other[3]
        return False

class _ColorFactory:
    @staticmethod
    def rgba(r, g, b, a=1.0):
        return Color(r, g, b, a)

color = _ColorFactory()


# Atlas layout: 4x4 grid (16 cells)
ATLAS_COLUMNS = 4
ATLAS_ROWS = 4
ATLAS_CELL_SIZE = 1.0 / ATLAS_COLUMNS
UV_PADDING = 0.003  # Half-texel inset to prevent atlas bleeding across mip levels

BLOCK_TEXTURES: Dict[str, Dict[str, Tuple[int, int]]] = {
    'grass':       {'top': (1, 0), 'bottom': (0, 1), 'side': (0, 0)},
    'dirt':        {'top': (0, 1), 'bottom': (0, 1), 'side': (0, 1)},
    'stone':       {'top': (2, 1), 'bottom': (2, 1), 'side': (2, 1)},
    'cobblestone': {'top': (2, 3), 'bottom': (2, 3), 'side': (2, 3)},
    'wood':        {'top': (3, 1), 'bottom': (3, 1), 'side': (3, 0)},
    'leaves':      {'top': (0, 2), 'bottom': (0, 2), 'side': (0, 2)},
    'planks':      {'top': (3, 3), 'bottom': (3, 3), 'side': (3, 3)},
    'sand':        {'top': (1, 1), 'bottom': (1, 1), 'side': (1, 1)},
    'brick':       {'top': (2, 0), 'bottom': (2, 0), 'side': (2, 0)},
    'coal_ore':    {'top': (1, 2), 'bottom': (1, 2), 'side': (1, 2)},
    'iron_ore':    {'top': (2, 2), 'bottom': (2, 2), 'side': (2, 2)},
    'gold_ore':    {'top': (3, 2), 'bottom': (3, 2), 'side': (3, 2)},
    'diamond_ore': {'top': (0, 3), 'bottom': (0, 3), 'side': (0, 3)},
    'bedrock':     {'top': (1, 3), 'bottom': (1, 3), 'side': (1, 3)},
}

BLOCK_LIST: List[str] = [
    'grass', 'dirt', 'stone', 'cobblestone', 'wood',
    'leaves', 'planks', 'sand', 'coal_ore', 'iron_ore', 'diamond_ore'
]

BLOCK_PROPERTIES: Dict[str, Dict[str, Any]] = {
    'grass':       {'hardness': 0.6, 'solid': True, 'transparent': False, 'drop': 'dirt'},
    'dirt':        {'hardness': 0.5, 'solid': True, 'transparent': False, 'drop': 'dirt'},
    'stone':       {'hardness': 1.5, 'solid': True, 'transparent': False, 'drop': 'cobblestone'},
    'cobblestone': {'hardness': 2.0, 'solid': True, 'transparent': False, 'drop': 'cobblestone'},
    'wood':        {'hardness': 2.0, 'solid': True, 'transparent': False, 'drop': 'wood'},
    'leaves':      {'hardness': 0.2, 'solid': True, 'transparent': True,  'drop': 'sapling'},
    'planks':      {'hardness': 2.0, 'solid': True, 'transparent': False, 'drop': 'planks'},
    'sand':        {'hardness': 0.5, 'solid': True, 'transparent': False, 'drop': 'sand'},
    'brick':       {'hardness': 2.0, 'solid': True, 'transparent': False, 'drop': 'brick'},
    'coal_ore':    {'hardness': 3.0, 'solid': True, 'transparent': False, 'drop': 'coal'},
    'iron_ore':    {'hardness': 3.0, 'solid': True, 'transparent': False, 'drop': 'iron_ore'},
    'gold_ore':    {'hardness': 3.0, 'solid': True, 'transparent': False, 'drop': 'gold_ore'},
    'diamond_ore': {'hardness': 3.0, 'solid': True, 'transparent': False, 'drop': 'diamond'},
    'bedrock':     {'hardness': -1.0, 'solid': True, 'transparent': False, 'drop': None},
}


def get_face_uvs(col: int, row: int, s: float = ATLAS_CELL_SIZE, pad: float = UV_PADDING) -> List[Any]:
    """
    Computes UV coordinates for quad vertices with half-texel padding to eliminate texture bleeding.
    """
    u0, v0 = col * s + pad, row * s + pad
    u1, v1 = (col + 1) * s - pad, (row + 1) * s - pad
    return [Vec2(u0, v0), Vec2(u1, v0), Vec2(u1, v1), Vec2(u0, v1)]


# Precomputed UV cache for all block types & orientations (5x faster meshing)
BLOCK_UVS: Dict[str, Dict[str, List[Any]]] = {}
for b_name, faces in BLOCK_TEXTURES.items():
    BLOCK_UVS[b_name] = {
        'top': get_face_uvs(*faces['top']),
        'bottom': get_face_uvs(*faces['bottom']),
        'side': get_face_uvs(*faces['side']),
    }

DEFAULT_BLOCK_UVS = BLOCK_UVS['stone']

# Precomputed face shading colors (ambient directional occlusion)
FACE_COLORS: Dict[str, List[Any]] = {
    'top': [color.rgba(1.0, 1.0, 1.0, 1.0)] * 4,
    'bottom': [color.rgba(0.55, 0.55, 0.55, 1.0)] * 4,
    'side_x': [color.rgba(0.72, 0.72, 0.72, 1.0)] * 4,
    'side_z': [color.rgba(0.85, 0.85, 0.85, 1.0)] * 4,
}
