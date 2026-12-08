"""
Headless Unit Tests for FastPerlin2D Terrain & Tree Noise
Imports zero Ursina or Panda3D modules.
"""

import math
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.world.noise import FastPerlin2D


class TestFastPerlin2D(unittest.TestCase):
    """Determinism, range, terrain-height, tree-density, and headless import tests."""

    def test_determinism_and_seed_separation(self):
        n1 = FastPerlin2D(octaves=2, seed=1337)
        n2 = FastPerlin2D(octaves=2, seed=1337)
        n3 = FastPerlin2D(octaves=2, seed=9001)
        coords = [(0.5, 0.25), (-12.3, 45.7), (100.1, -200.9), (-0.75, -0.25)]
        for x, z in coords:
            v1 = n1.noise2d(x, z)
            v2 = n2.noise2d(x, z)
            self.assertEqual(v1, v2)
            self.assertEqual(v1, n1([x, z]))
            self.assertEqual(v1, n1(x, z))
        self.assertTrue(any(n1.noise2d(x, z) != n3.noise2d(x, z) for x, z in coords))

    def test_bounded_values_and_continuity(self):
        noise = FastPerlin2D(octaves=2, seed=42)
        for ix in range(-40, 41):
            for iz in range(-40, 41):
                x, z = ix * 0.17, iz * 0.19
                val = noise.noise2d(x, z)
                self.assertLessEqual(abs(val), 0.75)
                nearby = noise.noise2d(x + 0.01, z)
                self.assertLess(abs(nearby - val), 0.05)

    def test_terrain_height_bounds_and_tree_spawns(self):
        for seed in (1000, 12345, 55555):
            base = FastPerlin2D(octaves=2, seed=seed)
            detail = FastPerlin2D(octaves=4, seed=seed + 1)
            tree = FastPerlin2D(octaves=2, seed=seed + 2)

            heights = [
                math.floor(base.noise2d(x / 48.0, z / 48.0) * 8 + detail.noise2d(x / 18.0, z / 18.0) * 3) + 6
                for x in range(-64, 65, 2)
                for z in range(-64, 65, 2)
            ]
            self.assertGreaterEqual(min(heights), -2)
            self.assertLessEqual(max(heights), 25)

            # Check initial 9x9 chunks (-64..79) on x % 6 == 0, z % 6 == 0 grid
            tree_hits = sum(
                1
                for x in range(-60, 78, 6)
                for z in range(-60, 78, 6)
                if tree.noise2d((x + 3.0) / 12.0, (z + 3.0) / 12.0) > 0.16
            )
            self.assertGreater(tree_hits, 0, f"Seed {seed} produced zero trees on chunk grid")

    def test_headless_import_without_graphics_context(self):
        code = (
            "import sys\n"
            "from mineria.world.noise import FastPerlin2D\n"
            "assert 'panda3d' not in sys.modules\n"
            "assert 'ursina' not in sys.modules\n"
            "print('NOISE_HEADLESS_OK')\n"
        )
        res = subprocess.run([sys.executable, "-c", code], cwd=str(REPO_ROOT), capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("NOISE_HEADLESS_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
