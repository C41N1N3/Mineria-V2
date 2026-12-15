"""
Mineria Biome Registry & Deterministic Climate Fields
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (REG-006, GEN-005, GEN-006, GEN-007)

Pure-Python headless biome definitions and 2D climate sampling built on FastPerlin2D.
Uses only blocks registered in mineria.blocks.registry / mineria_atlas.png.
"""

from dataclasses import dataclass
from typing import Dict, Tuple

from mineria.world.noise import FastPerlin2D


@dataclass(frozen=True, slots=True)
class BiomeSpec:
    """Immutable biome terrain, surface, and vegetation configuration (GEN-006, GEN-007)."""

    biome_id: str
    display_name: str
    surface_block: str
    subsurface_block: str
    subsurface_depth: int
    base_height: float
    height_amplitude: float
    detail_amplitude: float
    tree_threshold: float
    trunk_height: int = 4


BIOME_REGISTRY: Dict[str, BiomeSpec] = {
    spec.biome_id: spec
    for spec in (
        BiomeSpec(
            biome_id="plains",
            display_name="Plains",
            surface_block="grass",
            subsurface_block="dirt",
            subsurface_depth=2,
            base_height=6.0,
            height_amplitude=5.0,
            detail_amplitude=2.0,
            tree_threshold=0.28,
            trunk_height=4,
        ),
        BiomeSpec(
            biome_id="forest",
            display_name="Oak Forest",
            surface_block="grass",
            subsurface_block="dirt",
            subsurface_depth=2,
            base_height=7.0,
            height_amplitude=6.5,
            detail_amplitude=2.5,
            tree_threshold=0.05,
            trunk_height=5,
        ),
        BiomeSpec(
            biome_id="desert",
            display_name="Desert",
            surface_block="sand",
            subsurface_block="sand",
            subsurface_depth=3,
            base_height=5.0,
            height_amplitude=3.5,
            detail_amplitude=1.2,
            tree_threshold=2.0,  # No oak trees in desert
            trunk_height=4,
        ),
        BiomeSpec(
            biome_id="mountains",
            display_name="Rocky Mountains",
            surface_block="stone",
            subsurface_block="stone",
            subsurface_depth=1,
            base_height=11.0,
            height_amplitude=13.0,
            detail_amplitude=4.0,
            tree_threshold=2.0,  # No oak trees on rocky peaks
            trunk_height=4,
        ),
    )
}


def get_biome(biome_id: str) -> BiomeSpec:
    """Returns the BiomeSpec for `biome_id`, raising KeyError if unknown."""
    spec = BIOME_REGISTRY.get(biome_id)
    if spec is None:
        raise KeyError(f"Unknown biome_id: {biome_id!r}")
    return spec


class ClimateSampler:
    """Deterministic 2D temperature, moisture, and elevation climate fields (GEN-005, GEN-006)."""

    __slots__ = ("seed", "_temp_noise", "_moisture_noise", "_elev_noise")

    def __init__(self, seed: int) -> None:
        self.seed: int = int(seed)
        self._temp_noise = FastPerlin2D(octaves=1.0, seed=self.seed ^ 0x51A3)
        self._moisture_noise = FastPerlin2D(octaves=1.0, seed=self.seed ^ 0x9C27)
        self._elev_noise = FastPerlin2D(octaves=1.0, seed=self.seed ^ 0x3E7B)

    def sample_climate(self, x: float, z: float) -> Tuple[float, float, float]:
        """Returns `(temperature, moisture, elevation)` in approximately [-0.7, 0.7]."""
        temp = self._temp_noise.noise2d(x / 128.0, z / 128.0)
        moisture = self._moisture_noise.noise2d(x / 128.0, z / 128.0)
        elev = self._elev_noise.noise2d(x / 112.0, z / 112.0)
        return temp, moisture, elev

    def select_biome(self, x: float, z: float) -> BiomeSpec:
        """Maps continuous climate fields at (x, z) to a deterministic BiomeSpec."""
        temp, moisture, elev = self.sample_climate(x, z)
        if elev > 0.24:
            return BIOME_REGISTRY["mountains"]
        if temp > 0.10 and moisture < -0.02:
            return BIOME_REGISTRY["desert"]
        if moisture >= 0.06:
            return BIOME_REGISTRY["forest"]
        return BIOME_REGISTRY["plains"]