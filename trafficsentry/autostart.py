# -*- coding: utf-8 -*-
"""Запуск вместе с системой: запись в реестре в Windows, файл .desktop в Linux.

В macOS программа не может добавить себя в «Объекты входа» без лишних вопросов
системы — там это делается руками, о чём настройки и говорят.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional, Tuple

from . import paths

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "TrafficSentry"        # ASCII-имя для реестра и имени файла
TRAY_FLAG = "--tray"                # так запускаемся без окна, сразу в область уведомлений

IS_WINDOWS = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")
_DESKTOP_FILE = "trafficsentry.desktop"

MACOS_HINT = ("В macOS добавьте программу вручную: «Системные настройки» → «Основные» → "
              "«Объекты входа».")


def supported() -> bool:
    """Умеет ли программа сама включать и выключать автозапуск в этой системе."""
    return IS_WINDOWS or IS_LINUX


def _pythonw() -> str:
    """pythonw.exe не открывает окно консоли; python3 в Linux и так его не требует."""
    exe = sys.executable
    if os.path.basename(exe).lower() == "python.exe":
        candidate = str(Path(exe).with_name("pythonw.exe"))
        if os.path.exists(candidate):
            return candidate
    return exe


def command() -> str:
    """Команда автозапуска: pythonw + TrafficSentry.pyw — без окна консоли."""
    return f'"{_pythonw()}" "{paths.launcher_path()}" {TRAY_FLAG}'


def _desktop_file() -> Path:
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(config) / "autostart" / _DESKTOP_FILE


def stored_command() -> str:
    """Команда, записанная в автозапуск; «» — если автозапуска нет."""
    try:
        if IS_WINDOWS:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                return str(winreg.QueryValueEx(key, VALUE_NAME)[0])
        if IS_LINUX:
            path = _desktop_file()
            if path.is_file():
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line.startswith("Exec="):
                        return line[5:].strip()
    except OSError:
        pass
    return ""


def enabled() -> bool:
    return bool(stored_command())


def needs_update() -> bool:
    """Автозапуск включён, но указывает на старое место программы (файл перенесли)."""
    stored = stored_command()
    if not stored:
        return False
    wanted = command()
    if IS_WINDOWS:
        return os.path.normcase(stored) != os.path.normcase(wanted)
    return stored != wanted


def set_enabled(on: bool) -> Tuple[bool, str]:
    """Включает или выключает автозапуск; возвращает (получилось ли, пояснение)."""
    if not supported():
        return False, MACOS_HINT
    try:
        if IS_WINDOWS:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as key:
                if on:
                    winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command())
                else:
                    try:
                        winreg.DeleteValue(key, VALUE_NAME)
                    except FileNotFoundError:
                        pass
            return True, "запись в реестре (только для текущего пользователя)"
        path = _desktop_file()
        if on:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Трафик-сторож\n"
                "Comment=Показывает, куда уходит интернет-трафик\n"
                f"Exec={command()}\n"
                "Terminal=false\n"
                "StartupNotify=false\n"
                "X-GNOME-Autostart-enabled=true\n",
                encoding="utf-8")
        else:
            path.unlink(missing_ok=True)
        return True, str(path)
    except OSError as exc:
        return False, f"Не получилось: {exc}"


def refresh() -> Optional[Tuple[bool, str]]:
    """Если автозапуск указывает на старый файл — перезаписать под текущий.

    Возвращает результат set_enabled(), если пришлось обновлять, иначе None.
    """
    if not needs_update():
        return None
    return set_enabled(True)
