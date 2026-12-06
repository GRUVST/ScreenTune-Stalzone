"""Движок: замер центра экрана с заданной частотой и плавная подстройка гаммы."""

from __future__ import annotations

import collections
import logging
import math
import threading
import time
from dataclasses import dataclass, replace

from . import schedule
from .curve import IDENTITY_LUT, Curve
from .procs import is_process_on_monitor, process_running
from .settings import Settings
from .win32 import (
    GammaController,
    ScreenSampler,
    Sample,
    lower_current_thread_priority,
    monitors,
)

log = logging.getLogger(__name__)

TICK = 1.0 / 40.0            # частота сглаживания
MEASURE_TAU = 0.57           # постоянная времени сглаживания измерений, с
GAMMA_MIN_INTERVAL = 1.0 / 10.0  # не чаще 10 записей гаммы в секунду (стабильность звука)
GAMMA_MIN_DELTA = 64         # пропускать изменения меньше 1/1024 шкалы (незаметны глазом)
REAPPLY_INTERVAL = 10.0      # страховка: Windows иногда сбрасывает гамму
REFRESH_INTERVAL = 5.0       # перечитать список мониторов

MAX_LIFT = 0.42              # предел сдвига, чтобы экран не стал полностью чёрным/белым
MIN_CONTRAST = 0.25
MAX_CONTRAST = 2.20

# --- распознавание режима ПНВ по общему среднему цвету сцены ---
NVG_SCENE_SIZE = 64          # сторона сжатого снимка всей сцены
# Яркость проверяется ровно одним порогом — тем же ползунком «ПНВ: вход»
# на вкладке «ПНВ и ночь», от которого считается и сила режима. Второго
# порога яркости здесь нет: раньше он жил в чувствительности и мог
# сработать на сцене, где рамп ещё 0 %, то есть ПНВ включался без эффекта.
NVG_SAT_HARD = 0.20        # порог насыщенности при чувствительности 0
NVG_SAT_EASY = 0.64        # порог насыщенности при чувствительности 100
NVG_WHITE_SAT = 0.10       # «почти белый» вариант: оттенок не важен
NVG_HUE_MIN = 65.0         # зелёный ... голубой ... синий
NVG_HUE_MAX = 275.0
# Подтверждение по времени, а не по числу сканов: срабатывание не зависит
# от выбранной частоты срабатывания ПНВ.
NVG_ENTER_TIME = 0.09      # столько секунд подряд сцена должна быть «ПНВ»
NVG_EXIT_TIME = 0.30       # и столько — чтобы выключиться
NVG_SCENE_TAU = 0.12       # сглаживание замеров сцены (быстрое, чтобы не «залипало»)
NVG_BLEND_TAU = 0.22       # время перехода в ПНВ, не зависит от общей плавности

# --- режим ночи: работает на том же кадре сцены, что и детект ПНВ ---
NIGHT_ENTER_TIME = 0.09    # столько секунд сцена должна быть тёмной
NIGHT_EXIT_TIME = 0.35     # столько — чтобы режим выключился
NIGHT_HYST = 14.0          # запас по яркости при выходе, чтобы не мигать на пороге
NIGHT_BLEND_TAU = 0.25     # время перехода в ночной режим
NIGHT_SHADOW_PIVOT = 0.22  # точка, вокруг которой растягиваются тёмные тона

# --- авто-включение по процессу игры ---
PROCESS_CHECK_INTERVAL = 1.0  # как часто проверять окно игры, с


def mode_ramp(value: float, start: float, full: float) -> float:
    """0..1: сила режима растёт от порога входа до порога полной силы."""
    span = full - start
    if span <= 0.0:
        return 1.0 if value >= start else 0.0
    ratio = (value - start) / span
    return 0.0 if ratio < 0.0 else 1.0 if ratio > 1.0 else ratio


@dataclass(slots=True)
class Snapshot:
    running: bool = False
    lum: float = 0.0
    spread: float = 0.0
    r: float = 0.0
    g: float = 0.0
    b: float = 0.0
    lift: float = 0.0
    contrast: float = 1.0
    displays: int = 0
    scan_hz: float = 0.0
    scan_ms: float = 0.0
    error: str = ""
    supported: bool = True
    nvg: bool = False
    nvg_detected: bool = False
    nvg_blend: float = 0.0
    scene_ok: bool = False
    scene_lum: float = 0.0
    scene_sat: float = 0.0
    scene_nvg: bool = False
    night: bool = False
    night_detected: bool = False
    night_blend: float = 0.0
    scene_reason: str = ""
    process_ok: bool = True
    process_running: bool = False
    monitor_index: int = 0
    monitor_count: int = 0
    monitor_label: str = ""


