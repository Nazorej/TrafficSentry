# -*- coding: utf-8 -*-
"""Трафик-сторож (TrafficSentry) — запуск из исходников: двойной щелчок по файлу или
«python TrafficSentry.pyw». Аргументы командной строки — в trafficsentry/app.py."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def report_import_error(exc: ImportError) -> None:
    """Библиотека не установлена — показываем окно: у .pyw нет консоли, и без
    окна получалось бы «щелкаю — и ничего не происходит»."""
    if sys.platform != "win32":
        raise exc                         # в терминале трассировка понятнее
    import ctypes

    text = (f"Не хватает библиотеки {exc.name or exc}.\n\n"
            "Запустите install.bat в папке программы — он установит нужное "
            "(потребуется интернет), затем запустите программу ещё раз.\n\n"
            f"Подробности: {exc}")
    ctypes.windll.user32.MessageBoxW(0, text, "Трафик-сторож — не запускается", 0x10)   # MB_ICONERROR


if __name__ == "__main__":
    try:
        from trafficsentry.app import run
    except ImportError as exc:
        report_import_error(exc)
        sys.exit(1)
    sys.exit(run())
