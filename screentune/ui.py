"""Интерфейс на Tkinter: тёмная тема, кастомные слайдеры, живой мониторинг."""

from __future__ import annotations

import math
import os
import queue
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, simpledialog, ttk

from .curve import MAX_POINTS, MIN_GAP, Curve
from .engine import Engine, Snapshot, nvg_sat_limit
from . import preview, schedule
from .procs import list_processes
from .preview import PIL_AVAILABLE, SCENES
from .schedule import DEFAULT_CURVE
from .settings import (
    AUTO_CONTRAST_MAX_RANGE,
    AUTO_CONTRAST_MIN_RANGE,
    BRIGHTNESS_RANGE,
    CONTRAST_RANGE,
    MAX_AVG_RANGE,
    MIN_AVG_RANGE,
    NVG_BLACK_RANGE,
    NVG_GAMMA_RANGE,
    NVG_RATE_RANGE,
    NVG_SENSITIVITY_RANGE,
    NVG_STRENGTH_RANGE,
    NVG_WHITE_RANGE,
    NIGHT_BRIGHTNESS_RANGE,
    NIGHT_CONTRAST_RANGE,
    NIGHT_THRESHOLD_RANGE,
    REGION_RANGE,
    SCAN_HZ_RANGE,
    SCENE_LUM_RANGE,
    SMOOTH_RANGE,
    TIME_CONTRAST_RANGE,
    TIME_DARKEN_RANGE,
    Settings,
    config_path,
    export_settings,
    import_settings,
    load_presets,
    save_presets,
)
from .win32 import (
    HotkeyListener,
    MOD_ALT,
    MOD_CONTROL,
    alt_pressed,
    monitors,
    primary_monitor_rect,
)

BG = "#0d1117"
CARD = "#151b23"
CARD2 = "#1d2530"
TRACK = "#27303c"
TEXT = "#e6edf3"
MUTED = "#8b98ab"
DIM = "#5c6a7a"
ACCENT = "#4cc2ff"
ACCENT_DARK = "#1f5f7a"
GREEN = "#3ddc97"
AMBER = "#ffb454"
RED = "#ff6b6b"
BORDER = "#222b36"

S = 1.0


def px(value: float) -> int:
    return max(1, int(round(value * S)))


def format_hour(value: float) -> str:
    """0–24 в виде «ЧЧ:ММ» для ползунка времени суток."""
    total = int(round(float(value) * 60))
    hours = total // 60
    minutes = total % 60
    if hours >= 24:
        return "24:00"
    return f"{hours:02d}:{minutes:02d}"


def font(size: float, bold: bool = False) -> tuple:
    # Мелкий текст (7–9 px) не читался на мониторах с высокой плотностью —
    # поднимаем нижнюю границу, сохраняя порядок размеров.
    if size <= 7:
        size = 9.5
    elif size <= 8:
        size = 10.0
    elif size <= 9:
        size = 10.5
    return ("Segoe UI", -px(size), "bold" if bold else "normal")


# --------------------------------------------------------------- справка
#
# Alt + наведение (или Alt + ЛКМ) по элементу открывает короткую подсказку:
# что это, зачем нужно, как настраивать, что будет на краях диапазона и что ставить.
HELP: dict[str, tuple[str, str]] = {
    "brightness": (
        "Общая яркость",
        "Что делает: сдвигает всю картинку одинаково светлее или темнее поверх авто-коррекции.\n"
        "Зачем: быстро поправить экран под комнату, не трогая коридор яркости.\n"
        "Как настраивать: двигайте, пока не станет комфортно; авто-коррекция продолжает работать.\n"
        "Максимум (+100): очень светло, светлые участки выгорают.\n"
        "Минимум (−100): темно, детали в тенях теряются.\n"
        "Рекомендую: 0; вечером −10…−25.",
    ),
    "min_avg": (
        "Минимальная средняя яркость",
        "Что делает: нижняя граница коридора — если сцена темнее, программа её поднимает.\n"
        "Зачем: не даёт тёмным сценам стать неразличимыми.\n"
        "Как настраивать: ставьте чуть выше яркости, на которой уже тяжело играть.\n"
        "Максимум (255): программа будет вытягивать всё до белого.\n"
        "Минимум (0): тёмные сцены остаются тёмными.\n"
        "Рекомендую: 40–55 для игр, 25–35 для тёмных хорроров.",
    ),
    "max_avg": (
        "Максимальная средняя яркость",
        "Что делает: верхняя граница коридора — слишком светлую сцену программа приглушает.\n"
        "Зачем: спасает глаза от белых вспышек и снежных локаций.\n"
        "Как настраивать: держите на 60–100 выше минимальной.\n"
        "Максимум (255): ограничение практически отключено.\n"
        "Минимум (0): экран станет тёмным почти всегда.\n"
        "Рекомендую: 120–150.",
    ),
    "contrast": (
        "Контраст",
        "Что делает: растягивает или сжимает диапазон тонов вокруг середины.\n"
        "Зачем: поднять читаемость без изменения яркости.\n"
        "Как настраивать: сначала яркость, потом контраст.\n"
        "Максимум (200 %): пересветы и провалы в чёрное.\n"
        "Минимум (0 %): плоская сероватая картинка.\n"
        "Рекомендую: 100 %, для сочных игр 110–120 %.",
    ),
    "smooth": (
        "Плавность перехода",
        "Что делает: за сколько секунд гамма доезжает до новой цели.\n"
        "Зачем: без резких скачков при смене сцены.\n"
        "Как настраивать: больше — мягче, но медленнее реакция.\n"
        "Максимум (3.00 с): переходы почти незаметны, но «залипают».\n"
        "Минимум (0.05 с): резко, может дёргаться на видео и вспышках.\n"
        "Рекомендую: 0.5–0.8 с.",
    ),
    "scan_hz": (
        "Частота сканирования",
        "Что делает: сколько раз в секунду замеряется центр экрана.\n"
        "Зачем: выше — быстрее реакция на смену кадра.\n"
        "Как настраивать: поднимайте только если картинка заметно отстаёт.\n"
        "Максимум (20 Гц): больше нагрузки на видеочип и драйвер.\n"
        "Минимум (3 Гц): реакция вялая, но почти незаметна в фоне.\n"
        "Рекомендую: 3–5 Гц.",
    ),
    "region": (
        "Зона сканирования в центре",
        "Что делает: размер квадрата в центре монитора, по которому считается яркость.\n"
        "Зачем: маленькая зона точнее для прицела и HUD, большая — стабильнее.\n"
        "Как настраивать: если яркость скачет от прицела — увеличьте.\n"
        "Максимум (600 px): средняя яркость по большой части экрана.\n"
        "Минимум (40 px): сильно зависит от того, что под прицелом.\n"
        "Рекомендую: 140–200 px.",
    ),
    "nvg_rate_hz": (
        "Частота проверки сцены",
        "Что делает: сколько раз в секунду анализируется средний цвет всей сцены — для ПНВ и ночи.\n"
        "Зачем: общая частота для всех авто-режимов, чтобы они не спорили.\n"
        "Как настраивать: выше — быстрее вход/выход, но больше нагрузки.\n"
        "Максимум (20 Гц): мгновенная реакция.\n"
        "Минимум (1 Гц): до секунды задержки.\n"
        "Рекомендую: 6–10 Гц.",
    ),
    "nvg_ramp_start": (
        "ПНВ: вход",
        "Что делает: единственный порог яркости сцены, ниже которого ПНВ не включается.\n"
        "Зачем: убирает двойные пороги — детект и сила теперь от одного числа.\n"
        "Как настраивать: смотрите живую строку «Сцена» в окне ПНВ и поставьте порог чуть ниже типичной яркости сцены в игре.\n"
        "Максимум (255): ПНВ не включится никогда.\n"
        "Минимум (0): включается на любой сцене.\n"
        "Рекомендую: 100–150 (под вашу игру).",
    ),
    "nvg_ramp_full": (
        "ПНВ: максимум",
        "Что делает: при какой яркости сцены ПНВ достигает полной силы.\n"
        "Зачем: эффект нарастает постепенно, а не щелчком.\n"
        "Как настраивать: на 40–80 выше порога входа.\n"
        "Максимум (255): полная сила только на самой светлой сцене.\n"
        "Минимум: чуть выше входа — резкий вход.\n"
        "Рекомендую: вход + 60.",
    ),
    "night_threshold": (
        "Ночь: вход",
        "Что делает: порог яркости, ниже которого включается ночной режим.\n"
        "Зачем: вытянуть тени в тёмных локациях.\n"
        "Как настраивать: чуть выше яркости тёмной сцены, чтобы режим не мигал.\n"
        "Максимум (160): ночь включится даже в сумерках.\n"
        "Минимум (0): почти никогда.\n"
        "Рекомендую: 50–70.",
    ),
    "night_ramp_full": (
        "Ночь: максимум",
        "Что делает: при какой яркости ночной режим достигает полной силы.\n"
        "Зачем: плавное усиление по мере затемнения сцены.\n"
        "Как настраивать: ниже порога входа, обычно 20–40.\n"
        "Максимум: почти равен входу — резкий переход.\n"
        "Минимум (0): полная сила уже в полной темноте.\n"
        "Рекомендую: вход − 40.",
    ),
    "nvg_strength": (
        "Сила эффекта ПНВ",
        "Что делает: доля кривой ПНВ в готовой картинке.\n"
        "Зачем: от мягкого оттенка до полноценного ночного зрения.\n"
        "Как настраивать: сначала выставьте уровни, потом силу.\n"
        "Максимум (100 %): полный эффект.\n"
        "Минимум (0 %): ПНВ не виден вообще.\n"
        "Рекомендую: 70–100 %.",
    ),
    "nvg_gamma": (
        "Гамма уровней",
        "Что делает: форму кривой внутри диапазона «чёрный—белый».\n"
        "Зачем: выше — светлее средние тона, ниже — контрастнее.\n"
        "Как настраивать: смотрите на тёмные углы и текст HUD.\n"
        "Максимум (2.50): мутная светлая картинка.\n"
        "Минимум (0.80): тяжёлые тёмные тона.\n"
        "Рекомендую: 1.60–1.85.",
    ),
    "nvg_black": (
        "Подъём чёрного",
        "Что делает: насколько тёмное остаётся не абсолютно чёрным.\n"
        "Зачем: в ПНВ чёрный должен быть тёмно-зелёным, иначе теряются силуэты.\n"
        "Как настраивать: прибавьте, если в тенях ничего не видно.\n"
        "Максимум (60): мутная серая пелена.\n"
        "Минимум (0): провалы в чёрное.\n"
        "Рекомендую: 10–20.",
    ),
    "nvg_white": (
        "Потолок белого",
        "Что делает: до какой яркости растягиваются светлые тона.\n"
        "Зачем: «яркая каша» ночного зрения вместо чистого белого.\n"
        "Как настраивать: ниже — мягче и темнее, выше — резче.\n"
        "Максимум (255): обычный белый.\n"
        "Минимум (120): всё превращается в серо-зелёное.\n"
        "Рекомендую: 190–215.",
    ),
    "nvg_sensitivity": (
        "Чувствительность к цвету",
        "Что делает: насколько цветной может быть сцена, чтобы считаться ПНВ.\n"
        "Зачем: яркость срабатывания теперь отдельно, этот ползунок отвечает только за цвет.\n"
        "Как настраивать: если ПНВ не ловится в игре — поднимите; если ловит обычные сцены — опустите.\n"
        "Максимум (100): подходит любой оттенок.\n"
        "Минимум (0): только почти белая сцена.\n"
        "Рекомендую: 40–60.",
    ),
    "night_brightness": (
        "Яркость тёмных тонов",
        "Что делает: поднимает тени, почти не трогая светлые участки.\n"
        "Зачем: видеть в тёмных помещениях без «серой пелены».\n"
        "Как настраивать: больше — светлее тени; следите, чтобы не вымывался чёрный.\n"
        "Максимум (100 %): тени становятся серыми.\n"
        "Минимум (0 %): ночной режим ничего не поднимает.\n"
        "Рекомендую: 30–45 %.",
    ),
    "night_contrast": (
        "Контраст тёмных тонов",
        "Что делает: растягивает тени вокруг тёмной точки.\n"
        "Зачем: подъём яркости без потери формы объектов.\n"
        "Как настраивать: вместе с яркостью теней, малыми шагами.\n"
        "Максимум (100 %): шумные, рваные тени.\n"
        "Минимум (0 %): плоские тени.\n"
        "Рекомендую: 20–35 %.",
    ),
    "auto_contrast": (
        "Авто-контраст по содержимому",
        "Что делает: сам подбирает контраст под разброс яркостей сцены.\n"
        "Зачем: одинаково читаемо и в тумане, и на солнце.\n"
        "Как настраивать: включите — и работают только «минимум» и «максимум» ниже,\n"
        "а ползунок «Контраст» выше становится неактивным.\n"
        "Выключено: работает ручной «Контраст» из этой же карточки.\n"
        "Рекомендую: выключено для игр с HUD, включено для видео.",
    ),
    "contrast_meter": (
        "Шкала контраста",
        "Что делает: показывает текущий контраст, ручную базу и коридор авто-контраста.\n"
        "Зачем: видно, в какие границы программа держит контраст прямо сейчас.\n"
        "Как настраивать: точка — текущий контраст, пунктир — «Контраст» из «Основных»,\n"
        "полоса — минимум и максимум авто-контраста.",
    ),
    "auto_contrast_min": (
        "Авто-контраст: минимум",
        "Что делает: нижняя граница, ниже которой авто-контраст не опустит контраст.\n"
        "Зачем: плоские туманные сцены остаются различимыми, а не серыми.\n"
        "Как настраивать: поднимите, если в тумане пропадают детали.\n"
        "Максимум (200 %): очень резко для тёмных сцен.\n"
        "Минимум (40 %): мягкая, но всё ещё читаемая картинка.\n"
        "Рекомендую: 65–80 %.",
    ),
    "auto_contrast_max": (
        "Авто-контраст: максимум",
        "Что делает: верхняя граница, выше которой авто-контраст не поднимет контраст.\n"
        "Зачем: шумные и рябые сцены не превращаются в пересвет с провалами.\n"
        "Как настраивать: опустите, если на траве, листве и шуме режет глаза.\n"
        "Максимум (250 %): почти без ограничения.\n"
        "Минимум (40 %): авто-контраст почти не работает.\n"
        "Рекомендую: 150–180 %.",
    ),
    "nvg_auto": (
        "Авто-ПНВ",
        "Что делает: включает ночное зрение, когда сцена блеклая, холодная и достаточно светлая.\n"
        "Зачем: не переключать режим вручную.\n"
        "Как настраивать: пороги — на этой же вкладке, цвет — в окне ПНВ.\n"
        "Максимум: не применимо.\n"
        "Минимум: выключено — ПНВ только принудительно, галочкой."
        "\nРекомендую: включено, если играете в шутеры с ПНВ.",
    ),
    "night_auto": (
        "Авто-ночь",
        "Что делает: включает ночной режим на тусклой сцене.\n"
        "Зачем: тёмные локации без ручной настройки.\n"
        "Как настраивать: порог входа — на этой вкладке.\n"
        "Максимум: не применимо.\n"
        "Минимум: выключено — режим не включается сам.\n"
        "Рекомендую: включено для тёмных игр, выключено для кино.",
    ),
    "auto_process": (
        "Включать только при запущенной игре",
        "Что делает: эффект работает только пока игра — активное окно на выбранном мониторе.\n"
        "Зачем: не трогать рабочий стол и браузер.\n"
        "Свёрнутая, перекрытая или уведённая на другой экран игра не считается открытой.\n"
        "Как настраивать: выберите процесс игры в списке выше.\n"
        "Максимум: не применимо.\n"
        "Минимум: выключено — программа работает всегда.\n"
        "Ctrl+Alt+P ставит программу на паузу и возвращает её в работу.",
    ),
    "target_process": (
        "Процесс игры",
        "Что делает: имя .exe, при запуске которого включается эффект.\n"
        "Зачем: автоматический старт вместе с игрой.\n"
        "Как настраивать: запустите игру, нажмите «Обновить» и выберите её из списка.\n"
        "Пустое поле: авто-включение выключено.\n"
        "Рекомендую: имя без пути, например Game.exe.",
    ),
    "monitor_index": (
        "Монитор",
        "Что делает: к какому монитору применяется гамма и с какого снимается сцена.\n"
        "Зачем: игра на одном экране, а браузер на другом — второй не трогаем.\n"
        "Как настраивать: выберите тот же монитор, где открыта игра.\n"
        "Смена монитора перезапускает захват и сразу возвращает гамму остальным экранам.",
    ),
    "nvg_force": (
        "Включить ПНВ принудительно",
        "Что делает: держит ПНВ включённым независимо от сцены.\n"
        "Зачем: проверить настройки или поиграть в тёмной игре.\n"
        "Как настраивать: этим флажком, пока игра запущена.\n"
        "Максимум: не применимо.\n"
        "Минимум: выключено — работают авто-режимы.",
    ),
    "preview": (
        "Превью",
        "Что делает: открывает отдельное окно с шестью кадрами — утро/вечер, день и ночь, без ПНВ и с ПНВ.\n"
        "Зачем: результат яркости, контраста, ПНВ и ночи виден сразу, не заходя в игру.\n"
        "Как настраивать: откройте окно и двигайте ползунки в главном — кадры меняются на лету.\n"
        "Каждый кадр считается отдельно: под ним написано, какую яркость сцены программа в нём видит и сколько процентов ночи и ПНВ к нему применит.\n"
        "Ползунок времени в окне превью показывает кадры на выбранный час, не дожидаясь вечера.\n"
        "Двойной клик по кадру открывает его крупно, чтобы разглядеть детали.\n"
        "Удерживайте кадр кнопкой мыши, чтобы увидеть исходник («до»).\n"
        "Пока окно закрыто, кадры не пересчитываются и программа их не трогает.\n"
        "Файлы кадров лежат в assets/preview; их можно заменить своими скриншотами с теми же именами.",
    ),
    "meter": (
        "Шкала яркости",
        "Что делает: показывает текущую среднюю яркость и коридор настроек.\n"
        "Зачем: видно, куда двигается картинка.\n"
        "Как настраивать: белая риска левее коридора — экран темнее нужного, правее — светлее.",
    ),
    "pause": (
        "Пауза",
        "Что делает: полностью снимает эффект и возвращает исходную гамму.\n"
        "Зачем: быстрый выход из режима без закрытия программы.\n"
        "Как настраивать: то же самое делает Ctrl+Alt+P.\n"
        "При сворачивании окна ScreenTune программа сама встаёт на паузу.",
    ),
    "reset": (
        "Сбросить гамму",
        "Что делает: пауза плюс мгновенное восстановление штатной гаммы монитора.\n"
        "Зачем: если картинка выглядит неправильно.\n"
        "Горячая клавиша: Ctrl+Alt+R.",
    ),
    "curves": (
        "Кривые яркости",
        "Что делает: задаёт форму готовой рампы для обычного режима, ПНВ и ночи.\n"
        "Зачем: тонкая подстройка после авто-коррекции.\n"
        "Как настраивать: нажмите на график; ЛКМ — добавить/двигать точку, ПКМ — удалить.\n"
        "Пустая кривая ничего не меняет.\n"
        "Рекомендую: начинать с середины и не делать резких изломов.",
    ),
    "time_enabled": (
        "Учитывать время суток",
        "Что делает: к ночи опускает общую яркость и поднимает контраст, днём оставляет всё как обычно.\n"
        "Зачем: экран сам становится спокойнее к вечеру, без ручной правки ползунков.\n"
        "Как настраивать: включите флажок и задайте кривую силы по часам.\n"
        "Выключено: яркость и контраст от времени суток не зависят.",
    ),
    "time_darken": (
        "Затемнение к ночи",
        "Что делает: насколько опустить общую яркость, когда кривая времени в полной силе.\n"
        "Зачем: вечером и ночью свет не бьёт по глазам.\n"
        "Как настраивать: двигайте, пока ночной кадр в превью не станет комфортным.\n"
        "Максимум (100 %): заметно тёмная картинка; минимум (0 %): яркость не меняется.",
    ),
    "time_contrast": (
        "Прибавка контраста к ночи",
        "Что делает: насколько поднять контраст, когда кривая времени в полной силе.\n"
        "Зачем: в темноте тени и света легче различить, картинка не выглядит плоской.\n"
        "Как настраивать: по ночному кадру превью — чтобы детали не пропадали в чёрном.\n"
        "Максимум (100 %): до +60 % контраста; минимум (0 %): контраст не меняется.",
    ),
    "preview_hour": (
        "Время суток в превью",
        "Что делает: показывает все кадры на выбранный час, а не только на текущий.\n"
        "Зачем: расписание яркости и контраста можно настроить днём, не дожидаясь вечера.\n"
        "Как настраивать: двигайте ползунок — кадры и строка под ним пересчитываются сразу.\n"
        "Кнопка «Сейчас» возвращает текущее время компьютера.\n"
        "Работает только при включённом «Учитывать время суток» на вкладке расписания.",
    ),
    "schedule_curve": (
        "Кривая времени суток",
        "Что делает: задаёт силу эффекта для каждого часа — по горизонтали 0–24 ч, по вертикали 0–100 %.\n"
        "Зачем: плавный переход вместо резкого включения в определённый час.\n"
        "Как настраивать: нажмите на график; ЛКМ — добавить/двигать точку, ПКМ — удалить.\n"
        "Низ кривой — эффект выключен, верх — полная сила из ползунков вкладки.",
    ),
}

