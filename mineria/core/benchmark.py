"""
Mineria Unified Benchmark & CI Regression Harness
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (BENCH-001, PERF-001..009)

Pure-Python headless performance suite & CI regression gate:
- Measures WorldGenerator, Greedy Mesher, LightEngine BFS, FluidEngine+Mesher,
  and full unified GameSession.tick() frame budgets (min, p50, mean, p95, p99, max)
- Atomic JSON report export & Markdown table summary
- Baseline comparison gate (`compare_against_baseline`) with configurable regression ceiling
- CLI entrypoint: `python3 -m mineria.core.benchmark --frames 60 --json out.json`
"""

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import platform
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from mineria.core.config import GameConfig, _atomic_write_json
from mineria.core.profiler import _percentile
from mineria.core.session import GameSession
from mineria.rendering.fluid_mesher import build_fluid_chunk_mesh
from mineria.rendering.mesh_builder import build_chunk_mesh_greedy
from mineria.world.chunk_storage import ChunkStore
from mineria.world.fluids import FluidEngine, FluidKind
from mineria.world.generator import WorldGenerator
from mineria.world.lighting import LightEngine
from mineria.world.weather import WeatherKind

BENCHMARK_SCHEMA_VERSION: int = 1


@dataclass(frozen=True, slots=True)
class BenchmarkMetric:
    """Summary statistics for a single benchmark workload."""

    name: str
    unit: str
    samples: int
    min_val: float
    p50: float
    mean: float
    p95: float
    p99: float
    max_val: float
    target_p95: Optional[float] = None
    passed: bool = True
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "unit": self.unit,
            "samples": self.samples,
            "min": self.min_val,
            "p50": self.p50,
            "mean": self.mean,
            "p95": self.p95,
            "p99": self.p99,
            "max": self.max_val,
            "target_p95": self.target_p95,
            "passed": self.passed,
            "extra": dict(self.extra),
        }


@dataclass(frozen=True, slots=True)
class RegressionDelta:
    """Comparison result between a current benchmark p95 and a stored baseline p95."""

    metric_name: str
    baseline_p95: float
    current_p95: float
    ratio: float
    max_ratio: float
    regressed: bool


