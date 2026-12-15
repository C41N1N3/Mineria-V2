"""Headless unit tests for EVENT-003 (WeatherSystem & Ambient ParticlePool)."""

import sys
import unittest

from mineria.rendering.particles import PARTICLE_STRIDE, ParticleKind, ParticlePool
from mineria.world.chunk_storage import ChunkStore
from mineria.world.weather import PrecipitationKind, WeatherKind, WeatherSystem


class TestWeatherAndParticles(unittest.TestCase):
    def test_01_smooth_intensity_ramp_and_sky_darkening(self):
        ws = WeatherSystem(seed=10, initial_kind=WeatherKind.CLEAR, transition_s=4.0)
        self.assertEqual(ws.snapshot().intensity, 0.0)
        self.assertEqual(ws.effective_sky_ambient(1.0), 1.0)

        ws.set_weather(WeatherKind.RAIN, duration_s=60.0, instant=False)
        mid = ws.step(1.0)  # 0.25 of transition_s
        self.assertGreater(mid.intensity, 0.0)
        self.assertLess(mid.intensity, 0.65)

        full = ws.step(5.0)
        self.assertAlmostEqual(full.intensity, 0.65, places=3)
        self.assertLess(ws.effective_sky_ambient(1.0), 0.9)

    def test_02_storm_lightning_flash_triggers_and_decays(self):
        ws = WeatherSystem(seed=22, initial_kind=WeatherKind.STORM, lightning_interval_s=2.0)
        ws.set_weather(WeatherKind.STORM, duration_s=60.0, instant=True)

        flashed = False
        for _ in range(30):
            snap = ws.step(0.2)
            if snap.lightning_flash > 0.5:
                flashed = True
                boosted = ws.effective_sky_ambient(0.4)
                self.assertGreater(boosted, 0.4)
                break
        self.assertTrue(flashed)
        self.assertGreaterEqual(ws.lightning_strikes_total, 1)

        # Flash decays back to 0.0
        after = ws.step(1.0)
        self.assertEqual(after.lightning_flash, 0.0)

    def test_03_biome_precipitation_rules_and_persistence_roundtrip(self):
        ws = WeatherSystem(seed=77)
        ws.set_weather(WeatherKind.STORM, duration_s=90.0, instant=True)

        self.assertEqual(ws.precipitation_for_biome("plains", y=10.0), PrecipitationKind.RAIN)
        self.assertEqual(ws.precipitation_for_biome("forest", y=10.0), PrecipitationKind.RAIN)
        self.assertEqual(ws.precipitation_for_biome("desert", y=10.0), PrecipitationKind.SAND)
        self.assertEqual(ws.precipitation_for_biome("mountains", y=22.0), PrecipitationKind.SNOW)
        self.assertEqual(ws.precipitation_for_biome("mountains", y=10.0), PrecipitationKind.RAIN)

        restored = WeatherSystem.from_dict(ws.to_dict())
        self.assertEqual(restored.kind, WeatherKind.STORM)
        self.assertAlmostEqual(restored.intensity, ws.intensity, places=4)
        self.assertAlmostEqual(restored.time_remaining_s, ws.time_remaining_s, places=3)

    def test_04_particle_pool_capacity_cap_and_block_break_burst(self):
        pool = ParticlePool(max_particles=12, seed=5)
        spawned1 = pool.emit_block_break((0.0, 5.0, 0.0), count=8)
        spawned2 = pool.emit_block_break((1.0, 5.0, 0.0), count=8)
        self.assertEqual(spawned1, 8)
        self.assertEqual(spawned2, 4)  # Capped at max_particles=12
        self.assertEqual(len(pool), 12)

        buf = pool.pack_billboard_buffer()
        self.assertEqual(len(buf), 12 * PARTICLE_STRIDE)

    def test_05_weather_ambient_spawning_rain_sand_snow_and_fireflies(self):
        ws = WeatherSystem(seed=3)
        ws.set_weather(WeatherKind.RAIN, duration_s=60.0, instant=True)
        pool = ParticlePool(max_particles=64, seed=3)

        pool.emit_weather_ambient((0.0, 10.0, 0.0), ws, biome_id="plains", dt_s=0.1)
        self.assertTrue(any(p.kind == ParticleKind.RAIN for p in pool.particles))

        pool.clear()
        pool.emit_weather_ambient((0.0, 20.0, 0.0), ws, biome_id="mountains", dt_s=0.1)
        self.assertTrue(any(p.kind == ParticleKind.SNOW for p in pool.particles))

        pool.clear()
        pool.emit_weather_ambient((0.0, 10.0, 0.0), ws, biome_id="desert", dt_s=0.1)
        self.assertTrue(any(p.kind == ParticleKind.SAND for p in pool.particles))

        pool.clear()
        ws.set_weather(WeatherKind.CLEAR, duration_s=60.0, instant=True)
        pool.emit_weather_ambient((0.0, 10.0, 0.0), ws, biome_id="forest", is_night=True, dt_s=0.5)
        self.assertTrue(any(p.kind == ParticleKind.FIREFLY for p in pool.particles))

    def test_06_solid_block_collision_and_expiration_cull(self):
        store = ChunkStore()
        store.set_block(0, 5, 0, "stone")

        pool = ParticlePool(max_particles=16, seed=9)
        # Falling raindrop right above solid stone at y=5
        pool.spawn(ParticleKind.RAIN, (0.5, 6.1, 0.5), (0.0, -5.0, 0.0), max_age_s=2.0)
        # Short-lived spark in air
        pool.spawn(ParticleKind.TORCH_SPARK, (4.0, 10.0, 4.0), (0.0, 0.5, 0.0), max_age_s=0.1)
        self.assertEqual(len(pool), 2)

        # After 0.15s: raindrop enters y=5.35 (hits stone at floor=5), spark expires
        remaining = pool.step(0.15, chunk_store=store)
        self.assertEqual(remaining, 0)

    def test_07_headless_import_without_graphics_context(self):
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


if __name__ == "__main__":
    unittest.main()