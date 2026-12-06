"""Точка входа приложения ScreenTune."""

from __future__ import annotations

import logging
import os
import sys
import tkinter as tk
from logging.handlers import RotatingFileHandler

from .settings import config_dir
from .ui import App
from .win32 import acquire_single_instance, enable_dpi_awareness

log = logging.getLogger("screentune")


def setup_logging() -> None:
    path = os.path.join(config_dir(), "screentune.log")
    handler = RotatingFileHandler(path, maxBytes=256 * 1024, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def main() -> None:
    enable_dpi_awareness()
    setup_logging()

    def excepthook(exc_type, exc_value, exc_tb):
        log.error("необработанная ошибка", exc_info=(exc_type, exc_value, exc_tb))

    sys.excepthook = excepthook

    instance_ok, mutex = acquire_single_instance()

    root = tk.Tk()
    root.withdraw()
    if not instance_ok:
        from tkinter import messagebox

        messagebox.showinfo("ScreenTune", "ScreenTune уже запущен.\nНайдите его окно на панели задач.")
        root.destroy()
        return

    root.deiconify()
    try:
        app = App(root)
    except Exception:  # noqa: BLE001
        log.exception("не удалось создать интерфейс")
        from tkinter import messagebox

        messagebox.showerror(
            "ScreenTune",
            "Не удалось запустить программу.\n"
            f"Подробности в файле:\n{os.path.join(config_dir(), 'screentune.log')}",
        )
        root.destroy()
        return

    def report_callback_exception(exc_type, exc_value, exc_tb):
        log.error("ошибка интерфейса", exc_info=(exc_type, exc_value, exc_tb))

    root.report_callback_exception = report_callback_exception
    try:
        root.mainloop()
    finally:
        app.shutdown()
        del mutex
