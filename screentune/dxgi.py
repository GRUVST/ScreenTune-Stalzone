"""Захват экрана через DXGI Desktop Duplication (без внешних зависимостей).

Почему не GDI: ``BitBlt`` с экранного DC стоит около 13 мс *на каждый вызов*
независимо от размера области — видеодрайвер синхронно отдаёт кадр и тратит
на это несколько миллисекунд процессорного времени в ядре. При сканировании
20 раз в секунду это заметная фоновая нагрузка, которая мешает общему
(не-ASIO) звуку: появляются щелчки. Desktop Duplication копирует только
нужный прямоугольник (доли миллисекунды) и не трогает экранный DC.

Модуль использует только ctypes: никаких numpy/comtypes, поэтому .exe
остаётся компактным.
"""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes

from .win32 import Sample, primary_monitor_rect

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- COM basics


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def parse(cls, text: str) -> "GUID":
        parts = text.strip("{}").split("-")
        data4 = bytes.fromhex(parts[3] + parts[4])
        return cls(
            int(parts[0], 16),
            int(parts[1], 16),
            int(parts[2], 16),
            (ctypes.c_ubyte * 8)(*data4),
        )


IID_IDXGIFactory1 = GUID.parse("770aae78-f26f-4dba-a829-253c83d1b387")
IID_IDXGIOutput1 = GUID.parse("00cddea8-939b-4b83-a340-a685226666cc")
IID_ID3D11Texture2D = GUID.parse("6f15aaf2-d208-4e89-9ab4-489535d34f9c")

DXGI_ERROR_NOT_FOUND = ctypes.c_int32(0x887A0002).value
DXGI_ERROR_ACCESS_LOST = ctypes.c_int32(0x887A0026).value
DXGI_ERROR_WAIT_TIMEOUT = ctypes.c_int32(0x887A0027).value
DXGI_ERROR_INVALID_CALL = ctypes.c_int32(0x887A0001).value

D3D11_SDK_VERSION = 7
D3D11_DRIVER_TYPE_UNKNOWN = 0
D3D11_USAGE_STAGING = 3
D3D11_CPU_ACCESS_READ = 0x20000
D3D11_MAP_READ = 1
DXGI_FORMAT_B8G8R8A8_UNORM = 87

# Оценка общей сцены: несколько тонких полос, равномерно разнесённых по кадру.
# Копировать весь кадр 20 раз в секунду слишком дорого, а по полосам хватает
# для среднего цвета сцены и при этом не «залипает», даже если центр уже
# забрал свежий кадр.
SCENE_STRIPS = 24
SCENE_ROWS_PER_STRIP = 4


class D3D11_BOX(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.UINT),
        ("top", wintypes.UINT),
        ("front", wintypes.UINT),
        ("right", wintypes.UINT),
        ("bottom", wintypes.UINT),
        ("back", wintypes.UINT),
    ]


class DXGI_RATIONAL(ctypes.Structure):
    _fields_ = [("Numerator", wintypes.UINT), ("Denominator", wintypes.UINT)]


class DXGI_MODE_DESC(ctypes.Structure):
    _fields_ = [
        ("Width", wintypes.UINT),
        ("Height", wintypes.UINT),
        ("RefreshRate", DXGI_RATIONAL),
        ("Format", wintypes.UINT),
        ("ScanlineOrdering", wintypes.UINT),
        ("Scaling", wintypes.UINT),
    ]


