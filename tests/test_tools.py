"""
Pure-Python Headless Unit Tests for Mineria Tool Tiers & Mining Mechanics
Covers TOOL-001, TOOL-002, TOOL-003, TOOL-004, TOOL-005, and TOOL-006.
"""

import math
from pathlib import Path
import subprocess
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.blocks.registry import BLOCK_PROPERTIES
from mineria.tools import (
    BLOCK_MINING_SPECS,
    MiningSession,
    ToolCategory,
    ToolTier,
    calculate_break_time,
    can_harvest_block,
    get_block_mining_spec,
    get_tool_spec,
    resolve_mining_drop,
)


class TestToolsAndMining(unittest.TestCase):
    def test_01_all_registered_blocks_have_matching_hardness_specs(self):
        for block_name, props in BLOCK_PROPERTIES.items():
            self.assertIn(block_name, BLOCK_MINING_SPECS)
            spec = get_block_mining_spec(block_name)
            self.assertAlmostEqual(spec.hardness, float(props["hardness"]))

        bedrock = get_block_mining_spec("bedrock")
        self.assertTrue(bedrock.is_unbreakable)
        self.assertTrue(math.isinf(calculate_break_time("bedrock", "diamond_pickaxe")))
        self.assertFalse(can_harvest_block("bedrock", "diamond_pickaxe"))
        self.assertIsNone(resolve_mining_drop("bedrock", "diamond_pickaxe"))

    def test_02_pickaxe_tier_harvest_gates_and_drops(self):
        # Stone & coal_ore require at least Wood pickaxe
        self.assertFalse(can_harvest_block("stone", None))
        self.assertIsNone(resolve_mining_drop("stone", None))
        self.assertTrue(can_harvest_block("stone", "wooden_pickaxe"))
        self.assertEqual(resolve_mining_drop("stone", "wooden_pickaxe"), "cobblestone")
        self.assertEqual(resolve_mining_drop("coal_ore", "wooden_pickaxe"), "coal")

        # Iron ore requires Stone pickaxe+
        self.assertFalse(can_harvest_block("iron_ore", "wooden_pickaxe"))
        self.assertIsNone(resolve_mining_drop("iron_ore", "wooden_pickaxe"))
        self.assertTrue(can_harvest_block("iron_ore", "stone_pickaxe"))
        self.assertEqual(resolve_mining_drop("iron_ore", "stone_pickaxe"), "iron_ore")

        # Gold & diamond ore require Iron pickaxe+
        self.assertFalse(can_harvest_block("diamond_ore", "stone_pickaxe"))
        self.assertIsNone(resolve_mining_drop("diamond_ore", "stone_pickaxe"))
        self.assertTrue(can_harvest_block("diamond_ore", "iron_pickaxe"))
        self.assertEqual(resolve_mining_drop("diamond_ore", "iron_pickaxe"), "diamond")
        self.assertTrue(can_harvest_block("diamond_ore", "diamond_pickaxe"))

        # Wrong tool category cannot harvest pickaxe-gated blocks
        self.assertFalse(can_harvest_block("stone", "stone_axe"))
        self.assertFalse(can_harvest_block("iron_ore", "stone_shovel"))

    def test_03_tier_speed_progression_across_pickaxes_axes_and_shovels(self):
        # Pickaxe progression on stone: Hand > Wood > Stone > Iron > Diamond
        t_hand = calculate_break_time("stone", None)
        t_wood = calculate_break_time("stone", "wooden_pickaxe")
        t_stone = calculate_break_time("stone", "stone_pickaxe")
        t_iron = calculate_break_time("stone", "iron_pickaxe")
        t_diamond = calculate_break_time("stone", "diamond_pickaxe")
        self.assertGreater(t_hand, t_wood)
        self.assertGreater(t_wood, t_stone)
        self.assertGreater(t_stone, t_iron)
        self.assertGreater(t_iron, t_diamond)

        # Axe progression on wood (hand-harvestable, axes accelerate)
        self.assertTrue(can_harvest_block("wood", None))
        self.assertGreater(
            calculate_break_time("wood", None),
            calculate_break_time("wood", "wooden_axe"),
        )
        self.assertGreater(
            calculate_break_time("wood", "wooden_axe"),
            calculate_break_time("wood", "stone_axe"),
        )

        # Shovel progression on dirt/sand (wrong tool gives no speed bonus)
        self.assertAlmostEqual(
            calculate_break_time("dirt", None),
            calculate_break_time("dirt", "diamond_pickaxe"),
        )
        self.assertGreater(
            calculate_break_time("dirt", None),
            calculate_break_time("dirt", "wooden_shovel"),
        )
        self.assertGreater(
            calculate_break_time("dirt", "wooden_shovel"),
            calculate_break_time("dirt", "stone_shovel"),
        )

    def test_04_mining_session_progress_reset_and_unbreakable(self):
        session = MiningSession()
        total = calculate_break_time("dirt", "wooden_shovel")  # (0.5 * 1.5) / 2.0 = 0.375s
        self.assertAlmostEqual(total, 0.375, places=6)

        done, prog = session.tick(0.2, (1, 5, 2), "dirt", "wooden_shovel")
        self.assertFalse(done)
        self.assertAlmostEqual(prog, 0.2 / 0.375, places=5)

        # Switching target voxel resets progress
        done2, prog2 = session.tick(0.1, (2, 5, 2), "dirt", "wooden_shovel")
        self.assertFalse(done2)
        self.assertAlmostEqual(prog2, 0.1 / 0.375, places=5)

        # Completing the break returns (True, 1.0) and resets session
        done3, prog3 = session.tick(0.3, (2, 5, 2), "dirt", "wooden_shovel")
        self.assertTrue(done3)
        self.assertEqual(prog3, 1.0)
        self.assertFalse(session.active)

        # Bedrock never completes
        done_b, prog_b = session.tick(10.0, (0, -8, 0), "bedrock", "diamond_pickaxe")
        self.assertFalse(done_b)
        self.assertEqual(prog_b, 0.0)

    def test_05_headless_import_without_graphics_context(self):
        code = (
            "import sys; "
            "import mineria.tools; "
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