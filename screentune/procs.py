"""Запущенные процессы и их окна — авто-включение эффекта по игре.

Модуль намеренно не использует сторонние библиотеки: только ctypes. Он нужен
для двух вещей:

* показать список запущенных программ, чтобы игрок выбрал свою игру;
* понять, открыта ли игра и является ли она активным окном на выбранном
  мониторе, — тогда ScreenTune включает эффект сам, а когда игра свернута
  или ушла на второй план, выключает.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from .win32 import Monitor, RECT, kernel32, user32

TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
MAX_PATH = 260
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
MIN_WINDOW_WIDTH = 200
MIN_WINDOW_HEIGHT = 150


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PATH),
    ]


WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(PROCESSENTRY32W),
]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(PROCESSENTRY32W),
]
kernel32.Process32NextW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [
    wintypes.HWND,
    ctypes.POINTER(wintypes.DWORD),
]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
kernel32.GetCurrentProcessId.argtypes = []
kernel32.GetCurrentProcessId.restype = wintypes.DWORD


def _process_map() -> dict[int, str]:
    """Идентификатор процесса → имя исполняемого файла."""
    handle = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not handle or handle == INVALID_HANDLE_VALUE:
        return {}
    mapping: dict[int, str] = {}
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not kernel32.Process32FirstW(handle, ctypes.byref(entry)):
            return {}
        while True:
            name = str(entry.szExeFile)
            if name:
                mapping[int(entry.th32ProcessID)] = name
            if not kernel32.Process32NextW(handle, ctypes.byref(entry)):
                break
    finally:
        kernel32.CloseHandle(handle)
    return mapping


def list_processes() -> list[str]:
    """Уникальные имена запущенных программ без системного мусора."""
    names = {name for name in _process_map().values() if name}
    return sorted(names, key=str.lower)


def process_running(exe_name: str) -> bool:
    wanted = exe_name.strip().lower()
    if not wanted:
        return False
    return any(name.lower() == wanted for name in _process_map().values())


def _window_rects(pids: set[int]) -> list[tuple[int, int, int, int]]:
    """Прямоугольники видимых окон этих процессов в координатах рабочего стола."""
    rects: list[tuple[int, int, int, int]] = []

    def callback(hwnd, _param) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in pids:
            return True
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
            return True
        rect = RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        if width < MIN_WINDOW_WIDTH or height < MIN_WINDOW_HEIGHT:
            return True
        rects.append((rect.left, rect.top, rect.right, rect.bottom))
        return True

    try:
        user32.EnumWindows(WNDENUMPROC(callback), 0)
    except (AttributeError, OSError):
        return rects
    return rects


def is_process_on_monitor(exe_name: str, monitor: Monitor | None) -> bool:
    """Окно игры сейчас активно и находится на нужном мониторе.

    Раньше хватало любого видимого окна процесса: эффект включался, даже если
    игра свернута или перекрыта другим окном. Теперь нужен именно передний
    план (свои окна ScreenTune не мешают настройке игры на ходу).
    """
    wanted = exe_name.strip().lower()
    if not wanted:
        return False
    pids = {
        pid for pid, name in _process_map().items() if name.lower() == wanted
    }
    if not pids:
        return False
    try:
        active = _foreground_window_ok(pids, monitor)
    except (AttributeError, OSError):
        # Без GetForegroundWindow остаётся прежняя, более грубая проверка.
        active = None
    if active is not None:
        return active
    for left, top, right, bottom in _window_rects(pids):
        cx = (left + right) / 2.0
        cy = (top + bottom) / 2.0
        if monitor is None or monitor.contains(cx, cy):
            return True
    return False


def _foreground_window_ok(pids: set[int], monitor: Monitor | None) -> bool:
    """Активное окно принадлежит игре (или самой ScreenTune) и лежит на мониторе."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value not in pids:
        # Своё окно (настройка игры на ходу) не считаем чужим.
        return pid.value == int(kernel32.GetCurrentProcessId())
    if user32.IsIconic(hwnd):
        return False
    if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
        return False
    rect = RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width < MIN_WINDOW_WIDTH or height < MIN_WINDOW_HEIGHT:
        return False
    cx = (rect.left + rect.right) / 2.0
    cy = (rect.top + rect.bottom) / 2.0
    return monitor is None or monitor.contains(cx, cy)