class DXGI_OUTDUPL_DESC(ctypes.Structure):
    _fields_ = [
        ("ModeDesc", DXGI_MODE_DESC),
        ("Rotation", wintypes.UINT),
        ("DesktopImageInSystemMemory", wintypes.BOOL),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class DXGI_OUTDUPL_POINTER_POSITION(ctypes.Structure):
    _fields_ = [("Position", POINT), ("Visible", wintypes.BOOL)]


class LARGE_INTEGER(ctypes.Structure):
    _fields_ = [("QuadPart", ctypes.c_longlong)]


class DXGI_OUTDUPL_FRAME_INFO(ctypes.Structure):
    _fields_ = [
        ("LastPresentTime", LARGE_INTEGER),
        ("LastMouseUpdateTime", LARGE_INTEGER),
        ("AccumulatedFrames", wintypes.UINT),
        ("RectsCoalesced", wintypes.BOOL),
        ("ProtectedContentMaskedOut", wintypes.BOOL),
        ("PointerPosition", DXGI_OUTDUPL_POINTER_POSITION),
        ("TotalMetadataBufferSize", wintypes.UINT),
        ("PointerShapeBufferSize", wintypes.UINT),
    ]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class DXGI_OUTPUT_DESC(ctypes.Structure):
    _fields_ = [
        ("DeviceName", wintypes.WCHAR * 32),
        ("DesktopCoordinates", RECT),
        ("AttachedToDesktop", wintypes.BOOL),
        ("Rotation", wintypes.UINT),
        ("Monitor", wintypes.HMONITOR),
    ]


class D3D11_TEXTURE2D_DESC(ctypes.Structure):
    _fields_ = [
        ("Width", wintypes.UINT),
        ("Height", wintypes.UINT),
        ("MipLevels", wintypes.UINT),
        ("ArraySize", wintypes.UINT),
        ("Format", wintypes.UINT),
        ("SampleDesc", DXGI_RATIONAL),
        ("Usage", wintypes.UINT),
        ("BindFlags", wintypes.UINT),
        ("CPUAccessFlags", wintypes.UINT),
        ("MiscFlags", wintypes.UINT),
    ]


class D3D11_MAPPED_SUBRESOURCE(ctypes.Structure):
    _fields_ = [
        ("pData", ctypes.c_void_p),
        ("RowPitch", wintypes.UINT),
        ("DepthPitch", wintypes.UINT),
    ]


_dxgi = ctypes.WinDLL("dxgi", use_last_error=True)
_d3d11 = ctypes.WinDLL("d3d11", use_last_error=True)

_dxgi.CreateDXGIFactory1.argtypes = [
    ctypes.POINTER(GUID),
    ctypes.POINTER(ctypes.c_void_p),
]
_dxgi.CreateDXGIFactory1.restype = ctypes.c_int32

_d3d11.D3D11CreateDevice.argtypes = [
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_int),
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.POINTER(ctypes.c_int),
    ctypes.POINTER(ctypes.c_void_p),
]
_d3d11.D3D11CreateDevice.restype = ctypes.c_int32


def _com(ptr: ctypes.c_void_p, index: int, restype, *argtypes):
    """Готовит вызов метода COM по индексу в vtable."""
    vtable = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0]
    entry = ctypes.cast(vtable, ctypes.POINTER(ctypes.c_void_p))[index]
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(entry)


def _release(ptr: ctypes.c_void_p | None) -> None:
    if ptr and ptr.value:
        _com(ptr, 2, wintypes.ULONG)(ptr)
        ptr.value = None


def _query_interface(ptr: ctypes.c_void_p, iid: GUID) -> ctypes.c_void_p:
    out = ctypes.c_void_p()
    hr = _com(ptr, 0, ctypes.c_int32, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
        ptr, ctypes.byref(iid), ctypes.byref(out)
    )
    if hr != 0 or not out.value:
        raise OSError(f"QueryInterface не удался: 0x{hr & 0xFFFFFFFF:08X}")
    return out


# ---------------------------------------------------------------- sampler


