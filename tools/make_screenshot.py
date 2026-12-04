#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Делает снимок главного окна для README — screenshot.png в корне проекта.

Запускает демонстрационный режим, прокручивает три опроса (постепенно в
сети появляются новые адреса) и сохраняет окно целиком, 1200×720, без
всплывающих сообщений. Настоящие база и настройки не задеваются.

Запуск (окно на экране не появляется — снимок делается без экрана):
    python tools/make_screenshot.py [куда сохранить]
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QEvent, QSettings           # noqa: E402
from PyQt6.QtWidgets import QApplication, QToolButton   # noqa: E402

import trafficsentry                                # noqa: E402
from trafficsentry.app import install_translator     # noqa: E402
from trafficsentry.controller import Config, Controller   # noqa: E402
from trafficsentry.core.store import Store           # noqa: E402
from trafficsentry.gui.main_window import MainWindow   # noqa: E402
from trafficsentry.gui.theme import APP_QSS, make_palette, request_dark_scheme  # noqa: E402


def unhover(app, widget) -> None:
    """Без экрана «курсор» стоит в левом верхнем углу и первая кнопка выходит подсвеченной."""
    for kind in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
        app.sendEvent(widget, QEvent(kind))


def main(target: Path) -> None:
    tmp = tempfile.mkdtemp(prefix="trafficsentry-shot-")
    settings = QSettings(str(Path(tmp) / "settings.ini"), QSettings.Format.IniFormat)

    app = QApplication(sys.argv[:1])
    app.setApplicationName(trafficsentry.APP_NAME)
    app.setOrganizationName(trafficsentry.ORG_NAME)
    request_dark_scheme(app)               # тот же порядок, что в trafficsentry/app.py
    app.setStyle("Fusion")
    app.setPalette(make_palette())
    app.setStyleSheet(APP_QSS)
    install_translator(app)

    store = Store(str(Path(tmp) / "demo.db"))
    config = Config(settings)
    controller = Controller(config, store, demo_mode=True)
    window = MainWindow(controller, config, demo=True, force_tray=False)
    window.show()
    app.processEvents()
    for button in window.findChildren(QToolButton):
        unhover(app, button)

    for _step in range(3):                 # три опроса: адреса появляются постепенно
        controller._engine._tick()
        app.processEvents()
    window.table.scrollToTop()
    app.processEvents()

    rows = window.proxy.rowCount()
    rows_px = sum(window.table.rowHeight(row) for row in range(rows))
    view_px = window.table.viewport().height()
    print(f"таблица: строки занимают {rows_px} px, место для строк {view_px} px — "
          + ("все видны целиком" if rows_px <= view_px else "ПОСЛЕДНИЕ СТРОКИ СКРЫТЫ"))
    if rows_px > view_px:
        sys.exit("окно ниже, чем таблица: на снимке не будет последних строк")

    shot = window.grab()
    if shot.isNull() or not shot.save(str(target), "PNG"):
        sys.exit("снимок не получился: " + str(target))

    image = shot.toImage()
    background = image.pixelColor(0, 0).rgb()
    samples = [image.pixelColor(x, y).rgb() for y in range(0, image.height(), 4)
               for x in range(0, image.width(), 4)]
    share = samples.count(background) / len(samples)
    print(f"{target}: {image.width()}x{image.height()}, {target.stat().st_size} байт; цвет фона "
          f"#{background:06x} занимает {share:.0%} снимка, разных цветов {len(set(samples))}")
    print("строки таблицы:")
    for row in range(rows):
        source = window.proxy.mapToSource(window.proxy.index(row, 0)).row()
        item = window.model.target_at(source)
        print(f"  {item.process:<14} {item.host:<32} {item.kind:<10} "
              f"active={item.active}")
    print("источники:", window.sources_label.text())
    print("строка состояния:", window.counts_label.text())
    print("журнал:", len(controller.events()), "записей; домены:", len(controller.domains()))
    print("заголовок:", window.windowTitle())

    window.quit()
    controller.shutdown()
    app.processEvents()
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "screenshot.png")
