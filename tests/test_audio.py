"""Headless unit tests for AUDIO-001 (SoundEventBus & Spatial Audio Attenuation)."""

import sys
import unittest

from mineria.audio import (
    BUILTIN_SOUNDS,
    AttenuationModel,
    ListenerState,
    SoundCategory,
    SoundEventBus,
    SoundSpec,
    compute_spatial_params,
)
from mineria.core.config import GameConfig


class TestAudioEventBus(unittest.TestCase):
    def test_01_spatial_attenuation_linear_inverse_square_and_cutoff(self):
        listener = ListenerState(position=(0.0, 0.0, 0.0), forward=(0.0, 0.0, 1.0), up=(0.0, 1.0, 0.0))

        # Inside min_distance -> full gain
        g_near, pan_near, dist_near = compute_spatial_params(
            (1.0, 0.0, 0.0), listener, min_distance=2.0, max_distance=20.0, model=AttenuationModel.INVERSE_SQUARE
        )
        self.assertEqual(g_near, 1.0)
        self.assertAlmostEqual(pan_near, 1.0, places=5)
        self.assertAlmostEqual(dist_near, 1.0, places=5)

        # Mid-range inverse square < linear at same distance
        g_inv, _, _ = compute_spatial_params(
            (0.0, 0.0, 11.0), listener, min_distance=2.0, max_distance=20.0, model=AttenuationModel.INVERSE_SQUARE
        )
        g_lin, _, _ = compute_spatial_params(
            (0.0, 0.0, 11.0), listener, min_distance=2.0, max_distance=20.0, model=AttenuationModel.LINEAR
        )
        self.assertGreater(g_inv, 0.0)
        self.assertAlmostEqual(g_lin, 0.5, places=5)
        self.assertLess(g_inv, g_lin)

        # At/beyond max_distance -> zero gain
        g_far, _, _ = compute_spatial_params(
            (0.0, 0.0, 25.0), listener, min_distance=2.0, max_distance=20.0, model=AttenuationModel.INVERSE_SQUARE
        )
        self.assertEqual(g_far, 0.0)

    def test_02_stereo_panning_left_right_center_and_rotated_listener(self):
        listener = ListenerState(position=(0.0, 0.0, 0.0), forward=(0.0, 0.0, 1.0), up=(0.0, 1.0, 0.0))
        _, pan_r, _ = compute_spatial_params((10.0, 0.0, 0.0), listener)
        _, pan_l, _ = compute_spatial_params((-10.0, 0.0, 0.0), listener)
        _, pan_c, _ = compute_spatial_params((0.0, 0.0, 10.0), listener)
        self.assertAlmostEqual(pan_r, 1.0, places=5)
        self.assertAlmostEqual(pan_l, -1.0, places=5)
        self.assertAlmostEqual(pan_c, 0.0, places=5)

        # Turning 180 degrees flips +X from right ear to left ear
        turned = ListenerState(position=(0.0, 0.0, 0.0), forward=(0.0, 0.0, -1.0), up=(0.0, 1.0, 0.0))
        _, pan_flipped, _ = compute_spatial_params((10.0, 0.0, 0.0), turned)
        self.assertAlmostEqual(pan_flipped, -1.0, places=5)

    def test_03_cooldown_throttling_and_per_sound_polyphony_cap(self):
        bus = SoundEventBus(seed=42)
        bus.set_listener((0.0, 0.0, 0.0))

        # player.step has cooldown_s=0.22
        first = bus.emit("player.step", position=(0.0, 0.0, 0.0), now_s=1.00)
        throttled = bus.emit("player.step", position=(0.0, 0.0, 0.0), now_s=1.10)
        second = bus.emit("player.step", position=(0.0, 0.0, 0.0), now_s=1.25)
        # max_polyphony=2 for player.step -> third in same frame is culled
        third = bus.emit("player.step", position=(0.0, 0.0, 0.0), now_s=1.60)

        self.assertIsNotNone(first)
        self.assertIsNone(throttled)
        self.assertIsNotNone(second)
        self.assertIsNone(third)
        self.assertEqual(bus.stats()["culled_cooldown"], 1)
        self.assertEqual(bus.stats()["culled_polyphony"], 1)
        self.assertEqual(len(bus.flush()), 2)

    def test_04_priority_voice_cap_and_subscriber_dispatch(self):
        bus = SoundEventBus(max_voices_per_frame=2, seed=7)
        bus.register(SoundSpec("low.ping", SoundCategory.SFX, 0.5, 2.0, 24.0, AttenuationModel.NONE, 0.0, 0.0, 8, priority=1))
        bus.register(SoundSpec("high.alert", SoundCategory.UI, 0.9, 0.0, 0.0, AttenuationModel.NONE, 0.0, 0.0, 8, priority=10))

        received = []
        bus.subscribe(received.append)

        bus.emit("low.ping", now_s=0.0)
        bus.emit("low.ping", now_s=0.1)
        bus.emit("high.alert", now_s=0.2)
        bus.emit("boss.roar", position=(0.0, 0.0, 5.0), now_s=0.3)

        dispatched = bus.flush()
        self.assertEqual(len(dispatched), 2)
        self.assertEqual([e.sound_id for e in dispatched], ["high.alert", "boss.roar"])
        self.assertEqual(received, dispatched)
        self.assertEqual(bus.stats()["culled_voice_cap"], 2)

    def test_05_submerged_muffle_and_config_volume_sync(self):
        bus = SoundEventBus(seed=99)
        cfg = GameConfig(master_volume=0.5, music_volume=0.4, sfx_volume=0.8)
        bus.sync_from_config(cfg)

        bus.set_listener((0.0, 0.0, 0.0), submerged=False)
        dry = bus.emit("combat.hit", position=(0.0, 0.0, 1.0), now_s=0.0)
        bus.flush()

        bus.set_listener((0.0, 0.0, 0.0), submerged=True)
        wet = bus.emit("combat.hit", position=(0.0, 0.0, 1.0), now_s=1.0)
        ui_wet = bus.emit("ui.click", now_s=1.0)
        bus.flush()

        self.assertIsNotNone(dry)
        self.assertIsNotNone(wet)
        self.assertIsNotNone(ui_wet)
        self.assertLess(wet.gain, dry.gain)
        self.assertLess(wet.pitch, dry.pitch)
        # UI sounds are never muffled underwater
        expected_ui_gain = round(BUILTIN_SOUNDS["ui.click"].base_gain * bus.ui_volume * cfg.master_volume, 4)
        self.assertAlmostEqual(ui_wet.gain, expected_ui_gain, places=4)

    def test_06_dirty_flagged_music_selector_and_distance_cull(self):
        bus = SoundEventBus(seed=5)
        bus.set_listener((0.0, 0.0, 0.0))

        day_ev = bus.select_music_track(is_night=False, boss_active=False)
        day_repeat = bus.select_music_track(is_night=False, boss_active=False)
        night_ev = bus.select_music_track(is_night=True, boss_active=False)
        boss_ev = bus.select_music_track(is_night=True, boss_active=True)

        self.assertIsNotNone(day_ev)
        self.assertEqual(day_ev.sound_id, "music.day")
        self.assertIsNone(day_repeat)
        self.assertIsNotNone(night_ev)
        self.assertEqual(night_ev.sound_id, "music.night")
        self.assertIsNotNone(boss_ev)
        self.assertEqual(boss_ev.sound_id, "music.boss")

        # Out-of-range spatial SFX culled silently
        far = bus.emit("block.break.stone", position=(100.0, 0.0, 0.0))
        self.assertIsNone(far)
        self.assertEqual(bus.stats()["culled_distance"], 1)

    def test_07_headless_import_without_graphics_context(self):
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


if __name__ == "__main__":
    unittest.main()