def nvg_sat_limit(sensitivity: int) -> float:
    """Насколько цветной может быть сцена, чтобы считаться картинкой ПНВ."""
    sens = min(max(float(sensitivity), 0.0), 100.0) / 100.0
    return NVG_SAT_HARD + (NVG_SAT_EASY - NVG_SAT_HARD) * sens


def nvg_scene_reason(
    sample: Sample, sensitivity: int = 50, lum_min: float = 0.0
) -> str:
    """Почему сцена похожа или не похожа на ПНВ.

    Возвращает ``nvg`` (сцена подходит), ``dark`` (тусклее порога входа),
    ``color`` (слишком насыщенная) или ``hue`` (оттенок не зелёный/голубой).
    Порог яркости здесь один — ``lum_min`` из настроек входа в режим.
    """
    r, g, b = sample.r, sample.g, sample.b
    high = max(r, g, b)
    low = min(r, g, b)
    sat = 0.0 if high <= 1.0 else (high - low) / high
    if sample.lum < lum_min:
        return "dark"
    if sat > nvg_sat_limit(sensitivity):
        return "color"
    if sat <= NVG_WHITE_SAT:
        return "nvg"
    delta = high - low
    if high == r:
        hue = (60.0 * (g - b) / delta + 360.0) % 360.0
    elif high == g:
        hue = 60.0 * (b - r) / delta + 120.0
    else:
        hue = 60.0 * (r - g) / delta + 240.0
    return "nvg" if NVG_HUE_MIN <= hue <= NVG_HUE_MAX else "hue"


def looks_like_nvg(
    sample: Sample, sensitivity: int = 50, lum_min: float = 0.0
) -> bool:
    """Сцена блеклая и холодная (зелёная/голубая/почти белая) и не темнее входа."""
    return nvg_scene_reason(sample, sensitivity, lum_min) == "nvg"


