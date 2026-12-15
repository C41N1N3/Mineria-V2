"""
Mineria Frame Budget Profiler & Subsystem Telemetry
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (PERF-001 to PERF-005, PERF-008, PERF-009)

Pure-Python bounded-memory rolling frame profiler with p50/p95/p99 percentiles,
1%-low FPS, 16.67 ms (60 FPS) budget compliance tracking, per-stage context timers,
and atomic JSON benchmark export for CI / test.py.
"""

from collections import deque
from dataclasses import dataclass
from pathlib import Path
import time
from typing import Any, Callable, Deque, Dict, Optional, Sequence, Union

from mineria.core.config import _atomic_write_json

FRAME_BUDGET_60FPS_MS: float = 1000.0 / 60.0


def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile (q in [0.0, 100.0]) over a non-empty sorted sequence."""
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    if n == 1:
        return float(sorted_vals[0])
    pos = (max(0.0, min(100.0, q)) / 100.0) * (n - 1)
    lo = int(pos)
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return float(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac)


@dataclass(frozen=True, slots=True)
class StageSummary:
    """Aggregated latency statistics for a single named engine stage."""

    name: str
    samples: int
    mean_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    total_ms: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "samples": self.samples,
            "mean_ms": self.mean_ms,
            "p50_ms": self.p50_ms,
            "p95_ms": self.p95_ms,
            "p99_ms": self.p99_ms,
            "max_ms": self.max_ms,
            "total_ms": self.total_ms,
        }


@dataclass(frozen=True, slots=True)
class FrameReport:
    """Snapshot of rolling frame times, percentiles, and per-stage breakdowns (PERF-002)."""

    frame_count: int
    budget_ms: float
    mean_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    avg_fps: float
    one_percent_low_fps: float
    over_budget_frames: int
    over_budget_pct: float
    stages: Dict[str, StageSummary]

    def format_hud_line(self) -> str:
        """Compact single-line telemetry string for the F3 debug overlay."""
        if self.frame_count == 0:
            return "FPS -- | No frame samples"
        return (
            f"{self.avg_fps:.1f} FPS | p95 {self.p95_ms:.2f}ms | "
            f"p99 {self.p99_ms:.2f}ms | 1% low {self.one_percent_low_fps:.1f}"
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "frame_count": self.frame_count,
            "budget_ms": round(self.budget_ms, 4),
            "mean_ms": self.mean_ms,
            "p50_ms": self.p50_ms,
            "p95_ms": self.p95_ms,
            "p99_ms": self.p99_ms,
            "max_ms": self.max_ms,
            "avg_fps": self.avg_fps,
            "one_percent_low_fps": self.one_percent_low_fps,
            "over_budget_frames": self.over_budget_frames,
            "over_budget_pct": self.over_budget_pct,
            "stages": {k: v.to_dict() for k, v in self.stages.items()},
        }


class _StageTimer:
    __slots__ = ("_profiler", "_name", "_start_s")

    def __init__(self, profiler: "FrameProfiler", name: str) -> None:
        self._profiler = profiler
        self._name = name
        self._start_s = 0.0

    def __enter__(self) -> "_StageTimer":
        if self._profiler.enabled:
            self._start_s = self._profiler._clock()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._profiler.enabled:
            elapsed_ms = (self._profiler._clock() - self._start_s) * 1000.0
            self._profiler.record_stage_ms(self._name, elapsed_ms)


class _FrameTimer:
    __slots__ = ("_profiler",)

    def __init__(self, profiler: "FrameProfiler") -> None:
        self._profiler = profiler

    def __enter__(self) -> "_FrameTimer":
        self._profiler.begin_frame()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._profiler.end_frame()


class FrameProfiler:
    """
    O(1)-memory rolling frame & subsystem stage profiler (PERF-001, PERF-002).
    """

    __slots__ = (
        "window_size",
        "budget_ms",
        "enabled",
        "_clock",
        "_frames",
        "_stages",
        "_frame_start_s",
        "_in_frame",
    )

    def __init__(
        self,
        *,
        window_size: int = 300,
        budget_ms: float = FRAME_BUDGET_60FPS_MS,
        enabled: bool = True,
        clock_fn: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.window_size: int = max(1, int(window_size))
        self.budget_ms: float = max(0.1, float(budget_ms))
        self.enabled: bool = bool(enabled)
        self._clock: Callable[[], float] = clock_fn
        self._frames: Deque[float] = deque(maxlen=self.window_size)
        self._stages: Dict[str, Deque[float]] = {}
        self._frame_start_s: float = 0.0
        self._in_frame: bool = False

    def reset(self) -> None:
        self._frames.clear()
        self._stages.clear()
        self._in_frame = False

    def begin_frame(self) -> None:
        if not self.enabled:
            return
        self._frame_start_s = self._clock()
        self._in_frame = True

    def end_frame(self) -> float:
        if not self.enabled or not self._in_frame:
            return 0.0
        elapsed_ms = max(0.0, (self._clock() - self._frame_start_s) * 1000.0)
        self._in_frame = False
        self._frames.append(elapsed_ms)
        return elapsed_ms

    def frame(self) -> _FrameTimer:
        return _FrameTimer(self)

    def stage(self, name: str) -> _StageTimer:
        return _StageTimer(self, name)

    def record_frame_ms(self, ms: float) -> None:
        if self.enabled:
            self._frames.append(max(0.0, float(ms)))

    def record_stage_ms(self, name: str, ms: float) -> None:
        if not self.enabled:
            return
        buf = self._stages.get(name)
        if buf is None:
            buf = deque(maxlen=self.window_size)
            self._stages[name] = buf
        buf.append(max(0.0, float(ms)))

    def report(self) -> FrameReport:
        """Computes rolling frame & stage percentiles."""
        stage_summaries: Dict[str, StageSummary] = {}
        for name, buf in sorted(self._stages.items()):
            if not buf:
                continue
            svals = sorted(buf)
            total = sum(svals)
            stage_summaries[name] = StageSummary(
                name=name,
                samples=len(svals),
                mean_ms=round(total / len(svals), 4),
                p50_ms=round(_percentile(svals, 50.0), 4),
                p95_ms=round(_percentile(svals, 95.0), 4),
                p99_ms=round(_percentile(svals, 99.0), 4),
                max_ms=round(svals[-1], 4),
                total_ms=round(total, 4),
            )

        n = len(self._frames)
        if n == 0:
            return FrameReport(
                frame_count=0,
                budget_ms=self.budget_ms,
                mean_ms=0.0,
                p50_ms=0.0,
                p95_ms=0.0,
                p99_ms=0.0,
                max_ms=0.0,
                avg_fps=0.0,
                one_percent_low_fps=0.0,
                over_budget_frames=0,
                over_budget_pct=0.0,
                stages=stage_summaries,
            )

        sframes = sorted(self._frames)
        mean_ms = sum(sframes) / n
        p50 = _percentile(sframes, 50.0)
        p95 = _percentile(sframes, 95.0)
        p99 = _percentile(sframes, 99.0)
        max_ms = sframes[-1]
        over = sum(1 for v in sframes if v > self.budget_ms)
        avg_fps = (1000.0 / mean_ms) if mean_ms > 1e-6 else 0.0
        low_fps = (1000.0 / p99) if p99 > 1e-6 else 0.0

        return FrameReport(
            frame_count=n,
            budget_ms=self.budget_ms,
            mean_ms=round(mean_ms, 4),
            p50_ms=round(p50, 4),
            p95_ms=round(p95, 4),
            p99_ms=round(p99, 4),
            max_ms=round(max_ms, 4),
            avg_fps=round(avg_fps, 2),
            one_percent_low_fps=round(low_fps, 2),
            over_budget_frames=over,
            over_budget_pct=round((over / n) * 100.0, 2),
            stages=stage_summaries,
        )

    def export_json(self, path: Union[str, Path], *, metadata: Optional[Dict[str, Any]] = None) -> Path:
        """Atomically writes the current FrameReport (with optional metadata) to JSON."""
        out_path = Path(path)
        payload = self.report().to_dict()
        if metadata:
            payload["metadata"] = dict(metadata)
        _atomic_write_json(out_path, payload)
        return out_path