_help_popup = None
_help_targets: dict[str, tuple[str, str]] = {}


def bind_help(widget, key: str) -> None:
    """Alt + наведение на элемент — короткая справка (Alt + ЛКМ тоже работает)."""
    entry = HELP.get(key)
    if entry is None:
        return
    title, body = entry
    _help_targets[str(widget)] = (title, body)

    def handler(_event):
        show_help(widget, title, body)
        return "break"

    widget.bind("<Alt-Button-1>", handler, add="+")


def help_entry_for(widget) -> tuple[str, str] | None:
    """Ищет привязанную справку у виджета и его родителей."""
    while widget is not None:
        entry = _help_targets.get(str(widget))
        if entry is not None:
            return entry
        widget = getattr(widget, "master", None)
    return None


def help_under_pointer(root) -> tuple[str, str] | None:
    try:
        widget = root.winfo_containing(*root.winfo_pointerxy())
    except (tk.TclError, TypeError):
        return None
    return help_entry_for(widget)


def pointer_over_help() -> bool:
    """Курсор сейчас на самой подсказке — её не закрываем."""
    if _help_popup is None:
        return False
    try:
        widget = _help_popup.winfo_containing(*_help_popup.winfo_pointerxy())
    except tk.TclError:
        return False
    while widget is not None:
        if widget is _help_popup:
            return True
        widget = getattr(widget, "master", None)
    return False


def close_help() -> None:
    global _help_popup
    popup = _help_popup
    _help_popup = None
    if popup is not None:
        try:
            popup.destroy()
        except tk.TclError:
            pass


def show_help(widget, title: str, body: str) -> None:
    global _help_popup
    close_help()
    try:
        _help_popup = HelpPopup(widget.winfo_toplevel(), title, body)
    except tk.TclError:
        _help_popup = None


def _pointer_screen_rect(x: int, y: int) -> tuple[int, int, int, int]:
    """Прямоугольник монитора под точкой экрана; основной — если не нашли."""
    try:
        for monitor in monitors():
            if monitor.left <= x < monitor.right and monitor.top <= y < monitor.bottom:
                return monitor.left, monitor.top, monitor.right, monitor.bottom
    except Exception:  # noqa: BLE001
        pass
    try:
        return primary_monitor_rect()
    except Exception:  # noqa: BLE001
        return (0, 0, 1920, 1080)


class HelpPopup(tk.Toplevel):
    """Небольшая карточка-справка рядом с курсором (Alt + наведение).

    Ставится у курсора и не вылезает за монитор, на котором он находится:
    иначе при окне на втором экране подсказка прыгала к краю основного.
    """

    def __init__(self, master, title: str, body: str):
        super().__init__(master)
        self.overrideredirect(True)
        self.configure(bg=BORDER)
        try:
            self.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.help_title = title
        frame = tk.Frame(self, bg=CARD, padx=px(14), pady=px(12))
        frame.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Label(
            frame, text=title, bg=CARD, fg=ACCENT, font=font(11, True), anchor="w"
        ).pack(fill="x")
        tk.Label(
            frame,
            text=body,
            bg=CARD,
            fg=TEXT,
            font=font(10),
            justify="left",
            anchor="w",
            wraplength=px(430),
        ).pack(fill="x", pady=(px(6), 0))
        tk.Label(
            frame,
            text="Отведите курсор или нажмите Esc — закрыть",
            bg=CARD,
            fg=DIM,
            font=font(9),
            anchor="w",
        ).pack(fill="x", pady=(px(8), 0))
        self.update_idletasks()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        pointer_x = self.winfo_pointerx()
        pointer_y = self.winfo_pointery()
        left, top, right, bottom = _pointer_screen_rect(pointer_x, pointer_y)
        x = pointer_x + px(14)
        y = pointer_y + px(18)
        x = max(left + px(8), min(x, right - width - px(8)))
        y = max(top + px(8), min(y, bottom - height - px(48)))
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.bind("<Escape>", lambda _e: self.close())
        self.lift()

    def close(self) -> None:
        global _help_popup
        _help_popup = None
        try:
            self.destroy()
        except tk.TclError:
            pass


class Slider(tk.Canvas):
    """Слайдер с подписью и значением, отрисованный на Canvas."""

    def __init__(
        self,
        master,
        label: str,
        low,
        high,
        value,
        *,
        step=1,
        fmt=None,
        on_change=None,
        help_key: str | None = None,
    ):
        super().__init__(
            master,
            bg=CARD,
            highlightthickness=0,
            bd=0,
            width=px(120),
            height=px(46),
            cursor="hand2",
        )
        self.label = label
        self.low = low
        self.high = high
        self.step = step
        self.fmt = fmt or (lambda v: f"{v:g}")
        self.on_change = on_change
        self.value = self._snap(value)
        self._enabled = True
        self._dragging = False
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        if help_key:
            bind_help(self, help_key)

    # ---------------------------------------------------------- geometry

    def _track_span(self) -> tuple[float, float, float]:
        width = self.winfo_width() or px(300)
        pad = px(10)
        return pad, width - pad, (self.winfo_height() or px(46)) - px(11)

    def _x_of(self, value: float) -> float:
        x0, x1, _ = self._track_span()
        ratio = (value - self.low) / (self.high - self.low)
        return x0 + min(max(ratio, 0.0), 1.0) * (x1 - x0)

    def _value_at(self, x: float):
        x0, x1, _ = self._track_span()
        ratio = (x - x0) / max(1.0, x1 - x0)
        return self._snap(self.low + min(max(ratio, 0.0), 1.0) * (self.high - self.low))

    def _snap(self, value: float):
        value = min(max(float(value), self.low), self.high)
        steps = (value - self.low) / self.step
        value = self.low + round(steps) * self.step
        value = min(max(value, self.low), self.high)
        return int(round(value)) if self.step >= 1 else round(value, 2)

    # ---------------------------------------------------------- drawing

    def _draw(self) -> None:
        self.delete("all")
        width = self.winfo_width() or px(300)
        x0, x1, y = self._track_span()
        active = ACCENT if self._enabled else DIM
        self.create_text(
            px(2), px(2), text=self.label, anchor="nw", fill=MUTED, font=font(9)
        )
        self.create_text(
            width - px(2),
            px(1),
            text=self.fmt(self.value),
            anchor="ne",
            fill=ACCENT if self._enabled else DIM,
            font=font(9, True),
        )
        self.create_line(x0, y, x1, y, width=px(5), fill=TRACK, capstyle=tk.ROUND)
        thumb_x = self._x_of(self.value)
        if thumb_x > x0 + 0.5:
            self.create_line(x0, y, thumb_x, y, width=px(5), fill=active, capstyle=tk.ROUND)
        radius = px(6)
        self.create_oval(
            thumb_x - radius,
            y - radius,
            thumb_x + radius,
            y + radius,
            fill="#ffffff" if self._enabled else "#aab4c0",
            outline=active,
            width=px(2),
        )

    # ---------------------------------------------------------- interaction

    def _on_press(self, event) -> None:
        if not self._enabled:
            return
        self._dragging = True
        self._apply(self._value_at(event.x))

    def _on_drag(self, event) -> None:
        if self._dragging and self._enabled:
            self._apply(self._value_at(event.x))

    def _on_release(self, _event) -> None:
        self._dragging = False

    def _apply(self, value) -> None:
        if value == self.value:
            return
        self.value = value
        self._draw()
        if self.on_change is not None:
            self.on_change(value)

    # ---------------------------------------------------------- api

    def set_value(self, value, notify: bool = False) -> None:
        value = self._snap(value)
        if value == self.value:
            return
        self.value = value
        self._draw()
        if notify and self.on_change is not None:
            self.on_change(value)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.configure(cursor="hand2" if self._enabled else "arrow")
        self._draw()


class Card(tk.Frame):
    def __init__(self, master, title: str | None = None):
        super().__init__(
            master,
            bg=CARD,
            highlightbackground=BORDER,
            highlightthickness=1,
            bd=0,
        )
        self.inner = tk.Frame(self, bg=CARD)
        self.inner.pack(fill="both", expand=True, padx=px(13), pady=px(11))
        if title:
            tk.Label(
                self.inner,
                text=title.upper(),
                bg=CARD,
                fg=DIM,
                font=font(8, True),
            ).pack(anchor="w", pady=(0, px(4)))


class Meter(tk.Canvas):
    """Шкала 0..255 с выделенным коридором и текущей средней яркостью."""

    def __init__(self, master):
        super().__init__(master, bg=CARD, highlightthickness=0, bd=0, height=px(40))
        self._value = 0.0
        self._low = 45
        self._high = 140
        self.bind("<Configure>", lambda _e: self._draw())

    def set_values(self, value: float, low: float, high: float) -> None:
        self._value, self._low, self._high = value, low, high
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        width = self.winfo_width() or px(400)
        height = self.winfo_height() or px(40)
        x0, x1 = px(5), width - px(5)
        y = height // 2

        def x_of(v: float) -> float:
            return x0 + min(max(v, 0.0), 255.0) / 255.0 * (x1 - x0)

        self.create_line(x0, y, x1, y, width=px(8), fill=TRACK, capstyle=tk.ROUND)
        low, high = sorted((self._low, self._high))
        if high - low >= 1:
            self.create_line(
                x_of(low), y, x_of(high), y, width=px(8), fill=ACCENT_DARK, capstyle=tk.ROUND
            )
        vx = x_of(self._value)
        self.create_line(vx, y - px(10), vx, y + px(10), width=px(2), fill=TEXT)
        radius = px(4)
        self.create_oval(
            vx - radius, y - radius, vx + radius, y + radius, fill=ACCENT, outline=BG, width=px(1)
        )


class ContrastMeter(tk.Canvas):
    """Шкала контраста: ручная база, текущее значение и коридор авто-контраста."""

    SCALE_MAX = 250.0

    def __init__(self, master):
        super().__init__(master, bg=CARD, highlightthickness=0, bd=0, height=px(26))
        self._current = 100.0
        self._base = 100.0
        self._low = 70.0
        self._high = 170.0
        self._auto = False
        self.bind("<Configure>", lambda _e: self._draw())

    def set_values(
        self, current: float, base: float, low: float, high: float, auto: bool
    ) -> None:
        self._current, self._base = current, base
        self._low, self._high = low, high
        self._auto = bool(auto)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        width = self.winfo_width() or px(400)
        height = self.winfo_height() or px(26)
        x0, x1 = px(5), width - px(5)
        y = height // 2

        def x_of(v: float) -> float:
            ratio = min(max(v, 0.0), self.SCALE_MAX) / self.SCALE_MAX
            return x0 + ratio * (x1 - x0)

        self.create_line(x0, y, x1, y, width=px(8), fill=TRACK, capstyle=tk.ROUND)
        if self._auto:
            low, high = sorted((self._low, self._high))
            if high - low >= 1:
                self.create_line(
                    x_of(low),
                    y,
                    x_of(high),
                    y,
                    width=px(8),
                    fill=ACCENT_DARK,
                    capstyle=tk.ROUND,
                )
        # Пунктир — ручной контраст из «Основных», точка — то, что видно сейчас.
        base_x = x_of(self._base)
        self.create_line(
            base_x, y - px(7), base_x, y + px(7), width=px(2), fill=DIM, dash=(2, 2)
        )
        value_x = x_of(self._current)
        radius = px(4)
        self.create_oval(
            value_x - radius,
            y - radius,
            value_x + radius,
            y + radius,
            fill=AMBER if self._auto else ACCENT,
            outline=BG,
            width=px(1),
        )