@dataclass(frozen=True, slots=True)
class BenchmarkSuiteReport:
    """Complete benchmark suite output suitable for CI logs and JSON archiving."""

    seed: int
    python_version: str
    platform_name: str
    metrics: Dict[str, BenchmarkMetric]
    session_frame_report: Dict[str, Any]
    all_passed: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": BENCHMARK_SCHEMA_VERSION,
            "seed": self.seed,
            "python_version": self.python_version,
            "platform": self.platform_name,
            "all_passed": self.all_passed,
            "metrics": {k: v.to_dict() for k, v in self.metrics.items()},
            "session_frame_report": dict(self.session_frame_report),
        }

    def export_json(self, path: Union[str, Path]) -> Path:
        out = Path(path)
        _atomic_write_json(out, self.to_dict())
        return out

    def format_markdown(self) -> str:
        lines = [
            f"# Mineria Benchmark Report (seed={self.seed})",
            f"- Python: `{self.python_version}` | Platform: `{self.platform_name}` | Status: `{'PASS' if self.all_passed else 'FAIL'}`",
            "",
            "| Workload | Samples | p50 | Mean | p95 | p99 | Target p95 | Status |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
        for m in self.metrics.values():
            tgt = f"<= {m.target_p95:.2f} {m.unit}" if m.target_p95 is not None else "-"
            status = "PASS" if m.passed else "FAIL"
            lines.append(
                f"| `{m.name}` | {m.samples} | {m.p50:.3f} {m.unit} | {m.mean:.3f} {m.unit} | "
                f"{m.p95:.3f} {m.unit} | {m.p99:.3f} {m.unit} | {tgt} | {status} |"
            )
        return "\n".join(lines)


def _summarize_samples(
    name: str,
    samples: Sequence[float],
    *,
    unit: str = "ms",
    target_p95: Optional[float] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> BenchmarkMetric:
    ordered = sorted(float(v) for v in samples)
    if not ordered:
        return BenchmarkMetric(name, unit, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, target_p95, True, extra or {})
    p50 = round(_percentile(ordered, 50.0), 4)
    p95 = round(_percentile(ordered, 95.0), 4)
    p99 = round(_percentile(ordered, 99.0), 4)
    mean = round(sum(ordered) / len(ordered), 4)
    passed = True if target_p95 is None else (p95 <= target_p95)
    return BenchmarkMetric(
        name=name,
        unit=unit,
        samples=len(ordered),
        min_val=round(ordered[0], 4),
        p50=p50,
        mean=mean,
        p95=p95,
        p99=p99,
        max_val=round(ordered[-1], 4),
        target_p95=target_p95,
        passed=passed,
        extra=dict(extra) if extra else {},
    )


def _grid_coords(count: int) -> List[Tuple[int, int]]:
    side = max(1, int(count ** 0.5))
    coords: List[Tuple[int, int]] = []
    half = side // 2
    cx = -half
    while len(coords) < count:
        for cz in range(-half, -half + side + 1):
            coords.append((cx, cz))
            if len(coords) >= count:
                break
        cx += 1
    return coords


def bench_worldgen_chunk(
    seed: int = 1337,
    *,
    chunks: int = 9,
    warmup: int = 1,
    target_p95_ms: Optional[float] = None,
) -> BenchmarkMetric:
    """Measures WorldGenerator.generate_chunk latency per 16x64x16 column."""
    gen = WorldGenerator(seed=seed)
    store = ChunkStore()
    coords = _grid_coords(chunks + warmup)
    for cx, cz in coords[:warmup]:
        gen.generate_chunk(cx, cz, store)

    timings: List[float] = []
    for cx, cz in coords[warmup:]:
        t0 = time.perf_counter()
        gen.generate_chunk(cx, cz, store)
        timings.append((time.perf_counter() - t0) * 1000.0)
    return _summarize_samples("worldgen_chunk", timings, unit="ms", target_p95=target_p95_ms)


def bench_greedy_mesh(
    seed: int = 1337,
    *,
    chunks: int = 9,
    warmup: int = 1,
    target_p95_ms: Optional[float] = None,
) -> BenchmarkMetric:
    """Measures build_chunk_mesh_greedy latency across generated terrain chunks."""
    gen = WorldGenerator(seed=seed)
    store = ChunkStore()
    coords = _grid_coords(chunks + warmup)
    for cx, cz in coords:
        gen.generate_chunk(cx, cz, store)

    for cx, cz in coords[:warmup]:
        build_chunk_mesh_greedy(cx, cz, store)

    timings: List[float] = []
    total_faces = 0
    for cx, cz in coords[warmup:]:
        t0 = time.perf_counter()
        mesh = build_chunk_mesh_greedy(cx, cz, store)
        timings.append((time.perf_counter() - t0) * 1000.0)
        total_faces += mesh.visible_face_count

    return _summarize_samples(
        "greedy_mesh_chunk",
        timings,
        unit="ms",
        target_p95=target_p95_ms,
        extra={"avg_faces_per_chunk": round(total_faces / max(1, len(timings)), 1)},
    )


def bench_lighting_bfs(
    seed: int = 1337,
    *,
    iterations: int = 8,
    warmup: int = 1,
    target_p95_ms: Optional[float] = None,
) -> BenchmarkMetric:
    """Measures torch placement + removal BFS light propagation latency."""
    gen = WorldGenerator(seed=seed)
    store = ChunkStore()
    gen.generate_chunk(0, 0, store)
    light = LightEngine(store)
    light.initialize_chunk(0, 0)
    light.flush()

    y_air = gen.get_height(8, 8) + 2

    def _run_once() -> None:
        light.add_block_light(8, y_air, 8, 14)
        light.flush()
        light.remove_block_light(8, y_air, 8)
        light.flush()

    for _ in range(warmup):
        _run_once()

    timings: List[float] = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        _run_once()
        timings.append((time.perf_counter() - t0) * 1000.0)
    return _summarize_samples("lighting_torch_bfs", timings, unit="ms", target_p95=target_p95_ms)


def bench_fluid_meshing(
    seed: int = 1337,
    *,
    iterations: int = 8,
    warmup: int = 1,
    target_p95_ms: Optional[float] = None,
) -> BenchmarkMetric:
    """Measures water spread propagation + transparent fluid chunk meshing."""
    store = ChunkStore()
    for lx in range(16):
        for lz in range(16):
            store.set_block(lx, 4, lz, "stone")

    fluids = FluidEngine(store)
    fluids.place_source(8, 5, 8, FluidKind.WATER)
    fluids.flush(max_waves=10)

    for _ in range(warmup):
        build_fluid_chunk_mesh(0, 0, fluids, store)

    timings: List[float] = []
    faces = 0
    for _ in range(iterations):
        t0 = time.perf_counter()
        mesh = build_fluid_chunk_mesh(0, 0, fluids, store)
        timings.append((time.perf_counter() - t0) * 1000.0)
        faces = mesh.visible_face_count

    return _summarize_samples(
        "fluid_transparent_mesh",
        timings,
        unit="ms",
        target_p95=target_p95_ms,
        extra={"fluid_faces": faces},
    )


def bench_session_tick(
    seed: int = 1337,
    *,
    frames: int = 40,
    warmup: int = 5,
    render_distance: int = 2,
    target_p95_ms: Optional[float] = 16.67,
) -> Tuple[BenchmarkMetric, Dict[str, Any]]:
    """Measures steady-state unified GameSession.tick() frame time with all Milestone C systems active."""
    cfg = GameConfig(render_distance=render_distance, mesh_budget_ms=4.0, difficulty="normal")
    session = GameSession(seed=seed, config=cfg, enable_profiler=True)
    session.weather.set_weather(WeatherKind.RAIN, duration_s=300.0, instant=True)

    # Drain initial chunk generation/meshing queues, then run steady-state warmup ticks
    max_drain = max(120, (2 * render_distance + 1) ** 2 * 4)
    for _ in range(max_drain):
        res = session.tick(
            1.0 / 60.0,
            mesh_fn=lambda cx, cz: build_chunk_mesh_greedy(cx, cz, session.chunk_store),
        )
        if res.chunk_stats and res.chunk_stats.remaining_gen_queue == 0 and res.chunk_stats.remaining_mesh_queue == 0:
            break
    for _ in range(max(1, warmup)):
        session.tick(
            1.0 / 60.0,
            mesh_fn=lambda cx, cz: build_chunk_mesh_greedy(cx, cz, session.chunk_store),
        )
    session.profiler.reset()

    timings: List[float] = []
    for _ in range(frames):
        t0 = time.perf_counter()
        session.tick(
            1.0 / 60.0,
            mesh_fn=lambda cx, cz: build_chunk_mesh_greedy(cx, cz, session.chunk_store),
        )
        timings.append((time.perf_counter() - t0) * 1000.0)

    report_dict = session.profiler.report().to_dict()
    metric = _summarize_samples(
        "session_steady_tick",
        timings,
        unit="ms",
        target_p95=target_p95_ms,
        extra={"one_percent_low_fps": report_dict.get("one_percent_low_fps", 0.0)},
    )
    return metric, report_dict


def run_benchmark_suite(
    *,
    seed: int = 1337,
    frames: int = 40,
    chunks: int = 9,
    iterations: int = 8,
    export_path: Optional[Union[str, Path]] = None,
) -> BenchmarkSuiteReport:
    """Runs all canonical headless Mineria benchmarks and returns a consolidated report."""
    m_gen = bench_worldgen_chunk(seed=seed, chunks=chunks)
    m_mesh = bench_greedy_mesh(seed=seed, chunks=chunks)
    m_light = bench_lighting_bfs(seed=seed, iterations=iterations)
    m_fluid = bench_fluid_meshing(seed=seed, iterations=iterations)
    m_tick, frame_rep = bench_session_tick(seed=seed, frames=frames)

    metrics = {
        m.name: m for m in (m_gen, m_mesh, m_light, m_fluid, m_tick)
    }
    all_passed = all(m.passed for m in metrics.values())

    report = BenchmarkSuiteReport(
        seed=seed,
        python_version=platform.python_version(),
        platform_name=f"{platform.system()} {platform.machine()}",
        metrics=metrics,
        session_frame_report=frame_rep,
        all_passed=all_passed,
    )
    if export_path is not None:
        report.export_json(export_path)
    return report


def compare_against_baseline(
    current: BenchmarkSuiteReport,
    baseline: Mapping[str, Any],
    *,
    max_regression_ratio: float = 1.25,
) -> List[RegressionDelta]:
    """
    Compares each metric's p95 against a saved baseline JSON report.
    Flags `regressed=True` when `current_p95 > baseline_p95 * max_regression_ratio`.
    """
    base_metrics = baseline.get("metrics", {})
    if not isinstance(base_metrics, Mapping):
        return []

    deltas: List[RegressionDelta] = []
    limit = max(1.0, float(max_regression_ratio))
    for name, cur_metric in current.metrics.items():
        base_entry = base_metrics.get(name)
        if not isinstance(base_entry, Mapping):
            continue
        base_p95 = float(base_entry.get("p95", 0.0))
        if base_p95 <= 1e-9:
            ratio = 1.0
            regressed = False
        else:
            ratio = round(cur_metric.p95 / base_p95, 4)
            regressed = cur_metric.p95 > (base_p95 * limit)
        deltas.append(
            RegressionDelta(
                metric_name=name,
                baseline_p95=base_p95,
                current_p95=cur_metric.p95,
                ratio=ratio,
                max_ratio=limit,
                regressed=regressed,
            )
        )
    return deltas


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Mineria Unified Benchmark & CI Regression Harness")
    parser.add_argument("--seed", type=int, default=1337, help="Deterministic RNG seed")
    parser.add_argument("--frames", type=int, default=40, help="Steady-state GameSession ticks to measure")
    parser.add_argument("--chunks", type=int, default=9, help="Chunks for worldgen & greedy mesh benchmarks")
    parser.add_argument("--iterations", type=int, default=8, help="Iterations for lighting & fluid benchmarks")
    parser.add_argument("--json", type=str, default=None, help="Optional output path for JSON benchmark report")
    parser.add_argument("--baseline", type=str, default=None, help="Optional baseline JSON path for regression gate")
    parser.add_argument("--max-regression", type=float, default=1.25, help="Max allowed p95 ratio vs baseline")
    parser.add_argument("--quiet", action="store_true", help="Suppress Markdown summary output")
    args = parser.parse_args(argv)

    report = run_benchmark_suite(
        seed=args.seed,
        frames=args.frames,
        chunks=args.chunks,
        iterations=args.iterations,
        export_path=args.json,
    )
    if not args.quiet:
        print(report.format_markdown())

    exit_code = 0 if report.all_passed else 1
    if args.baseline:
        base_data = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        deltas = compare_against_baseline(report, base_data, max_regression_ratio=args.max_regression)
        regressed = [d for d in deltas if d.regressed]
        if regressed:
            exit_code = 1
            if not args.quiet:
                print("\nREGRESSIONS DETECTED:")
                for d in regressed:
                    print(
                        f"- {d.metric_name}: baseline p95={d.baseline_p95:.3f} -> "
                        f"current p95={d.current_p95:.3f} ({d.ratio:.2f}x > {d.max_ratio:.2f}x)"
                    )
    return exit_code


if __name__ == "__main__":
    sys.exit(main())