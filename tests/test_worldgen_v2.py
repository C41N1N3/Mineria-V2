"""
Pure-Python Headless Unit Tests for Mineria Deterministic World Generation
Covers GEN-001, GEN-002, GEN-004, GEN-006, GEN-007, GEN-013, and GEN-015.
"""

from pathlib import Path
import subprocess
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.world.biomes import BIOME_REGISTRY, ClimateSampler, get_biome
from mineria.world.chunk_storage import AIR_ID, BLOCK_TO_ID, CHUNK_SIZE, ChunkStore
from mineria.world.generator import BEDROCK_Y, GENERATOR_VERSION, ORE_VEIN_SPECS, WorldGenerator


class TestWorldGenV2(unittest.TestCase):
    def test_01_determinism_seed_separation_and_version_metadata(self):
        gen_a = WorldGenerator(seed=2026)
        gen_b = WorldGenerator(seed=2026)
        gen_c = WorldGenerator(seed=9090)

        self.assertEqual(gen_a.metadata_dict(), {"seed": 2026, "generator_version": GENERATOR_VERSION})

        store_a = ChunkStore()
        store_b = ChunkStore()
        store_c = ChunkStore()

        gen_a.generate_chunk(0, 0, store_a)
        gen_b.generate_chunk(0, 0, store_b)
        gen_c.generate_chunk(0, 0, store_c)

        self.assertEqual(store_a.get_column(0, 0).blocks, store_b.get_column(0, 0).blocks)
        self.assertNotEqual(store_a.get_column(0, 0).blocks, store_c.get_column(0, 0).blocks)

    def test_02_all_biomes_reachable_and_apply_surface_rules(self):
        sampler = ClimateSampler(seed=4242)
        seen = set()
        sample_coords = {}
        for x in range(-400, 401, 16):
            for z in range(-400, 401, 16):
                b = sampler.select_biome(x, z)
                seen.add(b.biome_id)
                if b.biome_id not in sample_coords:
                    sample_coords[b.biome_id] = (x, z)
        self.assertEqual(seen, set(BIOME_REGISTRY.keys()))

        # Verify each biome applies its declared surface block at its sampled coordinate
        gen = WorldGenerator(seed=4242, enable_trees=False)
        store = ChunkStore()
        for biome_id, (wx, wz) in sample_coords.items():
            cx, cz = wx >> 4, wz >> 4
            gen.generate_chunk(cx, cz, store)
            h = gen.get_height(wx, wz)
            expected_surface = get_biome(biome_id).surface_block
            self.assertEqual(store.get_block_name(wx, h, wz), expected_surface)

    def test_03_cave_carving_preserves_bedrock_and_creates_underground_air(self):
        gen_caves = WorldGenerator(seed=777, enable_caves=True, enable_ores=False, enable_trees=False)
        gen_solid = WorldGenerator(seed=777, enable_caves=False, enable_ores=False, enable_trees=False)
        store_caves = ChunkStore()
        store_solid = ChunkStore()

        cave_air = 0
        bedrock_id = BLOCK_TO_ID["bedrock"]
        for cx in range(-2, 3):
            for cz in range(-2, 3):
                gen_caves.generate_chunk(cx, cz, store_caves)
                gen_solid.generate_chunk(cx, cz, store_solid)
                col_c = store_caves.get_column(cx, cz)
                col_s = store_solid.get_column(cx, cz)
                for lz in range(CHUNK_SIZE):
                    for lx in range(CHUNK_SIZE):
                        # Bedrock must never be carved
                        self.assertEqual(col_c.get_local(lx, BEDROCK_Y, lz), bedrock_id)
                        h = gen_caves.get_height(cx * CHUNK_SIZE + lx, cz * CHUNK_SIZE + lz)
                        for y in range(BEDROCK_Y + 1, h - 2):
                            if col_s.get_local(lx, y, lz) != AIR_ID and col_c.get_local(lx, y, lz) == AIR_ID:
                                cave_air += 1

        self.assertGreater(cave_air, 20, "Expected cave carving to create underground tunnels")

    def test_04_ore_veins_respect_depth_bands_and_spawn_clusters(self):
        gen = WorldGenerator(seed=1337, enable_caves=False, enable_ores=True, enable_trees=False)
        store = ChunkStore()
        ore_bounds = {spec.block_name: (spec.min_y, spec.max_y) for spec in ORE_VEIN_SPECS}
        counts = {name: 0 for name in ore_bounds}

        for cx in range(-2, 2):
            for cz in range(-2, 2):
                gen.generate_chunk(cx, cz, store)
                col = store.get_column(cx, cz)
                for x, y, z in store.iter_column_coords(cx, cz):
                    name = store.get_block_name(x, y, z)
                    if name in ore_bounds:
                        lo, hi = ore_bounds[name]
                        self.assertGreaterEqual(y, lo)
                        self.assertLessEqual(y, hi)
                        counts[name] += 1

        for name, cnt in counts.items():
            self.assertGreater(cnt, 0, f"Expected at least one {name} vein across 16 chunks")

    def test_05_order_independent_core_generation(self):
        gen1 = WorldGenerator(seed=5555, enable_trees=False)
        gen2 = WorldGenerator(seed=5555, enable_trees=False)
        s1, s2 = ChunkStore(), ChunkStore()

        coords = [(0, 0), (1, 0), (-1, -1), (0, -1)]
        for cx, cz in coords:
            gen1.generate_chunk(cx, cz, s1)
        for cx, cz in reversed(coords):
            gen2.generate_chunk(cx, cz, s2)

        for cx, cz in coords:
            self.assertEqual(s1.get_column(cx, cz).blocks, s2.get_column(cx, cz).blocks)

    def test_06_headless_import_without_graphics_context(self):
        code = (
            "import sys; "
            "import mineria.world.biomes, mineria.world.generator; "
            "assert 'ursina' not in sys.modules; "
            "assert 'panda3d' not in sys.modules"
        )
        res = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()