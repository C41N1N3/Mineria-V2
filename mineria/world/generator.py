"""
Mineria Deterministic World Generator (Biomes, Caves & Ore Veins)
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (GEN-001, GEN-002, GEN-004, GEN-006, GEN-007, GEN-013, GEN-015)

Pure-Python headless chunk generator built on FastPerlin2D and ChunkStore:
- Stable seeded generation + explicit GENERATOR_VERSION metadata
- Smooth biome-blended heightmaps (Plains, Oak Forest, Desert, Rocky Mountains)
- Orthogonal ridge-noise 3D cave tunnels strictly above bedrock
- Deterministic per-chunk clustered ore veins (coal, iron, gold, diamond)
- Biome-gated oak trees with cross-chunk neighbor notification
"""

from dataclasses import dataclass
import math
import random
from typing import Any, Dict, List, Set, Tuple

from mineria.world.biomes import BiomeSpec, ClimateSampler
from mineria.world.chunk_storage import (
    AIR_ID,
    BLOCK_TO_ID,
    CHUNK_SIZE,
    ChunkColumn,
    ChunkStore,
)
from mineria.world.coordinates import get_chunk_coord
from mineria.world.noise import FastPerlin2D

GENERATOR_VERSION: str = "2.0.0"
BEDROCK_Y: int = -8

_ID_STONE = BLOCK_TO_ID["stone"]
_ID_BEDROCK = BLOCK_TO_ID["bedrock"]
_ID_WOOD = BLOCK_TO_ID["wood"]
_ID_LEAVES = BLOCK_TO_ID["leaves"]


@dataclass(frozen=True, slots=True)
class OreVeinSpec:
    """Deterministic underground ore cluster configuration (GEN-015)."""

    block_name: str
    min_y: int
    max_y: int
    veins_per_chunk: int
    vein_size: int
    salt: int


ORE_VEIN_SPECS: Tuple[OreVeinSpec, ...] = (
    OreVeinSpec("coal_ore", min_y=-7, max_y=16, veins_per_chunk=10, vein_size=7, salt=0x1101),
    OreVeinSpec("iron_ore", min_y=-7, max_y=4, veins_per_chunk=8, vein_size=5, salt=0x2202),
    OreVeinSpec("gold_ore", min_y=-7, max_y=-2, veins_per_chunk=4, vein_size=4, salt=0x3303),
    OreVeinSpec("diamond_ore", min_y=-7, max_y=-5, veins_per_chunk=3, vein_size=3, salt=0x4404),
)

_NEIGHBOR_STEPS: Tuple[Tuple[int, int, int], ...] = (
    (1, 0, 0), (-1, 0, 0),
    (0, 1, 0), (0, -1, 0),
    (0, 0, 1), (0, 0, -1),
)


def _chunk_seed(world_seed: int, cx: int, cz: int, salt: int) -> int:
    return (
        (world_seed * 0x9E3779B97F4A7C15)
        ^ (cx * 0xBF58476D1CE4E5B9)
        ^ (cz * 0x94D049BB133111EB)
        ^ salt
    ) & 0xFFFFFFFFFFFFFFFF


