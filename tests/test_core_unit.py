"""
Pure-Python Headless Unit Tests for Core Mineria Subsystems
Imports zero graphics/windowing packages (no Ursina or Panda3D).
"""

import logging
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.blocks.registry import BLOCK_LIST, BLOCK_PROPERTIES, BLOCK_UVS
from mineria.core.ledger import (
    CANONICAL_FEATURE_REGISTRY,
    load_feature_coverage,
    parse_hard_dependencies,
    validate_dependencies,
)
from mineria.core.logger import get_logger, setup_logging
from mineria.entities.combat import calculate_damage_mitigation, calculate_knockback
from mineria.physics.raycast import set_default_world, voxel_raycast
from mineria.world.coordinates import (
    chunk_to_world_bounds,
    get_chunk_coord,
    get_neighbor_chunk_coords,
    world_to_local_coord,
)
from version import CURRENT_MILESTONE, VERSION, get_version_info


class TestCoreUnit(unittest.TestCase):
    """Pure-Python unit tests covering core math, combat, DDA, registry, logger, ledger, and version."""

    def test_coordinates_and_chunk_bounds(self):
        self.assertEqual(get_chunk_coord(0, 0), (0, 0))
        self.assertEqual(get_chunk_coord(15.9, 15.9), (0, 0))
        self.assertEqual(get_chunk_coord(16.0, 0), (1, 0))
        self.assertEqual(get_chunk_coord(-0.1, -0.1), (-1, -1))
        self.assertEqual(get_chunk_coord(-16.0, -16.0), (-1, -1))
        self.assertEqual(get_chunk_coord(-16.1, 0), (-2, 0))

        self.assertEqual(chunk_to_world_bounds(2, -3), (32, 48, -48, -32))
        self.assertEqual(world_to_local_coord(17.5, 31.9), (1, 15))
        neighbors = get_neighbor_chunk_coords(0, 0, radius=1)
        self.assertEqual(len(neighbors), 9)
        self.assertIn((0, 0), neighbors)
        self.assertIn((-1, 1), neighbors)

    def test_combat_mitigation_and_knockback(self):
        self.assertEqual(calculate_damage_mitigation(10, 0), 10)
        self.assertEqual(calculate_damage_mitigation(10, 4), 8)
        self.assertEqual(calculate_damage_mitigation(10, 20), 1)

        kb = calculate_knockback((0, 0, 1), force=10.0, knockback_resist=0.2)
        self.assertAlmostEqual(kb[2], 8.0, places=5)
        self.assertEqual(calculate_knockback((1, 0, 0), force=10.0, knockback_resist=1.0), (0.0, 0.0, 0.0))
        self.assertEqual(calculate_knockback((0, 0, 0), force=10.0, knockback_resist=0.0), (0.0, 0.0, 0.0))

    def test_voxel_raycast_faces_and_boundaries(self):
        world = {(10, 0, 10): "stone", (-5, -3, -8): "dirt"}
        probes = (
            ((6, 0, 10), (1, 0, 0), (-1, 0, 0)),
            ((14, 0, 10), (-1, 0, 0), (1, 0, 0)),
            ((10, -4, 10), (0, 1, 0), (0, -1, 0)),
            ((10, 4, 10), (0, -1, 0), (0, 1, 0)),
            ((10, 0, 6), (0, 0, 1), (0, 0, -1)),
            ((10, 0, 14), (0, 0, -1), (0, 0, 1)),
        )
        for origin, direction, expected_normal in probes:
            hit = voxel_raycast(origin, direction, max_distance=10.0, world_dict=world)
            self.assertIsNotNone(hit)
            self.assertEqual(hit["block"], (10, 0, 10))
            self.assertEqual(hit["normal"], expected_normal)

        neg_diag = voxel_raycast((-2, -3, -5), (-1, 0, -1), max_distance=8.0, world_dict=world)
        self.assertIsNotNone(neg_diag)
        self.assertEqual(neg_diag["block"], (-5, -3, -8))

        inside = voxel_raycast((10, 0, 10), (0, -1, 0), max_distance=6.0, world_dict=world)
        self.assertIsNotNone(inside)
        self.assertEqual(inside["distance"], 0.0)

        exact = voxel_raycast((10, 4, 10), (0, -1, 0), max_distance=3.5, world_dict=world)
        self.assertIsNotNone(exact)
        self.assertAlmostEqual(exact["distance"], 3.5, places=6)
        self.assertIsNone(voxel_raycast((10, 4, 10), (0, -1, 0), max_distance=3.499, world_dict=world))

        set_default_world(world)
        try:
            default_hit = voxel_raycast((10, 4, 10), (0, -1, 0), max_distance=6.0)
            self.assertIsNotNone(default_hit)
            self.assertEqual(default_hit["block"], (10, 0, 10))
        finally:
            set_default_world(None)

    def test_block_registry_and_headless_imports(self):
        self.assertIn("grass", BLOCK_LIST)
        self.assertIn("diamond_ore", BLOCK_LIST)
        self.assertEqual(BLOCK_PROPERTIES["bedrock"]["hardness"], -1.0)
        for uv in BLOCK_UVS["grass"]["top"]:
            self.assertTrue(0.0 <= uv.x <= 1.0 and 0.0 <= uv.y <= 1.0)

        code = (
            "import sys\n"
            "import mineria.blocks.registry, mineria.core.ledger, mineria.physics.raycast, "
            "mineria.entities.combat, mineria.world.coordinates\n"
            "assert 'panda3d' not in sys.modules\n"
            "assert 'ursina' not in sys.modules\n"
            "print('CORE_HEADLESS_OK')\n"
        )
        res = subprocess.run([sys.executable, "-c", code], cwd=str(REPO_ROOT), capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("CORE_HEADLESS_OK", res.stdout)

    def test_logger_post_init_file_handler(self):
        log = get_logger("unit_core")
        root_log = logging.getLogger("mineria")
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "core_unit.log"
            setup_logging(log_file=str(lp))
            try:
                log.info("headless-core-log-check")
                for h in root_log.handlers:
                    if isinstance(h, logging.FileHandler):
                        h.flush()
                self.assertIn("headless-core-log-check", lp.read_text(encoding="utf-8"))
            finally:
                for h in list(root_log.handlers):
                    if isinstance(h, logging.FileHandler) and Path(h.baseFilename).resolve() == lp.resolve():
                        h.close()
                        root_log.removeHandler(h)

    def test_ledger_validation_and_version_info(self):
        self.assertEqual(parse_hard_dependencies("HARD: CORE-001 (note), WORLD-001; SOFT: TEST-001"), ["CORE-001", "WORLD-001"])
        self.assertEqual(parse_hard_dependencies("NONE"), [])

        bad_feats = {
            "CORE-001": {
                "id": "CORE-001",
                "name": CANONICAL_FEATURE_REGISTRY["CORE-001"],
                "academic_requirement": "REQUIRED",
                "portfolio_requirement": "REQUIRED",
                "system_complete_requirement": "REQUIRED",
                "priority": "P0 CRITICAL",
                "dependencies": "HARD: CORE-001",
                "status": "COMPLETE",
                "verification": "FAIL",
            }
        }
        bad_json, bad_md = validate_dependencies(REPO_ROOT, bad_feats)
        self.assertEqual(bad_json["overall_status"], "FAIL")
        self.assertIn("| **Rule 3** | No self-dependencies | `FAIL` |", bad_md)
        self.assertIn("| **Rule 5** | Status & verification coherence | `FAIL` |", bad_md)

        cov = load_feature_coverage(REPO_ROOT)
        real_json, _ = validate_dependencies(REPO_ROOT, cov.get("features", {}))
        self.assertTrue(real_json["registry_checksum_verified"])
        self.assertEqual(real_json["hard_dependency_cycles_count"], 0)
        self.assertEqual(real_json["status_verification_violations_count"], 0)

        v_info = get_version_info()
        self.assertEqual(v_info["version"], VERSION)
        self.assertEqual(v_info["milestone"], CURRENT_MILESTONE)

    def test_mineria_import_has_no_bootstrap_side_effects(self):
        code = (
            "import Mineria\n"
            "assert Mineria._bootstrapped is False\n"
            "assert Mineria.app is None\n"
            "assert len(Mineria.chunks) == 0\n"
            "assert len(Mineria.world) == 0\n"
            "print('IMPORT_SAFE_OK')\n"
        )
        res = subprocess.run([sys.executable, "-c", code], cwd=str(REPO_ROOT), capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("IMPORT_SAFE_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