class CurvePreview(tk.Canvas):
    """Мини-график кривой: показывает форму и открывает редактор по клику."""

    def __init__(self, master, title: str, color: str, on_open):
        super().__init__(
            master,
            bg="#0b0f14",
            highlightthickness=1,
            highlightbackground=BORDER,
            bd=0,
            height=px(80),
            cursor="hand2",
        )
        self.title = title
        self.color = color
        self.on_open = on_open
        self._points: list[list[float]] = []
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Button-1>", lambda _e: self.on_open())

    def set_points(self, points) -> None:
        self._points = [list(point) for point in points] if points else []
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        width = self.winfo_width() or px(420)
        height = self.winfo_height() or px(80)
        left, top = px(12), px(22)
        right, bottom = max(left + px(20), width - px(12)), height - px(8)
        for step in range(1, 4):
            gy = bottom - step / 4.0 * (bottom - top)
            self.create_line(left, gy, right, gy, fill=TRACK)
        self.create_line(left, bottom, right, top, fill=DIM, dash=(2, 4))
        lut = Curve(self._points).lut(97)
        coords: list[float] = []
        for i, y in enumerate(lut):
            coords.append(left + i / 96.0 * (right - left))
            coords.append(bottom - y * (bottom - top))
        if len(coords) >= 4:
            self.create_line(*coords, fill=self.color, width=px(2), capstyle=tk.ROUND)
        self.create_text(
            left, px(5), text=self.title, anchor="nw", fill=MUTED, font=font(8, True)
        )
        self.create_text(
            right, px(5), text="изменить…", anchor="ne", fill=DIM, font=font(8)
        )


class PreviewWindow(tk.Toplevel):
    """Отдельное окно превью: ночь и ПНВ считаются для каждого кадра."""

    THUMB_WIDTH = 208
    THUMB_HEIGHT = 130

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("ScreenTune — превью настроек")
        self.configure(bg=BG)
        self.resizable(False, False)
        try:
            self.iconbitmap(default=resource_path("assets/icon.ico"))
        except tk.TclError:
            pass
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.transient(app.root)

        self._photos: dict[tuple[str, bool], object] = {}
        self._sources: dict[tuple[str, bool], object] = {}
        self._labels: dict[tuple[str, bool], tk.Label] = {}
        self._state_labels: dict[tuple[str, bool], tk.Label] = {}
        self._before: set[tuple[str, bool]] = set()
        self._scenes = {scene.key: scene for scene in SCENES}
        self.hour = schedule.current_hour()
        self.zoom = None

        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True, padx=px(14), pady=px(12))
        tk.Label(
            outer,
            text="Превью настроек",
            bg=BG,
            fg=TEXT,
            font=font(14, True),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            outer,
            text=(
                "Каждый кадр считается отдельно: яркость и насыщенность берутся "
                "из него самого, поэтому ночь и ПНВ включаются на нём по тем же "
                "порогам, что и в игре. Под каждым кадром — сколько процентов "
                "эффекта достаётся именно ему. Двигайте ползунки в главном окне — "
                "кадры обновляются на лету. Ползунок времени показывает кадры на "
                "выбранный час, а двойной клик открывает кадр крупно."
            ),
            bg=BG,
            fg=MUTED,
            font=font(8),
            anchor="w",
            justify="left",
            wraplength=px(700),
        ).pack(fill="x", pady=(px(3), px(2)))

        self.schedule_label = tk.Label(
            outer,
            text="",
            bg=BG,
            fg=DIM,
            font=font(8),
            anchor="w",
        )
        self.schedule_label.pack(fill="x", pady=(0, px(3)))

        # Время суток для всех кадров: расписание видно на выбранный час,
        # а не только «сейчас».
        time_card = tk.Frame(
            outer, bg=CARD, highlightbackground=BORDER, highlightthickness=1
        )
        time_card.pack(fill="x", pady=(0, px(9)))
        time_inner = tk.Frame(time_card, bg=CARD)
        time_inner.pack(fill="x", padx=px(10), pady=px(5))
        self.hour_slider = Slider(
            time_inner,
            "Время суток в превью",
            0.0,
            24.0,
            self.hour,
            step=0.25,
            fmt=format_hour,
            on_change=self._on_hour,
            help_key="preview_hour",
        )
        self.hour_slider.pack(side="left", fill="x", expand=True)
        tk.Button(
            time_inner,
            text="Сейчас",
            command=self._use_now,
            bg=CARD2,
            fg=TEXT,
            activebackground="#26303d",
            activeforeground=TEXT,
            font=font(8, True),
            bd=0,
            relief="flat",
            padx=px(10),
            pady=px(3),
            cursor="hand2",
            highlightthickness=0,
            takefocus=0,
        ).pack(side="right", padx=(px(8), 0))

        grid = tk.Frame(outer, bg=BG)
        grid.pack(fill="both", expand=True)
        for column, scene in enumerate(SCENES):
            grid.columnconfigure(column, weight=1, uniform="scene")
            tk.Label(
                grid,
                text=scene.title,
                bg=BG,
                fg=TEXT,
                font=font(9, True),
                anchor="w",
            ).grid(row=0, column=column, sticky="w", padx=(0, px(8)))
            for row, (nvg, subtitle) in enumerate(
                ((False, "без ПНВ"), (True, "с ПНВ")), start=1
            ):
                key = (scene.key, nvg)
                holder = tk.Frame(grid, bg=CARD)
                holder.grid(
                    row=row,
                    column=column,
                    sticky="nw",
                    padx=(0, px(8)),
                    pady=(px(3), px(9)),
                )
                box = tk.Frame(
                    holder,
                    bg="#0b0f14",
                    width=px(self.THUMB_WIDTH),
                    height=px(self.THUMB_HEIGHT),
                    highlightthickness=1,
                    highlightbackground=BORDER,
                )
                box.pack()
                box.pack_propagate(False)
                picture = tk.Label(
                    box,
                    text="загрузка…",
                    bg="#0b0f14",
                    fg=DIM,
                    font=font(8),
                    cursor="hand2",
                )
                picture.pack(fill="both", expand=True)
                picture.bind("<ButtonPress-1>", lambda _e, k=key: self._show_before(k))
                picture.bind("<ButtonRelease-1>", lambda _e, k=key: self._show_after(k))
                picture.bind("<Leave>", lambda _e, k=key: self._show_after(k))
                picture.bind("<Double-Button-1>", lambda _e, k=key: self._open_zoom(k))
                self._labels[key] = picture
                tk.Label(
                    holder, text=subtitle, bg=CARD, fg=MUTED, font=font(8), anchor="w"
                ).pack(fill="x", pady=(px(2), 0))
                state_label = tk.Label(
                    holder, text="—", bg=CARD, fg=DIM, font=font(8), anchor="w"
                )
                state_label.pack(fill="x")
                self._state_labels[key] = state_label

        tk.Label(
            outer,
            text=(
                "Двойной клик по кадру — открыть крупно. "
                "Удерживайте кадр левой кнопкой — покажется исходник («до»)."
            ),
            bg=BG,
            fg=DIM,
            font=font(8),
            anchor="w",
        ).pack(fill="x", pady=(px(4), 0))

        self.refresh(app.settings)
        self._place_near_root()
        self.lift()

    def _place_near_root(self) -> None:
        self.update_idletasks()
        width = self.winfo_reqwidth()
        root = self.app.root
        screen = self.winfo_screenwidth()
        # По возможности — сразу справа от главного окна, чтобы видеть и его.
        x = root.winfo_rootx() + root.winfo_width() + px(12)
        if x + width > screen:
            x = max(0, screen - width - px(16))
        y = max(0, root.winfo_rooty())
        self.geometry(f"+{x}+{y}")

    def _show_before(self, key: tuple[str, bool]) -> None:
        photo = self._sources.get(key)
        if photo is None:
            return
        self._before.add(key)
        self._labels[key].configure(image=photo, text="")

    def _show_after(self, key: tuple[str, bool]) -> None:
        photo = self._photos.get(key)
        if photo is None:
            return
        self._before.discard(key)
        self._labels[key].configure(image=photo, text="")

    def refresh(self, settings: Settings, hour: float | None = None) -> None:
        if hour is not None:
            self.hour = float(hour)
            if abs(self.hour_slider.value - self.hour) > 0.05:
                self.hour_slider.set_value(self.hour)
        text = schedule.describe(settings, self.hour)
        if abs(self.hour - schedule.current_hour()) > 0.02:
            # Кадры показаны на выбранный час, а не на текущий.
            text = text.replace("Сейчас ", "Час ", 1)
        self.schedule_label.config(text=text)
        size = (px(self.THUMB_WIDTH), px(self.THUMB_HEIGHT))
        for scene in SCENES:
            for nvg in (False, True):
                key = (scene.key, nvg)
                label = self._labels[key]
                state_label = self._state_labels[key]
                if not PIL_AVAILABLE:
                    label.configure(image="", text="нужен Pillow")
                    state_label.configure(text="", fg=DIM)
                    continue
                image, state = preview.render(
                    scene, settings, nvg, size, self.hour
                )
                if image is None or state is None:
                    label.configure(image="", text="нет картинки")
                    state_label.configure(text="", fg=DIM)
                    continue
                photo = preview.ImageTk.PhotoImage(image)
                self._photos[key] = photo
                src = preview.source(scene, nvg, size)
                self._sources[key] = (
                    preview.ImageTk.PhotoImage(src) if src is not None else photo
                )
                shown = self._sources[key] if key in self._before else photo
                label.configure(image=shown, text="")
                if state.nvg >= 0.02 and state.nvg >= state.night:
                    color = preview.NVG_COLOR
                elif state.night > 0.02:
                    color = preview.NIGHT_COLOR
                else:
                    color = DIM
                state_label.configure(text=state.describe(), fg=color)
        if self.zoom is not None:
            self.zoom.refresh(settings, self.hour)

    def _on_hour(self, value) -> None:
        self.hour = float(value)
        self.refresh(self.app.settings)

    def _use_now(self) -> None:
        self.hour_slider.set_value(schedule.current_hour(), notify=True)

    def _open_zoom(self, key: tuple[str, bool]) -> None:
        scene = self._scenes.get(key[0])
        if scene is None:
            return
        if self.zoom is not None:
            self.zoom.show(scene, key[1])
            self.zoom.deiconify()
            self.zoom.lift()
            self.zoom.focus_force()
            return
        self.zoom = ZoomWindow(self, scene, key[1])

    def _zoom_closed(self) -> None:
        self.zoom = None

    def close(self) -> None:
        if self.zoom is not None:
            self.zoom.close()
        self.app._preview_closed()
        try:
            self.destroy()
        except tk.TclError:
            pass


