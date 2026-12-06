"""Низкоуровневый слой Windows: гамма-рампы, захват экрана, мониторы, горячие клавиши."""

from __future__ import annotations

import ctypes
import math
import threading
from ctypes import wintypes
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WM_APP = 0x8000
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
COLORONCOLOR = 3
ERROR_ALREADY_EXISTS = 183

MONITOR_DEFAULTTOPRIMARY = 1
DISPLAY_DEVICE_ATTACHED_TO_DESKTOP = 0x1


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


@dataclass(frozen=True)
class Monitor:
    """Монитор рабочего стола: имя устройства и прямоугольник в пикселях."""

    device: str
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def rect(self) -> tuple[int, int, int, int]:
        return (self.left, self.top, self.right, self.bottom)

    def contains(self, x: float, y: float) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("DeviceName", wintypes.WCHAR * 32),
        ("DeviceString", wintypes.WCHAR * 128),
        ("StateFlags", wintypes.DWORD),
        ("DeviceID", wintypes.WCHAR * 128),
        ("DeviceKey", wintypes.WCHAR * 128),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


# ---------------------------------------------------------------- prototypes

user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM
)
user32.EnumDisplayMonitors.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(RECT),
    MONITORENUMPROC,
    wintypes.LPARAM,
]
user32.EnumDisplayMonitors.restype = wintypes.BOOL
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.EnumDisplayDevicesW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.POINTER(DISPLAY_DEVICEW),
    wintypes.DWORD,
]
user32.EnumDisplayDevicesW.restype = wintypes.BOOL
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
]
user32.GetMessageW.restype = ctypes.c_int
user32.PeekMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
    wintypes.UINT,
]
user32.PeekMessageW.restype = wintypes.BOOL
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL

gdi32.CreateDCW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
gdi32.CreateDCW.restype = wintypes.HDC
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteDC.restype = wintypes.BOOL
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.BitBlt.argtypes = [
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.DWORD,
]
gdi32.BitBlt.restype = wintypes.BOOL
gdi32.GetDIBits.argtypes = [
    wintypes.HDC,
    wintypes.HBITMAP,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.c_void_p,
    ctypes.POINTER(BITMAPINFO),
    wintypes.UINT,
]
gdi32.GetDIBits.restype = ctypes.c_int
gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(BITMAPINFO),
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.StretchBlt.argtypes = [
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.DWORD,
]
gdi32.StretchBlt.restype = wintypes.BOOL
gdi32.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
gdi32.SetStretchBltMode.restype = ctypes.c_int
gdi32.SetDeviceGammaRamp.argtypes = [wintypes.HDC, ctypes.c_void_p]
gdi32.SetDeviceGammaRamp.restype = wintypes.BOOL
gdi32.GetDeviceGammaRamp.argtypes = [wintypes.HDC, ctypes.c_void_p]
gdi32.GetDeviceGammaRamp.restype = wintypes.BOOL

kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetCurrentThread.argtypes = []
kernel32.GetCurrentThread.restype = wintypes.HANDLE
kernel32.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]
kernel32.SetThreadPriority.restype = wintypes.BOOL
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE

THREAD_PRIORITY_BELOW_NORMAL = -1


# ---------------------------------------------------------------- helpers

def enable_dpi_awareness() -> None:
    """Делает процесс DPI-осознанным, чтобы координаты были в физических пикселях."""
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
        return
    except (AttributeError, OSError):
        pass
    try:
        user32.SetProcessDPIAware()
    except AttributeError:
        pass


def primary_monitor_rect() -> tuple[int, int, int, int]:
    point = wintypes.POINT(0, 0)
    hmon = user32.MonitorFromPoint(point, MONITOR_DEFAULTTOPRIMARY)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
        r = info.rcMonitor
        return (r.left, r.top, r.right, r.bottom)
    return (0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))


def monitors() -> list[Monitor]:
    """Все мониторы рабочего стола в стабильном порядке (слева направо, сверху вниз)."""
    found: list[Monitor] = []

    def callback(hmon, _hdc, _rect, _param) -> bool:
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return True
        r = info.rcMonitor
        found.append(
            Monitor(str(info.szDevice), r.left, r.top, r.right, r.bottom)
        )
        return True

    try:
        user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(callback), 0)
    except (AttributeError, OSError):
        pass
    if not found:
        left, top, right, bottom = primary_monitor_rect()
        found.append(Monitor("", left, top, right, bottom))
    found.sort(key=lambda m: (m.left, m.top))
    return found


VK_MENU = 0x12


def alt_pressed() -> bool:
    """Клавиша Alt сейчас зажата — для подсказок по наведению."""
    try:
        return bool(user32.GetAsyncKeyState(VK_MENU) & 0x8000)
    except Exception:  # noqa: BLE001
        return False


def attached_display_devices() -> list[str]:
    names: list[str] = []
    index = 0
    while True:
        device = DISPLAY_DEVICEW()
        device.cb = ctypes.sizeof(DISPLAY_DEVICEW)
        if not user32.EnumDisplayDevicesW(None, index, ctypes.byref(device), 0):
            break
        if device.StateFlags & DISPLAY_DEVICE_ATTACHED_TO_DESKTOP:
            names.append(device.DeviceName)
        index += 1
    return names


