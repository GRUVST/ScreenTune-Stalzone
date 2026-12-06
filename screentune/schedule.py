"""Расписание по времени суток: насколько темнить и поднимать контраст.

Кривая задана в долях суток: по горизонтали 0..1 (0–24 часа), по вертикали
0..1 — сила эффекта. Пустая кривая означает «по умолчанию»: дни обычные,
к вечеру картинка темнеет и становится контрастнее, к утру возвращается.
"""

from __future__ import annotations

import time

from .curve import Curve

HOURS = 24.0

# Значения по умолчанию: 0:00–6:00 полная сила, к 8:00 выключается,
# днём 0 %, с 18:00 плавно растёт и к 21:00 снова полная. Концы повторяют
# ночные значения, чтобы кривая была непрерывной через полночь.
DEFAULT_CURVE = [
    [0.0, 1.0],
    [6.0 / 24.0, 1.0],
    [8.0 / 24.0, 0.0],
    [18.0 / 24.0, 0.0],
    [21.0 / 24.0, 1.0],
    [1.0, 1.0],
]

# Пределы, чтобы даже на максимуме ползунков картинка оставалась читаемой.
MAX_DARKEN = 0.45            # сдвиг яркости вниз, доля полной шкалы
MAX_CONTRAST_GAIN = 0.60     # множитель контраста: 1 + 0.60 = +60 %


def points(settings) -> list[list[float]]:
    """Точки кривой из настроек; пустая кривая — значения по умолчанию."""
    raw = getattr(settings, "time_curve", None)
    return raw if raw else DEFAULT_CURVE


def current_hour() -> float:
    now = time.localtime()
    return now.tm_hour + now.tm_min / 60.0 + now.tm_sec / 3600.0


def strength(points_raw, hour: float) -> float:
    """Сила эффекта 0..1 в указанный час (0–24)."""
    value = Curve(points_raw or DEFAULT_CURVE).evaluate((hour % HOURS) / HOURS)
    return min(max(value, 0.0), 1.0)


def strength_now(settings, hour: float | None = None) -> float:
    if not getattr(settings, "time_enabled", False):
        return 0.0
    return strength(points(settings), current_hour() if hour is None else hour)


def adjust(settings, hour: float | None = None) -> tuple[float, float]:
    """Поправка к яркости и контрасту: (сдвиг lift, множитель контраста)."""
    if not getattr(settings, "time_enabled", False):
        return 0.0, 1.0
    level = strength(points(settings), current_hour() if hour is None else hour)
    if level <= 0.0:
        return 0.0, 1.0
    darken = -level * (getattr(settings, "time_darken", 40) / 100.0) * MAX_DARKEN
    gain = 1.0 + level * (getattr(settings, "time_contrast", 35) / 100.0) * MAX_CONTRAST_GAIN
    return darken, gain


def describe(settings, hour: float | None = None) -> str:
    """Текст для интерфейса: текущий час, сила и поправки."""
    if not getattr(settings, "time_enabled", False):
        return "Расписание выключено — яркость и контраст от времени суток не зависят."
    moment = current_hour() if hour is None else hour
    level = strength(points(settings), moment)
    darken, gain = adjust(settings, moment)
    hh = int(moment) % 24
    mm = int((moment - int(moment)) * 60)
    return (
        f"Сейчас {hh:02d}:{mm:02d} · сила {level * 100:.0f} % · "
        f"яркость {darken * 100:+.0f} %, контраст {(gain - 1.0) * 100:+.0f} %"
    )
