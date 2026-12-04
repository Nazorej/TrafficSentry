# -*- coding: utf-8 -*-
"""Где что лежит: папка программы, база данных, журнал."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

DB_FILE_NAME = "TrafficSentry.db"
DB_ENV = "TRAFFICSENTRY_DB"       # переменной окружения можно указать другой файл базы
APP_DIR_NAME = "TrafficSentry"
LAUNCHER_NAME = "TrafficSentry.pyw"


def program_dir() -> Path:
    """Папка, где лежит программа (рядом с TrafficSentry.pyw)."""
    return Path(__file__).resolve().parent.parent


def launcher_path() -> Path:
    """TrafficSentry.pyw — точка входа при запуске из исходников."""
    return program_dir() / LAUNCHER_NAME


def user_data_dir() -> Path:
    """Папка данных пользователя — сюда база попадает, если рядом с программой писать нельзя."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"),
                                                              "AppData", "Local")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / APP_DIR_NAME


def _writable(folder: Path) -> bool:
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def db_path() -> Path:
    """Файл базы: рядом с программой, если туда можно писать, иначе в папке данных.

    В своей папке программа держит базу и журнал рядом с собой. Из папки, куда
    без прав администратора писать нельзя, база уходит в %LOCALAPPDATA%.
    """
    override = os.environ.get(DB_ENV)
    if override:
        return Path(override).expanduser()
    candidate = program_dir() / DB_FILE_NAME
    if (candidate.exists() and os.access(candidate, os.W_OK)) or _writable(candidate.parent):
        return candidate
    return user_data_dir() / DB_FILE_NAME