class Engine(threading.Thread):
    """Фоновый поток управления. Все публичные методы потокобезопасны."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(daemon=True, name="screentune-engine")
        self._lock = threading.RLock()
        self._settings = settings.normalized()
        self._enabled = bool(self._settings.enabled)
        self._stop_event = threading.Event()

        self._gamma: GammaController | None = None
        self._sampler: ScreenSampler | None = None
        self._sample = Sample(0.0, 0.0, 0.0, 0.0, 0.0)
        self._lum_smooth: float | None = None
        self._spread_smooth: float | None = None
        self._scan_ms = 0.0
        self._scan_times: collections.deque[float] = collections.deque(maxlen=8)

        self._cur_lift = 0.0
        self._cur_contrast = 1.0
        self._tgt_lift = 0.0
        self._tgt_contrast = 1.0
        self._cur_nvg = 0.0
        self._tgt_nvg = 0.0
        self._cur_night = 0.0
        self._tgt_night = 0.0

        self._night_detected = False
        self._night_on_since: float | None = None
        self._night_off_since: float | None = None
        self._night_flip = False

        self._nvg_detected = False
        self._nvg_on_since: float | None = None
        self._nvg_off_since: float | None = None
        self._nvg_flip = False

        self._process_ok = True
        self._process_running = False
        self._process_override = False
        self._last_process_check = 0.0

        self._monitor_list: list = []
        self._capture_monitor: str | None = None
        self._capture_rect: tuple[int, int, int, int] | None = None
        self._monitor_label = ""
        self._last_monitor_refresh = 0.0
        self._scene_ok = False
        self._scene_lum = 0.0
        self._scene_sat = 0.0
        self._scene_nvg = False
        self._scene_reason = ""
        self._scene_ema: list[float] | None = None
        self._scene_time = 0.0
        self._last_scene_check = 0.0

        self._lut_normal: list[float] = list(IDENTITY_LUT)
        self._lut_nvg: list[float] = list(IDENTITY_LUT)
        self._lut_night: list[float] = list(IDENTITY_LUT)
        self._refresh_curves(self._settings)

        self._last_curve_key: tuple[int, ...] | None = None
        self._last_gamma_write = 0.0
        self._last_reapply = 0.0
        self._last_refresh = 0.0
        self._next_sample = 0.0
        self._last_capture = 0.0
        self._last_probe = 0.0
        self._last_tick = 0.0
        self._restored = True

        self._state = Snapshot(supported=True)
        self._error = ""
        self._fail_count = 0
        self._backend = "gdi"

    # ------------------------------------------------------------ public API

    def update_settings(self, settings: Settings) -> None:
        settings = settings.normalized()
        with self._lock:
            old = self._settings
            self._settings = settings
            if settings.scan_hz != old.scan_hz:
                # Не ждём старый интервал: сразу берём новый темп сканирования.
                self._next_sample = 0.0
            if settings.nvg_rate_hz != old.nvg_rate_hz:
                self._last_probe = 0.0
                # Новая частота — сразу новый темп сканирования.
                self._next_sample = 0.0
            if (
                settings.nvg_force != old.nvg_force
                or settings.nvg_auto != old.nvg_auto
                or settings.nvg_strength != old.nvg_strength
                or settings.nvg_ramp_start != old.nvg_ramp_start
                or settings.nvg_ramp_full != old.nvg_ramp_full
            ):
                # Принудительное включение и сила влияют на рампу сразу,
                # без ожидания очередного «шага» сглаживания.
                self._nvg_off_since = None
                self._nvg_on_since = None
                self._last_curve_key = None
                self._last_gamma_write = 0.0
            if (
                settings.night_auto != old.night_auto
                or settings.night_threshold != old.night_threshold
                or settings.night_brightness != old.night_brightness
                or settings.night_contrast != old.night_contrast
                or settings.night_ramp_full != old.night_ramp_full
            ):
                self._night_on_since = None
                self._night_off_since = None
                self._last_curve_key = None
                self._last_gamma_write = 0.0
            if (
                settings.auto_process != old.auto_process
                or settings.target_process != old.target_process
            ):
                # Смена игры — сразу проверяем её, без ожидания интервала.
                self._last_process_check = 0.0
                self._process_override = False
            if settings.monitor_index != old.monitor_index:
                self._last_refresh = 0.0
            if (
                settings.curve_normal != old.curve_normal
                or settings.curve_nvg != old.curve_nvg
                or settings.curve_night != old.curve_night
            ):
                self._refresh_curves(settings)
                self._last_curve_key = None
            if settings.enabled != self._enabled:
                self._set_enabled_locked(settings.enabled)

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._set_enabled_locked(bool(enabled))
            self._settings.enabled = bool(enabled)

    def override_process_gate(self) -> None:
        """Игрок сам прервал авто-включение по процессу (Ctrl+Alt+P).

        Пока состояние игры не изменится, эффект не выключается сам.
        """
        with self._lock:
            self._process_override = True
            self._last_curve_key = None
            self._last_gamma_write = 0.0

    def emergency_stop(self) -> None:
        """Пауза + мгновенный возврат исходной гаммы."""
        self.set_enabled(False)

    def snapshot(self) -> Snapshot:
        with self._lock:
            return replace(self._state)

    def stop(self) -> None:
        self._stop_event.set()
        self.join(timeout=3.0)
        gamma = self._gamma
        if gamma is not None:
            try:
                gamma.close()
            except Exception:  # noqa: BLE001
                log.exception("не удалось восстановить гамму")

    # ------------------------------------------------------------ internals

    def _set_enabled_locked(self, enabled: bool) -> None:
        self._enabled = enabled
        if enabled:
            self._cur_lift = 0.0
            self._cur_contrast = 1.0
            self._tgt_lift = 0.0
            self._tgt_contrast = 1.0
            self._cur_nvg = 0.0
            self._tgt_nvg = 0.0
            self._cur_night = 0.0
            self._tgt_night = 0.0
            self._last_curve_key = None
            self._last_gamma_write = 0.0
            self._next_sample = 0.0
            self._last_capture = 0.0
            self._last_probe = 0.0
            self._last_tick = 0.0
            self._nvg_on_since = None
            self._nvg_off_since = None
            self._nvg_flip = False
            self._night_detected = False
            self._night_on_since = None
            self._night_off_since = None
            self._night_flip = False
            self._scene_ema = None
            self._scene_time = 0.0
            self._last_scene_check = 0.0
            self._restored = False
        else:
            self._restored = False

    def run(self) -> None:
        lower_current_thread_priority()
        self._refresh_monitors()
        monitor = self._monitor_for(self._settings)
        if monitor is not None:
            self._capture_monitor = monitor.device
            self._capture_rect = monitor.rect
            self._monitor_label = self._label_for(monitor, self._settings)
        self._open_capture()

        try:
            self._gamma = GammaController()
            if self._gamma.display_count == 0:
                self._set_error("Не найдено ни одного дисплея")
        except Exception as exc:  # noqa: BLE001
            self._gamma = None
            self._set_error(f"Гамма недоступна: {exc}")

        with self._lock:
            self._state.displays = self._gamma.display_count if self._gamma else 0
            self._state.supported = bool(self._gamma and self._gamma.display_count)
            self._restored = not self._enabled
        if self._gamma is not None:
            try:
                self._gamma.set_target(self._capture_monitor)
            except Exception:  # noqa: BLE001
                log.debug("не удалось выбрать монитор", exc_info=True)

        try:
            while not self._stop_event.is_set():
                self._tick()
        finally:
            if self._gamma is not None:
                try:
                    self._gamma.restore()
                except Exception:  # noqa: BLE001
                    log.exception("ошибка восстановления гаммы")
            closed: set[int] = set()
            for sampler in (self._sampler,):
                if sampler is None or id(sampler) in closed:
                    continue
                closed.add(id(sampler))
                try:
                    sampler.close()
                except Exception:  # noqa: BLE001
                    log.exception("ошибка закрытия захвата")

    def _open_capture(self) -> None:
        """DXGI предпочтительнее: GDI-захват стоит ~13 мс на вызов и мешает звуку."""
        try:
            from .dxgi import DxgiSampler

            sampler = DxgiSampler(self._capture_rect)
            self._sampler = sampler
            self._backend = "dxgi"
            log.info("захват экрана: DXGI Desktop Duplication")
            return
        except Exception as exc:  # noqa: BLE001
            log.info("DXGI недоступен (%s), перехожу на GDI", exc)

        try:
            self._sampler = ScreenSampler()
            self._backend = "gdi"
        except Exception as exc:  # noqa: BLE001
            self._sampler = None
            self._set_error(f"Захват экрана недоступен: {exc}")

    def _switch_to_gdi(self) -> None:
        """Если DXGI перестал отдавать кадры (например, эксклюзивный полноэкранный
        режим), возвращаемся на GDI, чтобы яркость продолжала подстраиваться."""
        log.warning("DXGI перестал отдавать кадры, перехожу на GDI")
        old = self._sampler
        self._sampler = None
        if old is not None:
            try:
                old.close()
            except Exception:  # noqa: BLE001
                log.debug("ошибка закрытия DXGI", exc_info=True)
        try:
            self._sampler = ScreenSampler()
            self._backend = "gdi"
            self._fail_count = 0
        except Exception as exc:  # noqa: BLE001
            self._set_error(f"Захват экрана недоступен: {exc}")

    # ------------------------------------------------------------ мониторы

    def _refresh_monitors(self) -> None:
        try:
            found = monitors()
        except Exception:  # noqa: BLE001
            log.debug("не удалось перечислить мониторы", exc_info=True)
            return
        if found:
            self._monitor_list = found

    def _monitor_for(self, settings: Settings):
        if not self._monitor_list:
            return None
        index = int(settings.monitor_index)
        if index < 0 or index >= len(self._monitor_list):
            index = 0
        return self._monitor_list[index]

    @staticmethod
    def _label_for(monitor, settings: Settings) -> str:
        if monitor is None:
            return ""
        try:
            index = min(settings.monitor_index, max(0, 15)) + 1
        except (TypeError, ValueError):
            index = 1
        return f"монитор {index} · {monitor.width}×{monitor.height}"

    def _sync_capture_target(self, settings: Settings, gamma) -> None:
        """Переводит захват и гамму на выбранный монитор, если он изменился."""
        monitor = self._monitor_for(settings)
        if monitor is None:
            return
        self._monitor_label = self._label_for(monitor, settings)
        if monitor.device == self._capture_monitor:
            return
        self._capture_monitor = monitor.device
        self._capture_rect = monitor.rect
        if gamma is not None:
            try:
                gamma.set_target(monitor.device)
            except Exception:  # noqa: BLE001
                log.debug("не удалось выбрать монитор", exc_info=True)
        old = self._sampler
        self._sampler = None
        if old is not None:
            try:
                old.close()
            except Exception:  # noqa: BLE001
                log.debug("ошибка закрытия захвата", exc_info=True)
        self._open_capture()
        self._last_curve_key = None
        self._last_gamma_write = 0.0

    # ------------------------------------------------------------ процесс

    def _update_process_gate(self, settings: Settings, now: float) -> None:
        """Включает эффект только когда игра открыта на выбранном мониторе."""
        target = settings.target_process.strip()
        if not settings.auto_process or not target:
            self._process_ok = True
            self._process_running = False
            self._process_override = False
            return
        if self._last_process_check and (
            now - self._last_process_check < PROCESS_CHECK_INTERVAL
        ):
            return
        self._last_process_check = now
        try:
            running = process_running(target)
            active = running and is_process_on_monitor(
                target, self._monitor_for(settings)
            )
        except Exception:  # noqa: BLE001
            log.debug("проверка процесса не удалась", exc_info=True)
            return
        self._process_running = running
        if active != self._process_ok:
            self._process_ok = active
            self._process_override = False
            self._last_curve_key = None
            self._last_gamma_write = 0.0
            log.info(
                "игра %s %s", target, "открыта" if active else "закрыта/не на мониторе"
            )

    def _process_gate(self) -> float:
        return 1.0 if (self._process_ok or self._process_override) else 0.0

    def _tick(self) -> None:
        now = time.perf_counter()
        with self._lock:
            settings = self._settings
            enabled = self._enabled
            gamma = self._gamma

        if not enabled or gamma is None:
            if not self._restored:
                self._restore(gamma)
            self._publish(running=False)
            time.sleep(0.05)
            return

        if (now - self._last_refresh) > REFRESH_INTERVAL:
            self._last_refresh = now
            try:
                gamma.refresh()
            except Exception:  # noqa: BLE001
                log.debug("refresh дисплеев не удался", exc_info=True)
            self._refresh_monitors()
            self._sync_capture_target(settings, gamma)
            self._last_curve_key = None

        # Захват идёт с той частотой, которая выше: частота сканирования центра
        # или частота срабатывания ПНВ. Кадр один на оба замера, поэтому сцена
        # больше никогда не бывает старше кадра, а реакция ПНВ не «залипает».
        scan_interval = 1.0 / max(1.0, float(settings.scan_hz))
        interval = scan_interval
        if settings.nvg_auto or settings.nvg_force or settings.night_auto:
            interval = min(interval, 1.0 / max(1.0, float(settings.nvg_rate_hz)))
        if now >= self._next_sample:
            self._capture(settings)
            self._next_sample = now + interval

        dt = now - self._last_tick if self._last_tick else TICK
        self._last_tick = now
        dt = min(max(dt, 0.0), 0.25)
        # Реагируем на переключение force/auto сразу, не дожидаясь скана.
        self._update_process_gate(settings, now)
        self._update_mode_targets(settings)
        self._smooth(settings, dt)
        self._apply(now, gamma, settings)
        self._publish(running=True)

        elapsed = time.perf_counter() - now
        time.sleep(max(0.0, TICK - elapsed))

    def _capture(self, settings: Settings) -> None:
        sampler = self._sampler
        if sampler is None:
            return
        started = time.perf_counter()
        scene: Sample | None = None
        try:
            grab_with_scene = getattr(sampler, "grab_with_scene", None)
            if grab_with_scene is not None:
                # Один кадр — и центр, и вся сцена: детект ПНВ всегда свежий,
                # даже если центр снимается чаще (раньше сцена «залипала»).
                sample, scene = grab_with_scene(
                    settings.region, NVG_SCENE_SIZE, self._capture_rect
                )
            else:
                sample = sampler.grab(settings.region, self._capture_rect)
        except Exception as exc:  # noqa: BLE001
            self._fail_count += 1
            if self._fail_count == 1:
                log.warning("скан экрана не удался: %s", exc)
            if self._fail_count >= 5 and self._backend == "dxgi":
                self._switch_to_gdi()
            return
        self._fail_count = 0
        captured_at = time.perf_counter()
        self._scan_ms = (captured_at - started) * 1000.0
        self._sample = sample
        self._scan_times.append(captured_at)

        # Слегка сглаживаем измерения, чтобы текст/анимация не «дёргали» яркость.
        # Постоянная времени задана в секундах, поэтому поведение не зависит от частоты сканов.
        dt = captured_at - self._last_capture if self._last_capture else 0.0
        self._last_capture = captured_at
        if self._lum_smooth is None or dt <= 0.0:
            self._lum_smooth = sample.lum
            self._spread_smooth = sample.spread
        else:
            alpha = 1.0 - math.exp(-min(dt, 1.0) / MEASURE_TAU)
            self._lum_smooth += (sample.lum - self._lum_smooth) * alpha
            self._spread_smooth += (sample.spread - self._spread_smooth) * alpha

        if scene is not None:
            # Сцену проверяем ровно с выбранной частотой: кадр для центра может
            # сниматься чаще, но частота из настроек ПНВ больше не «растворяется»
            # в частоте сканирования (раньше побеждала большая из двух).
            scene_interval = 1.0 / max(1.0, float(settings.nvg_rate_hz))
            if captured_at - self._last_scene_check >= scene_interval - 0.001:
                self._last_scene_check = captured_at
                self._update_scene(scene, settings, captured_at)
                if self._nvg_flip or self._night_flip:
                    # Состояние режима только что изменилось — применяем рампу сразу,
                    # не дожидаясь ограничителя частоты записей и порога дельты.
                    self._nvg_flip = False
                    self._night_flip = False
                    self._last_curve_key = None
                    self._last_gamma_write = 0.0
        self._update_process_gate(settings, captured_at)
        self._update_mode_targets(settings)
        self._compute_targets(settings)

    # ------------------------------------------------------------ ПНВ

    def _update_scene(self, scene: Sample, settings: Settings, now: float) -> None:
        # Лёгкое сглаживание по времени: одиночный кадр (курсор, вспышка HUD)
        # не переключает режим, но реакция остаётся быстрой и не зависит
        # от частоты срабатывания.
        dt = now - self._scene_time if self._scene_time else 0.0
        self._scene_time = now
        if self._scene_ema is None or dt <= 0.0:
            self._scene_ema = [scene.r, scene.g, scene.b, scene.lum, scene.spread]
        else:
            alpha = 1.0 - math.exp(-min(dt, 1.0) / NVG_SCENE_TAU)
            ema = self._scene_ema
            ema[0] += (scene.r - ema[0]) * alpha
            ema[1] += (scene.g - ema[1]) * alpha
            ema[2] += (scene.b - ema[2]) * alpha
            ema[3] += (scene.lum - ema[3]) * alpha
            ema[4] += (scene.spread - ema[4]) * alpha

        r, g, b, lum, spread = self._scene_ema
        high = max(r, g, b)
        self._scene_ok = True
        self._scene_lum = lum
        self._scene_sat = 0.0 if high <= 0 else (high - min(r, g, b)) / high
        reason = nvg_scene_reason(
            Sample(r, g, b, lum, spread),
            settings.nvg_sensitivity,
            float(settings.nvg_ramp_start),
        )
        self._scene_reason = reason
        self._scene_nvg = reason == "nvg"

        if not (settings.nvg_auto and not settings.nvg_force):
            # Авто-определение выключено или ПНВ держится принудительно:
            # показания сцены обновляем, но подтверждение не копим.
            self._nvg_on_since = None
            self._nvg_off_since = None
            self._nvg_detected = False
        elif self._scene_nvg:
            self._nvg_off_since = None
            if self._nvg_on_since is None:
                self._nvg_on_since = now
            elif not self._nvg_detected and (now - self._nvg_on_since) >= NVG_ENTER_TIME:
                self._nvg_detected = True
                self._nvg_flip = True
                log.info(
                    "ПНВ обнаружен: rgb=(%.0f, %.0f, %.0f) lum=%.0f sat=%.2f",
                    r,
                    g,
                    b,
                    lum,
                    self._scene_sat,
                )
        else:
            self._nvg_on_since = None
            if self._nvg_detected:
                if self._nvg_off_since is None:
                    self._nvg_off_since = now
                elif (now - self._nvg_off_since) >= NVG_EXIT_TIME:
                    self._nvg_detected = False
                    self._nvg_flip = True
                    log.info("ПНВ выключен")

        self._update_night_detect(settings, lum, now)

    def _update_night_detect(self, settings: Settings, lum: float, now: float) -> None:
        """Режим ночи: сцена стала слишком тёмной (тот же замер, что у ПНВ)."""
        if not settings.night_auto:
            self._night_on_since = None
            self._night_off_since = None
            self._night_detected = False
            return

        threshold = float(settings.night_threshold)
        # Порог выхода выше порога входа: на границе режим не мигает.
        limit = threshold + NIGHT_HYST if self._night_detected else threshold
        if lum <= limit:
            self._night_off_since = None
            if self._night_on_since is None:
                self._night_on_since = now
            elif not self._night_detected and (now - self._night_on_since) >= NIGHT_ENTER_TIME:
                self._night_detected = True
                self._night_flip = True
                log.info("Ночной режим включён: яркость сцены %.0f ≤ %.0f", lum, threshold)
        else:
            self._night_on_since = None
            if self._night_detected:
                if self._night_off_since is None:
                    self._night_off_since = now
                elif (now - self._night_off_since) >= NIGHT_EXIT_TIME:
                    self._night_detected = False
                    self._night_flip = True
                    log.info("Ночной режим выключен")

    def _update_mode_targets(self, settings: Settings) -> None:
        gate = self._process_gate()
        if gate <= 0.0:
            self._tgt_night = 0.0
            self._tgt_nvg = 0.0
            return

        lum = self._scene_lum
        if settings.night_auto and self._night_detected:
            # Чем темнее сцена, тем сильнее ночной режим: от порога входа (0 %)
            # до порога максимального эффекта (100 %).
            self._tgt_night = 1.0 - mode_ramp(
                lum,
                float(settings.night_ramp_full),
                float(settings.night_threshold),
            )
        else:
            self._tgt_night = 0.0

        strength = settings.nvg_strength / 100.0
        if settings.nvg_force:
            self._nvg_detected = False
            self._nvg_on_since = None
            self._nvg_off_since = None
            self._tgt_nvg = strength
            return
        if not settings.nvg_auto:
            self._nvg_detected = False
            self._nvg_on_since = None
            self._nvg_off_since = None
            self._tgt_nvg = 0.0
            return
        if self._nvg_detected:
            # Та же идея для ПНВ: на пороге входа эффект слабый и растёт вместе
            # с яркостью сцены до максимума.
            ramp = mode_ramp(
                lum,
                float(settings.nvg_ramp_start),
                float(settings.nvg_ramp_full),
            )
            self._tgt_nvg = strength * ramp
        else:
            self._tgt_nvg = 0.0

    # ------------------------------------------------------------ curve

    def _refresh_curves(self, settings: Settings) -> None:
        self._lut_normal = Curve(settings.curve_normal).lut()
        self._lut_nvg = Curve(settings.curve_nvg).lut()
        self._lut_night = Curve(settings.curve_night).lut()

    @staticmethod
    def _lookup(lut: list[float], value: float) -> float:
        pos = value * 255.0
        if pos <= 0.0:
            return lut[0]
        if pos >= 255.0:
            return lut[255]
        index = int(pos)
        frac = pos - index
        return lut[index] + (lut[index + 1] - lut[index]) * frac

    def _compute_targets(self, settings: Settings) -> None:
        """Подбирает сдвиг гаммы так, чтобы средняя яркость попала в заданный коридор."""
        if self._process_gate() <= 0.0:
            # Игра не открыта на выбранном мониторе — экран не трогаем.
            self._tgt_lift = 0.0
            self._tgt_contrast = 1.0
            return
        lum = self._lum_smooth if self._lum_smooth is not None else self._sample.lum
        spread = self._spread_smooth if self._spread_smooth is not None else self._sample.spread

        low = min(settings.min_avg, settings.max_avg)
        high = max(settings.min_avg, settings.max_avg)
        target = low if lum < low else high if lum > high else lum

        if settings.auto_contrast:
            # Авто-контраст живёт только в коридоре «минимум—максимум»:
            # плоская сцена получает максимальный контраст, шумная — минимальный.
            low_contrast = min(
                settings.auto_contrast_min, settings.auto_contrast_max
            ) / 100.0
            high_contrast = max(
                settings.auto_contrast_min, settings.auto_contrast_max
            ) / 100.0
            ratio = min(max(spread / 64.0, 0.0), 1.0)
            contrast = high_contrast - (high_contrast - low_contrast) * ratio
        else:
            # Ручной контраст из вкладки «Основные».
            contrast = settings.contrast / 100.0
        contrast = min(max(contrast, MIN_CONTRAST), MAX_CONTRAST)

        # f(x) = contrast * (x - 0.5) + 0.5 + lift  =>  f(lum/255) = target/255
        lift = target / 255.0 - (contrast * (lum / 255.0 - 0.5) + 0.5)
        if abs(lift) < 0.003:
            lift = 0.0
        lift += settings.brightness / 100.0 * 0.4
        lift = min(max(lift, -MAX_LIFT), MAX_LIFT)

        # Время суток: к ночи картинка темнее и контрастнее, днём — как обычно.
        darken, gain = schedule.adjust(settings)
        lift = min(max(lift + darken, -MAX_LIFT), MAX_LIFT)
        contrast = min(max(contrast * gain, MIN_CONTRAST), MAX_CONTRAST)

        self._tgt_lift = lift
        self._tgt_contrast = contrast

    def _build_curve(self, settings: Settings) -> list[float]:
        lift = self._cur_lift
        contrast = self._cur_contrast
        blend = self._cur_nvg
        black = settings.nvg_black / 255.0
        white = settings.nvg_white / 255.0
        gamma = settings.nvg_gamma
        normal_lut = self._lut_normal
        nvg_lut = self._lut_nvg
        night_lut = self._lut_night
        night_blend = self._cur_night
        # Яркость и контраст тёмных тонов для ночного режима.
        night_lift = settings.night_brightness / 100.0 * 0.55
        night_gain = settings.night_contrast / 100.0

        curve = [0.0] * 256
        for i in range(256):
            x = i / 255.0
            y = contrast * (x - 0.5) + 0.5 + lift
            if y < 0.0:
                y = 0.0
            elif y > 1.0:
                y = 1.0
            # Пользовательская кривая обычного режима применяется после
            # авто-коррекции и задаёт итоговую форму рампы.
            value = self._lookup(normal_lut, y)
            if night_blend > 0.0005:
                # Ночь поднимает именно тени: вес падает к светам,
                # поэтому белое не выгорает, а тёмное становится различимым.
                shadow = (1.0 - value) * (1.0 - value)
                night_value = value + night_lift * shadow
                night_value += (
                    night_value - NIGHT_SHADOW_PIVOT
                ) * night_gain * shadow
                if night_value < 0.0:
                    night_value = 0.0
                elif night_value > 1.0:
                    night_value = 1.0
                night_value = self._lookup(night_lut, night_value)
                value += (night_value - value) * night_blend
            if blend > 0.0005:
                # Уровни ПНВ: тянем верхний диапазон, низ оставляем тёмным, но не чёрным.
                # Кривая применяется к уже сдвинутой яркости, чтобы коридор продолжал работать.
                level = black + (white - black) * (y ** gamma)
                nvg_value = self._lookup(nvg_lut, level)
                value += (nvg_value - value) * blend
            if value < 0.0:
                value = 0.0
            elif value > 1.0:
                value = 1.0
            curve[i] = value
        return curve

    def _smooth(self, settings: Settings, dt: float) -> None:
        tau = max(0.05, settings.smooth)
        alpha = 1.0 - math.exp(-dt / tau)
        self._cur_lift += (self._tgt_lift - self._cur_lift) * alpha
        self._cur_contrast += (self._tgt_contrast - self._cur_contrast) * alpha
        # Переход в ПНВ и обратно не должен тянуться вместе с общей плавностью
        # (до 3 с) — иначе режим ощущается как «залипший». Берём своё, короткое время.
        nvg_alpha = 1.0 - math.exp(-dt / min(tau, NVG_BLEND_TAU))
        self._cur_nvg += (self._tgt_nvg - self._cur_nvg) * nvg_alpha
        night_alpha = 1.0 - math.exp(-dt / min(tau, NIGHT_BLEND_TAU))
        self._cur_night += (self._tgt_night - self._cur_night) * night_alpha
        if abs(self._tgt_lift - self._cur_lift) < 0.0008:
            self._cur_lift = self._tgt_lift
        if abs(self._tgt_contrast - self._cur_contrast) < 0.0008:
            self._cur_contrast = self._tgt_contrast
        if abs(self._tgt_nvg - self._cur_nvg) < 0.0015:
            self._cur_nvg = self._tgt_nvg
        if abs(self._tgt_night - self._cur_night) < 0.0015:
            self._cur_night = self._tgt_night
    def _apply(self, now: float, gamma: GammaController, settings: Settings) -> None:
        curve = self._build_curve(settings)
        # Сравниваем 16-битную рампу: изменение меньше 1/1024 полной шкалы
        # (примерно 0.25 из 255) глаз всё равно не различит.
        ramp16 = tuple(int(y * 65535.0 + 0.5) for y in curve)
        if self._last_curve_key is None:
            changed = True
        else:
            changed = max(
                abs(a - b) for a, b in zip(ramp16, self._last_curve_key)
            ) >= GAMMA_MIN_DELTA
        reapply_due = (now - self._last_reapply) > REAPPLY_INTERVAL
        if not changed and not reapply_due:
            return
        # Ограничиваем частоту записей LUT: при 40 Гц они давали заметную
        # нагрузку на драйвер дисплея и провоцировали щелчки в общем аудио.
        if not reapply_due and (now - self._last_gamma_write) < GAMMA_MIN_INTERVAL:
            return
        try:
            gamma.apply_curve(curve)
        except Exception:  # noqa: BLE001
            log.warning("не удалось применить гамму", exc_info=True)
            return
        self._last_curve_key = ramp16
        self._last_gamma_write = now
        self._last_reapply = now

    def _restore(self, gamma: GammaController | None) -> None:
        if gamma is not None:
            try:
                gamma.restore()
            except Exception:  # noqa: BLE001
                log.debug("restore не удался", exc_info=True)
        self._last_curve_key = None
        self._last_gamma_write = 0.0
        self._last_reapply = 0.0
        self._restored = True

    def _set_error(self, message: str) -> None:
        self._error = message
        log.error(message)

    def _publish(self, running: bool) -> None:
        now = time.perf_counter()
        while self._scan_times and now - self._scan_times[0] > 2.0:
            self._scan_times.popleft()
        scan_hz = 0.0
        if len(self._scan_times) >= 2:
            span = self._scan_times[-1] - self._scan_times[0]
            if span > 0:
                scan_hz = (len(self._scan_times) - 1) / span

        sample = self._sample
        with self._lock:
            self._state = Snapshot(
                running=running,
                lum=sample.lum,
                spread=sample.spread,
                r=sample.r,
                g=sample.g,
                b=sample.b,
                lift=self._cur_lift,
                contrast=self._cur_contrast,
                displays=self._gamma.display_count if self._gamma else 0,
                scan_hz=scan_hz,
                scan_ms=self._scan_ms,
                error=self._error,
                supported=bool(self._gamma and self._gamma.display_count),
                nvg=self._cur_nvg > 0.02,
                nvg_detected=self._nvg_detected,
                nvg_blend=self._cur_nvg,
                scene_ok=self._scene_ok,
                scene_lum=self._scene_lum,
                scene_sat=self._scene_sat,
                scene_nvg=self._scene_nvg,
                night=self._cur_night > 0.02,
                night_detected=self._night_detected,
                night_blend=self._cur_night,
                scene_reason=self._scene_reason,
                process_ok=self._process_ok,
                process_running=self._process_running,
                monitor_index=self._settings.monitor_index,
                monitor_count=len(self._monitor_list),
                monitor_label=self._monitor_label,
            )