class ZoomWindow(tk.Toplevel):
    """Крупный кадр превью: видно шум, градиенты и детали в тенях."""

    def __init__(self, owner: "PreviewWindow", scene, nvg: bool):
        super().__init__(owner)
        self.owner = owner
        self.scene = scene
        self.nvg = bool(nvg)
        self._photo = None
        self._source = None
        self._before = False
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(owner)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _e: self.close())

        width = px(760)
        height = max(px(200), round(width * owner.THUMB_HEIGHT / owner.THUMB_WIDTH))
        self.size = (width, height)

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=px(12), pady=px(10))
        self.heading = tk.Label(
            body, text="", bg=BG, fg=TEXT, font=font(12, True), anchor="w"
        )
        self.heading.pack(fill="x")

        box = tk.Frame(
            body,
            bg="#0b0f14",
            width=width,
            height=height,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        box.pack(pady=(px(8), px(6)))
        box.pack_propagate(False)
        self.picture = tk.Label(
            box,
            text="загрузка…",
            bg="#0b0f14",
            fg=DIM,
            font=font(9),
            cursor="hand2",
        )
        self.picture.pack(fill="both", expand=True)
        self.picture.bind("<ButtonPress-1>", self._show_before)
        self.picture.bind("<ButtonRelease-1>", self._show_after)
        self.picture.bind("<Leave>", self._show_after)

        self.info = tk.Label(body, text="", bg=BG, fg=MUTED, font=font(9), anchor="w")
        self.info.pack(fill="x")
        tk.Label(
            body,
            text=(
                "Удерживайте ЛКМ — исходник («до»). "
                "Время суток берётся из ползунка окна превью."
            ),
            bg=BG,
            fg=DIM,
            font=font(8),
            anchor="w",
        ).pack(fill="x", pady=(px(2), px(8)))
        tk.Button(
            body,
            text="Закрыть",
            command=self.close,
            bg=CARD2,
            fg=TEXT,
            activebackground="#26303d",
            activeforeground=TEXT,
            font=font(9, True),
            bd=0,
            relief="flat",
            padx=px(16),
            pady=px(5),
            cursor="hand2",
            highlightthickness=0,
            takefocus=0,
        ).pack(anchor="e")

        self.show(scene, nvg)
        self._place()
        self.lift()

    def show(self, scene, nvg: bool) -> None:
        self.scene = scene
        self.nvg = bool(nvg)
        title = f"Превью — {scene.title} · {'с ПНВ' if nvg else 'без ПНВ'}"
        self.title(title)
        self.heading.config(text=title)
        self.refresh(self.owner.app.settings, self.owner.hour)

    def _show_before(self, _event=None) -> None:
        self._before = True
        if self._source is not None:
            self.picture.configure(image=self._source, text="")

    def _show_after(self, _event=None) -> None:
        self._before = False
        if self._photo is not None:
            self.picture.configure(image=self._photo, text="")

    def refresh(self, settings: Settings, hour: float | None = None) -> None:
        moment = self.owner.hour if hour is None else float(hour)
        if not PIL_AVAILABLE:
            self.picture.configure(image="", text="нужен Pillow")
            return
        image, state = preview.render(
            self.scene, settings, self.nvg, self.size, moment
        )
        if image is None or state is None:
            self.picture.configure(image="", text="нет картинки")
            return
        self._photo = preview.ImageTk.PhotoImage(image)
        src = preview.source(self.scene, self.nvg, self.size)
        self._source = (
            preview.ImageTk.PhotoImage(src) if src is not None else self._photo
        )
        self.picture.configure(
            image=self._source if self._before else self._photo, text=""
        )
        if state.nvg >= 0.02 and state.nvg >= state.night:
            color = preview.NVG_COLOR
        elif state.night > 0.02:
            color = preview.NIGHT_COLOR
        else:
            color = DIM
        self.info.config(
            text=f"{format_hour(moment)} · {state.describe()}", fg=color
        )

    def _place(self) -> None:
        self.update_idletasks()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        owner = self.owner
        left, top, right, bottom = _pointer_screen_rect(
            owner.winfo_rootx(), owner.winfo_rooty()
        )
        x = owner.winfo_rootx() + max(0, (owner.winfo_width() - width) // 2)
        y = owner.winfo_rooty() + px(20)
        x = max(left + px(8), min(x, right - width - px(8)))
        y = max(top + px(8), min(y, bottom - height - px(8)))
        self.geometry(f"{width}x{height}+{x}+{y}")

    def close(self) -> None:
        self.owner._zoom_closed()
        try:
            self.destroy()
        except tk.TclError:
            pass


class App:
    def __init__(self, root: tk.Tk):
        global S
        S = max(1.0, root.winfo_fpixels("1i") / 96.0)
        try:
            root.tk.call("tk", "scaling", S * 96.0 / 72.0)
        except tk.TclError:
            pass

        self.root = root
        self.root.title("ScreenTune — адаптивная яркость")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        try:
            self.root.iconbitmap(default=resource_path("assets/icon.ico"))
        except tk.TclError:
            pass

        self.settings = Settings.load()
        self._running = bool(self.settings.enabled)
        self._schedule_text = ""
        self._closed = False
        self._save_job = None
        self._preview_job = None
        self._easter_holder = None
        self._easter_spacer = None
        self._hotkey_actions: queue.Queue[str] = queue.Queue()
        self._presets = load_presets()

        self.engine = Engine(self.settings)
        self.sliders: dict[str, Slider] = {}
        self.nvg_dialog = None
        self.night_dialog = None
        self.profiles_dialog = None
        self.profile_box = None
        self.profile_hint = None
        self.easter_egg = None
        self.preview_window = None
        self.curve_dialogs: dict[str, "CurveDialog"] = {}
        self.curve_previews: dict[str, "CurvePreview"] = {}

        self._init_style()
        self._build()
        self._finish_geometry()

        self.hotkeys = HotkeyListener(
            {
                (MOD_CONTROL | MOD_ALT, 0x50): lambda: self._hotkey_actions.put("toggle"),  # P
                (MOD_CONTROL | MOD_ALT, 0x52): lambda: self._hotkey_actions.put("reset"),   # R
            }
        )
        self.hotkeys.start()
        self.engine.start()

        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)
        self.root.bind("<Unmap>", self._on_unmap)
        self._update_pause_button()
        self._poll()
        self._poll_hotkeys()

    # ------------------------------------------------------------ layout

    def _init_style(self) -> None:
        self.root.option_add("*TCombobox*Listbox.background", CARD2)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_DARK)
        self.root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "ScreenTune.TCombobox",
            fieldbackground=CARD2,
            background=CARD2,
            foreground=TEXT,
            arrowcolor=MUTED,
            bordercolor=BORDER,
            lightcolor=CARD2,
            darkcolor=CARD2,
            padding=px(4),
        )
        style.map(
            "ScreenTune.TCombobox",
            fieldbackground=[("readonly", CARD2)],
            foreground=[("readonly", TEXT)],
            selectbackground=[("readonly", CARD2)],
            selectforeground=[("readonly", TEXT)],
            bordercolor=[("focus", ACCENT)],
        )
        style.configure(
            "ScreenTune.TNotebook",
            background=BG,
            borderwidth=0,
            tabmargins=(0, 0, 0, 0),
        )
        style.configure(
            "ScreenTune.TNotebook.Tab",
            background=CARD2,
            foreground=MUTED,
            font=font(9, True),
            padding=(px(13), px(6)),
            borderwidth=0,
        )
        style.map(
            "ScreenTune.TNotebook.Tab",
            background=[("selected", CARD), ("active", "#26303d")],
            foreground=[("selected", TEXT), ("active", TEXT)],
        )

    def _build(self) -> None:
        outer = tk.Frame(self.root, bg=BG)
        outer.pack(fill="both", expand=True, padx=px(16), pady=px(14))

        header = tk.Frame(outer, bg=BG)
        header.pack(fill="x")
        self.title_label = tk.Label(
            header,
            text="ScreenTune",
            bg=BG,
            fg=TEXT,
            font=font(18, True),
            cursor="hand2",
        )
        self.title_label.pack(side="left")
        self.title_label.bind("<Button-1>", lambda _e: self._open_easter_egg())
        self._small_button(header, "Профили", self._open_profiles).pack(
            side="left", padx=(px(12), 0), pady=(px(6), 0)
        )
        self.pill = tk.Label(
            header,
            text="● Пауза",
            bg=CARD2,
            fg=AMBER,
            font=font(9, True),
            padx=px(10),
            pady=px(3),
        )
        self.pill.pack(side="right", pady=(px(4), 0))

        tk.Label(
            outer,
            text="Держит среднюю яркость экрана в заданном коридоре и плавно правит контраст",
            bg=BG,
            fg=MUTED,
            font=font(9),
            anchor="w",
            justify="left",
            wraplength=px(470),
        ).pack(fill="x", pady=(px(2), px(10)))

        # --- вкладки: окно остаётся коротким, блоки не тянутся вниз
        self.notebook = ttk.Notebook(outer, style="ScreenTune.TNotebook")
        self.notebook.pack(fill="x", pady=(0, px(9)))
        main_tab = tk.Frame(self.notebook, bg=BG)
        preview_tab = tk.Frame(self.notebook, bg=BG)
        behavior_tab = tk.Frame(self.notebook, bg=BG)
        modes_tab = tk.Frame(self.notebook, bg=BG)
        schedule_tab = tk.Frame(self.notebook, bg=BG)
        curves_tab = tk.Frame(self.notebook, bg=BG)
        capture_tab = tk.Frame(self.notebook, bg=BG)
        self.notebook.add(main_tab, text="Основные")
        self.notebook.add(preview_tab, text="Превью")
        self.notebook.add(behavior_tab, text="Поведение")
        self.notebook.add(capture_tab, text="Захват")
        self.notebook.add(modes_tab, text="ПНВ и ночь")
        self.notebook.add(schedule_tab, text="Расписание")
        self.notebook.add(curves_tab, text="Кривые")

        # «Основные» прокручиваются колесом: ниже профилей спрятана пасхалка,
        # поэтому окно не становится выше ради неё.
        self.main_canvas = tk.Canvas(
            main_tab,
            bg=BG,
            highlightthickness=0,
            bd=0,
            width=px(500),
            yscrollincrement=px(40),
        )
        self.main_canvas.pack(fill="both", expand=True)
        self.main_inner = tk.Frame(self.main_canvas, bg=BG)
        self._main_window = self.main_canvas.create_window(
            (0, 0), window=self.main_inner, width=px(500), anchor="nw"
        )
        self.main_canvas.bind("<Configure>", self._on_main_canvas_configure)
        self.main_inner.bind("<Configure>", self._on_main_inner_configure)

        main_card = Card(self.main_inner, "Основные параметры")
        main_card.pack(fill="x", pady=(px(10), px(9)))
        self._add_slider(
            main_card.inner,
            "brightness",
            "Общая яркость",
            *BRIGHTNESS_RANGE,
            self.settings.brightness,
            step=1,
            fmt=lambda v: f"{int(v):+d} %",
            on_change=self._on_brightness,
        )
        self._add_slider(
            main_card.inner,
            "min_avg",
            "Минимальная средняя яркость",
            *MIN_AVG_RANGE,
            self.settings.min_avg,
            step=1,
            fmt=lambda v: f"{int(v)}",
            on_change=self._on_min_avg,
        )
        self._add_slider(
            main_card.inner,
            "max_avg",
            "Максимальная средняя яркость",
            *MAX_AVG_RANGE,
            self.settings.max_avg,
            step=1,
            fmt=lambda v: f"{int(v)}",
            on_change=self._on_max_avg,
        )
        self._add_slider(
            main_card.inner,
            "contrast",
            "Контраст",
            *CONTRAST_RANGE,
            self.settings.contrast,
            step=1,
            fmt=lambda v: f"{int(v)} %",
            on_change=self._on_contrast,
        )

        # Авто-контраст и его коридор живут рядом с ручным контрастом:
        # работает либо один ползунок, либо пара «минимум—максимум».
        self.auto_contrast_var = tk.BooleanVar(value=self.settings.auto_contrast)
        auto_contrast = tk.Checkbutton(
            main_card.inner,
            text="Авто-контраст по содержимому",
            variable=self.auto_contrast_var,
            command=self._on_auto_contrast,
            bg=CARD,
            fg=TEXT,
            activebackground=CARD,
            activeforeground=TEXT,
            selectcolor="#0b0f14",
            font=font(9),
            bd=0,
            highlightthickness=0,
            anchor="w",
        )
        auto_contrast.pack(fill="x", pady=(px(2), 0))
        bind_help(auto_contrast, "auto_contrast")

        contrast_pair = tk.Frame(main_card.inner, bg=CARD)
        contrast_pair.pack(fill="x")
        contrast_pair.columnconfigure(0, weight=1, uniform="auto_contrast")
        contrast_pair.columnconfigure(1, weight=1, uniform="auto_contrast")
        self._add_slider_cell(
            contrast_pair,
            0,
            0,
            "auto_contrast_min",
            "Авто-контраст: минимум",
            *AUTO_CONTRAST_MIN_RANGE,
            self.settings.auto_contrast_min,
            fmt=lambda v: f"{int(v)} %",
            on_change=self._on_auto_contrast_min,
        )
        self._add_slider_cell(
            contrast_pair,
            0,
            1,
            "auto_contrast_max",
            "Авто-контраст: максимум",
            *AUTO_CONTRAST_MAX_RANGE,
            self.settings.auto_contrast_max,
            fmt=lambda v: f"{int(v)} %",
            on_change=self._on_auto_contrast_max,
        )
        self._set_auto_contrast_enabled(self.settings.auto_contrast)

        # --- поведение
        behavior = Card(behavior_tab, "Поведение")
        behavior.pack(fill="x", pady=(px(10), px(9)))
        self._add_slider(
            behavior.inner,
            "smooth",
            "Плавность перехода",
            *SMOOTH_RANGE,
            self.settings.smooth,
            step=0.05,
            fmt=lambda v: f"{v:.2f} с",
            on_change=self._on_smooth,
        )
        self._add_slider(
            behavior.inner,
            "scan_hz",
            "Частота сканирования",
            *SCAN_HZ_RANGE,
            self.settings.scan_hz,
            step=1,
            fmt=lambda v: f"{int(v)} Гц",
            on_change=self._on_scan_hz,
        )
        self._add_slider(
            behavior.inner,
            "region",
            "Зона сканирования в центре",
            *REGION_RANGE,
            self.settings.region,
            step=10,
            fmt=lambda v: f"{int(v)} px",
            on_change=self._on_region,
        )

        self._build_capture_tab(capture_tab)
        self._build_modes_tab(modes_tab)
        self._build_schedule_tab(schedule_tab)
        self._build_preview_tab(preview_tab)

        # --- кривые (вся вкладка сразу); профили — в отдельном мини-окне
        self._build_curves_tab(curves_tab)

        # Строка профилей остаётся источником выбранного имени для обработчиков.
        self.preset_var = tk.StringVar(value="")
        self._refresh_presets(select=self.settings.preset_name)
        self._build_hidden_easter()
        self.main_canvas.configure(scrollregion=self.main_canvas.bbox("all"))

        # --- мониторинг
        live = Card(outer, "Сейчас")
        live.pack(fill="x", pady=(0, px(9)))
        self.meter = Meter(live.inner)
        self.meter.pack(fill="x", pady=(0, px(2)))
        bind_help(self.meter, "meter")

        row = tk.Frame(live.inner, bg=CARD)
        row.pack(fill="x")
        left = tk.Frame(row, bg=CARD)
        left.pack(side="left", anchor="s")
        self.lum_label = tk.Label(left, text="—", bg=CARD, fg=TEXT, font=font(26, True))
        self.lum_label.pack(side="left")
        tk.Label(left, text="/ 255", bg=CARD, fg=DIM, font=font(9)).pack(
            side="left", anchor="s", padx=(px(4), 0), pady=(0, px(6))
        )

        right = tk.Frame(row, bg=CARD)
        right.pack(side="right", anchor="s")
        tk.Label(
            right, text="ПРИМЕНЕНО", bg=CARD, fg=DIM, font=font(8, True)
        ).pack(anchor="e")
        self.applied_label = tk.Label(
            right, text="—", bg=CARD, fg=AMBER, font=font(10, True)
        )
        self.applied_label.pack(anchor="e")

        row2 = tk.Frame(live.inner, bg=CARD)
        row2.pack(fill="x", pady=(px(5), 0))
        self.swatch = tk.Canvas(
            row2, width=px(16), height=px(16), bg=CARD, highlightthickness=0, bd=0
        )
        self.swatch.pack(side="left")
        self.swatch.bind("<Configure>", lambda _e: self._draw_swatch())
        self._swatch_color = "#000000"
        self.hex_label = tk.Label(row2, text="#000000", bg=CARD, fg=MUTED, font=font(9))
        self.hex_label.pack(side="left", padx=(px(6), 0))
        self.spread_label = tk.Label(
            row2, text="контраст содержимого: —", bg=CARD, fg=MUTED, font=font(9)
        )
        self.spread_label.pack(side="right")

        # Контраст: текущий, ручная база и коридор авто-контраста.
        self.contrast_meter = ContrastMeter(live.inner)
        self.contrast_meter.pack(fill="x", pady=(px(7), px(1)))
        bind_help(self.contrast_meter, "contrast_meter")
        self.contrast_label = tk.Label(
            live.inner, text="контраст: —", bg=CARD, fg=MUTED, font=font(8), anchor="w"
        )
        self.contrast_label.pack(fill="x")

        self.scan_row = tk.Frame(live.inner, bg=CARD)
        self.scan_row.pack(fill="x", pady=(px(5), 0))
        self.scan_label = tk.Label(
            self.scan_row, text="сканирование: —", bg=CARD, fg=DIM, font=font(8)
        )
        self.scan_label.pack(side="left")
        self.nvg_badge = tk.Label(
            self.scan_row,
            text="ПНВ",
            bg="#2a2114",
            fg=AMBER,
            font=font(8, True),
            padx=px(6),
        )
        self.night_badge = tk.Label(
            self.scan_row,
            text="НОЧЬ",
            bg="#101f2b",
            fg=ACCENT,
            font=font(8, True),
            padx=px(6),
        )
        self.error_label = tk.Label(
            live.inner, text="", bg=CARD, fg=RED, font=font(8), wraplength=px(460), justify="left"
        )

        # --- кнопки
        buttons = tk.Frame(outer, bg=BG)
        buttons.pack(fill="x", pady=(px(1), 0))
        self.pause_button = self._button(buttons, "Пауза", self._toggle, primary=True)
        self.pause_button.pack(side="left")
        bind_help(self.pause_button, "pause")
        reset_button = self._button(
            buttons, "Сбросить гамму", self._reset, primary=False
        )
        reset_button.pack(side="left", padx=(px(8), 0))
        bind_help(reset_button, "reset")
        self._button(buttons, "Выход", self.shutdown, primary=False).pack(side="right")

        tk.Label(
            outer,
            text="Ctrl+Alt+P — пауза / продолжить · Ctrl+Alt+R — сброс гаммы",
            bg=BG,
            fg=DIM,
            font=font(8),
            anchor="w",
        ).pack(fill="x", pady=(px(8), 0))
        tk.Label(
            outer,
            text="Настройки: " + config_path(),
            bg=BG,
            fg=DIM,
            font=font(8),
            anchor="w",
        ).pack(fill="x", pady=(px(1), 0))
        tk.Label(
            outer,
            text="vibecoded by GruvstNyashka",
            bg=BG,
            fg="#6f7d90",
            font=font(8, True),
            anchor="w",
        ).pack(fill="x", pady=(px(2), 0))

        self._bind_wheel_tree(self.main_canvas)

    def _add_slider(self, parent, key, label, low, high, value, **kwargs) -> None:
        kwargs.setdefault("help_key", key)
        slider = Slider(parent, label, low, high, value, **kwargs)
        slider.pack(fill="x")
        self.sliders[key] = slider

    def _add_slider_cell(self, parent, row, column, key, label, low, high, value, **kwargs) -> None:
        kwargs.setdefault("help_key", key)
        slider = Slider(parent, label, low, high, value, **kwargs)
        slider.grid(
            row=row,
            column=column,
            sticky="ew",
            padx=(0, px(5)) if column == 0 else (px(5), 0),
        )
        self.sliders[key] = slider

    def _build_capture_tab(self, parent) -> None:
        """Вкладка «Захват»: процесс игры и монитор, к которому применяется эффект."""
        card = Card(parent, "Игра и монитор")
        card.pack(fill="x", pady=(px(10), px(9)))

        process_row = tk.Frame(card.inner, bg=CARD)
        process_row.pack(fill="x")
        tk.Label(
            process_row, text="Процесс игры:", bg=CARD, fg=TEXT, font=font(9)
        ).pack(side="left")
        self.process_var = tk.StringVar(value=self.settings.target_process)
        self.process_box = ttk.Combobox(
            process_row,
            textvariable=self.process_var,
            values=list_processes(),
            width=18,
            style="ScreenTune.TCombobox",
            font=font(9),
        )
        self.process_box.pack(side="left", padx=(px(8), px(6)))
        self._small_button(process_row, "Обновить", self._refresh_processes).pack(
            side="left"
        )
        self.process_box.bind("<<ComboboxSelected>>", self._on_process)
        self.process_box.bind("<Return>", self._on_process)
        self.process_box.bind("<FocusOut>", self._on_process)
        bind_help(self.process_box, "target_process")

        self.auto_process_var = tk.BooleanVar(value=self.settings.auto_process)
        auto = tk.Checkbutton(
            card.inner,
            text="Включать только когда игра открыта на выбранном мониторе",
            variable=self.auto_process_var,
            command=self._on_auto_process,
            bg=CARD,
            fg=TEXT,
            activebackground=CARD,
            activeforeground=TEXT,
            selectcolor="#0b0f14",
            font=font(9),
            bd=0,
            highlightthickness=0,
            anchor="w",
        )
        auto.pack(fill="x", pady=(px(6), 0))
        bind_help(auto, "auto_process")

        monitor_row = tk.Frame(card.inner, bg=CARD)
        monitor_row.pack(fill="x", pady=(px(8), 0))
        tk.Label(
            monitor_row, text="Монитор:", bg=CARD, fg=TEXT, font=font(9)
        ).pack(side="left")
        self.monitor_labels = self._monitor_labels()
        self.monitor_var = tk.StringVar(
            value=self.monitor_labels[
                min(self.settings.monitor_index, len(self.monitor_labels) - 1)
            ]
        )
        self.monitor_box = ttk.Combobox(
            monitor_row,
            textvariable=self.monitor_var,
            values=self.monitor_labels,
            state="readonly",
            width=22,
            style="ScreenTune.TCombobox",
            font=font(9),
        )
        self.monitor_box.pack(side="left", padx=(px(8), 0))
        self.monitor_box.bind("<<ComboboxSelected>>", self._on_monitor)
        bind_help(self.monitor_box, "monitor_index")

        self.capture_status = tk.Label(
            card.inner,
            text="",
            bg=CARD,
            fg=MUTED,
            font=font(8),
            wraplength=px(430),
            justify="left",
            anchor="w",
        )
        self.capture_status.pack(fill="x", pady=(px(8), 0))
        tk.Label(
            card.inner,
            text=(
                "Эффект применяется только к выбранному монитору и включается сам, "
                "когда на нём открывается окно выбранной игры. Ctrl+Alt+P ставит "
                "программу на паузу и возвращает её в работу из любой программы."
            ),
            bg=CARD,
            fg=DIM,
            font=font(8),
            wraplength=px(430),
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(px(6), 0))

    def _monitor_labels(self) -> list[str]:
        try:
            found = monitors()
        except Exception:  # noqa: BLE001
            found = []
        labels = [
            f"Монитор {index + 1} · {item.width}×{item.height} ({item.left},{item.top})"
            for index, item in enumerate(found)
        ]
        return labels or ["Монитор 1"]

    def _sync_monitor_box(self, index: int) -> None:
        self.monitor_labels = self._monitor_labels()
        self.monitor_box.configure(values=self.monitor_labels)
        self.monitor_var.set(
            self.monitor_labels[min(max(0, index), len(self.monitor_labels) - 1)]
        )

    def _on_monitor(self, _event=None) -> None:
        try:
            index = self.monitor_labels.index(self.monitor_var.get())
        except ValueError:
            index = 0
        self.settings.monitor_index = index
        self._commit()

    def _refresh_processes(self) -> None:
        values = list_processes()
        self.process_box.configure(values=values)
        self.capture_status.config(
            text=f"Найдено процессов: {len(values)}", fg=MUTED
        )

    def _on_process(self, _event=None) -> None:
        name = self.process_var.get().strip()
        if name == self.settings.target_process:
            return
        self.settings.target_process = name
        self._commit()

    def _on_auto_process(self) -> None:
        self.settings.auto_process = bool(self.auto_process_var.get())
        self._commit()

    def _build_modes_tab(self, parent) -> None:
        """Вкладка «ПНВ и ночь»: авто-режимы, частота проверки сцены и пороги."""
        modes = Card(parent, "Автоматические режимы")
        modes.pack(fill="x", pady=(px(10), px(9)))

        nvg_row = tk.Frame(modes.inner, bg=CARD)
        nvg_row.pack(fill="x")
        self.nvg_auto_var = tk.BooleanVar(value=self.settings.nvg_auto)
        nvg_check = tk.Checkbutton(
            nvg_row,
            text="Авто-ПНВ (ночное зрение)",
            variable=self.nvg_auto_var,
            command=self._on_nvg_auto,
            bg=CARD,
            fg=TEXT,
            activebackground=CARD,
            activeforeground=TEXT,
            selectcolor="#0b0f14",
            font=font(9),
            bd=0,
            highlightthickness=0,
            anchor="w",
        )
        nvg_check.pack(side="left")
        bind_help(nvg_check, "nvg_auto")
        self._small_button(nvg_row, "Настроить ПНВ…", self._open_nvg).pack(side="right")

        night_row = tk.Frame(modes.inner, bg=CARD)
        night_row.pack(fill="x", pady=(px(6), 0))
        self.night_auto_var = tk.BooleanVar(value=self.settings.night_auto)
        night_check = tk.Checkbutton(
            night_row,
            text="Авто-ночь (тусклая сцена)",
            variable=self.night_auto_var,
            command=self._on_night_auto,
            bg=CARD,
            fg=TEXT,
            activebackground=CARD,
            activeforeground=TEXT,
            selectcolor="#0b0f14",
            font=font(9),
            bd=0,
            highlightthickness=0,
            anchor="w",
        )
        night_check.pack(side="left")
        bind_help(night_check, "night_auto")
        self._small_button(night_row, "Настроить ночь…", self._open_night).pack(
            side="right"
        )

        limits = Card(parent, "Частота и пороги")
        limits.pack(fill="x")
        self._add_slider(
            limits.inner,
            "nvg_rate_hz",
            "Частота проверки сцены (ПНВ и ночь)",
            *NVG_RATE_RANGE,
            self.settings.nvg_rate_hz,
            step=1,
            fmt=lambda v: f"{int(v)} Гц",
            on_change=self._on_nvg_rate,
        )
        tk.Label(
            limits.inner,
            text="Порог яркости сцены (0–255) для входа и для полной силы:",
            bg=CARD,
            fg=MUTED,
            font=font(8),
            anchor="w",
        ).pack(fill="x", pady=(px(4), 0))
        pairs = tk.Frame(limits.inner, bg=CARD)
        pairs.pack(fill="x")
        pairs.columnconfigure(0, weight=1, uniform="ramp")
        pairs.columnconfigure(1, weight=1, uniform="ramp")
        self._add_slider_cell(
            pairs,
            0,
            0,
            "nvg_ramp_start",
            "ПНВ: вход",
            *SCENE_LUM_RANGE,
            self.settings.nvg_ramp_start,
            fmt=lambda v: f"{int(v)}",
            on_change=self._on_nvg_ramp_start,
        )
        self._add_slider_cell(
            pairs,
            0,
            1,
            "nvg_ramp_full",
            "ПНВ: максимум",
            *SCENE_LUM_RANGE,
            self.settings.nvg_ramp_full,
            fmt=lambda v: f"{int(v)}",
            on_change=self._on_nvg_ramp_full,
        )
        self._add_slider_cell(
            pairs,
            1,
            0,
            "night_threshold",
            "Ночь: вход",
            *NIGHT_THRESHOLD_RANGE,
            self.settings.night_threshold,
            fmt=lambda v: f"{int(v)}",
            on_change=self._on_night_threshold,
        )
        self._add_slider_cell(
            pairs,
            1,
            1,
            "night_ramp_full",
            "Ночь: максимум",
            *SCENE_LUM_RANGE,
            self.settings.night_ramp_full,
            fmt=lambda v: f"{int(v)}",
            on_change=self._on_night_ramp_full,
        )
        tk.Label(
            limits.inner,
            text=(
                "Между входом и этими порогами сила режима растёт постепенно, "
                "а кривая так же плавно перетекает из обычной в кривую режима."
            ),
            bg=CARD,
            fg=DIM,
            font=font(8),
            wraplength=px(420),
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(px(4), 0))

    def _build_preview_tab(self, parent) -> None:
        """Вкладка «Превью»: кнопка, открывающая отдельное окно с кадрами."""
        card = Card(parent, "Как выглядит с настройками")
        card.pack(fill="x", pady=(px(10), px(9)))
        bind_help(card, "preview")
        tk.Label(
            card.inner,
            text=(
                "Превью живёт в отдельном окне: оно не мешает главному и "
                "пересчитывает кадры только пока открыто. В нём шесть кадров — "
                "утро/вечер, день и ночь, без ПНВ и с ПНВ; под каждым видно, "
                "сколько процентов ночи и ПНВ программа применит именно к нему, "
                "а по удержанию кнопки мыши показывается исходник («до»). "
                "Ползунок времени показывает кадры на выбранный час, двойной клик "
                "открывает кадр крупно — видно детали и шум."
            ),
            bg=CARD,
            fg=MUTED,
            font=font(8),
            wraplength=px(440),
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(0, px(6)))
        button = self._button(
            card.inner, "Открыть окно превью", self._open_preview, primary=True
        )
        button.pack(anchor="w")
        bind_help(button, "preview")
        tk.Label(
            card.inner,
            text=(
                "Файлы кадров лежат в assets/preview (off — без ПНВ, on — с ПНВ); "
                "их можно заменить своими скриншотами с теми же именами."
            ),
            bg=CARD,
            fg=DIM,
            font=font(8),
            wraplength=px(440),
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(px(6), 0))

    def _build_hidden_easter(self) -> None:
        """Пасхалка ниже профилей: видна целиком только после прокрутки вниз."""
        # Пустой зазор между карточками и картинкой: он весь уходит под край,
        # поэтому картинку видно только после прокрутки колесом.
        spacer = tk.Frame(self.main_inner, bg=BG, height=px(280))
        spacer.pack(fill="x", pady=(px(10), 0))
        self._easter_spacer = spacer
        holder = tk.Frame(self.main_inner, bg=BG)
        holder.pack(fill="x", pady=(0, px(9)))
        self._easter_holder = holder
        self._easter_photo = self._load_easter_photo()
        if self._easter_photo is not None:
            tk.Label(holder, image=self._easter_photo, bg=BG, bd=0).pack()
        else:
            tk.Label(
                holder,
                text="(картинка пасхалки не найдена)",
                bg=BG,
                fg=DIM,
                font=font(9),
            ).pack(pady=px(30))

    @staticmethod
    def _load_easter_photo():
        path = resource_path("assets/easter_egg.png")
        try:
            from PIL import Image, ImageTk

            image = Image.open(path).convert("RGB")
            width = px(240)
            height = max(1, round(image.height * width / image.width))
            image = image.resize((width, height), Image.LANCZOS)
            return ImageTk.PhotoImage(image)
        except Exception:  # noqa: BLE001
            try:
                photo = tk.PhotoImage(file=path)
            except tk.TclError:
                return None
            factor = max(1, photo.width() // px(240))
            return photo.subsample(factor, factor)

    # ------------------------------------------------------------ прокрутка

    def _on_main_canvas_configure(self, event) -> None:
        # До первого расклада ширина канвы неизвестна — тогда оставляем
        # ширину по умолчанию, чтобы карточки не переносились в столбик.
        if event.width > px(100):
            self.main_canvas.itemconfigure(self._main_window, width=event.width)

    def _on_main_inner_configure(self, _event) -> None:
        self.main_canvas.configure(scrollregion=self.main_canvas.bbox("all"))

    def _bind_wheel_tree(self, widget) -> None:
        widget.bind("<MouseWheel>", self._on_main_wheel, add="+")
        for child in widget.winfo_children():
            self._bind_wheel_tree(child)

    def _on_main_wheel(self, event):
        self.main_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _build_schedule_tab(self, parent) -> None:
        """Вкладка «Расписание»: яркость и контраст по времени суток."""
        card = Card(parent, "Время суток")
        card.pack(fill="x", pady=(px(10), px(9)))

        self.time_enabled_var = tk.BooleanVar(value=self.settings.time_enabled)
        check = tk.Checkbutton(
            card.inner,
            text="Учитывать время суток (день и ночь)",
            variable=self.time_enabled_var,
            command=self._on_time_enabled,
            bg=CARD,
            fg=TEXT,
            activebackground=CARD,
            activeforeground=TEXT,
            selectcolor="#0b0f14",
            font=font(9),
            bd=0,
            highlightthickness=0,
            anchor="w",
        )
        check.pack(fill="x")
        bind_help(check, "time_enabled")

        tk.Label(
            card.inner,
            text=(
                "Кривая задаёт силу эффекта: по горизонтали часы 0–24, по "
                "вертикали 0–100 %. Чем выше кривая, тем сильнее в этот час "
                "работают ползунки ниже."
            ),
            bg=CARD,
            fg=MUTED,
            font=font(8),
            wraplength=px(440),
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(px(2), px(6)))

        graph = CurvePreview(
            card.inner,
            "Сила эффекта по часам",
            ACCENT,
            lambda: self._open_curve("time"),
        )
        graph.pack(fill="x", pady=(0, px(6)))
        bind_help(graph, "schedule_curve")
        self.curve_previews["time"] = graph

        self.schedule_label = tk.Label(
            card.inner,
            text="",
            bg=CARD,
            fg=DIM,
            font=font(8),
            wraplength=px(440),
            justify="left",
            anchor="w",
        )
        self.schedule_label.pack(fill="x", pady=(0, px(6)))

        self._add_slider(
            card.inner,
            "time_darken",
            "Затемнение к ночи",
            *TIME_DARKEN_RANGE,
            self.settings.time_darken,
            step=1,
            fmt=lambda v: f"{int(v)} %",
            on_change=self._on_time_darken,
        )
        self._add_slider(
            card.inner,
            "time_contrast",
            "Прибавка контраста к ночи",
            *TIME_CONTRAST_RANGE,
            self.settings.time_contrast,
            step=1,
            fmt=lambda v: f"{int(v)} %",
            on_change=self._on_time_contrast,
        )
        self._set_schedule_enabled(self.settings.time_enabled)

        tk.Label(
            card.inner,
            text=(
                "Днём кривая обычно на нуле — картинка обычная; к вечеру она "
                "поднимается, и экран постепенно темнеет и становится "
                "контрастнее. Нажмите на график, чтобы изменить кривую."
            ),
            bg=CARD,
            fg=DIM,
            font=font(8),
            wraplength=px(440),
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(px(4), 0))
        self._refresh_schedule_status()

    def _set_schedule_enabled(self, enabled: bool) -> None:
        for key in ("time_darken", "time_contrast"):
            slider = self.sliders.get(key)
            if slider is not None:
                slider.set_enabled(bool(enabled))

    def _refresh_schedule_status(self) -> None:
        label = getattr(self, "schedule_label", None)
        if label is None:
            return
        text = schedule.describe(self.settings)
        if text == self._schedule_text:
            return
        self._schedule_text = text
        active = self.settings.time_enabled and schedule.strength_now(self.settings) > 0.01
        label.config(text=text, fg=ACCENT if active else DIM)

    def _build_curves_tab(self, parent) -> None:
        """Вкладка «Кривые»: все три кривые видны сразу."""
        card = Card(parent, "Кривые яркости")
        card.pack(fill="x", pady=(px(10), px(9)))
        for mode, title, color in (
            ("normal", "Обычный режим", ACCENT),
            ("nvg", "ПНВ", GREEN),
            ("night", "Ночной режим", AMBER),
        ):
            preview = CurvePreview(
                card.inner,
                title,
                color,
                lambda m=mode: self._open_curve(m),
            )
            preview.pack(fill="x", pady=(0, px(6)))
            bind_help(preview, "curves")
            self.curve_previews[mode] = preview
        self._sync_curve_previews()
        tk.Label(
            card.inner,
            text=(
                "Нажмите на кривую, чтобы открыть редактор: ЛКМ — добавить или "
                "перетащить точку, ПКМ — удалить."
            ),
            bg=CARD,
            fg=DIM,
            font=font(8),
            wraplength=px(420),
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(px(2), 0))

    def _sync_curve_previews(self) -> None:
        for mode, preview in self.curve_previews.items():
            if mode == "normal":
                preview.set_points(self.settings.curve_normal)
            elif mode == "night":
                preview.set_points(self.settings.curve_night)
            elif mode == "time":
                preview.set_points(self.settings.time_curve)
            else:
                preview.set_points(self.settings.curve_nvg)

    def _button(self, parent, text, command, primary: bool) -> tk.Button:
        background = ACCENT if primary else CARD2
        foreground = "#07131b" if primary else TEXT
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=background,
            fg=foreground,
            activebackground=ACCENT if primary else "#26303d",
            activeforeground=foreground,
            font=font(10, True),
            bd=0,
            relief="flat",
            padx=px(18),
            pady=px(8),
            cursor="hand2",
            highlightthickness=0,
            takefocus=0,
        )

    def _small_button(self, parent, text, command) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=CARD2,
            fg=TEXT,
            activebackground="#26303d",
            activeforeground=TEXT,
            font=font(8),
            bd=0,
            relief="flat",
            padx=px(8),
            pady=px(3),
            cursor="hand2",
            highlightthickness=0,
            takefocus=0,
        )

    def _finish_geometry(self) -> None:
        # Видимая высота «Основных» — это их содержимое без пасхалки: картинка
        # всегда остаётся ниже края и появляется только при прокрутке колесом.
        self.root.update_idletasks()
        if self._easter_spacer is not None:
            # Видимая часть — всё до зазора: и зазор, и картинка остаются ниже края.
            visible_height = self._easter_spacer.winfo_y() - px(2)
        elif self._easter_holder is not None:
            visible_height = self._easter_holder.winfo_y() - px(2)
        else:
            visible_height = self.main_inner.winfo_reqheight()
        self.main_canvas.configure(height=max(px(120), visible_height))
        self.main_canvas.configure(scrollregion=self.main_canvas.bbox("all"))
        # Размеры пересчитываются не за один проход: дожидаемся устойчивого.
        self.root.update_idletasks()
        self.root.update()
        width = max(px(520), self.root.winfo_reqwidth())
        height = self.root.winfo_reqheight()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = (screen_w - width) // 2
        y = max(0, (screen_h - height) // 2 - px(10))
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    # ------------------------------------------------------------ settings

    def _commit(self) -> None:
        if self.settings.preset_name:
            self.settings.preset_name = ""
            if self.preset_var.get():
                self.preset_var.set("")
        self.settings = self.settings.normalized()
        self.engine.update_settings(self.settings)
        self._schedule_preview()
        if self._save_job is not None:
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(700, self._save_now)

    def _schedule_preview(self) -> None:
        """Пересчёт кадров не чаще ~8 раз в секунду и только при открытом окне."""
        if self._closed or self.preview_window is None or self._preview_job is not None:
            return
        self._preview_job = self.root.after(120, self._refresh_preview)

    def _refresh_preview(self) -> None:
        self._preview_job = None
        if self._closed or self.preview_window is None:
            return
        self.preview_window.refresh(self.settings)

    # ------------------------------------------------------------ превью

    def _open_preview(self) -> None:
        if self.preview_window is not None:
            self.preview_window.deiconify()
            self.preview_window.lift()
            return
        self.preview_window = PreviewWindow(self)

    def _preview_closed(self) -> None:
        self.preview_window = None

    def _save_now(self) -> None:
        self._save_job = None
        self.settings.save()

    # ------------------------------------------------------------ профили

    def _refresh_presets(self, select: str | None = None) -> None:
        names = sorted(self._presets)
        if self.profile_box is not None:
            self.profile_box.configure(values=names)
        if select is None:
            select = self.preset_var.get()
        self.preset_var.set(select if select in self._presets else "")

    def _set_profile_hint(self, text: str, color: str) -> None:
        if self.profile_hint is not None:
            self.profile_hint.config(text=text, fg=color)

    def _open_profiles(self) -> None:
        if self.profiles_dialog is not None:
            self.profiles_dialog.deiconify()
            self.profiles_dialog.lift()
            self.profiles_dialog.focus_force()
            return
        self.profiles_dialog = ProfilesWindow(self)

    def _profiles_closed(self) -> None:
        self.profiles_dialog = None
        self.profile_box = None
        self.profile_hint = None

    def _apply_settings(self, settings: Settings, preset_name: str | None = None) -> None:
        """Применяет набор настроек целиком, сохраняя паузу/работу."""
        enabled = self.settings.enabled
        incoming = settings.normalized()
        incoming.enabled = enabled
        if preset_name is not None:
            incoming.preset_name = preset_name
        self.settings = incoming
        self._running = incoming.enabled
        self.engine.update_settings(incoming)
        for key, slider in self.sliders.items():
            slider.set_value(getattr(incoming, key))
        self.auto_contrast_var.set(incoming.auto_contrast)
        self._set_auto_contrast_enabled(incoming.auto_contrast)
        self.nvg_auto_var.set(incoming.nvg_auto)
        self.night_auto_var.set(incoming.night_auto)
        self.time_enabled_var.set(incoming.time_enabled)
        self._set_schedule_enabled(incoming.time_enabled)
        self.auto_process_var.set(incoming.auto_process)
        self.process_var.set(incoming.target_process)
        self._sync_monitor_box(incoming.monitor_index)
        self._update_pause_button()
        if self.nvg_dialog is not None:
            self.nvg_dialog.sync()
        if self.night_dialog is not None:
            self.night_dialog.sync()
        for dialog in list(self.curve_dialogs.values()):
            dialog.sync()
        self._sync_curve_previews()
        self._refresh_presets(select=incoming.preset_name)
        self._schedule_preview()
        self._save_now()

    def _apply_preset(self) -> None:
        name = self.preset_var.get().strip()
        data = self._presets.get(name)
        if data is None:
            return
        self._apply_settings(Settings.from_dict(data), preset_name=name)
        self._set_profile_hint(f"Профиль «{name}» применён", GREEN)

    def _save_preset(self) -> None:
        name = simpledialog.askstring(
            "Профиль",
            "Название профиля:",
            initialvalue=self.preset_var.get() or "Мой профиль",
            parent=self.root,
        )
        if not name:
            return
        name = name.strip()
        if not name:
            return
        if name in self._presets and not messagebox.askyesno(
            "Профиль", f"Профиль «{name}» уже есть. Заменить?", parent=self.root
        ):
            return
        self._presets[name] = self.settings.normalized().to_dict()
        save_presets(self._presets)
        self.settings.preset_name = name
        self.engine.update_settings(self.settings)
        self._save_now()
        self._refresh_presets(select=name)
        self._set_profile_hint(f"Сохранён профиль «{name}»", GREEN)

    def _delete_preset(self) -> None:
        name = self.preset_var.get().strip()
        if name not in self._presets:
            return
        if not messagebox.askyesno(
            "Профиль", f"Удалить профиль «{name}»?", parent=self.root
        ):
            return
        del self._presets[name]
        save_presets(self._presets)
        if self.settings.preset_name == name:
            self.settings.preset_name = ""
            self._save_now()
        self._refresh_presets(select="")
        self._set_profile_hint(f"Профиль «{name}» удалён", MUTED)

    def _export_settings(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Экспорт настроек ScreenTune",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile="ScreenTune-settings.json",
        )
        if not path:
            return
        try:
            export_settings(self.settings, path)
        except OSError as exc:
            messagebox.showerror(
                "ScreenTune", f"Не удалось сохранить файл:\n{exc}", parent=self.root
            )
            return
        self._set_profile_hint(
            f"Экспортировано: {os.path.basename(path)}", GREEN
        )

    def _import_settings(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Импорт настроек ScreenTune",
            filetypes=[("JSON", "*.json"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        try:
            imported = import_settings(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                "ScreenTune", f"Не удалось прочитать настройки:\n{exc}", parent=self.root
            )
            return
        imported.preset_name = ""
        self._apply_settings(imported)
        self._set_profile_hint(
            f"Импортировано: {os.path.basename(path)}", GREEN
        )

    def _on_brightness(self, value) -> None:
        self.settings.brightness = int(value)
        self._commit()

    def _on_contrast(self, value) -> None:
        self.settings.contrast = int(value)
        self._commit()

    def _on_smooth(self, value) -> None:
        self.settings.smooth = float(value)
        self._commit()

    def _on_scan_hz(self, value) -> None:
        self.settings.scan_hz = int(value)
        self._commit()

    def _on_region(self, value) -> None:
        self.settings.region = int(value)
        self._commit()

    def _on_min_avg(self, value) -> None:
        self.settings.min_avg = int(value)
        if self.settings.min_avg > self.settings.max_avg:
            self.settings.max_avg = self.settings.min_avg
            self.sliders["max_avg"].set_value(self.settings.max_avg)
        self._commit()

    def _on_max_avg(self, value) -> None:
        self.settings.max_avg = int(value)
        if self.settings.max_avg < self.settings.min_avg:
            self.settings.min_avg = self.settings.max_avg
            self.sliders["min_avg"].set_value(self.settings.min_avg)
        self._commit()

    def _on_auto_contrast(self) -> None:
        self.settings.auto_contrast = bool(self.auto_contrast_var.get())
        self._set_auto_contrast_enabled(self.settings.auto_contrast)
        self._commit()

    def _set_auto_contrast_enabled(self, enabled: bool) -> None:
        # Работает либо ручной «Контраст», либо пара авто-контраста.
        for key in ("auto_contrast_min", "auto_contrast_max"):
            slider = self.sliders.get(key)
            if slider is not None:
                slider.set_enabled(bool(enabled))
        manual = self.sliders.get("contrast")
        if manual is not None:
            manual.set_enabled(not enabled)

    def _on_auto_contrast_min(self, value) -> None:
        self.settings.auto_contrast_min = int(value)
        if self.settings.auto_contrast_min > self.settings.auto_contrast_max:
            self.settings.auto_contrast_max = self.settings.auto_contrast_min
            self.sliders["auto_contrast_max"].set_value(
                self.settings.auto_contrast_max
            )
        self._commit()

    def _on_auto_contrast_max(self, value) -> None:
        self.settings.auto_contrast_max = int(value)
        if self.settings.auto_contrast_max < self.settings.auto_contrast_min:
            self.settings.auto_contrast_min = self.settings.auto_contrast_max
            self.sliders["auto_contrast_min"].set_value(
                self.settings.auto_contrast_min
            )
        self._commit()

    def _on_nvg_auto(self) -> None:
        self.settings.nvg_auto = bool(self.nvg_auto_var.get())
        self._commit()

    def _on_night_auto(self) -> None:
        self.settings.night_auto = bool(self.night_auto_var.get())
        self._commit()

    def _on_time_enabled(self) -> None:
        self.settings.time_enabled = bool(self.time_enabled_var.get())
        self._set_schedule_enabled(self.settings.time_enabled)
        self._commit()

    def _on_time_darken(self, value) -> None:
        self.settings.time_darken = int(value)
        self._commit()

    def _on_time_contrast(self, value) -> None:
        self.settings.time_contrast = int(value)
        self._commit()

    def _on_night_threshold(self, value) -> None:
        self.settings.night_threshold = int(value)
        if self.settings.night_ramp_full >= self.settings.night_threshold:
            self.settings.night_ramp_full = max(0, self.settings.night_threshold - 1)
            self.sliders["night_ramp_full"].set_value(self.settings.night_ramp_full)
        self._commit()

    def _on_night_ramp_full(self, value) -> None:
        self.settings.night_ramp_full = int(value)
        if self.settings.night_ramp_full >= self.settings.night_threshold:
            self.settings.night_threshold = min(160, self.settings.night_ramp_full + 1)
            self.sliders["night_threshold"].set_value(self.settings.night_threshold)
        self._commit()

    def _on_nvg_ramp_start(self, value) -> None:
        self.settings.nvg_ramp_start = int(value)
        if self.settings.nvg_ramp_start >= self.settings.nvg_ramp_full:
            self.settings.nvg_ramp_full = min(255, self.settings.nvg_ramp_start + 1)
            self.sliders["nvg_ramp_full"].set_value(self.settings.nvg_ramp_full)
        self._commit()

    def _on_nvg_ramp_full(self, value) -> None:
        self.settings.nvg_ramp_full = int(value)
        if self.settings.nvg_ramp_full <= self.settings.nvg_ramp_start:
            self.settings.nvg_ramp_start = max(0, self.settings.nvg_ramp_full - 1)
            self.sliders["nvg_ramp_start"].set_value(self.settings.nvg_ramp_start)
        self._commit()

    def _on_night_brightness(self, value) -> None:
        self.settings.night_brightness = int(value)
        self._commit()

    def _on_night_contrast(self, value) -> None:
        self.settings.night_contrast = int(value)
        self._commit()

    def _on_nvg_sensitivity(self, value) -> None:
        self.settings.nvg_sensitivity = int(value)
        self._commit()

    def _on_nvg_rate(self, value) -> None:
        self.settings.nvg_rate_hz = int(value)
        self._commit()

    def _on_nvg_strength(self, value) -> None:
        self.settings.nvg_strength = int(value)
        self._commit()

    def _on_nvg_gamma(self, value) -> None:
        self.settings.nvg_gamma = float(value)
        self._commit()

    def _on_nvg_black(self, value) -> None:
        self.settings.nvg_black = int(value)
        self._commit()

    def _on_nvg_white(self, value) -> None:
        self.settings.nvg_white = int(value)
        self._commit()

    def _set_nvg_force(self, flag: bool) -> None:
        self.settings.nvg_force = bool(flag)
        if self.nvg_dialog is not None:
            self.nvg_dialog.force_var.set(self.settings.nvg_force)
        self._commit()

    def _open_nvg(self) -> None:
        if self.nvg_dialog is not None:
            self.nvg_dialog.deiconify()
            self.nvg_dialog.lift()
            self.nvg_dialog.focus_force()
            return
        self.nvg_dialog = NvgDialog(self)

    def _nvg_closed(self) -> None:
        self.nvg_dialog = None

    def _open_night(self) -> None:
        if self.night_dialog is not None:
            self.night_dialog.deiconify()
            self.night_dialog.lift()
            self.night_dialog.focus_force()
            return
        self.night_dialog = NightDialog(self)

    def _night_closed(self) -> None:
        self.night_dialog = None

    # ------------------------------------------------------------ пасхалка

    def _open_easter_egg(self) -> None:
        if self.easter_egg is not None:
            self.easter_egg.deiconify()
            self.easter_egg.lift()
            self.easter_egg.focus_force()
            return
        self.easter_egg = EasterEggWindow(self)

    def _easter_egg_closed(self) -> None:
        self.easter_egg = None

    # ------------------------------------------------------------ кривые

    def _open_curve(self, mode: str) -> None:
        dialog = self.curve_dialogs.get(mode)
        if dialog is not None:
            dialog.deiconify()
            dialog.lift()
            dialog.focus_force()
            return
        self.curve_dialogs[mode] = CurveDialog(self, mode)

    def _curve_closed(self, mode: str) -> None:
        self.curve_dialogs.pop(mode, None)

    def _on_curve_changed(self, mode: str, points) -> None:
        if mode == "normal":
            self.settings.curve_normal = points
        elif mode == "night":
            self.settings.curve_night = points
        elif mode == "time":
            self.settings.time_curve = points
        else:
            self.settings.curve_nvg = points
        self._sync_curve_previews()
        self._commit()

    # ------------------------------------------------------------ actions

    def _toggle(self) -> None:
        self._running = not self._running
        self.settings.enabled = self._running
        self.engine.set_enabled(self._running)
        self._update_pause_button()
        self._save_now()

    def _reset(self) -> None:
        self._running = False
        self.settings.enabled = False
        self.engine.emergency_stop()
        self._update_pause_button()
        self._save_now()

    def _pause(self) -> None:
        """Обычная пауза (без сброса): снимает эффект и ставит кнопку на «Продолжить»."""
        if not self._running:
            return
        self._running = False
        self.settings.enabled = False
        self.engine.set_enabled(False)
        self._update_pause_button()
        self._save_now()

    def _on_unmap(self, event) -> None:
        """Окно свернули — отслеживание прекращается, в интерфейсе пауза."""
        if self._closed or event.widget is not self.root:
            return
        close_help()
        self._pause()

    def _update_pause_button(self) -> None:
        self.pause_button.config(text="Пауза" if self._running else "Продолжить")

    def _poll_hotkeys(self) -> None:
        try:
            while True:
                action = self._hotkey_actions.get_nowait()
                if action == "toggle":
                    self._toggle()
                elif action == "reset":
                    self._reset()
        except queue.Empty:
            pass
        if not self._closed:
            self.root.after(120, self._poll_hotkeys)

    # ------------------------------------------------------------ render

    def _poll(self) -> None:
        if self._closed:
            return
        self._update_help_hover()
        try:
            state = self.engine.snapshot()
        except Exception:  # noqa: BLE001
            state = Snapshot(supported=False)
        self._render(state)
        self.root.after(66, self._poll)

    def _update_help_hover(self) -> None:
        """Alt + наведение — справка без клика; отвод курсора её закрывает."""
        if self._closed:
            return
        try:
            minimized = self.root.state() == "iconic"
        except tk.TclError:
            minimized = False
        if minimized:
            close_help()
            return
        if not alt_pressed():
            close_help()
            return
        if pointer_over_help():
            return
        entry = help_under_pointer(self.root)
        if entry is None:
            close_help()
            return
        title, body = entry
        popup = _help_popup
        if popup is not None and getattr(popup, "help_title", None) == title:
            return
        show_help(self.root, title, body)

    def _render(self, state: Snapshot) -> None:
        self._refresh_schedule_status()
        running = state.running and self._running
        self.pill.config(
            text="● Активно" if running else "● Пауза",
            fg=GREEN if running else AMBER,
        )

        if state.scan_hz > 0.05:
            self.lum_label.config(text=f"{state.lum:.0f}")
        self.meter.set_values(state.lum, self.settings.min_avg, self.settings.max_avg)
        parts: list[str] = []
        if state.nvg_blend > 0.05:
            parts.append(f"ПНВ {state.nvg_blend * 100:.0f} %")
        if state.night_blend > 0.05:
            parts.append(f"ночь {state.night_blend * 100:.0f} %")
        parts.append(f"яркость {state.lift * 100:+.0f} %")
        if state.nvg_blend <= 0.05:
            parts.append(f"контраст {state.contrast * 100:.0f} %")
        self.applied_label.config(text=" · ".join(parts))
        if state.nvg:
            self.nvg_badge.pack(side="left", padx=(px(8), 0))
        else:
            self.nvg_badge.pack_forget()
        if state.night:
            self.night_badge.pack(side="left", padx=(px(8), 0))
        else:
            self.night_badge.pack_forget()
        self._swatch_color = f"#{int(state.r):02x}{int(state.g):02x}{int(state.b):02x}"
        self._draw_swatch()
        self.hex_label.config(text=self._swatch_color)
        self.spread_label.config(text=f"контраст содержимого: {state.spread:.0f}")
        settings = self.settings
        low = min(settings.auto_contrast_min, settings.auto_contrast_max)
        high = max(settings.auto_contrast_min, settings.auto_contrast_max)
        current = state.contrast * 100.0
        self.contrast_meter.set_values(
            current, settings.contrast, low, high, settings.auto_contrast
        )
        if settings.auto_contrast:
            self.contrast_label.config(
                text=(
                    f"контраст {current:.0f} % · база {settings.contrast} % · "
                    f"авто-коридор {low}–{high} %"
                ),
                fg=ACCENT,
            )
        else:
            self.contrast_label.config(
                text=(
                    f"контраст {current:.0f} % · база {settings.contrast} % · "
                    "авто-контраст выключен"
                ),
                fg=MUTED,
            )
        monitor_part = (
            f" · монитор {state.monitor_index + 1}/{state.monitor_count}"
            if state.monitor_count
            else ""
        )
        self.scan_label.config(
            text=(
                f"сканирование: {state.scan_hz:.1f} Гц · {state.scan_ms:.0f} мс · "
                f"мониторов: {state.displays}{monitor_part}"
            )
        )
        self._render_status(state)
        if self.nvg_dialog is not None:
            self.nvg_dialog.update_status(state)
        if self.night_dialog is not None:
            self.night_dialog.update_status(state)
        if state.error:
            self.error_label.config(text=state.error)
            self.error_label.pack(anchor="w", pady=(px(4), 0))
        else:
            self.error_label.config(text="")
            self.error_label.pack_forget()

    def _render_status(self, state: Snapshot) -> None:
        """Строка об игре и мониторе на вкладке «Захват»."""
        settings = self.settings
        if settings.auto_process and settings.target_process:
            if state.process_running and state.process_ok:
                text = f"Игра {settings.target_process}: открыта — эффект включён"
                color = GREEN
            elif state.process_running:
                text = (
                    f"Игра {settings.target_process}: свёрнута, перекрыта или не на "
                    "выбранном мониторе — эффект ждёт"
                )
                color = AMBER
            else:
                text = f"Игра {settings.target_process}: не запущена — эффект ждёт"
                color = MUTED
        else:
            text = "Авто-включение по игре выключено"
            color = DIM
        if state.monitor_label:
            text += f" · {state.monitor_label}"
        self.capture_status.config(text=text, fg=color)

    def _draw_swatch(self) -> None:
        width = self.swatch.winfo_width() or px(16)
        height = self.swatch.winfo_height() or px(16)
        self.swatch.delete("all")
        self.swatch.create_oval(
            0, 0, width - 1, height - 1, fill=self._swatch_color, outline=BORDER
        )

    # ------------------------------------------------------------ shutdown

    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        close_help()
        try:
            if self._save_job is not None:
                self.root.after_cancel(self._save_job)
            if self._preview_job is not None:
                self.root.after_cancel(self._preview_job)
                self._preview_job = None
            self.settings.save()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.hotkeys.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.engine.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass


class ProfilesWindow(tk.Toplevel):
    """Мини-окно профилей: применить, сохранить, удалить и обмен файлами."""

    def __init__(self, app: "App"):
        super().__init__(app.root)
        self.app = app
        self.title("ScreenTune — профили")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(app.root)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._place()

    def _build(self) -> None:
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=px(14), pady=px(12))

        tk.Label(body, text="Профили", bg=BG, fg=TEXT, font=font(13, True)).pack(
            anchor="w"
        )
        tk.Label(
            body,
            text=(
                "Профиль — это весь набор настроек целиком: примените его одним "
                "нажатием, сохраните текущие значения под именем или удалите."
            ),
            bg=BG,
            fg=MUTED,
            font=font(8),
            wraplength=px(360),
            justify="left",
        ).pack(anchor="w", pady=(px(3), px(9)))

        card = Card(body)
        card.pack(fill="x")

        preset_row = tk.Frame(card.inner, bg=CARD)
        preset_row.pack(fill="x")
        tk.Label(
            preset_row, text="Профиль:", bg=CARD, fg=TEXT, font=font(9)
        ).pack(side="left")
        self.box = ttk.Combobox(
            preset_row,
            textvariable=self.app.preset_var,
            state="readonly",
            width=18,
            style="ScreenTune.TCombobox",
            font=font(9),
        )
        self.box.pack(side="left", padx=(px(8), 0))
        self.app.profile_box = self.box

        buttons = tk.Frame(card.inner, bg=CARD)
        buttons.pack(fill="x", pady=(px(8), 0))
        for text, command in (
            ("Применить", self.app._apply_preset),
            ("Сохранить…", self.app._save_preset),
            ("Удалить", self.app._delete_preset),
        ):
            self.app._small_button(buttons, text, command).pack(
                side="left", padx=(0, px(4))
            )

        io_row = tk.Frame(card.inner, bg=CARD)
        io_row.pack(fill="x", pady=(px(6), 0))
        self.app._small_button(io_row, "Экспорт…", self.app._export_settings).pack(
            side="left"
        )
        self.app._small_button(io_row, "Импорт…", self.app._import_settings).pack(
            side="left", padx=(px(4), 0)
        )

        self.hint = tk.Label(
            card.inner,
            text="",
            bg=CARD,
            fg=DIM,
            font=font(8),
            anchor="w",
            wraplength=px(360),
            justify="left",
        )
        self.hint.pack(fill="x", pady=(px(7), 0))
        self.app.profile_hint = self.hint
        self.app._refresh_presets()

    def _place(self) -> None:
        self.update_idletasks()
        width = max(px(400), self.winfo_reqwidth())
        height = self.winfo_reqheight()
        self.minsize(width, height)
        root = self.app.root
        x = root.winfo_rootx() + root.winfo_width() + px(10)
        y = root.winfo_rooty()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        if x + width > screen_w:
            x = max(px(8), root.winfo_rootx() - width - px(10))
        if y + height > screen_h:
            y = max(px(8), screen_h - height - px(48))
        self.geometry(f"{width}x{height}+{x}+{y}")

    def close(self) -> None:
        self.app._profiles_closed()
        try:
            self.destroy()
        except tk.TclError:
            pass


class NvgDialog(tk.Toplevel):
    """Окно настройки «уровней» для режима ПНВ."""

    def __init__(self, app: "App"):
        super().__init__(app.root)
        self.app = app
        self.title("ПНВ — ночное зрение")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(app.root)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._place()

    def _build(self) -> None:
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=px(14), pady=px(12))

        tk.Label(body, text="ПНВ — ночное зрение", bg=BG, fg=TEXT, font=font(13, True)).pack(
            anchor="w"
        )
        tk.Label(
            body,
            text=(
                "Уровни включаются, когда сцена становится блеклой и холодной: "
                "зелёной, голубой или почти белой. Светлые тона расходятся по яркости, "
                "тёмные остаются тёмными, но не чёрными. Яркость срабатывания задаётся "
                "один раз — порогами «вход» и «максимум» на вкладке «ПНВ и ночь»; сила "
                "растёт между ними постепенно. Ползунок ниже двигает только цветовой "
                "порог: насколько цветной может быть сцена, чтобы считаться ПНВ."
            ),
            bg=BG,
            fg=MUTED,
            font=font(8),
            wraplength=px(400),
            justify="left",
        ).pack(anchor="w", pady=(px(3), px(10)))

        card = Card(body)
        card.pack(fill="x")
        settings = self.app.settings
        self.strength = Slider(
            card.inner,
            "Сила эффекта",
            *NVG_STRENGTH_RANGE,
            settings.nvg_strength,
            step=1,
            fmt=lambda v: f"{int(v)} %",
            on_change=self.app._on_nvg_strength,
            help_key="nvg_strength",
        )
        self.strength.pack(fill="x")
        self.gamma = Slider(
            card.inner,
            "Гамма уровней (контраст светлых тонов)",
            *NVG_GAMMA_RANGE,
            settings.nvg_gamma,
            step=0.05,
            fmt=lambda v: f"{v:.2f}",
            on_change=self.app._on_nvg_gamma,
            help_key="nvg_gamma",
        )
        self.gamma.pack(fill="x")
        self.black = Slider(
            card.inner,
            "Подъём чёрного (тёмное не в ноль)",
            *NVG_BLACK_RANGE,
            settings.nvg_black,
            step=1,
            fmt=lambda v: f"{int(v)}",
            on_change=self.app._on_nvg_black,
            help_key="nvg_black",
        )
        self.black.pack(fill="x")
        self.white = Slider(
            card.inner,
            "Потолок белого (яркая каша)",
            *NVG_WHITE_RANGE,
            settings.nvg_white,
            step=1,
            fmt=lambda v: f"{int(v)}",
            on_change=self.app._on_nvg_white,
            help_key="nvg_white",
        )
        self.white.pack(fill="x")

        self.sensitivity = Slider(
            card.inner,
            "Чувствительность к цвету (0 — только белое, 100 — любой оттенок)",
            *NVG_SENSITIVITY_RANGE,
            settings.nvg_sensitivity,
            step=1,
            fmt=lambda v: f"{int(v)} %",
            on_change=self.app._on_nvg_sensitivity,
            help_key="nvg_sensitivity",
        )
        self.sensitivity.pack(fill="x")

        self.force_var = tk.BooleanVar(value=settings.nvg_force)
        force_check = tk.Checkbutton(
            body,
            text="Включить ПНВ принудительно",
            variable=self.force_var,
            command=self._on_force,
            bg=BG,
            fg=TEXT,
            activebackground=BG,
            activeforeground=TEXT,
            selectcolor="#0b0f14",
            font=font(9),
            bd=0,
            highlightthickness=0,
            anchor="w",
        )
        force_check.pack(anchor="w", pady=(px(8), 0))
        bind_help(force_check, "nvg_force")

        self.scene = tk.Label(
            body,
            text="Сцена: —",
            bg=BG,
            fg=MUTED,
            font=font(8),
            wraplength=px(400),
            justify="left",
        )
        self.scene.pack(anchor="w", pady=(px(8), 0))

        self.status = tk.Label(body, text="Сейчас: —", bg=BG, fg=MUTED, font=font(9))
        self.status.pack(anchor="w", pady=(px(4), 0))

        # Кнопки делят ширину строки поровну: текст не вылезает за край
        # ни при крупном масштабе Windows, ни после удлинения подписей.
        button_row = tk.Frame(body, bg=BG)
        button_row.pack(fill="x", pady=(px(10), 0))
        button_row.columnconfigure(0, weight=1, uniform="dialog_buttons")
        button_row.columnconfigure(1, weight=1, uniform="dialog_buttons")
        tk.Button(
            button_row,
            text="Кривая ПНВ…",
            command=lambda: self.app._open_curve("nvg"),
            bg=CARD2,
            fg=TEXT,
            activebackground="#26303d",
            activeforeground=TEXT,
            font=font(8, True),
            bd=0,
            relief="flat",
            padx=px(10),
            pady=px(6),
            cursor="hand2",
            highlightthickness=0,
            takefocus=0,
        ).grid(row=0, column=0, sticky="ew", padx=(0, px(4)))
        tk.Button(
            button_row,
            text="Закрыть",
            command=self.close,
            bg=CARD2,
            fg=TEXT,
            activebackground="#26303d",
            activeforeground=TEXT,
            font=font(9, True),
            bd=0,
            relief="flat",
            padx=px(10),
            pady=px(6),
            cursor="hand2",
            highlightthickness=0,
            takefocus=0,
        ).grid(row=0, column=1, sticky="ew", padx=(px(4), 0))

    def _on_force(self) -> None:
        self.app._set_nvg_force(bool(self.force_var.get()))

    def update_status(self, state: Snapshot) -> None:
        settings = self.app.settings
        if state.scene_ok:
            sat_max = nvg_sat_limit(settings.nvg_sensitivity)
            reasons = {
                "nvg": "сцена подходит",
                "dark": "тусклее порога входа",
                "color": "слишком цветная — поднимите чувствительность",
                "hue": "оттенок не зелёный и не голубой",
            }
            hint = reasons.get(state.scene_reason, "")
            self.scene.config(
                text=(
                    f"Сцена: яркость {state.scene_lum:.0f} · "
                    f"насыщенность {state.scene_sat:.2f} · {hint}\n"
                    f"Вход: яркость ≥ {settings.nvg_ramp_start} · полная сила "
                    f"{settings.nvg_ramp_full} · цвет: насыщенность ≤ {sat_max:.2f}\n"
                    f"Сила сейчас {state.nvg_blend * 100:.0f} % · проверка сцены "
                    f"{settings.nvg_rate_hz} Гц"
                ),
                fg=GREEN if state.scene_nvg else MUTED,
            )
        else:
            self.scene.config(text="Сцена: нет данных", fg=DIM)

        if settings.nvg_force:
            text, color = "Сейчас: включён принудительно", AMBER
        elif state.nvg:
            text, color = "Сейчас: ПНВ обнаружен", GREEN
        elif settings.nvg_auto:
            text, color = "Сейчас: не обнаружен", MUTED
        else:
            text, color = "Авто-определение выключено", DIM
        self.status.config(text=text, fg=color)

    def sync(self) -> None:
        settings = self.app.settings
        self.strength.set_value(settings.nvg_strength)
        self.gamma.set_value(settings.nvg_gamma)
        self.black.set_value(settings.nvg_black)
        self.white.set_value(settings.nvg_white)
        self.sensitivity.set_value(settings.nvg_sensitivity)
        self.force_var.set(bool(settings.nvg_force))

    def _place(self) -> None:
        self.update_idletasks()
        # Ширина по содержимому: длинные подписи и ряд кнопок не обрезаются.
        width = max(px(460), self.winfo_reqwidth())
        height = self.winfo_reqheight()
        self.minsize(width, height)
        root = self.app.root
        x = root.winfo_rootx() + root.winfo_width() + px(10)
        y = root.winfo_rooty()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        if x + width > screen_w:
            x = max(px(8), root.winfo_rootx() - width - px(10))
        if y + height > screen_h:
            y = max(px(8), screen_h - height - px(48))
        self.geometry(f"{width}x{height}+{x}+{y}")

    def close(self) -> None:
        self.app._nvg_closed()
        try:
            self.destroy()
        except tk.TclError:
            pass


class CurveDialog(tk.Toplevel):
    """Редактор кривой яркости: ЛКМ — добавить/перетащить, ПКМ — удалить."""

    TITLES = {
        "normal": "Кривая яркости — обычный режим",
        "nvg": "Кривая яркости — ПНВ",
        "night": "Кривая яркости — ночной режим",
        "time": "Кривая времени суток",
    }
    ACCENTS = {"normal": ACCENT, "nvg": GREEN, "night": AMBER, "time": ACCENT}

    def __init__(self, app: "App", mode: str):
        super().__init__(app.root)
        self.app = app
        self.mode = mode
        self._selected: int | None = None
        self._dragging = False
        self._accent = self.ACCENTS.get(mode, ACCENT)
        self._heading = self.TITLES.get(mode, "Кривая яркости")
        raw = self._source_points(app.settings, mode)
        self.points = [list(p) for p in raw] if raw else self._default_points(mode)

        self.title(self._heading)
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(app.root)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._place()
        self._draw()

    @staticmethod
    def _source_points(settings: Settings, mode: str):
        if mode == "normal":
            return settings.curve_normal
        if mode == "night":
            return settings.curve_night
        if mode == "time":
            return settings.time_curve
        return settings.curve_nvg

    @staticmethod
    def _default_points(mode: str):
        if mode == "time":
            return [list(point) for point in DEFAULT_CURVE]
        return [[0.0, 0.0], [1.0, 1.0]]

    # ---------------------------------------------------------- построение

    def _build(self) -> None:
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=px(14), pady=px(12))

        tk.Label(
            body,
            text=self._heading,
            bg=BG,
            fg=TEXT,
            font=font(12, True),
        ).pack(anchor="w")
        if self.mode == "time":
            intro = (
                "Кривая показывает силу эффекта в каждый час: слева 0:00, справа "
                "24:00, низ — затемнение и контраст выключены, верх — полная сила "
                "из ползунков на вкладке «Расписание»."
            )
        else:
            intro = (
                "Кривая применяется после авто-коррекции и задаёт форму готовой рампы: "
                "низ можно придавить, середину поднять, верха растянуть. "
                "Пустая кривая (по умолчанию) ничего не меняет."
            )
        tk.Label(
            body,
            text=intro,
            bg=BG,
            fg=MUTED,
            font=font(8),
            wraplength=px(360),
            justify="left",
        ).pack(anchor="w", pady=(px(3), px(8)))

        self.canvas = tk.Canvas(
            body,
            width=px(360),
            height=px(360),
            bg="#0b0f14",
            highlightthickness=1,
            highlightbackground=BORDER,
            bd=0,
            cursor="crosshair",
        )
        self.canvas.pack()
        self.canvas.bind("<Configure>", lambda _e: self._draw())
        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Button-3>", self._on_right)

        self.readout = tk.Label(body, text="", bg=BG, fg=MUTED, font=font(8))
        self.readout.pack(anchor="w", pady=(px(5), 0))
        tk.Label(
            body,
            text=(
                "ЛКМ — добавить точку или перетащить существующую · "
                "ПКМ — удалить точку · крайние точки закреплены по X"
            ),
            bg=BG,
            fg=DIM,
            font=font(8),
            wraplength=px(360),
            justify="left",
        ).pack(anchor="w", pady=(px(2), 0))

        row = tk.Frame(body, bg=BG)
        row.pack(fill="x", pady=(px(10), 0))
        tk.Button(
            row,
            text="Сбросить кривую",
            command=self._reset,
            bg=CARD2,
            fg=TEXT,
            activebackground="#26303d",
            activeforeground=TEXT,
            font=font(8, True),
            bd=0,
            relief="flat",
            padx=px(12),
            pady=px(4),
            cursor="hand2",
            highlightthickness=0,
            takefocus=0,
        ).pack(side="left")
        tk.Button(
            row,
            text="Закрыть",
            command=self.close,
            bg=CARD2,
            fg=TEXT,
            activebackground="#26303d",
            activeforeground=TEXT,
            font=font(8, True),
            bd=0,
            relief="flat",
            padx=px(16),
            pady=px(4),
            cursor="hand2",
            highlightthickness=0,
            takefocus=0,
        ).pack(side="right")

    # ---------------------------------------------------------- геометрия

    def _box(self) -> tuple[float, float, float, float]:
        width = self.canvas.winfo_width() or px(360)
        height = self.canvas.winfo_height() or px(360)
        pad = px(22)
        return pad, pad, max(pad + 2, width - pad), max(pad + 2, height - pad)

    def _to_screen(self, x: float, y: float) -> tuple[float, float]:
        left, top, right, bottom = self._box()
        return left + x * (right - left), bottom - y * (bottom - top)

    def _from_screen(self, sx: float, sy: float) -> tuple[float, float]:
        left, top, right, bottom = self._box()
        x = (sx - left) / max(1.0, right - left)
        y = (bottom - sy) / max(1.0, bottom - top)
        return min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)

    # ---------------------------------------------------------- отрисовка

    def _draw(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        left, top, right, bottom = self._box()

        for step in range(5):
            t = step / 4.0
            gx = left + t * (right - left)
            gy = bottom - t * (bottom - top)
            canvas.create_line(gx, top, gx, bottom, fill=TRACK)
            canvas.create_line(left, gy, right, gy, fill=TRACK)
        canvas.create_line(left, bottom, right, top, fill=DIM, dash=(2, 4))

        lut = Curve(self.points).lut(129)
        coords: list[float] = []
        for i, y in enumerate(lut):
            sx, sy = self._to_screen(i / 128.0, y)
            coords.extend((sx, sy))
        if len(coords) >= 4:
            canvas.create_line(
                *coords, fill=self._accent, width=px(2), capstyle=tk.ROUND
            )

        if self.mode == "time":
            # Часы по горизонтали: 0, 6, 12, 18, 24.
            for step in range(5):
                t = step / 4.0
                gx = left + t * (right - left)
                anchor = "nw" if step == 0 else "ne" if step == 4 else "n"
                canvas.create_text(
                    gx,
                    bottom + px(6),
                    text=f"{int(round(t * 24)):02d}:00",
                    anchor=anchor,
                    fill=DIM,
                    font=font(7),
                )
        else:
            canvas.create_text(
                left, bottom + px(6), text="0", anchor="nw", fill=DIM, font=font(7)
            )
            canvas.create_text(
                right, bottom + px(6), text="255", anchor="ne", fill=DIM, font=font(7)
            )
        canvas.create_text(
            left - px(4),
            top,
            text="100 %" if self.mode == "time" else "255",
            anchor="ne",
            fill=DIM,
            font=font(7),
        )

        for index, (x, y) in enumerate(self.points):
            sx, sy = self._to_screen(x, y)
            radius = px(6) if index == self._selected else px(5)
            fill = "#ffffff" if index == self._selected else self._accent
            canvas.create_oval(
                sx - radius,
                sy - radius,
                sx + radius,
                sy + radius,
                fill=fill,
                outline=BG,
                width=px(2),
            )

        if self._selected is not None and self._selected < len(self.points):
            x, y = self.points[self._selected]
            if self.mode == "time":
                text = f"Точка: {x * 24:.1f} ч → {y * 100:.0f} %"
            else:
                text = f"Точка: вход {x * 255:.0f} → выход {y * 255:.0f}"
            self.readout.config(text=text)
        else:
            self.readout.config(text="Точка не выбрана")

    # ---------------------------------------------------------- мышь

    def _hit(self, sx: float, sy: float) -> int | None:
        best: int | None = None
        best_distance = px(11)
        for index, (x, y) in enumerate(self.points):
            px_, py_ = self._to_screen(x, y)
            distance = math.hypot(px_ - sx, py_ - sy)
            if distance <= best_distance:
                best_distance = distance
                best = index
        return best

    def _on_press(self, event) -> None:
        hit = self._hit(event.x, event.y)
        if hit is not None:
            self._selected = hit
            self._dragging = True
            self._draw()
            return
        if len(self.points) >= MAX_POINTS:
            return
        x, y = self._from_screen(event.x, event.y)
        if any(abs(x - point[0]) < MIN_GAP for point in self.points):
            return
        point = [round(x, 3), round(y, 3)]
        self.points.append(point)
        self.points.sort(key=lambda item: item[0])
        self._selected = self.points.index(point)
        self._dragging = True
        self._commit()
        self._draw()

    def _on_drag(self, event) -> None:
        if not self._dragging or self._selected is None:
            return
        x, y = self._from_screen(event.x, event.y)
        index = self._selected
        if index == 0:
            x = 0.0
        elif index == len(self.points) - 1:
            x = 1.0
        else:
            low = self.points[index - 1][0] + MIN_GAP
            high = self.points[index + 1][0] - MIN_GAP
            if high < low:
                high = low = (low + high) / 2.0
            x = min(max(x, low), high)
        self.points[index] = [round(x, 3), round(y, 3)]
        self._commit()
        self._draw()

    def _on_release(self, _event) -> None:
        if not self._dragging:
            return
        self._dragging = False
        self._commit()

    def _on_right(self, event) -> None:
        hit = self._hit(event.x, event.y)
        if hit is None or hit == 0 or hit == len(self.points) - 1:
            return
        del self.points[hit]
        self._selected = None
        self._commit()
        self._draw()

    # ---------------------------------------------------------- api

    def _commit(self) -> None:
        self.app._on_curve_changed(self.mode, [list(point) for point in self.points])

    def _reset(self) -> None:
        self.points = self._default_points(self.mode)
        self._selected = None
        self._dragging = False
        self._commit()
        self._draw()

    def sync(self) -> None:
        if self._dragging:
            return
        raw = self._source_points(self.app.settings, self.mode)
        points = [list(point) for point in raw] if raw else self._default_points(self.mode)
        if points != self.points:
            self.points = points
            self._selected = None
            self._draw()

    def _place(self) -> None:
        self.update_idletasks()
        width = max(px(400), self.winfo_reqwidth())
        height = self.winfo_reqheight()
        root = self.app.root
        x = root.winfo_rootx() + (root.winfo_width() - width) // 2
        y = root.winfo_rooty() + px(40)
        x = max(px(8), min(x, self.winfo_screenwidth() - width - px(8)))
        y = max(px(8), min(y, self.winfo_screenheight() - height - px(48)))
        self.geometry(f"{width}x{height}+{x}+{y}")

    def close(self) -> None:
        self.app._curve_closed(self.mode)
        try:
            self.destroy()
        except tk.TclError:
            pass


class NightDialog(tk.Toplevel):
    """Окно режима ночи: яркость/контраст тёмных тонов и порог срабатывания."""

    def __init__(self, app: "App"):
        super().__init__(app.root)
        self.app = app
        self.title("Ночной режим — тёмные тона")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(app.root)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._place()

    def _build(self) -> None:
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=px(14), pady=px(12))

        tk.Label(body, text="Ночной режим", bg=BG, fg=TEXT, font=font(13, True)).pack(
            anchor="w"
        )
        tk.Label(
            body,
            text=(
                "Работает вместе с ПНВ и использует то же сканирование сцены: когда картинка "
                "становится слишком тусклой, тени и тёмные тона становятся светлее и контрастнее, "
                "а светлые участки почти не меняются. Сила растёт постепенно, по мере того как "
                "сцена темнеет: от порога входа до порога полной силы — оба задаются на вкладке "
                "«ПНВ и ночь». Своя кривая плавно перетекает в нормальную по мере роста силы."
            ),
            bg=BG,
            fg=MUTED,
            font=font(8),
            wraplength=px(380),
            justify="left",
        ).pack(anchor="w", pady=(px(3), px(10)))

        card = Card(body)
        card.pack(fill="x")
        settings = self.app.settings
        self.brightness = Slider(
            card.inner,
            "Яркость тёмных тонов",
            *NIGHT_BRIGHTNESS_RANGE,
            settings.night_brightness,
            step=1,
            fmt=lambda v: f"{int(v)} %",
            on_change=self.app._on_night_brightness,
            help_key="night_brightness",
        )
        self.brightness.pack(fill="x")
        self.contrast = Slider(
            card.inner,
            "Контраст тёмных тонов",
            *NIGHT_CONTRAST_RANGE,
            settings.night_contrast,
            step=1,
            fmt=lambda v: f"{int(v)} %",
            on_change=self.app._on_night_contrast,
            help_key="night_contrast",
        )
        self.contrast.pack(fill="x")

        self.auto_var = tk.BooleanVar(value=settings.night_auto)
        night_auto_check = tk.Checkbutton(
            body,
            text="Включить ночной режим автоматически",
            variable=self.auto_var,
            command=self._on_auto,
            bg=BG,
            fg=TEXT,
            activebackground=BG,
            activeforeground=TEXT,
            selectcolor="#0b0f14",
            font=font(9),
            bd=0,
            highlightthickness=0,
            anchor="w",
        )
        night_auto_check.pack(anchor="w", pady=(px(8), 0))
        bind_help(night_auto_check, "night_auto")

        self.scene = tk.Label(
            body,
            text="Сцена: —",
            bg=BG,
            fg=MUTED,
            font=font(8),
            wraplength=px(380),
            justify="left",
        )
        self.scene.pack(anchor="w", pady=(px(8), 0))

        self.status = tk.Label(body, text="Сейчас: —", bg=BG, fg=MUTED, font=font(9))
        self.status.pack(anchor="w", pady=(px(4), 0))

        row = tk.Frame(body, bg=BG)
        row.pack(fill="x", pady=(px(10), 0))
        row.columnconfigure(0, weight=1, uniform="dialog_buttons")
        row.columnconfigure(1, weight=1, uniform="dialog_buttons")
        tk.Button(
            row,
            text="Кривая ночи…",
            command=lambda: self.app._open_curve("night"),
            bg=CARD2,
            fg=TEXT,
            activebackground="#26303d",
            activeforeground=TEXT,
            font=font(8, True),
            bd=0,
            relief="flat",
            padx=px(10),
            pady=px(5),
            cursor="hand2",
            highlightthickness=0,
            takefocus=0,
        ).grid(row=0, column=0, sticky="ew", padx=(0, px(4)))
        tk.Button(
            row,
            text="Закрыть",
            command=self.close,
            bg=CARD2,
            fg=TEXT,
            activebackground="#26303d",
            activeforeground=TEXT,
            font=font(9, True),
            bd=0,
            relief="flat",
            padx=px(10),
            pady=px(5),
            cursor="hand2",
            highlightthickness=0,
            takefocus=0,
        ).grid(row=0, column=1, sticky="ew", padx=(px(4), 0))

    def _on_auto(self) -> None:
        self.app.night_auto_var.set(bool(self.auto_var.get()))
        self.app._on_night_auto()

    def update_status(self, state: Snapshot) -> None:
        settings = self.app.settings
        if state.scene_ok:
            threshold = settings.night_threshold
            self.scene.config(
                text=(
                    f"Сцена: яркость {state.scene_lum:.0f} · сила ночи "
                    f"{state.night_blend * 100:.0f} %\n"
                    f"Вход {threshold} · полная сила {settings.night_ramp_full} · "
                    f"срабатывание {settings.nvg_rate_hz} Гц"
                ),
                fg=ACCENT if state.scene_lum <= threshold else MUTED,
            )
        else:
            self.scene.config(text="Сцена: нет данных", fg=DIM)

        if not settings.night_auto:
            text, color = "Авто-ночь выключена", DIM
        elif state.night:
            text, color = "Сейчас: ночной режим включён", ACCENT
        else:
            text, color = "Сейчас: сцена достаточно светлая", MUTED
        self.status.config(text=text, fg=color)

    def sync(self) -> None:
        settings = self.app.settings
        self.brightness.set_value(settings.night_brightness)
        self.contrast.set_value(settings.night_contrast)
        self.auto_var.set(bool(settings.night_auto))

    def _place(self) -> None:
        self.update_idletasks()
        # Ширина по содержимому: длинные подписи и ряд кнопок не обрезаются.
        width = max(px(430), self.winfo_reqwidth())
        height = self.winfo_reqheight()
        self.minsize(width, height)
        root = self.app.root
        x = root.winfo_rootx() + root.winfo_width() + px(10)
        y = root.winfo_rooty()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        if x + width > screen_w:
            x = max(px(8), root.winfo_rootx() - width - px(10))
        if y + height > screen_h:
            y = max(px(8), screen_h - height - px(48))
        self.geometry(f"{width}x{height}+{x}+{y}")

    def close(self) -> None:
        self.app._night_closed()
        try:
            self.destroy()
        except tk.TclError:
            pass