class DxgiSampler:
    """Захват центра экрана и общей сцены через Desktop Duplication."""

    def __init__(self, target_rect: tuple[int, int, int, int] | None = None) -> None:
        self._factory: ctypes.c_void_p | None = None
        self._adapter: ctypes.c_void_p | None = None
        self._output: ctypes.c_void_p | None = None
        self._output_origin = (0, 0)
        self._device: ctypes.c_void_p | None = None
        self._context: ctypes.c_void_p | None = None
        self._dupl: ctypes.c_void_p | None = None

        self._staging: ctypes.c_void_p | None = None
        self._staging_size = (0, 0)
        self._scene_staging: ctypes.c_void_p | None = None
        self._scene_size = (0, 0)

        self._frame = ctypes.c_void_p()
        self._frame_texture: ctypes.c_void_p | None = None
        self._frame_size = (0, 0)

        self._last_center: Sample | None = None
        self._last_scene: Sample | None = None
        self._monitor_rect = target_rect or primary_monitor_rect()
        self.rotated = False
        try:
            self._open()
        except Exception:
            self.close()
            raise

    # -- инициализация -------------------------------------------------

    def _open(self) -> None:
        self._factory = self._create_factory()
        self._find_output()
        self._create_device()
        self._create_duplicator()
        if self.rotated:
            raise OSError("повёрнутый монитор: Desktop Duplication не поддерживается")
        # Первый кадр после DuplicateOutput часто приходит пустым, поэтому
        # заодно прогреваем и проверяем, что картинка уже настоящая.
        for attempt in range(3):
            if not self._acquire(500 if attempt == 0 else 150):
                continue
            try:
                full = self._read_scene()
                sample = self._sample_center(self._monitor_rect, 160)
            finally:
                self._release_frame()
            if sample.lum > 0.0:
                self._last_center = sample
                self._last_scene = self._scene_sample(*full, 32)
                break

    @staticmethod
    def _create_factory() -> ctypes.c_void_p:
        factory = ctypes.c_void_p()
        hr = _dxgi.CreateDXGIFactory1(
            ctypes.byref(IID_IDXGIFactory1), ctypes.byref(factory)
        )
        if hr != 0 or not factory.value:
            raise OSError(f"CreateDXGIFactory1: 0x{hr & 0xFFFFFFFF:08X}")
        return factory

    def _find_output(self) -> None:
        left, top, right, bottom = self._monitor_rect
        cx = (left + right) // 2
        cy = (top + bottom) // 2

        index = 0
        while True:
            adapter = ctypes.c_void_p()
            hr = _com(
                self._factory,
                12,
                ctypes.c_int32,
                wintypes.UINT,
                ctypes.POINTER(ctypes.c_void_p),
            )(self._factory, index, ctypes.byref(adapter))
            if hr != 0:
                break
            index += 1
            out_index = 0
            while True:
                output = ctypes.c_void_p()
                hr = _com(
                    adapter,
                    7,
                    ctypes.c_int32,
                    wintypes.UINT,
                    ctypes.POINTER(ctypes.c_void_p),
                )(adapter, out_index, ctypes.byref(output))
                if hr != 0:
                    break
                out_index += 1
                desc = DXGI_OUTPUT_DESC()
                hr = _com(
                    output, 7, ctypes.c_int32, ctypes.POINTER(DXGI_OUTPUT_DESC)
                )(output, ctypes.byref(desc))
                if hr != 0:
                    _release(output)
                    continue
                r = desc.DesktopCoordinates
                if r.left <= cx < r.right and r.top <= cy < r.bottom:
                    self._adapter = adapter
                    self._output = output
                    self._output_origin = (r.left, r.top)
                    self._monitor_rect = (r.left, r.top, r.right, r.bottom)
                    log.debug(
                        "DXGI выход %s (%dx%d)",
                        desc.DeviceName,
                        r.right - r.left,
                        r.bottom - r.top,
                    )
                    return
                _release(output)
            _release(adapter)
        _release(self._factory)
        self._factory = None
        raise OSError("не найден DXGI-выход выбранного монитора")

    def _create_device(self) -> None:
        device = ctypes.c_void_p()
        context = ctypes.c_void_p()
        level = ctypes.c_int()
        hr = _d3d11.D3D11CreateDevice(
            self._adapter,
            D3D11_DRIVER_TYPE_UNKNOWN,
            None,
            0,
            None,
            0,
            D3D11_SDK_VERSION,
            ctypes.byref(device),
            ctypes.byref(level),
            ctypes.byref(context),
        )
        if hr != 0 or not device.value:
            raise OSError(f"D3D11CreateDevice: 0x{hr & 0xFFFFFFFF:08X}")
        self._device = device
        self._context = context

    def _create_duplicator(self) -> None:
        output1 = _query_interface(self._output, IID_IDXGIOutput1)
        try:
            dupl = ctypes.c_void_p()
            hr = _com(
                output1,
                22,
                ctypes.c_int32,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_void_p),
            )(output1, self._device, ctypes.byref(dupl))
            if hr != 0 or not dupl.value:
                raise OSError(f"DuplicateOutput: 0x{hr & 0xFFFFFFFF:08X}")
            self._dupl = dupl
        finally:
            _release(output1)
        self._frame_desc_size()

    def _frame_desc_size(self) -> None:
        desc = DXGI_OUTDUPL_DESC()
        hr = _com(self._dupl, 7, ctypes.c_int32, ctypes.POINTER(DXGI_OUTDUPL_DESC))(
            self._dupl, ctypes.byref(desc)
        )
        if hr != 0:
            raise OSError(f"GetDesc дубликатора: 0x{hr & 0xFFFFFFFF:08X}")
        self._frame_size = (int(desc.ModeDesc.Width), int(desc.ModeDesc.Height))
        # DXGI_MODE_ROTATION_IDENTITY == 1; всё, что больше, — поворот экрана.
        self.rotated = int(desc.Rotation) > 1

    # -- кадры ---------------------------------------------------------

    def _acquire(self, timeout_ms: int = 0) -> bool:
        """Забирает новый кадр. False — кадр не изменился (или дубликатор пересоздан)."""
        if self._dupl is None:
            raise OSError("DXGI: дубликатор недоступен")
        info = DXGI_OUTDUPL_FRAME_INFO()
        resource = ctypes.c_void_p()
        hr = _com(
            self._dupl,
            8,
            ctypes.c_int32,
            wintypes.UINT,
            ctypes.POINTER(DXGI_OUTDUPL_FRAME_INFO),
            ctypes.POINTER(ctypes.c_void_p),
        )(self._dupl, timeout_ms, ctypes.byref(info), ctypes.byref(resource))
        if hr == DXGI_ERROR_WAIT_TIMEOUT:
            return False
        if hr in (DXGI_ERROR_ACCESS_LOST, DXGI_ERROR_INVALID_CALL):
            log.debug("DXGI: доступ потерян, пересоздаю дубликатор")
            self._reopen()
            return False
        if hr != 0:
            raise OSError(f"AcquireNextFrame: 0x{hr & 0xFFFFFFFF:08X}")
        self._frame = resource
        return True

    def _release_frame(self) -> None:
        _release(self._frame_texture)
        self._frame_texture = None
        if self._frame.value:
            _release(self._frame)
        if self._dupl is not None:
            _com(self._dupl, 14, ctypes.c_int32)(self._dupl)

    def _reopen(self) -> None:
        self._close_duplicator()
        self._close_device()
        _release(self._output)
        _release(self._adapter)
        self._output = None
        self._adapter = None
        try:
            if self._factory is None:
                self._factory = self._create_factory()
            self._find_primary_output()
            self._create_device()
            self._create_duplicator()
        except OSError:
            log.warning("DXGI недоступен после сброса", exc_info=True)

    def _frame_texture_locked(self) -> ctypes.c_void_p:
        if self._frame_texture is None:
            self._frame_texture = _query_interface(self._frame, IID_ID3D11Texture2D)
        return self._frame_texture

    def _make_staging(self, width: int, height: int) -> ctypes.c_void_p:
        if self._staging is not None and self._staging_size == (width, height):
            return self._staging
        _release(self._staging)
        desc = D3D11_TEXTURE2D_DESC()
        desc.Width = width
        desc.Height = height
        desc.MipLevels = 1
        desc.ArraySize = 1
        desc.Format = DXGI_FORMAT_B8G8R8A8_UNORM
        desc.SampleDesc.Numerator = 1
        desc.SampleDesc.Denominator = 0
        desc.Usage = D3D11_USAGE_STAGING
        desc.BindFlags = 0
        desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ
        desc.MiscFlags = 0
        texture = ctypes.c_void_p()
        hr = _com(
            self._device,
            5,
            ctypes.c_int32,
            ctypes.POINTER(D3D11_TEXTURE2D_DESC),
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )(self._device, ctypes.byref(desc), None, ctypes.byref(texture))
        if hr != 0 or not texture.value:
            raise OSError(f"CreateTexture2D: 0x{hr & 0xFFFFFFFF:08X}")
        self._staging = texture
        self._staging_size = (width, height)
        return texture

    def _read_block(self, x: int, y: int, width: int, height: int) -> tuple[bytes, int]:
        """Копирует прямоугольник текущего кадра в память и возвращает (данные, шаг строки)."""
        texture = self._frame_texture_locked()
        staging = self._make_staging(width, height)
        box = D3D11_BOX(x, y, 0, x + width, y + height, 1)
        # Возвращаемое значение этого метода у драйвера не определено (всегда
        # мусор), поэтому успех проверяем по Map ниже.
        _com(
            self._context,
            46,
            ctypes.c_int32,
            ctypes.c_void_p,
            wintypes.UINT,
            wintypes.UINT,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.c_void_p,
            wintypes.UINT,
            ctypes.POINTER(D3D11_BOX),
        )(self._context, staging, 0, 0, 0, 0, texture, 0, ctypes.byref(box))

        mapped = D3D11_MAPPED_SUBRESOURCE()
        hr = _com(
            self._context,
            14,
            ctypes.c_int32,
            ctypes.c_void_p,
            wintypes.UINT,
            ctypes.c_int,
            wintypes.UINT,
            ctypes.POINTER(D3D11_MAPPED_SUBRESOURCE),
        )(self._context, staging, 0, D3D11_MAP_READ, 0, ctypes.byref(mapped))
        if hr != 0:
            raise OSError(f"Map: 0x{hr & 0xFFFFFFFF:08X}")
        try:
            data = ctypes.string_at(mapped.pData, mapped.RowPitch * height)
            pitch = int(mapped.RowPitch)
        finally:
            _com(self._context, 15, None, ctypes.c_void_p, wintypes.UINT)(
                self._context, staging, 0
            )
        return data, pitch

    # -- измерения -----------------------------------------------------

    @staticmethod
    def _mean_channels(data: bytes, pitch: int, width: int, height: int) -> tuple[float, float, float]:
        step = 1 if width <= 256 else 2
        b = g = r = 0
        count = 0
        row = 0
        while row < height:
            base = row * pitch
            line = data[base : base + width * 4]
            b += sum(line[0::4 * step])
            g += sum(line[1::4 * step])
            r += sum(line[2::4 * step])
            count += len(line[0::4 * step])
            row += step
        if not count:
            return 0.0, 0.0, 0.0
        return r / count, g / count, b / count

    @staticmethod
    def _spread(data: bytes, pitch: int, width: int, height: int) -> float:
        grid = 24
        gx = max(1, width // grid)
        gy = max(1, height // grid)
        values: list[float] = []
        for y in range(0, height, gy):
            base = y * pitch
            line = data[base : base + width * 4]
            for x in range(0, width * 4, gx * 4):
                values.append(
                    0.2126 * line[x + 2] + 0.7152 * line[x + 1] + 0.0722 * line[x]
                )
        if not values:
            return 0.0
        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        return variance ** 0.5

    def _sample_block(self, x: int, y: int, width: int, height: int) -> Sample:
        data, pitch = self._read_block(x, y, width, height)
        r, g, b = self._mean_channels(data, pitch, width, height)
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        return Sample(r, g, b, lum, self._spread(data, pitch, width, height))

    # -- публичный интерфейс как у ScreenSampler -----------------------

    def grab(self, size: int = 160, rect: tuple[int, int, int, int] | None = None) -> Sample:
        if not self._acquire():
            if self._last_center is None:
                raise OSError("DXGI: нет кадра")
            return self._last_center
        try:
            sample = self._sample_center(rect or self._monitor_rect, size)
        finally:
            self._release_frame()
        self._last_center = sample
        return sample

    def _sample_center(self, rect: tuple[int, int, int, int], size: int) -> Sample:
        left, top, right, bottom = rect
        width = right - left
        height = bottom - top
        size = max(16, min(int(size), width, height))
        if size % 2:
            size -= 1
        x = left + (width - size) // 2 - self._output_origin[0]
        y = top + (height - size) // 2 - self._output_origin[1]
        return self._sample_block(max(0, x), max(0, y), size, size)

    def grab_scaled(self, size: int = 64, rect: tuple[int, int, int, int] | None = None) -> Sample:
        """Сжатая оценка всей сцены: считаем средние по сетке пикселей всего выхода."""
        if not self._acquire():
            if self._last_scene is None:
                raise OSError("DXGI: нет кадра")
            return self._last_scene
        try:
            data, pitch, width, height = self._read_scene()
        finally:
            self._release_frame()
        sample = self._scene_sample(data, pitch, width, height, max(8, int(size)))
        self._last_scene = sample
        return sample

    def grab_with_scene(
        self,
        size: int = 160,
        scene_size: int = 64,
        rect: tuple[int, int, int, int] | None = None,
    ) -> tuple[Sample, Sample]:
        """Центр и вся сцена из одного кадра.

        Раньше детект ПНВ снимал сцену отдельным запросом: центр успевал
        забрать единственный новый кадр, и сцена «залипала». Здесь один
        AcquireNextFrame обслуживает оба замера.
        """
        if not self._acquire():
            if self._last_center is None or self._last_scene is None:
                raise OSError("DXGI: нет кадра")
            return self._last_center, self._last_scene
        try:
            center = self._sample_center(rect or self._monitor_rect, size)
            data, pitch, width, height = self._read_scene()
        finally:
            self._release_frame()
        scene = self._scene_sample(data, pitch, width, height, max(8, int(scene_size)))
        self._last_center = center
        self._last_scene = scene
        return center, scene

    def _read_scene(self) -> tuple[bytes, int, int, int]:
        """Копирует несколько тонких полос кадра и возвращает их как «сцену».

        Полный кадр 1920×1200 — это ~9 МБ; копировать его на каждом скане
        слишком дорого. Полосы дают честное среднее по всей площади и стоят
        в разы дешевле, поэтому сцену можно обновлять на каждом захваченном
        кадре, а не ждать отдельного «свободного» кадра для ПНВ.
        """
        texture = self._frame_texture_locked()
        width, height = self._frame_size
        strips = max(1, min(SCENE_STRIPS, height))
        rows_per = max(1, min(SCENE_ROWS_PER_STRIP, height // strips))
        rows = strips * rows_per
        if self._scene_staging is None or self._scene_size != (width, rows):
            _release(self._scene_staging)
            self._scene_staging = self._make_readback(width, rows)
            self._scene_size = (width, rows)
        copy = _com(
            self._context,
            46,
            ctypes.c_int32,
            ctypes.c_void_p,
            wintypes.UINT,
            wintypes.UINT,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.c_void_p,
            wintypes.UINT,
            ctypes.POINTER(D3D11_BOX),
        )
        last_y = max(0, height - rows_per)
        for index in range(strips):
            y = min(last_y, int(index * height / strips))
            box = D3D11_BOX(0, y, 0, width, y + rows_per, 1)
            # Возвращаемое значение у драйвера не определено; ошибка вылезет на Map.
            copy(
                self._context,
                self._scene_staging,
                0,
                0,
                index * rows_per,
                0,
                texture,
                0,
                ctypes.byref(box),
            )

        mapped = D3D11_MAPPED_SUBRESOURCE()
        hr = _com(
            self._context,
            14,
            ctypes.c_int32,
            ctypes.c_void_p,
            wintypes.UINT,
            ctypes.c_int,
            wintypes.UINT,
            ctypes.POINTER(D3D11_MAPPED_SUBRESOURCE),
        )(self._context, self._scene_staging, 0, D3D11_MAP_READ, 0, ctypes.byref(mapped))
        if hr != 0:
            raise OSError(f"Map (сцена): 0x{hr & 0xFFFFFFFF:08X}")
        try:
            data = ctypes.string_at(mapped.pData, mapped.RowPitch * rows)
            pitch = int(mapped.RowPitch)
        finally:
            _com(self._context, 15, None, ctypes.c_void_p, wintypes.UINT)(
                self._context, self._scene_staging, 0
            )
        return data, pitch, width, rows

    def _make_readback(self, width: int, height: int) -> ctypes.c_void_p:
        desc = D3D11_TEXTURE2D_DESC()
        desc.Width = width
        desc.Height = height
        desc.MipLevels = 1
        desc.ArraySize = 1
        desc.Format = DXGI_FORMAT_B8G8R8A8_UNORM
        desc.SampleDesc.Numerator = 1
        desc.SampleDesc.Denominator = 0
        desc.Usage = D3D11_USAGE_STAGING
        desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ
        texture = ctypes.c_void_p()
        hr = _com(
            self._device,
            5,
            ctypes.c_int32,
            ctypes.POINTER(D3D11_TEXTURE2D_DESC),
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )(self._device, ctypes.byref(desc), None, ctypes.byref(texture))
        if hr != 0 or not texture.value:
            raise OSError(f"CreateTexture2D (полный кадр): 0x{hr & 0xFFFFFFFF:08X}")
        return texture

    @staticmethod
    def _scene_sample(data: bytes, pitch: int, width: int, height: int, grid: int) -> Sample:
        """Средние по разреженной, но широкой выборке всего кадра.

        Один пиксель на ячейку сетки сильно смещает оценку к ярким точкам,
        поэтому берём каждую N-ю строку целиком (через срезы это быстро).
        """
        rows = max(64, int(grid) * 2)
        row_step = max(1, height // rows)
        col_step = 8 if width > 1024 else 4
        r = g = b = 0
        count = 0
        values: list[float] = []
        for y in range(0, height, row_step):
            base = y * pitch
            line = data[base : base + width * 4]
            bs = line[0::4 * col_step]
            gs = line[1::4 * col_step]
            rs = line[2::4 * col_step]
            r += sum(rs)
            g += sum(gs)
            b += sum(bs)
            count += len(rs)
            if len(values) < 1024:
                take = min(1024 - len(values), len(rs))
                stride = max(1, len(rs) // max(1, take))
                for i in range(0, len(rs), stride):
                    values.append(0.2126 * rs[i] + 0.7152 * gs[i] + 0.0722 * bs[i])
                    if len(values) >= 1024:
                        break
        if not count:
            return Sample(0.0, 0.0, 0.0, 0.0, 0.0)
        mean_r = r / count
        mean_g = g / count
        mean_b = b / count
        lum = 0.2126 * mean_r + 0.7152 * mean_g + 0.0722 * mean_b
        if values:
            mean_v = sum(values) / len(values)
            variance = sum((v - mean_v) ** 2 for v in values) / len(values)
            spread = variance ** 0.5
        else:
            spread = 0.0
        return Sample(mean_r, mean_g, mean_b, lum, spread)

    # -- служебное -----------------------------------------------------

    def _close_duplicator(self) -> None:
        _release(self._frame_texture)
        self._frame_texture = None
        _release(self._frame)
        _release(self._dupl)
        self._dupl = None
        _release(self._staging)
        self._staging = None
        self._staging_size = (0, 0)
        _release(self._full_staging)
        self._full_staging = None
        self._full_size = (0, 0)

    def _close_device(self) -> None:
        _release(self._context)
        self._context = None
        _release(self._device)
        self._device = None

    def close(self) -> None:
        self._close_duplicator()
        self._close_device()
        _release(self._output)
        self._output = None
        _release(self._adapter)
        self._adapter = None
        _release(self._factory)
        self._factory = None
