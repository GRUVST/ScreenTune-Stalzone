"""Настройки программы и их сохранение в %APPDATA%\\ScreenTune."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields, replace

from .curve import Curve
from .schedule import DEFAULT_CURVE

APP_NAME = "ScreenTune"
EXPORT_VERSION = 7

BRIGHTNESS_RANGE = (-100, 100)
MIN_AVG_RANGE = (0, 255)
MAX_AVG_RANGE = (0, 255)
CONTRAST_RANGE = (0, 200)
SMOOTH_RANGE = (0.05, 3.0)
SCAN_HZ_RANGE = (3, 20)
REGION_RANGE = (40, 600)
AUTO_CONTRAST_MIN_RANGE = (40, 200)
AUTO_CONTRAST_MAX_RANGE = (40, 250)

NVG_STRENGTH_RANGE = (0, 100)
NVG_RATE_RANGE = (1, 20)
NVG_GAMMA_RANGE = (0.80, 2.50)
NVG_BLACK_RANGE = (0, 60)
NVG_WHITE_RANGE = (120, 255)
NVG_SENSITIVITY_RANGE = (0, 100)

NIGHT_THRESHOLD_RANGE = (0, 160)
NIGHT_BRIGHTNESS_RANGE = (0, 100)
NIGHT_CONTRAST_RANGE = (0, 100)

TIME_DARKEN_RANGE = (0, 100)
TIME_CONTRAST_RANGE = (0, 100)

MONITOR_INDEX_RANGE = (0, 15)
PROCESS_NAME_LENGTH = 120

# Яркость сцены (0..255), при которой режим включается и достигает полной силы.
SCENE_LUM_RANGE = (0, 255)

DEFAULT_MIN_AVG = 45
DEFAULT_MAX_AVG = 140


def _clamp(value: float, low: float, high: float) -> float:
    return low if value < low else high if value > high else value


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def config_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def config_path() -> str:
    return os.path.join(config_dir(), "settings.json")


@dataclass
class Settings:
    brightness: int = 0
    min_avg: int = DEFAULT_MIN_AVG
    max_avg: int = DEFAULT_MAX_AVG
    contrast: int = 100
    smooth: float = 0.6
    scan_hz: int = 3
    region: int = 160
    auto_contrast: bool = False
    auto_contrast_min: int = 70
    auto_contrast_max: int = 170
    enabled: bool = True
    nvg_auto: bool = True
    nvg_sensitivity: int = 50
    nvg_force: bool = False
    nvg_strength: int = 100
    nvg_rate_hz: int = 8
    nvg_gamma: float = 1.70
    nvg_black: int = 14
    nvg_white: int = 200
    nvg_ramp_start: int = 140
    nvg_ramp_full: int = 210
    night_auto: bool = True
    night_threshold: int = 60
    night_brightness: int = 35
    night_contrast: int = 25
    night_ramp_full: int = 20
    time_enabled: bool = True
    time_darken: int = 40
    time_contrast: int = 35
    time_curve: list[list[float]] = field(
        default_factory=lambda: [list(point) for point in DEFAULT_CURVE]
    )
    auto_process: bool = True
    target_process: str = ""
    monitor_index: int = 0
    curve_normal: list[list[float]] = field(default_factory=list)
    curve_nvg: list[list[float]] = field(default_factory=list)
    curve_night: list[list[float]] = field(default_factory=list)
    preset_name: str = ""

    def copy(self) -> "Settings":
        return replace(self)

    def normalized(self) -> "Settings":
        s = self.copy()
        s.brightness = int(_clamp(_as_int(s.brightness, 0), *BRIGHTNESS_RANGE))
        s.min_avg = int(_clamp(_as_int(s.min_avg, DEFAULT_MIN_AVG), *MIN_AVG_RANGE))
        s.max_avg = int(_clamp(_as_int(s.max_avg, DEFAULT_MAX_AVG), *MAX_AVG_RANGE))
        if s.min_avg > s.max_avg:
            s.min_avg, s.max_avg = s.max_avg, s.min_avg
        s.contrast = int(_clamp(_as_int(s.contrast, 100), *CONTRAST_RANGE))
        s.smooth = round(_clamp(_as_float(s.smooth, 0.6), *SMOOTH_RANGE), 2)
        s.scan_hz = int(_clamp(_as_int(s.scan_hz, 3), *SCAN_HZ_RANGE))
        s.region = int(_clamp(_as_int(s.region, 160), *REGION_RANGE))
        s.auto_contrast = bool(s.auto_contrast)
        s.auto_contrast_min = int(
            _clamp(_as_int(s.auto_contrast_min, 70), *AUTO_CONTRAST_MIN_RANGE)
        )
        s.auto_contrast_max = int(
            _clamp(_as_int(s.auto_contrast_max, 170), *AUTO_CONTRAST_MAX_RANGE)
        )
        if s.auto_contrast_min > s.auto_contrast_max:
            s.auto_contrast_min, s.auto_contrast_max = (
                s.auto_contrast_max,
                s.auto_contrast_min,
            )
        s.enabled = bool(s.enabled)
        s.nvg_auto = bool(s.nvg_auto)
        s.nvg_sensitivity = int(_clamp(_as_int(s.nvg_sensitivity, 50), *NVG_SENSITIVITY_RANGE))
        s.nvg_force = bool(s.nvg_force)
        s.nvg_strength = int(_clamp(_as_int(s.nvg_strength, 100), *NVG_STRENGTH_RANGE))
        s.nvg_rate_hz = int(_clamp(_as_int(s.nvg_rate_hz, 8), *NVG_RATE_RANGE))
        s.nvg_gamma = round(_clamp(_as_float(s.nvg_gamma, 1.7), *NVG_GAMMA_RANGE), 2)
        s.nvg_black = int(_clamp(_as_int(s.nvg_black, 14), *NVG_BLACK_RANGE))
        s.nvg_white = int(_clamp(_as_int(s.nvg_white, 200), *NVG_WHITE_RANGE))
        s.nvg_ramp_start = int(
            _clamp(_as_int(s.nvg_ramp_start, 140), *SCENE_LUM_RANGE)
        )
        s.nvg_ramp_full = int(_clamp(_as_int(s.nvg_ramp_full, 210), *SCENE_LUM_RANGE))
        # Полная сила всегда достигается позже входа: иначе расти некуда.
        if s.nvg_ramp_full <= s.nvg_ramp_start:
            s.nvg_ramp_full = min(SCENE_LUM_RANGE[1], s.nvg_ramp_start + 1)
            if s.nvg_ramp_full <= s.nvg_ramp_start:
                s.nvg_ramp_start = max(SCENE_LUM_RANGE[0], s.nvg_ramp_full - 1)
        s.night_auto = bool(s.night_auto)
        s.night_threshold = int(
            _clamp(_as_int(s.night_threshold, 60), *NIGHT_THRESHOLD_RANGE)
        )
        s.night_brightness = int(
            _clamp(_as_int(s.night_brightness, 35), *NIGHT_BRIGHTNESS_RANGE)
        )
        s.night_contrast = int(
            _clamp(_as_int(s.night_contrast, 25), *NIGHT_CONTRAST_RANGE)
        )
        s.night_ramp_full = int(
            _clamp(_as_int(s.night_ramp_full, 20), *SCENE_LUM_RANGE)
        )
        # Полная сила наступает на более тёмной сцене, чем вход в режим.
        if s.night_ramp_full >= s.night_threshold:
            s.night_ramp_full = max(SCENE_LUM_RANGE[0], s.night_threshold - 1)
        s.time_enabled = bool(s.time_enabled)
        s.time_darken = int(_clamp(_as_int(s.time_darken, 40), *TIME_DARKEN_RANGE))
        s.time_contrast = int(
            _clamp(_as_int(s.time_contrast, 35), *TIME_CONTRAST_RANGE)
        )
        # Пустая кривая означает «по умолчанию»: день обычный, ночь темнее.
        s.time_curve = Curve.sanitize_points(s.time_curve) or [
            list(point) for point in DEFAULT_CURVE
        ]
        s.auto_process = bool(s.auto_process)
        s.monitor_index = int(
            _clamp(_as_int(s.monitor_index, 0), *MONITOR_INDEX_RANGE)
        )
        name = s.target_process
        s.target_process = (name.strip() if isinstance(name, str) else "")[
            :PROCESS_NAME_LENGTH
        ]
        s.curve_normal = Curve.sanitize_points(s.curve_normal)
        s.curve_nvg = Curve.sanitize_points(s.curve_nvg)
        s.curve_night = Curve.sanitize_points(s.curve_night)
        s.preset_name = str(s.preset_name)[:64] if isinstance(s.preset_name, str) else ""
        return s

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict) -> "Settings":
        allowed = {f.name for f in fields(cls)}
        data = {key: raw[key] for key in raw if key in allowed}
        try:
            settings = cls(**data)
        except (TypeError, ValueError):
            settings = cls()
        return settings.normalized()

    @classmethod
    def load(cls) -> "Settings":
        try:
            with open(config_path(), "r", encoding="utf-8") as handle:
                raw = json.load(handle)
            if isinstance(raw, dict):
                return cls.from_dict(raw)
        except (OSError, ValueError):
            pass
        return cls()

    def save(self) -> None:
        path = config_path()
        temp = path + ".tmp"
        try:
            with open(temp, "w", encoding="utf-8") as handle:
                json.dump(self.normalized().to_dict(), handle, ensure_ascii=False, indent=2)
            os.replace(temp, path)
        except OSError:
            pass


# ---------------------------------------------------------------- профили


def presets_path() -> str:
    return os.path.join(config_dir(), "presets.json")


def _read_json(path: str):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def load_presets() -> dict[str, dict]:
    raw = _read_json(presets_path())
    if not isinstance(raw, dict):
        return {}
    data = raw.get("presets")
    if not isinstance(data, dict):
        data = raw
    presets: dict[str, dict] = {}
    for name, value in data.items():
        if isinstance(name, str) and name and isinstance(value, dict):
            presets[name] = Settings.from_dict(value).to_dict()
    return presets


def save_presets(presets: dict[str, dict]) -> None:
    path = presets_path()
    temp = path + ".tmp"
    payload = {"version": EXPORT_VERSION, "presets": presets}
    try:
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        os.replace(temp, path)
    except OSError:
        pass


# ---------------------------------------------------------------- экспорт/импорт


def export_settings(settings: Settings, path: str) -> None:
    payload = {
        "app": APP_NAME,
        "version": EXPORT_VERSION,
        "settings": settings.normalized().to_dict(),
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)


def import_settings(path: str) -> Settings:
    raw = _read_json(path)
    if not isinstance(raw, dict):
        raise ValueError("файл не является JSON-настройками ScreenTune")
    data = raw.get("settings")
    if not isinstance(data, dict):
        data = raw
    known = {f.name for f in fields(Settings)}
    if not (known & set(data.keys())):
        raise ValueError("в файле нет знакомых настроек ScreenTune")
    return Settings.from_dict(data)
