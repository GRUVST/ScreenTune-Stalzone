"""Пользовательская кривая яркости: точки, монотонная интерполяция, LUT.

Кривая хранится как список точек ``[[x, y], ...]`` в диапазоне 0..1 и
применяется к уже рассчитанной гамма-кривой. Пустой список означает
«по умолчанию» — прямую ``y = x``.
"""

from __future__ import annotations

import math

MAX_POINTS = 16
MIN_GAP = 0.008          # минимальное расстояние между точками по X
IDENTITY_LUT: list[float] = [i / 255.0 for i in range(256)]


def _clamp01(value: float) -> float:
    return 0.0 if value < 0.0 else 1.0 if value > 1.0 else value


def sanitize_points(raw) -> list[list[float]]:
    """Приводит произвольные точки к безопасному виду.

    Возвращает [] для мусора/пустоты, иначе отсортированный список с
    гарантированными концами в x=0 и x=1.
    """
    if not raw:
        return []
    points: list[tuple[float, float]] = []
    try:
        for item in raw:
            x = float(item[0])
            y = float(item[1])
            if not (math.isfinite(x) and math.isfinite(y)):
                continue
            points.append((_clamp01(x), _clamp01(y)))
    except (TypeError, ValueError, IndexError, KeyError):
        return []
    if len(points) < 2:
        return []

    points.sort()
    merged: list[tuple[float, float]] = []
    for x, y in points:
        if merged and x - merged[-1][0] < MIN_GAP:
            merged[-1] = (x, y)
        else:
            merged.append((x, y))
    if len(merged) < 2:
        return []
    if merged[0][0] > 0.0:
        merged.insert(0, (0.0, merged[0][1]))
    if merged[-1][0] < 1.0:
        merged.append((1.0, merged[-1][1]))

    # Слишком много точек — выкидываем самые близкие соседние пары.
    while len(merged) > MAX_POINTS:
        best = min(
            range(1, len(merged) - 1),
            key=lambda i: merged[i + 1][0] - merged[i - 1][0],
            default=1,
        )
        del merged[best]

    return [[round(x, 3), round(y, 3)] for x, y in merged]


def _edge_slope(h0: float, h1: float, d0: float, d1: float) -> float:
    slope = ((2.0 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
    if slope * d0 <= 0.0:
        return 0.0
    if d0 * d1 <= 0.0 and abs(slope) > abs(3.0 * d0):
        return 3.0 * d0
    return slope


def _pchip_slopes(xs: list[float], ys: list[float]) -> list[float]:
    """Наклоны Фрича–Карлсона: плавно и без выбросов между точками."""
    n = len(xs)
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    slopes = [0.0] * n
    if n == 2:
        slopes[0] = slopes[1] = d[0]
        return slopes
    slopes[0] = _edge_slope(h[0], h[1], d[0], d[1])
    slopes[-1] = _edge_slope(h[-1], h[-2], d[-1], d[-2])
    for i in range(1, n - 1):
        if d[i - 1] * d[i] <= 0.0:
            slopes[i] = 0.0
        else:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            slopes[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    return slopes


class Curve:
    """Кривая по точкам. Считает LUT один раз при создании."""

    __slots__ = ("points", "_xs", "_ys", "_slopes")

    def __init__(self, raw=None) -> None:
        self.points = sanitize_points(raw)
        if self.points:
            self._xs = [p[0] for p in self.points]
            self._ys = [p[1] for p in self.points]
            self._slopes = _pchip_slopes(self._xs, self._ys)
        else:
            self._xs = []
            self._ys = []
            self._slopes = []

    @property
    def is_identity(self) -> bool:
        if not self.points:
            return True
        return all(abs(x - y) < 0.004 for x, y in self.points)

    def evaluate(self, x: float) -> float:
        if not self.points:
            return _clamp01(x)
        xs, ys, slopes = self._xs, self._ys, self._slopes
        if x <= xs[0]:
            return ys[0]
        if x >= xs[-1]:
            return ys[-1]

        lo, hi = 0, len(xs) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if xs[mid] <= x:
                lo = mid
            else:
                hi = mid
        h = xs[hi] - xs[lo]
        t = (x - xs[lo]) / h
        t2 = t * t
        t3 = t2 * t
        # Эрмитова интерполяция кубиком.
        value = (
            (2.0 * t3 - 3.0 * t2 + 1.0) * ys[lo]
            + (t3 - 2.0 * t2 + t) * h * slopes[lo]
            + (-2.0 * t3 + 3.0 * t2) * ys[hi]
            + (t3 - t2) * h * slopes[hi]
        )
        return _clamp01(value)

    def lut(self, size: int = 256) -> list[float]:
        if not self.points:
            return [i / (size - 1) for i in range(size)]
        return [self.evaluate(i / (size - 1)) for i in range(size)]

    def to_list(self) -> list[list[float]]:
        return [list(p) for p in self.points]

    sanitize_points = staticmethod(sanitize_points)
