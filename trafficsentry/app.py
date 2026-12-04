# -*- coding: utf-8 -*-
"""Точка входа: аргументы командной строки, единственная копия программы, окно.

Обычный запуск показывает окно (или сразу прячет в область уведомлений, если
программа запущена с --tray — так её запускает автозапуск).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import tempfile
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import List, Optional

from PyQt6.QtCore import QLibraryInfo, QObject, QSettings, QTranslator, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QMessageBox

from . import APP_NAME, APP_TITLE, GITHUB_URL, ORG_NAME, __version__, autostart, paths
from .controller import Config, Controller
from .core.store import Store
from .gui.main_window import MainWindow
from .gui.theme import APP_QSS, app_icon, make_palette, request_dark_scheme


# === Настройки и журнал =======================================================

def open_settings(demo: bool) -> QSettings:
    """Настройки: реестр в Windows, ini-файл в Linux и macOS (демо — во временной папке).

    Если системное хранилище недоступно (запуск с защищённого носителя, испорченный
    профиль), настройки лежат файлом settings.ini в папке данных.
    """
    if demo:
        folder = tempfile.mkdtemp(prefix="trafficsentry-demo-")
        return QSettings(str(Path(folder) / "settings.ini"), QSettings.Format.IniFormat)
    settings = QSettings(ORG_NAME, APP_NAME)
    settings.setValue("general/app", APP_NAME)
    settings.sync()
    if settings.status() == QSettings.Status.NoError:
        return settings
    folder = paths.user_data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    return QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)


def setup_logging(demo: bool) -> Optional[Path]:
    """Журнал работы (256 КБ, три файла) там же, где база — пригодится для отчёта об ошибке."""
    if demo:
        return None
    try:
        log = paths.db_path().parent / "trafficsentry.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(log, maxBytes=256 * 1024, backupCount=2,
                                      encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logging.getLogger().addHandler(handler)
        logging.getLogger().setLevel(logging.INFO)
        return log
    except OSError:
        return None


def install_translator(app: QApplication) -> None:
    """Кнопки «Отменить», «Закрыть» и подсказки Qt — по-русски, как и вся программа."""
    translator = QTranslator(app)
    folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load("qtbase_ru", folder):
        app.installTranslator(translator)


# === Единственная копия =======================================================

class SingleInstance(QObject):
    """Вторая копия не запускается: она просит первую показать окно и выходит."""

    show_requested = pyqtSignal()

    def __init__(self, name: str):
        super().__init__()
        self.name = name
        self.server = QLocalServer()
        self.server.newConnection.connect(self._accept)

    def start(self) -> bool:
        """True — мы первая копия; False — программа уже работает."""
        probe = QLocalSocket()
        probe.connectToServer(self.name)
        if probe.waitForConnected(400):
            probe.write(b"show\n")
            probe.waitForBytesWritten(800)
            probe.disconnectFromServer()
            return False
        QLocalServer.removeServer(self.name)      # остаток от копии, которая упала
        return self.server.listen(self.name)

    def _accept(self) -> None:
        connection = self.server.nextPendingConnection()
        if connection is not None:
            connection.waitForReadyRead(300)
            connection.readAll()
            connection.disconnectFromServer()
            self.show_requested.emit()

    def close(self) -> None:
        self.server.close()


def instance_name(demo: bool) -> str:
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    suffix = "-demo" if demo else ""
    return f"{APP_NAME}-{user}{suffix}"


# === Запуск ===================================================================

USAGE = f"""{APP_TITLE} {__version__} — показывает, куда уходит интернет-трафик.

Запуск:  TrafficSentry.pyw [--tray] [--demo]

  --tray       не показывать окно, начать свернутым в область уведомлений
  --demo       демонстрация на выдуманном трафике: не трогает настоящие базу и настройки
  --version    показать версию и выйти
  -h, --help   показать эту справку и выйти"""


def parse_args(argv: List[str]) -> argparse.Namespace:
    for stream in (sys.stdout, sys.stderr):
        # У pythonw потоков вывода нет, а в консоли с чужой кодировкой русский
        # текст не должен обрывать программу ошибкой.
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    if "-h" in argv or "--help" in argv:      # своя справка: у argparse она только по-английски
        print(USAGE)
        sys.exit(0)
    parser = argparse.ArgumentParser(
        prog=APP_NAME, add_help=False,
        description=f"{APP_TITLE} — показывает, куда уходит интернет-трафик.")
    parser.add_argument("--tray", action="store_true",
                        help="не показывать окно, начать свернутым в область уведомлений")
    parser.add_argument("--demo", action="store_true",
                        help="демонстрация на выдуманном трафике: не трогает настоящие "
                             "базу и настройки")
    parser.add_argument("--version", action="version",
                        version=f"{APP_TITLE} {__version__}")
    return parser.parse_args(argv)


def run(argv: Optional[List[str]] = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_TITLE)
    app.setOrganizationName(ORG_NAME)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)      # окно закрывается в область уведомлений
    request_dark_scheme(app)                  # до палитры и стилей: просьба перечитывает тему
    app.setStyle("Fusion")
    app.setPalette(make_palette())
    app.setStyleSheet(APP_QSS)
    app.setWindowIcon(app_icon())
    install_translator(app)

    log_path = setup_logging(args.demo)
    sys.excepthook = _make_excepthook(log_path)
    logging.info("запуск %s %s, %s", APP_NAME, __version__, sys.platform)

    single = SingleInstance(instance_name(args.demo))
    if not single.start():
        logging.info("программа уже работает — окно показано, эта копия завершается")
        return 0

    settings = open_settings(args.demo)
    db_file = (Path(tempfile.mkdtemp(prefix="trafficsentry-demo-")) / "demo.db"
               if args.demo else paths.db_path())
    store = Store(str(db_file))
    if not store.ok and not args.demo:
        QMessageBox.warning(None, APP_TITLE,
                            "Не удалось открыть базу данных:\n" + str(paths.db_path()) +
                            "\n\nЖурнал и сводка по доменам работать не будут.")
    config = Config(settings)
    controller = Controller(config, store, demo_mode=args.demo)
    window = MainWindow(controller, config, demo=args.demo)
    single.show_requested.connect(window.activate_window)

    def finish() -> None:
        controller.shutdown()
        single.close()
        settings.sync()
        app.quit()

    window.quit_requested.connect(finish)
    controller.start()
    autostart.refresh()

    if args.tray and window.tray is not None:
        window.start_in_tray()
    else:
        window.show()
    code = app.exec()
    controller.shutdown()                     # если цикл событий кончился без окна
    single.close()
    logging.info("выход, код %s", code)
    return code


def _make_excepthook(log_path: Optional[Path]):
    def hook(exc_type, exc_value, exc_tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logging.error("необработанная ошибка:\n%s", text)
        app = QApplication.instance()
        if app is not None:
            where = f"\n\nПодробности — в файле:\n{log_path}" if log_path else ""
            QMessageBox.critical(None, APP_TITLE,
                                 "Произошла ошибка. Если она повторяется, сообщите:\n" +
                                 GITHUB_URL + "\n\n" + f"{exc_type.__name__}: {exc_value}" + where)

    return hook


def main() -> int:
    return run()


if __name__ == "__main__":
    sys.exit(main())
