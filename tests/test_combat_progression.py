"""
Pure-Python Headless Unit Tests for Mineria Combat Progression & Equipment
Covers COMBAT-004, COMBAT-005, COMBAT-006, COMBAT-007, COMBAT-008, COMBAT-011, and INV-004.
"""

import json
from pathlib import Path
import random
import subprocess
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mineria.entities.attack import (
    AttackCooldown,
    InvulnerabilityTracker,
    resolve_attack,
    resolve_weapon_attack,
)
from mineria.entities.gear import (
    ARMOR_SPECS,
    ArmorSlot,
    DamageType,
    EquipmentLoadout,
    UNARMED_WEAPON,
    get_armor_spec,
    get_weapon_spec,
)
from mineria.inventory import ITEM_REGISTRY


class TestCombatProgression(unittest.TestCase):
    def test_01_sword_tier_progression_and_unarmed_fallback(self):
        unarmed = get_weapon_spec(None)
        wood = get_weapon_spec("wooden_sword")
        stone = get_weapon_spec("stone_sword")
        iron = get_weapon_spec("iron_sword")
        diamond = get_weapon_spec("diamond_sword")

        self.assertEqual(unarmed, UNARMED_WEAPON)
        self.assertLess(unarmed.damage, wood.damage)
        self.assertLess(wood.damage, stone.damage)
        self.assertLess(stone.damage, iron.damage)
        self.assertLess(iron.damage, diamond.damage)

        # Higher-tier swords swing faster and crit more often
        self.assertGreater(wood.use_time, stone.use_time)
        self.assertGreater(stone.use_time, iron.use_time)
        self.assertGreater(iron.use_time, diamond.use_time)
        self.assertLess(wood.crit_chance, diamond.crit_chance)

    def test_02_armor_equipment_set_bonuses_and_serialization(self):
        for armor_id in ARMOR_SPECS:
            self.assertIn(armor_id, ITEM_REGISTRY)
            self.assertIsNotNone(get_armor_spec(armor_id))

        loadout = EquipmentLoadout()
        self.assertEqual(loadout.total_defense(base_defense=4), 4)
        self.assertEqual(loadout.active_set_bonus(), (None, 0))

        # Partial iron armor -> no set bonus yet
        self.assertIsNone(loadout.equip("iron_helmet"))      # +3 DEF
        self.assertIsNone(loadout.equip("iron_chestplate"))  # +5 DEF
        self.assertEqual(loadout.active_set_bonus(), (None, 0))
        self.assertEqual(loadout.total_defense(base_defense=4), 12)

        # Completing iron set grants +4 DEF piece + 2 DEF set bonus = 14 armor + 4 base = 18
        self.assertIsNone(loadout.equip("iron_leggings"))
        self.assertEqual(loadout.active_set_bonus(), ("iron", 2))
        self.assertEqual(loadout.total_defense(base_defense=4), 18)
        self.assertAlmostEqual(loadout.total_knockback_resist(0.1), 0.30, places=6)

        # Swapping helmet breaks iron set bonus and returns replaced item_id
        prev = loadout.equip("diamond_helmet")
        self.assertEqual(prev, "iron_helmet")
        self.assertEqual(loadout.active_set_bonus(), (None, 0))
        self.assertEqual(loadout.total_defense(base_defense=0), 6 + 5 + 4)

        # JSON round-trip for SAVE-002
        restored = EquipmentLoadout.from_dict(json.loads(json.dumps(loadout.to_dict())))
        self.assertEqual(restored.to_dict(), loadout.to_dict())
        self.assertEqual(restored.total_defense(0), 15)

        with self.assertRaises(ValueError):
            loadout.equip("wooden_sword")

    def test_03_invulnerability_frames_and_attack_cooldown(self):
        iframes = InvulnerabilityTracker(default_duration=0.65)
        self.assertFalse(iframes.is_invulnerable)

        hit1 = resolve_attack(20, target_defense=4, kb_direction=(1, 0, 0), kb_force=5.0, iframes=iframes)
        self.assertTrue(hit1.applied)
        self.assertEqual(hit1.damage, 18)
        self.assertTrue(iframes.is_invulnerable)

        # Repeat hit inside i-frame window is blocked cleanly
        hit2 = resolve_attack(20, target_defense=4, kb_direction=(1, 0, 0), kb_force=5.0, iframes=iframes)
        self.assertFalse(hit2.applied)
        self.assertEqual(hit2.damage, 0)
        self.assertEqual(hit2.reason, "invulnerable")

        # After i-frames expire, damage applies again
        iframes.tick(0.70)
        self.assertFalse(iframes.is_invulnerable)
        hit3 = resolve_attack(20, target_defense=4, kb_direction=(1, 0, 0), kb_force=5.0, iframes=iframes)
        self.assertTrue(hit3.applied)

        # Weapon swing cooldown gating (COMBAT-007)
        cd = AttackCooldown()
        self.assertTrue(cd.ready)
        self.assertTrue(cd.trigger(0.40))
        self.assertFalse(cd.ready)
        self.assertFalse(cd.trigger(0.40))
        cd.tick(0.20)
        self.assertAlmostEqual(cd.progress, 0.5, places=5)
        cd.tick(0.25)
        self.assertTrue(cd.ready)

    def test_04_critical_hits_and_damage_types(self):
        sword = get_weapon_spec("iron_sword")  # damage=24

        # Guaranteed non-crit vs guaranteed crit
        normal = resolve_attack(
            sword.damage, target_defense=6, kb_direction=(0, 0, 1), kb_force=sword.knockback,
            crit_chance=0.0, crit_multiplier=1.5, rng=random.Random(1),
        )
        crit = resolve_attack(
            sword.damage, target_defense=6, kb_direction=(0, 0, 1), kb_force=sword.knockback,
            crit_chance=1.0, crit_multiplier=1.5, rng=random.Random(1),
        )
        self.assertFalse(normal.is_crit)
        self.assertEqual(normal.damage, 21)  # 24 - floor(6 * 0.5) = 21
        self.assertTrue(crit.is_crit)
        self.assertEqual(crit.damage, int(21 * 1.5))

        # TRUE damage bypasses defense completely (COMBAT-006)
        true_hit = resolve_attack(
            15, target_defense=50, kb_direction=(0, 1, 0), kb_force=0.0,
            damage_type=DamageType.TRUE,
        )
        self.assertEqual(true_hit.damage, 15)

        # Convenience weapon helper
        w_hit = resolve_weapon_attack(sword, target_defense=4, kb_direction=(1, 0, 0), target_kb_resist=0.5, rng=random.Random(42))
        self.assertTrue(w_hit.applied)
        self.assertAlmostEqual(w_hit.knockback[0], sword.knockback * 0.5, places=6)

    def test_05_headless_import_without_graphics_context(self):
        code = (
            "import sys; "
            "import mineria.entities.gear, mineria.entities.attack; "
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