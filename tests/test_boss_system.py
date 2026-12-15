"""
Headless unit tests for Multi-Phase Boss Framework, Summoning & Loot Progression
(BOSS-001, BOSS-002, BOSS-003, BOSS-004, BOSS-005, PROG-002).
"""

import random
import sys
import unittest

from mineria.entities.boss import (
    BOSS_SPECS,
    BossEncounterManager,
    get_boss_spec,
)
from mineria.inventory.inventory import Inventory


def _flat_ground(ix: int, iy: int, iz: int) -> bool:
    return iy <= 0


class TestBossSystem(unittest.TestCase):
    def test_01_summoning_gates_and_transactional_item_consumption(self) -> None:
        mgr = BossEncounterManager()
        inv = Inventory()
        inv.add_item("suspicious_lens", 1)

        # Nocturnal boss rejected during daytime without consuming summon item
        boss, msg = mgr.summon(
            "abyssal_watcher",
            (0.0, 2.0, 0.0),
            is_night=False,
            inventory=inv,
            consume_item=True,
        )
        self.assertIsNone(boss)
        self.assertIn("night", msg.lower())
        self.assertEqual(inv.count_item("suspicious_lens"), 1)

        # Peaceful difficulty rejected without consuming item
        boss_p, _ = mgr.summon(
            "abyssal_watcher",
            (0.0, 2.0, 0.0),
            is_night=True,
            inventory=inv,
            consume_item=True,
            difficulty="peaceful",
        )
        self.assertIsNone(boss_p)
        self.assertEqual(inv.count_item("suspicious_lens"), 1)

        # Valid night summon consumes item and blocks duplicate boss summon
        boss_ok, banner = mgr.summon(
            "abyssal_watcher",
            (0.0, 2.0, 0.0),
            is_night=True,
            inventory=inv,
            consume_item=True,
        )
        self.assertIsNotNone(boss_ok)
        self.assertIn("Abyssal Watcher", banner)
        self.assertEqual(inv.count_item("suspicious_lens"), 0)

        dup, _ = mgr.summon("gelatinous_monarch", (0.0, 2.0, 0.0), is_night=True)
        self.assertIsNone(dup)

    def test_02_multi_phase_transition_hud_view_and_defense_shift(self) -> None:
        mgr = BossEncounterManager()
        boss, _ = mgr.summon("abyssal_watcher", (0.0, 2.0, 0.0), is_night=True)
        self.assertEqual(boss.phase_index, 1)
        self.assertEqual(boss.current_phase.defense, 10)

        # Deal >50% damage in one hit to cross into Phase 2
        dmg, died = boss.apply_hit(350)
        self.assertFalse(died)
        self.assertGreater(dmg, 300)
        self.assertEqual(boss.phase_index, 2)
        self.assertEqual(boss.current_phase.defense, 2)

        hud = boss.hud_view()
        self.assertEqual(hud.phase_index, 2)
        self.assertEqual(hud.total_phases, 2)
        self.assertLessEqual(hud.hp_ratio, 0.5)
        self.assertTrue(hud.active)

        # Step emits the phase transition banner event once
        res = mgr.step((0.0, 2.0, 0.0), 0.05, is_night=True)
        self.assertEqual(res.phase_changed_to, 2)
        self.assertIn("shatters", res.banner_event.lower())

    def test_03_abyssal_watcher_dash_minions_and_dawn_flee(self) -> None:
        mgr = BossEncounterManager()
        boss, _ = mgr.summon("abyssal_watcher", (0.0, 2.0, 0.0), is_night=True)
        boss.state_timer = 0.05
        boss.minion_timer = 0.05

        res = mgr.step((0.0, 2.0, 0.0), 0.1, is_night=True)
        self.assertEqual(boss.state, "dash")
        self.assertEqual(len(res.minion_spawns), 1)
        self.assertEqual(res.minion_spawns[0][0], "demon_eye")

        # Dawn arrives -> boss climbs and flees, clearing active_boss
        fled = False
        for _ in range(40):
            r = mgr.step((0.0, 2.0, 0.0), 0.1, is_night=False)
            if r and r.fled:
                fled = True
                break
        self.assertTrue(fled)
        self.assertIsNone(mgr.active_boss)
        self.assertFalse(mgr.has_defeated("abyssal_watcher"))

    def test_04_gelatinous_monarch_leaps_and_spawns_slimes_in_daytime(self) -> None:
        mgr = BossEncounterManager()
        boss, _ = mgr.summon("gelatinous_monarch", (0.0, 2.0, 0.0), is_night=False)
        self.assertIsNotNone(boss)
        boss.y = 1.0 + boss.spec.foot_offset
        boss.grounded = True
        boss.state_timer = 0.05
        boss.minion_timer = 0.05

        res = mgr.step((0.0, 2.0, 0.0), 0.1, is_night=False, solid_fn=_flat_ground)
        self.assertGreater(boss.vy, 5.0)
        self.assertEqual(res.minion_spawns[0][0], "green_slime")

    def test_05_boss_defeat_rolls_loot_and_unlocks_progression_flag(self) -> None:
        mgr = BossEncounterManager()
        boss, _ = mgr.summon("abyssal_watcher", (0.0, 2.0, 0.0), is_night=True)

        # Defeat boss
        _, died = boss.apply_hit(2000)
        self.assertTrue(died)

        res = mgr.step((0.0, 2.0, 0.0), 0.05, is_night=True, rng=random.Random(99))
        self.assertTrue(res.defeated)
        self.assertEqual(res.unlocked_flag, "defeated_abyssal_watcher")
        self.assertTrue(mgr.has_defeated("abyssal_watcher"))
        self.assertIsNone(mgr.active_boss)

        drop_ids = {item_id for item_id, _ in res.loot_drops}
        self.assertIn("diamond", drop_ids)
        self.assertIn("gold_ore", drop_ids)

        # Progression persistence round-trip
        restored = BossEncounterManager.from_dict(mgr.to_dict())
        self.assertTrue(restored.has_defeated("abyssal_watcher"))
        self.assertFalse(restored.has_defeated("gelatinous_monarch"))

    def test_06_all_boss_specs_valid_and_cleanroom(self) -> None:
        self.assertGreaterEqual(len(BOSS_SPECS), 2)
        for bid, spec in BOSS_SPECS.items():
            self.assertEqual(get_boss_spec(bid), spec)
            self.assertGreaterEqual(len(spec.phases), 2)
            self.assertEqual(spec.knockback_resist, 1.0)

    def test_07_headless_import_without_graphics_context(self) -> None:
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


if __name__ == "__main__":
    unittest.main()