class EasterEggWindow(tk.Toplevel):
    """Пасхалка: открывается кликом по надписи ScreenTune в заголовке.

    Это отдельная картинка от той, что ждёт ниже карточек при прокрутке
    (assets/easter_egg.png) — они не связаны.
    """

    LINK = "https://forum.exbo.net/u/OBOSSISH"
    IMAGE = "assets/easter_egg_click.png"

    def __init__(self, app: "App"):
        super().__init__(app.root)
        self.app = app
        self.title("ScreenTune — пасхалка")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.transient(app.root)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._photo = None
        self._build()
        self._place()

    def _build(self) -> None:
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=px(14), pady=px(12))
        photo = self._load_photo(self.IMAGE)
        if photo is not None:
            self._photo = photo
            tk.Label(body, image=photo, bg=BG, bd=0).pack()
        else:
            tk.Label(
                body, text="(картинка пасхалки не найдена)", bg=BG, fg=DIM, font=font(9)
            ).pack(pady=px(40))

        tk.Label(
            body,
            text="Ник в игре: GruvstNyashka",
            bg=BG,
            fg=TEXT,
            font=font(20, True),
        ).pack(pady=(px(12), px(4)))
        link = tk.Label(
            body,
            text=self.LINK,
            bg=BG,
            fg=ACCENT,
            font=font(15, True),
            cursor="hand2",
        )
        link.pack()
        link.bind("<Button-1>", lambda _e: webbrowser.open(self.LINK))

        tk.Button(
            body,
            text="Закрыть",
            command=self.close,
            bg=CARD2,
            fg=TEXT,
            activebackground="#26303d",
            activeforeground=TEXT,
            font=font(9, True),
            bd=0,
            relief="flat",
            padx=px(16),
            pady=px(5),
            cursor="hand2",
            highlightthickness=0,
            takefocus=0,
        ).pack(pady=(px(10), 0))

    @staticmethod
    def _load_photo(relative: str):
        path = resource_path(relative)
        try:
            from PIL import Image, ImageTk

            image = Image.open(path).convert("RGB")
            width = px(620)
            height = max(1, round(image.height * width / image.width))
            image = image.resize((width, height), Image.LANCZOS)
            return ImageTk.PhotoImage(image)
        except Exception:  # noqa: BLE001
            try:
                return tk.PhotoImage(file=path)
            except tk.TclError:
                return None

    def _place(self) -> None:
        self.update_idletasks()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        left, top, right, bottom = _pointer_screen_rect(
            self.app.root.winfo_rootx(), self.app.root.winfo_rooty()
        )
        x = max(left + px(8), left + ((right - left) - width) // 2)
        y = max(top + px(8), top + ((bottom - top) - height) // 2 - px(20))
        self.geometry(f"{width}x{height}+{x}+{y}")

    def close(self) -> None:
        self.app._easter_egg_closed()
        try:
            self.destroy()
        except tk.TclError:
            pass


def resource_path(relative: str) -> str:
    import os
    import sys

    base = getattr(sys, "_MEIPASS", None)
    if base is None:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative)