class WorldGenerator:
    """Pure-Python deterministic chunk terrain, biome, cave, and ore generator."""

    __slots__ = (
        "seed",
        "generator_version",
        "enable_caves",
        "enable_ores",
        "enable_trees",
        "climate",
        "_noise_base",
        "_noise_detail",
        "_tree_noise",
        "_cave_a",
        "_cave_b",
        "_height_cache",
        "_biome_cache",
    )

    def __init__(
        self,
        seed: int,
        *,
        enable_caves: bool = True,
        enable_ores: bool = True,
        enable_trees: bool = True,
    ) -> None:
        self.seed: int = int(seed)
        self.generator_version: str = GENERATOR_VERSION
        self.enable_caves: bool = enable_caves
        self.enable_ores: bool = enable_ores
        self.enable_trees: bool = enable_trees

        self.climate = ClimateSampler(self.seed)
        self._noise_base = FastPerlin2D(octaves=2.0, seed=self.seed)
        self._noise_detail = FastPerlin2D(octaves=4.0, seed=self.seed + 1)
        self._tree_noise = FastPerlin2D(octaves=2.0, seed=self.seed + 2)
        self._cave_a = FastPerlin2D(octaves=1.0, seed=self.seed ^ 0xC47E)
        self._cave_b = FastPerlin2D(octaves=1.0, seed=self.seed ^ 0xA1E5)

        self._height_cache: Dict[Tuple[int, int], int] = {}
        self._biome_cache: Dict[Tuple[int, int], BiomeSpec] = {}

    def metadata_dict(self) -> Dict[str, Any]:
        """Returns seed and generator version metadata for WorldMetadata (GEN-001, GEN-002)."""
        return {
            "seed": self.seed,
            "generator_version": self.generator_version,
        }

    def get_biome(self, x: int, z: int) -> BiomeSpec:
        key = (x, z)
        biome = self._biome_cache.get(key)
        if biome is None:
            biome = self.climate.select_biome(x, z)
            self._biome_cache[key] = biome
        return biome

    def get_height(self, x: int, z: int) -> int:
        """Computes a smooth biome-blended integer terrain surface height at (x, z) (GEN-004)."""
        key = (x, z)
        cached = self._height_cache.get(key)
        if cached is not None:
            return cached

        # 5-point cross blend smooths elevation across biome borders without cliffs
        b0 = self.get_biome(x, z)
        b1 = self.get_biome(x + 4, z)
        b2 = self.get_biome(x - 4, z)
        b3 = self.get_biome(x, z + 4)
        b4 = self.get_biome(x, z - 4)

        base_h = (b0.base_height * 2.0 + b1.base_height + b2.base_height + b3.base_height + b4.base_height) / 6.0
        amp_h = (b0.height_amplitude * 2.0 + b1.height_amplitude + b2.height_amplitude + b3.height_amplitude + b4.height_amplitude) / 6.0
        det_h = (b0.detail_amplitude * 2.0 + b1.detail_amplitude + b2.detail_amplitude + b3.detail_amplitude + b4.detail_amplitude) / 6.0

        n_base = self._noise_base.noise2d(x / 48.0, z / 48.0) * amp_h
        n_det = self._noise_detail.noise2d(x / 18.0, z / 18.0) * det_h
        h = max(BEDROCK_Y + 4, min(36, int(math.floor(base_h + n_base + n_det))))
        self._height_cache[key] = h
        return h

    def is_cave(self, x: int, y: int, z: int, surface_y: int) -> bool:
        """
        Evaluates orthogonal ridge-noise cave carving at (x, y, z) (GEN-013).
        Strictly preserves bedrock (y <= BEDROCK_Y) and a 2-block surface crust.
        """
        if not self.enable_caves:
            return False
        if y <= BEDROCK_Y or y >= surface_y - 1:
            return False
        # Intersect two orthogonal ridge bands to carve winding 3D tunnels in pure Python
        n1 = self._cave_a.noise2d((x + y * 0.75) / 14.0, (z - y * 0.45) / 14.0)
        if abs(n1) > 0.095:
            return False
        n2 = self._cave_b.noise2d((z + y * 0.65) / 14.0, (x + y * 0.35) / 14.0)
        return abs(n2) <= 0.095

    def _carve_ore_veins(
        self,
        cx: int,
        cz: int,
        col: ChunkColumn,
        heights: List[int],
    ) -> None:
        """Places deterministic multi-block ore clusters into solid stone (GEN-015)."""
        col_get = col.get_local
        col_set = col.set_local

        for spec in ORE_VEIN_SPECS:
            ore_id = BLOCK_TO_ID[spec.block_name]
            rng = random.Random(_chunk_seed(self.seed, cx, cz, spec.salt))
            for _ in range(spec.veins_per_chunk):
                lx = rng.randrange(CHUNK_SIZE)
                lz = rng.randrange(CHUNK_SIZE)
                max_valid_y = min(spec.max_y, heights[(lz << 4) | lx] - 3)
                if max_valid_y < spec.min_y:
                    continue
                y = rng.randint(spec.min_y, max_valid_y)

                # Random-walk blob inside chunk bounds (order-independent)
                for _step in range(spec.vein_size):
                    if col_get(lx, y, lz) == _ID_STONE:
                        col_set(lx, y, lz, ore_id)
                    dx, dy, dz = _NEIGHBOR_STEPS[rng.randrange(6)]
                    nx = lx + dx
                    ny = y + dy
                    nz = lz + dz
                    if 0 <= nx < CHUNK_SIZE and 0 <= nz < CHUNK_SIZE and spec.min_y <= ny <= max_valid_y:
                        lx, y, lz = nx, ny, nz

    def generate_chunk(self, cx: int, cz: int, store: ChunkStore) -> Set[Tuple[int, int]]:
        """
        Generates terrain, biomes, caves, ore veins, and oak trees for chunk (cx, cz).
        Returns the set of neighboring chunk coordinates touched by cross-chunk tree canopies.
        """
        touched_neighbors: Set[Tuple[int, int]] = set()
        col = store.get_or_create_column(cx, cz)
        col_set = col.set_local
        get_bid = store.get_block_id

        x_start = cx * CHUNK_SIZE
        z_start = cz * CHUNK_SIZE
        heights = [0] * (CHUNK_SIZE * CHUNK_SIZE)
        tree_candidates: List[Tuple[int, int, int, int, int, int]] = []

        # Pass 1: Surface, subsurface, bedrock, underground stone, and caves
        for lz in range(CHUNK_SIZE):
            z = z_start + lz
            row_off = lz << 4
            for lx in range(CHUNK_SIZE):
                x = x_start + lx
                biome = self.get_biome(x, z)
                h = self.get_height(x, z)
                heights[row_off | lx] = h

                surf_id = BLOCK_TO_ID[biome.surface_block]
                sub_id = BLOCK_TO_ID[biome.subsurface_block]
                sub_depth = biome.subsurface_depth

                col_set(lx, BEDROCK_Y, lz, _ID_BEDROCK)
                col_set(lx, h, lz, surf_id)
                for d in range(1, sub_depth + 1):
                    sy = h - d
                    if sy > BEDROCK_Y:
                        col_set(lx, sy, lz, sub_id)

                stone_top = h - sub_depth
                for y in range(BEDROCK_Y + 1, stone_top):
                    if not self.is_cave(x, y, z, h):
                        col_set(lx, y, lz, _ID_STONE)

                if (
                    self.enable_trees
                    and biome.tree_threshold < 1.0
                    and (x % 6 == 0 and z % 6 == 0)
                    and self._tree_noise.noise2d((x + 3.0) / 12.0, (z + 3.0) / 12.0) > biome.tree_threshold
                ):
                    tree_candidates.append((lx, lz, x, z, h, biome.trunk_height))

        # Pass 2: Clustered underground ore veins
        if self.enable_ores:
            self._carve_ore_veins(cx, cz, col, heights)

        # Pass 3: Biome-gated oak trees
        if tree_candidates:
            def _place_leaf(bx: int, by: int, bz: int) -> None:
                if get_bid(bx, by, bz) == AIR_ID:
                    store.set_block(bx, by, bz, "leaves")
                    nc = get_chunk_coord(bx, bz)
                    if nc != (cx, cz):
                        touched_neighbors.add(nc)

            for lx, lz, x, z, h, trunk_h in tree_candidates:
                for th in range(1, trunk_h + 1):
                    col_set(lx, h + th, lz, _ID_WOOD)
                top_y = h + trunk_h
                for ox in range(-2, 3):
                    for oz in range(-2, 3):
                        for ly in range(top_y - 1, top_y + 1):
                            if abs(ox) == 2 and abs(oz) == 2:
                                continue
                            _place_leaf(x + ox, ly, z + oz)
                for ox in range(-1, 2):
                    for oz in range(-1, 2):
                        _place_leaf(x + ox, top_y + 1, z + oz)
                col_set(lx, top_y + 2, lz, _ID_LEAVES)

        return touched_neighbors