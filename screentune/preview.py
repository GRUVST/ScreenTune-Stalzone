"""Живое превью: как текущие настройки меняют кадры из игры.

Каждый кадр обрабатывается отдельно: яркость и насыщенность сцены меряются
по самому кадру (сжатому до 64×64, как в движке), поэтому ночной режим и ПНВ
включаются на нём ровно по тем же порогам и рампам, что и в игре, — видно,
сколько процентов эффекта достаётся именно этому кадру.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from . import schedule
from .curve import Curve
from .engine import NIGHT_SHADOW_PIVOT, mode_ramp, nvg_scene_reason
from .settings import Settings
from .win32 import Sample

try:  # Pillow пересчитывает кадры; без него превью показывает исходники как есть
    from PIL import Image, ImageStat, ImageTk

    PIL_AVAILABLE = True
except Exception:  # noqa: BLE001
    Image = None
    ImageStat = None
    ImageTk = None
    PIL_AVAILABLE = False

MIN_CONTRAST = 0.25
MAX_CONTRAST = 2.20
MAX_LIFT = 0.42

SCENE_SIDE = 64  # как у движка: сцена оценивается по кадру 64×64

# Цвета бейджей силы режимов (совпадают с темой интерфейса).
NIGHT_COLOR = "#ffb454"
NVG_COLOR = "#3ddc97"


@dataclass(frozen=True)
class Scene:
    key: str
    title: str
    file: str


# Утро/вечер, день и ночь. Файлы: assets/preview/<file>_off.png и _on.png
# (off — кадр без ПНВ, on — тот же кадр с ПНВ). Их можно заменить своими.
SCENES = (
    Scene("evening", "Утро / вечер", "evening"),
    Scene("day", "День", "day"),
    Scene("night", "Ночь", "night"),
)


@dataclass(frozen=True)
class FrameState:
    """Что программа делает с конкретным кадром."""

    lum: float
    sat: float
    night: float
    nvg: float
    reason: str = ""
    spread: float = 0.0
    target: float | None = None

    def night_text(self) -> str:
        return f"ночь {self.night * 100:.0f}%"

    def nvg_text(self) -> str:
        return f"ПНВ {self.nvg * 100:.0f}%"

    def describe(self) -> str:
        if self.target is not None and abs(self.target - self.lum) >= 1.0:
            # Стрелка показывает, к какой средней яркости тянет коридор.
            head = f"яркость {self.lum:.0f}→{self.target:.0f}"
        else:
            head = f"яркость {self.lum:.0f}"
        return f"{head} · {self.night_text()} · {self.nvg_text()}"


def _base_dir() -> str:
    base = getattr(sys, "_MEIPASS", None)
    if base is None:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return base


def scene_path(scene: Scene, nvg: bool) -> str:
    suffix = "on" if nvg else "off"
    return os.path.join(_base_dir(), "assets", "preview", f"{scene.file}_{suffix}.png")


_source_cache: dict[str, object] = {}
_measure_cache: dict[str, tuple[float, float, float, float, float, float]] = {}


def load_scene(scene: Scene, nvg: bool):
    """Открывает исходный кадр (кэшируется по файлу)."""
    if not PIL_AVAILABLE:
        return None
    path = scene_path(scene, nvg)
    image = _source_cache.get(path)
    if image is None:
        try:
            image = Image.open(path).convert("RGB")
        except (OSError, ValueError):
            return None
        _source_cache[path] = image
    return image


def _measure(
    scene: Scene, nvg: bool, image
) -> tuple[float, float, float, float, float, float]:
    """Средний цвет, яркость, насыщенность и разброс — как снимок сцены в движке."""
    path = scene_path(scene, nvg)
    cached = _measure_cache.get(path)
    if cached is not None:
        return cached
    small = image.resize((SCENE_SIDE, SCENE_SIDE), Image.BILINEAR)
    stat = ImageStat.Stat(small)
    r, g, b = stat.mean
    sr, sg, sb = stat.stddev
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    # «Разброс» содержимого — та же величина, что движок берёт для авто-контраста.
    spread = 0.2126 * sr + 0.7152 * sg + 0.0722 * sb
    high = max(r, g, b)
    sat = 0.0 if high <= 1.0 else (high - min(r, g, b)) / high
    measured = (r, g, b, lum, sat, spread)
    _measure_cache[path] = measured
    return measured


def corridor_target(settings: Settings, lum: float) -> float:
    """Средняя яркость, к которой тянет коридор из настроек."""
    low, high = sorted((settings.min_avg, settings.max_avg))
    return low if lum < low else high if lum > high else lum


def _contrast(settings: Settings, spread: float) -> float:
    if settings.auto_contrast:
        # Тот же расчёт, что и в движке: авто-контраст берёт коридор из
        # «минимума» и «максимума» и сам выбирает уровень по разбросу сцены.
        low, high = sorted(
            (settings.auto_contrast_min, settings.auto_contrast_max)
        )
        ratio = min(max(spread / 64.0, 0.0), 1.0)
        contrast = high / 100.0 - (high - low) / 100.0 * ratio
    else:
        contrast = settings.contrast / 100.0
    return min(max(contrast, MIN_CONTRAST), MAX_CONTRAST)


def frame_state(scene: Scene, settings: Settings, nvg: bool) -> FrameState | None:
    """Сила ночи и ПНВ для этого кадра — по его собственной сцене."""
    image = load_scene(scene, nvg)
    if image is None:
        return None
    r, g, b, lum, sat, spread = _measure(scene, nvg, image)

    night = 0.0
    if settings.night_auto:
        night = 1.0 - mode_ramp(
            lum, float(settings.night_ramp_full), float(settings.night_threshold)
        )
        night = min(max(night, 0.0), 1.0)

    reason = nvg_scene_reason(
        Sample(r, g, b, lum, 0.0),
        settings.nvg_sensitivity,
        float(settings.nvg_ramp_start),
    )
    strength = settings.nvg_strength / 100.0
    if settings.nvg_force:
        nvg_amount = strength
        reason = "force"
    elif settings.nvg_auto and reason == "nvg":
        ramp = mode_ramp(
            lum, float(settings.nvg_ramp_start), float(settings.nvg_ramp_full)
        )
        nvg_amount = strength * ramp
    else:
        nvg_amount = 0.0
    return FrameState(
        lum=lum,
        sat=sat,
        night=night,
        nvg=nvg_amount,
        reason=reason,
        spread=spread,
        target=corridor_target(settings, lum),
    )


def _lookup(lut: list[float], value: float) -> float:
    pos = value * 255.0
    if pos <= 0.0:
        return lut[0]
    if pos >= 255.0:
        return lut[255]
    index = int(pos)
    frac = pos - index
    return lut[index] + (lut[index + 1] - lut[index]) * frac


def build_lut(
    settings: Settings,
    night: float,
    nvg: float,
    lum: float | None = None,
    spread: float = 0.0,
    hour: float | None = None,
) -> list[int]:
    """Та же формула, что у движка: коридор яркости, контраст и время суток."""
    contrast = _contrast(settings, spread)
    if lum is None:
        lift = settings.brightness / 100.0 * 0.4
    else:
        # Движок тянет среднюю яркость кадра в коридор min_avg..max_avg:
        # тот же сдвиг считаем и здесь, иначе эти ползунки не видны на превью.
        target = corridor_target(settings, lum)
        lift = target / 255.0 - (contrast * (lum / 255.0 - 0.5) + 0.5)
        if abs(lift) < 0.003:
            lift = 0.0
        lift += settings.brightness / 100.0 * 0.4
    darken, gain = schedule.adjust(settings, hour)
    lift = min(max(lift + darken, -MAX_LIFT), MAX_LIFT)
    contrast = min(max(contrast * gain, MIN_CONTRAST), MAX_CONTRAST)
    normal_lut = Curve(settings.curve_normal).lut()
    nvg_lut = Curve(settings.curve_nvg).lut()
    night_lut = Curve(settings.curve_night).lut()
    black = settings.nvg_black / 255.0
    white = settings.nvg_white / 255.0
    gamma = settings.nvg_gamma
    night_lift = settings.night_brightness / 100.0 * 0.55
    night_gain = settings.night_contrast / 100.0
    night_blend = min(max(night, 0.0), 1.0)
    nvg_blend = min(max(nvg, 0.0), 1.0)
    lut: list[int] = []
    for i in range(256):
        x = i / 255.0
        y = min(max(contrast * (x - 0.5) + 0.5 + lift, 0.0), 1.0)
        value = _lookup(normal_lut, y)
        if night_blend > 0.0:
            shadow = (1.0 - value) * (1.0 - value)
            night_value = value + night_lift * shadow
            night_value += (night_value - NIGHT_SHADOW_PIVOT) * night_gain * shadow
            night_value = min(max(night_value, 0.0), 1.0)
            night_value = _lookup(night_lut, night_value)
            value += (night_value - value) * night_blend
        if nvg_blend > 0.0:
            level = black + (white - black) * (y ** gamma)
            nvg_value = _lookup(nvg_lut, level)
            value += (nvg_value - value) * nvg_blend
        lut.append(int(round(min(max(value, 0.0), 1.0) * 255.0)))
    return lut


def render(
    scene: Scene,
    settings: Settings,
    nvg: bool,
    size: tuple[int, int],
    hour: float | None = None,
):
    """Кадр с настройками, уменьшенный до размера плитки, и состояние кадра.

    ``hour`` — время суток для расписания; ``None`` означает «сейчас».
    """
    state = frame_state(scene, settings, nvg)
    if state is None:
        return None, None
    image = load_scene(scene, nvg)
    lut = build_lut(
        settings, state.night, state.nvg, state.lum, state.spread, hour=hour
    )
    return image.point(lut * 3).resize(size, Image.LANCZOS), state


def source(scene: Scene, nvg: bool, size: tuple[int, int]):
    """Исходный кадр («до») в размере плитки."""
    image = load_scene(scene, nvg)
    if image is None:
        return None
    return image.resize(size, Image.LANCZOS)