def lower_current_thread_priority() -> bool:
    """Опускает приоритет текущего потока чуть ниже обычного.

    Движку не нужна реакция в миллисекундах, а звуковой тракт Windows должен
    получать процессор раньше фонового сканирования экрана.
    """
    try:
        handle = kernel32.GetCurrentThread()
        return bool(kernel32.SetThreadPriority(handle, THREAD_PRIORITY_BELOW_NORMAL))
    except (AttributeError, OSError):
        return False


def acquire_single_instance(name: str = "Local\\ScreenTune.SingleInstance"):
    """Возвращает (успех, handle). Если программа уже запущена — успех = False."""
    handle = kernel32.CreateMutexW(None, True, name)
    if not handle:
        return True, None
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        return False, handle
    return True, handle


# ---------------------------------------------------------------- gamma

RAMP_SIZE = 768  # 3 канала x 256 значений
IDENTITY_RAMP = tuple(int(round(i / 255.0 * 65535)) for i in range(256)) * 3


@dataclass
class _Display:
    name: str
    hdc: int
    base: tuple[int, ...]


class GammaController:
    """Применяет произвольную кривую (256 отсчётов) ко всем активным дисплеям."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._displays: list[_Display] = []
        self._ramp = (wintypes.WORD * RAMP_SIZE)()
        self._target: str | None = None
        self.errors = 0
        self.refresh()

    @property
    def display_count(self) -> int:
        with self._lock:
            return len(self._displays)

    def refresh(self) -> None:
        names = attached_display_devices()
        with self._lock:
            if [d.name for d in self._displays] == names:
                return
            self._close_locked()
            for name in names:
                hdc = gdi32.CreateDCW("DISPLAY", name, None, None)
                if not hdc:
                    continue
                base_ramp = (wintypes.WORD * RAMP_SIZE)()
                if not gdi32.GetDeviceGammaRamp(hdc, ctypes.byref(base_ramp)):
                    for i, value in enumerate(IDENTITY_RAMP):
                        base_ramp[i] = value
                self._displays.append(_Display(name, hdc, tuple(base_ramp)))

    def set_target(self, device: str | None) -> None:
        """Ограничивает эффект одним монитором (None — все мониторы)."""
        with self._lock:
            if device == self._target:
                return
            self.restore()
            self._target = device

    @property
    def target(self) -> str | None:
        with self._lock:
            return self._target

    def apply_curve(self, values) -> bool:
        """values: 256 чисел 0..1 (одинаковая кривая для R, G и B)."""
        with self._lock:
            if not self._displays:
                return False
            ramp = self._ramp
            for i in range(256):
                y = values[i]
                if y < 0.0:
                    y = 0.0
                elif y > 1.0:
                    y = 1.0
                value = int(y * 65535.0 + 0.5)
                ramp[i] = value
                ramp[256 + i] = value
                ramp[512 + i] = value
            ok = True
            for display in self._displays:
                if self._target is not None and display.name != self._target:
                    continue
                if not gdi32.SetDeviceGammaRamp(display.hdc, ctypes.byref(ramp)):
                    self.errors += 1
                    ok = False
            return ok

    def restore(self) -> None:
        with self._lock:
            for display in self._displays:
                base = (wintypes.WORD * RAMP_SIZE)(*display.base)
                gdi32.SetDeviceGammaRamp(display.hdc, ctypes.byref(base))

    def close(self) -> None:
        with self._lock:
            self.restore()
            self._close_locked()

    def _close_locked(self) -> None:
        for display in self._displays:
            if display.hdc:
                gdi32.DeleteDC(display.hdc)
        self._displays = []


# ---------------------------------------------------------------- screen capture


@dataclass(slots=True)
class Sample:
    r: float
    g: float
    b: float
    lum: float
    spread: float


class ScreenSampler:
    """Быстрый захват центра экрана через GDI (без наложений и хуков)."""

    def __init__(self) -> None:
        self._src = user32.GetDC(None)
        if not self._src:
            raise OSError("не удалось получить контекст экрана")
        self._mem = gdi32.CreateCompatibleDC(self._src)
        if not self._mem:
            user32.ReleaseDC(None, self._src)
            raise OSError("не удалось создать контекст захвата")
        self._bitmap = None
        self._old_bitmap = None
        self._bits = ctypes.c_void_p()
        self._size = 0
        self._scene_sampler: "ScreenSampler | None" = None
        self._info = BITMAPINFO()
        self._info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        self._info.bmiHeader.biPlanes = 1
        self._info.bmiHeader.biBitCount = 32
        self._info.bmiHeader.biCompression = 0

    def _ensure(self, size: int) -> None:
        if size == self._size and self._bitmap:
            return
        if self._bitmap:
            gdi32.SelectObject(self._mem, self._old_bitmap)
            gdi32.DeleteObject(self._bitmap)
            self._bitmap = None
            self._bits = ctypes.c_void_p()
        self._info.bmiHeader.biWidth = size
        self._info.bmiHeader.biHeight = -size  # сверху вниз
        self._info.bmiHeader.biSizeImage = 0
        # DIB-секция: BitBlt пишет сразу в нашу память, без отдельного GetDIBits.
        self._bitmap = gdi32.CreateDIBSection(
            self._src,
            ctypes.byref(self._info),
            DIB_RGB_COLORS,
            ctypes.byref(self._bits),
            None,
            0,
        )
        if not self._bitmap:
            raise OSError("не удалось создать битмап захвата")
        self._old_bitmap = gdi32.SelectObject(self._mem, self._bitmap)
        self._size = size

    def grab(self, size: int = 160, rect: tuple[int, int, int, int] | None = None) -> Sample:
        left, top, right, bottom = rect or primary_monitor_rect()
        width = right - left
        height = bottom - top
        size = max(16, min(int(size), width, height))
        if size % 2:
            size -= 1
        self._ensure(size)

        x = left + (width - size) // 2
        y = top + (height - size) // 2
        if not gdi32.BitBlt(self._mem, 0, 0, size, size, self._src, x, y, SRCCOPY):
            raise OSError("BitBlt не удался")
        return self._read_sample(size)

    def grab_scaled(self, size: int = 64, rect: tuple[int, int, int, int] | None = None) -> Sample:
        """Сжатый снимок всего монитора — для оценки общей сцены (детект ПНВ)."""
        left, top, right, bottom = rect or primary_monitor_rect()
        width = right - left
        height = bottom - top
        size = max(8, min(int(size), width, height))
        self._ensure(size)
        gdi32.SetStretchBltMode(self._mem, COLORONCOLOR)
        if not gdi32.StretchBlt(
            self._mem, 0, 0, size, size, self._src, left, top, width, height, SRCCOPY
        ):
            raise OSError("StretchBlt не удался")
        return self._read_sample(size)

    def grab_with_scene(
        self,
        size: int = 160,
        scene_size: int = 64,
        rect: tuple[int, int, int, int] | None = None,
    ) -> tuple[Sample, Sample]:
        """Центр и общая сцена — для свежего детекта ПНВ."""
        if self._scene_sampler is None:
            self._scene_sampler = ScreenSampler()
        return self.grab(size, rect), self._scene_sampler.grab_scaled(scene_size, rect)

    def _read_sample(self, size: int) -> Sample:
        data = ctypes.string_at(self._bits.value, size * size * 4)
        count = size * size
        mean_b = sum(data[0::4]) / count
        mean_g = sum(data[1::4]) / count
        mean_r = sum(data[2::4]) / count
        lum = 0.2126 * mean_r + 0.7152 * mean_g + 0.0722 * mean_b

        # Разброс яркости (контраст содержимого) — по подвыборке, быстро и достаточно точно.
        step = max(1, count // 1024)
        values: list[float] = []
        append = values.append
        for pixel in range(0, count, step):
            offset = pixel * 4
            append(0.2126 * data[offset + 2] + 0.7152 * data[offset + 1] + 0.0722 * data[offset])
        mean_v = sum(values) / len(values)
        variance = sum((v - mean_v) ** 2 for v in values) / len(values)
        spread = math.sqrt(variance)

        return Sample(mean_r, mean_g, mean_b, lum, spread)

    def close(self) -> None:
        if self._scene_sampler is not None:
            self._scene_sampler.close()
            self._scene_sampler = None
        if self._bitmap:
            gdi32.SelectObject(self._mem, self._old_bitmap)
            gdi32.DeleteObject(self._bitmap)
            self._bitmap = None
        if self._mem:
            gdi32.DeleteDC(self._mem)
            self._mem = None
        if self._src:
            user32.ReleaseDC(None, self._src)
            self._src = None


# ---------------------------------------------------------------- hotkeys


class HotkeyListener(threading.Thread):
    """Слушает глобальные горячие клавиши в отдельном потоке."""

    def __init__(
        self,
        bindings: dict[tuple[int, int], object],
    ) -> None:
        super().__init__(daemon=True, name="screentune-hotkeys")
        self._bindings = bindings
        self._callbacks: dict[int, object] = {}
        self._registered: set[int] = set()
        self._thread_id = 0
        self._ready = threading.Event()
        self._stop = threading.Event()

    def run(self) -> None:
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # создать очередь потока
        for index, ((mods, vk), callback) in enumerate(self._bindings.items(), start=1):
            if user32.RegisterHotKey(None, index, mods | MOD_NOREPEAT, vk):
                self._callbacks[index] = callback
                self._registered.add(index)
        self._thread_id = kernel32.GetCurrentThreadId()
        self._ready.set()
        try:
            while not self._stop.is_set():
                result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if result <= 0:
                    break
                if msg.message == WM_HOTKEY:
                    callback = self._callbacks.get(int(msg.wParam))
                    if callback is not None:
                        try:
                            callback()
                        except Exception:  # noqa: BLE001 - горячая клавиша не должна ронять поток
                            pass
        finally:
            for index in list(self._registered):
                user32.UnregisterHotKey(None, index)
            self._registered.clear()
            self._callbacks.clear()

    def stop(self) -> None:
        self._stop.set()
        self._ready.wait(1.0)
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
