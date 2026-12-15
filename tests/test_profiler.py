"""
Headless unit tests for Frame Budget Profiler & Subsystem Telemetry
(PERF-001, PERF-002, PERF-003, PERF-004, PERF-008, PERF-009).
"""

import json
from pathlib import Path
import sys
import tempfile
import unittest

from mineria.core.profiler import FRAME_BUDGET_60FPS_MS, FrameProfiler


class _FakeClock:
    def __init__(self) -> None:
        self.now_s = 0.0

    def __call__(self) -> float:
        return self.now_s

    def advance_ms(self, ms: float) -> None:
        self.now_s += ms / 1000.0


class TestFrameProfiler(unittest.TestCase):
    def test_01_percentiles_fps_and_budget_compliance(self) -> None:
        profiler = FrameProfiler(window_size=100, budget_ms=FRAME_BUDGET_60FPS_MS)
        # 90 fast frames (10ms) + 8 medium frames (15ms) + 2 spike frames (25ms)
        for _ in range(90):
            profiler.record_frame_ms(10.0)
        for _ in range(8):
            profiler.record_frame_ms(15.0)
        for _ in range(2):
            profiler.record_frame_ms(25.0)

        rep = profiler.report()
        self.assertEqual(rep.frame_count, 100)
        self.assertAlmostEqual(rep.p50_ms, 10.0, places=3)
        self.assertAlmostEqual(rep.p95_ms, 15.0, places=3)
        self.assertGreater(rep.p99_ms, 20.0)
        self.assertEqual(rep.over_budget_frames, 2)
        self.assertAlmostEqual(rep.over_budget_pct, 2.0, places=2)
        self.assertGreater(rep.avg_fps, 85.0)
        self.assertLess(rep.one_percent_low_fps, 50.0)
        self.assertIn("FPS", rep.format_hud_line())

    def test_02_context_manager_frame_and_stage_timing(self) -> None:
        clock = _FakeClock()
        profiler = FrameProfiler(window_size=60, clock_fn=clock)

        with profiler.frame():
            with profiler.stage("chunk_mesh"):
                clock.advance_ms(3.5)
            with profiler.stage("lighting"):
                clock.advance_ms(1.5)
            with profiler.stage("entity_ai"):
                clock.advance_ms(0.5)

        rep = profiler.report()
        self.assertEqual(rep.frame_count, 1)
        self.assertAlmostEqual(rep.mean_ms, 5.5, places=3)
        self.assertAlmostEqual(rep.stages["chunk_mesh"].mean_ms, 3.5, places=3)
        self.assertAlmostEqual(rep.stages["lighting"].mean_ms, 1.5, places=3)
        self.assertAlmostEqual(rep.stages["entity_ai"].mean_ms, 0.5, places=3)

    def test_03_rolling_window_evicts_old_samples_and_stays_bounded(self) -> None:
        profiler = FrameProfiler(window_size=5)
        for _ in range(5):
            profiler.record_frame_ms(40.0)
        for _ in range(5):
            profiler.record_frame_ms(8.0)

        rep = profiler.report()
        self.assertEqual(rep.frame_count, 5)
        self.assertAlmostEqual(rep.max_ms, 8.0, places=3)
        self.assertEqual(rep.over_budget_frames, 0)

    def test_04_disabled_profiler_is_zero_recording_noop(self) -> None:
        clock = _FakeClock()
        profiler = FrameProfiler(enabled=False, clock_fn=clock)
        with profiler.frame():
            with profiler.stage("chunk_gen"):
                clock.advance_ms(5.0)
        rep = profiler.report()
        self.assertEqual(rep.frame_count, 0)
        self.assertEqual(rep.stages, {})

    def test_05_atomic_json_benchmark_export(self) -> None:
        profiler = FrameProfiler(window_size=20)
        profiler.record_frame_ms(11.2)
        profiler.record_stage_ms("chunk_mesh", 2.4)

        with tempfile.TemporaryDirectory() as tmp:
            out = profiler.export_json(
                Path(tmp) / "perf_report.json",
                metadata={"profile": "headless_ci"},
            )
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["frame_count"], 1)
            self.assertAlmostEqual(data["p50_ms"], 11.2, places=3)
            self.assertAlmostEqual(data["stages"]["chunk_mesh"]["p50_ms"], 2.4, places=3)
            self.assertEqual(data["metadata"]["profile"], "headless_ci")

    def test_06_headless_import_without_graphics_context(self) -> None:
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


if __name__ == "__main__":
    unittest.main()