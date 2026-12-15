"""Headless unit tests for BENCH-001 (Unified Benchmark & CI Regression Harness)."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

from mineria.core.benchmark import (
    BENCHMARK_SCHEMA_VERSION,
    BenchmarkMetric,
    BenchmarkSuiteReport,
    bench_fluid_meshing,
    bench_greedy_mesh,
    bench_lighting_bfs,
    bench_worldgen_chunk,
    compare_against_baseline,
    main as bench_main,
    run_benchmark_suite,
)


class TestBenchmarkHarness(unittest.TestCase):
    def test_01_individual_microbenchmarks_return_valid_percentiles(self):
        for metric in (
            bench_worldgen_chunk(seed=11, chunks=2, warmup=1),
            bench_greedy_mesh(seed=11, chunks=2, warmup=1),
            bench_lighting_bfs(seed=11, iterations=2, warmup=1),
            bench_fluid_meshing(seed=11, iterations=2, warmup=1),
        ):
            self.assertEqual(metric.samples, 2)
            self.assertGreaterEqual(metric.min_val, 0.0)
            self.assertLessEqual(metric.min_val, metric.p50)
            self.assertLessEqual(metric.p50, metric.p95)
            self.assertLessEqual(metric.p95, metric.max_val)

    def test_02_full_suite_runs_end_to_end_and_formats_markdown(self):
        report = run_benchmark_suite(seed=42, frames=10, chunks=2, iterations=2)
        expected_names = {
            "worldgen_chunk",
            "greedy_mesh_chunk",
            "lighting_torch_bfs",
            "fluid_transparent_mesh",
            "session_steady_tick",
        }
        self.assertEqual(set(report.metrics.keys()), expected_names)
        self.assertEqual(report.session_frame_report["frame_count"], 10)
        md = report.format_markdown()
        self.assertIn("Mineria Benchmark Report", md)
        self.assertIn("session_steady_tick", md)

    def test_03_atomic_json_export_and_schema_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "bench.json"
            report = run_benchmark_suite(seed=7, frames=8, chunks=2, iterations=2, export_path=out_path)
            self.assertTrue(out_path.exists())
            parsed = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(parsed["schema_version"], BENCHMARK_SCHEMA_VERSION)
            self.assertEqual(parsed["seed"], 7)
            self.assertIn("session_steady_tick", parsed["metrics"])
            self.assertEqual(parsed["all_passed"], report.all_passed)

    def test_04_regression_gate_passes_within_threshold_and_flags_slowdown(self):
        cur = BenchmarkSuiteReport(
            seed=1,
            python_version="3.11",
            platform_name="Linux",
            metrics={
                "greedy_mesh_chunk": BenchmarkMetric("greedy_mesh_chunk", "ms", 10, 1.0, 2.0, 2.0, 2.2, 2.5, 3.0),
                "session_steady_tick": BenchmarkMetric("session_steady_tick", "ms", 10, 1.0, 3.0, 3.0, 5.0, 5.5, 6.0),
            },
            session_frame_report={},
            all_passed=True,
        )
        baseline = {
            "metrics": {
                "greedy_mesh_chunk": {"p95": 2.0},    # 2.2 / 2.0 = 1.10x (OK <= 1.25x)
                "session_steady_tick": {"p95": 3.0},  # 5.0 / 3.0 = 1.67x (REGRESSED > 1.25x)
            }
        }
        deltas = {d.metric_name: d for d in compare_against_baseline(cur, baseline, max_regression_ratio=1.25)}
        self.assertFalse(deltas["greedy_mesh_chunk"].regressed)
        self.assertTrue(deltas["session_steady_tick"].regressed)
        self.assertGreater(deltas["session_steady_tick"].ratio, 1.25)

    def test_05_cli_main_exits_zero_on_pass_and_nonzero_on_regression(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_json = Path(tmp) / "run.json"
            rc_ok = bench_main(["--seed", "1", "--frames", "6", "--chunks", "2", "--iterations", "2", "--json", str(out_json), "--quiet"])
            self.assertEqual(rc_ok, 0)
            self.assertTrue(out_json.exists())

            # Construct an artificially ultra-fast baseline so regression gate must fail (exit 1)
            strict_base = Path(tmp) / "strict_base.json"
            strict_base.write_text(
                json.dumps({"metrics": {"session_steady_tick": {"p95": 0.0001}}}),
                encoding="utf-8",
            )
            rc_fail = bench_main(
                ["--seed", "1", "--frames", "6", "--chunks", "2", "--iterations", "2", "--baseline", str(strict_base), "--quiet"]
            )
            self.assertEqual(rc_fail, 1)

    def test_06_headless_import_without_graphics_context(self):
        self.assertNotIn("ursina", sys.modules)
        self.assertNotIn("panda3d", sys.modules)


    def test_07_percentile_scale_matches_0_to_100(self) -> None:
        from mineria.core.benchmark import _summarize_samples

        metric = _summarize_samples("synthetic", [float(i) for i in range(1, 101)])
        self.assertAlmostEqual(metric.min_val, 1.0, places=3)
        self.assertAlmostEqual(metric.p50, 50.5, places=2)
        self.assertAlmostEqual(metric.p95, 95.05, places=2)
        self.assertAlmostEqual(metric.p99, 99.01, places=2)
        self.assertAlmostEqual(metric.max_val, 100.0, places=3)

if __name__ == "__main__":
    unittest.main()