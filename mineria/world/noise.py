"""
Pure-Python Fast 2D Gradient Noise (Ken Perlin Improved Noise)
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (GEN-001, GEN-003)

Provides low-overhead deterministic 2D gradient noise without list allocations
or per-coordinate object instantiation.
"""

import math
import random
from typing import Iterable, Tuple, Union

_DIAG = 0.7071067811865475  # 1 / sqrt(2) for unit-length diagonal gradients
_GX: Tuple[float, ...] = (1.0, -1.0, 0.0, 0.0, _DIAG, -_DIAG, _DIAG, -_DIAG)
_GY: Tuple[float, ...] = (0.0, 0.0, 1.0, -1.0, _DIAG, _DIAG, -_DIAG, -_DIAG)


class FastPerlin2D:
    """Fast deterministic 2D gradient noise generator using a 512-entry permutation table."""

    __slots__ = ("octaves", "seed", "_perm")

    def __init__(self, octaves: float = 1.0, seed: int = 0) -> None:
        if octaves <= 0:
            raise ValueError("octaves must be positive")
        self.octaves = float(octaves)
        self.seed = int(seed)
        p = list(range(256))
        random.Random(self.seed).shuffle(p)
        self._perm: Tuple[int, ...] = tuple(p + p)

    def noise2d(self, x: float, z: float) -> float:
        """Evaluates 2D Perlin noise at (x, z) scaled by self.octaves."""
        oct_scale = self.octaves
        sx = x * oct_scale
        sz = z * oct_scale

        xi = math.floor(sx)
        zi = math.floor(sz)
        xf = sx - xi
        zf = sz - zi

        u = xf * xf * xf * (xf * (xf * 6.0 - 15.0) + 10.0)
        v = zf * zf * zf * (zf * (zf * 6.0 - 15.0) + 10.0)

        perm = self._perm
        gx = _GX
        gy = _GY

        X = xi & 255
        Z = zi & 255
        p0 = perm[X] + Z
        p1 = perm[X + 1] + Z

        aa = perm[p0] & 7
        ba = perm[p1] & 7
        ab = perm[p0 + 1] & 7
        bb = perm[p1 + 1] & 7

        xf1 = xf - 1.0
        zf1 = zf - 1.0

        n00 = gx[aa] * xf + gy[aa] * zf
        n10 = gx[ba] * xf1 + gy[ba] * zf
        n01 = gx[ab] * xf + gy[ab] * zf1
        n11 = gx[bb] * xf1 + gy[bb] * zf1

        nx0 = n00 + u * (n10 - n00)
        nx1 = n01 + u * (n11 - n01)
        return nx0 + v * (nx1 - nx0)

    def __call__(
        self,
        x_or_pair: Union[float, int, Iterable[float]],
        z: Union[float, int, None] = None,
    ) -> float:
        """Evaluates 2D noise from either (x, z) scalars or an [x, z] pair."""
        if z is not None:
            return self.noise2d(float(x_or_pair), float(z))  # type: ignore[arg-type]
        if isinstance(x_or_pair, (tuple, list)):
            return self.noise2d(float(x_or_pair[0]), float(x_or_pair[1]))
        it = iter(x_or_pair)  # type: ignore[arg-type]
        return self.noise2d(float(next(it)), float(next(it)))
