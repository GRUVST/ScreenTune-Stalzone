"""Генерация иконки приложения (assets/icon.ico) без внешних библиотек.

Рисуем в увеличенном масштабе и усредняем — так получается сглаживание.
"""

from __future__ import annotations

import math
import os
import struct

SIZES = (16, 24, 32, 48, 64, 128, 256)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def clamp01(v: float) -> float:
    return 0.0 if v < 0.0 else 1.0 if v > 1.0 else v


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge0 == edge1:
        return 0.0
    t = clamp01((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


TILE_TOP = (32, 44, 60)
TILE_BOTTOM = (11, 15, 21)
SUN_CENTER = (255, 214, 120)
SUN_EDGE = (255, 146, 36)
GLOW = (255, 170, 60)


def sample(u: float, v: float, with_rays: bool) -> tuple[float, float, float, float]:
    """u, v в диапазоне 0..1. Возвращает RGBA (0..255)."""
    # скруглённый квадрат
    radius = 0.22
    qx = abs(u - 0.5) - (0.5 - radius)
    qy = abs(v - 0.5) - (0.5 - radius)
    outside = math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - radius
    if outside > 0.0:
        return (0.0, 0.0, 0.0, 0.0)

    # фон с градиентом и лёгкой подсветкой сверху
    t = clamp01(v * 1.05)
    r = lerp(TILE_TOP[0], TILE_BOTTOM[0], t)
    g = lerp(TILE_TOP[1], TILE_BOTTOM[1], t)
    b = lerp(TILE_TOP[2], TILE_BOTTOM[2], t)

    dx = u - 0.5
    dy = v - 0.5
    dist = math.hypot(dx, dy)

    # мягкое свечение вокруг солнца
    glow = (1.0 - smoothstep(0.10, 0.40, dist)) * 0.55
    r = lerp(r, GLOW[0], glow)
    g = lerp(g, GLOW[1], glow)
    b = lerp(b, GLOW[2], glow)

    # лучи
    if with_rays:
        angle = math.atan2(dy, dx)
        sector = (angle + math.pi) / (2.0 * math.pi) * 8.0
        sector_dist = abs(sector - round(sector)) / 8.0 * 2.0 * math.pi * dist
        ray_band = smoothstep(0.205, 0.235, dist) * (1.0 - smoothstep(0.285, 0.315, dist))
        ray_width = 1.0 - smoothstep(0.018, 0.042, sector_dist)
        ray = ray_band * ray_width
        r = lerp(r, SUN_EDGE[0], ray)
        g = lerp(g, SUN_EDGE[1], ray)
        b = lerp(b, SUN_EDGE[2], ray)

    # диск солнца с радиальным градиентом
    disc = 1.0 - smoothstep(0.170, 0.190, dist)
    if disc > 0.0:
        radial = clamp01(dist / 0.19)
        sr = lerp(SUN_CENTER[0], SUN_EDGE[0], radial)
        sg = lerp(SUN_CENTER[1], SUN_EDGE[1], radial)
        sb = lerp(SUN_CENTER[2], SUN_EDGE[2], radial)
        r = lerp(r, sr, disc)
        g = lerp(g, sg, disc)
        b = lerp(b, sb, disc)

    return (r, g, b, 255.0)


def render(size: int) -> list[tuple[int, int, int, int]]:
    scale = 4 if size <= 64 else 2
    big = size * scale
    with_rays = size >= 24
    rows: list[list[tuple[int, int, int, int]]] = []
    for y in range(size):
        row: list[tuple[int, int, int, int]] = []
        for x in range(size):
            acc_r = acc_g = acc_b = acc_a = 0.0
            for sy in range(scale):
                v = (y * scale + sy + 0.5) / big
                for sx in range(scale):
                    u = (x * scale + sx + 0.5) / big
                    r, g, b, a = sample(u, v, with_rays)
                    acc_r += r * a
                    acc_g += g * a
                    acc_b += b * a
                    acc_a += a
            total = scale * scale
            if acc_a <= 0.0:
                row.append((0, 0, 0, 0))
            else:
                row.append(
                    (
                        int(round(acc_r / acc_a)),
                        int(round(acc_g / acc_a)),
                        int(round(acc_b / acc_a)),
                        int(round(acc_a / total)),
                    )
                )
        rows.append(row)
    return rows


def dib_bytes(rows, size: int) -> bytes:
    header = struct.pack(
        "<IiiHHIIiiII",
        40,
        size,
        size * 2,
        1,
        32,
        0,
        size * size * 4,
        0,
        0,
        0,
        0,
    )
    xor = bytearray()
    for y in range(size - 1, -1, -1):
        for r, g, b, a in rows[y]:
            xor.extend((b, g, r, a))
    mask_row = ((size + 31) // 32) * 4
    mask = bytes(mask_row * size)
    return header + bytes(xor) + mask


def build_ico(path: str, sizes=SIZES) -> None:
    images = []
    for size in sizes:
        rows = render(size)
        images.append((size, dib_bytes(rows, size)))
    count = len(images)
    offset = 6 + 16 * count
    header = struct.pack("<HHH", 0, 1, count)
    entries = b""
    data = b""
    for size, blob in images:
        entries += struct.pack(
            "<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset
        )
        offset += len(blob)
        data += blob
    with open(path, "wb") as handle:
        handle.write(header + entries + data)


def main() -> None:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assets = os.path.join(root, "assets")
    os.makedirs(assets, exist_ok=True)
    icon = os.path.join(assets, "icon.ico")
    build_ico(icon)
    print("icon:", icon, os.path.getsize(icon), "bytes")


if __name__ == "__main__":
    main()
