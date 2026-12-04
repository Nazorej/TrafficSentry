# -*- coding: utf-8 -*-
"""Оформление: тёмная палитра, таблица стилей и значки.

Цвета — те же, что у WiFi-сторожа и Сетевого сторожа: фон #1a1a1a, синий
акцент #3399ff, светло-синий #66ccff, мятный #00ffcc, шапки таблиц с
цианом #00ffff.

Значки не хранятся в файлах: они рисуются кодом (QPainter), поэтому всегда
чёткие при любом масштабе экрана.
"""

from __future__ import annotations

import math
from typing import Dict, Optional

from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QIcon, QLinearGradient, QPainter,
                         QPainterPath, QPalette, QPen, QPixmap)

C_BG, C_TEXT = "#1a1a1a", "#f5f5f5"
C_ACCENT, C_ACCENT2 = "#3399ff", "#66ccff"
C_MINT, C_GRAY = "#00ffcc", "#999999"
C_WARN, C_ERR = "#ffb86c", "#ff6b6b"
C_OK, C_BAD, C_OFF = "#3fb950", "#e5484d", "#8a8a8a"

APP_QSS = """
QMainWindow, QDialog { background-color: #1a1a1a; }
QWidget { color: #f5f5f5; font-family: "Segoe UI"; font-size: 10pt; }
QLabel#hint { color: #999999; font-size: 9pt; }
QLabel#title { color: #66ccff; font-size: 12pt; font-weight: 600; }
QLabel#error { color: #ff6b6b; }

/* Таблицы */
QTableView {
    background-color: #202020;
    alternate-background-color: #262626;
    border: 1px solid #444;
    border-radius: 6px;
    gridline-color: #3a3a3a;
    selection-background-color: #2d5a8e;
    selection-color: #ffffff;
    outline: none;
}
QTableView::item { padding: 3px 8px; }
QTableView::item:hover { background-color: #24344a; }
QTableView::item:selected { background-color: #2d5a8e; }
QTableCornerButton::section { background-color: #333; border: none; }
QHeaderView::section {
    background-color: #333;
    color: #00ffff;
    border: none;
    border-right: 1px solid #444;
    border-bottom: 2px solid #3399ff;
    padding: 5px 8px;
    font-weight: 600;
}
QHeaderView::section:first { border-top-left-radius: 5px; }

/* Поля ввода */
QLineEdit, QSpinBox, QComboBox {
    background-color: #202020;
    border: 1px solid #444;
    border-radius: 4px;
    padding: 4px 6px;
    color: #f5f5f5;
    selection-background-color: #2d5a8e;
    selection-color: #ffffff;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border: 1px solid #3399ff; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background-color: #222222;
    border: 1px solid #444;
    selection-background-color: #3399ff;
    selection-color: #ffffff;
}
QSpinBox::up-button, QSpinBox::down-button {
    background-color: #2f2f2f;
    border: none;
    width: 18px;
}
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background-color: #3399ff; }
QLineEdit[readOnly="true"] { color: #bbbbbb; }

/* Кнопки */
QPushButton {
    background-color: #2f2f2f;
    border: 1px solid #444;
    border-radius: 4px;
    padding: 6px 14px;
}
QPushButton:hover { background-color: #3399ff; border-color: #66ccff; color: #ffffff; }
QPushButton:pressed { background-color: #2470c0; }
QPushButton:disabled { color: #7a7a7a; background-color: #262626; }
QPushButton:default { border-color: #3399ff; }

/* Панель инструментов */
QToolBar { background: transparent; border: none; padding: 6px 8px 2px 8px; spacing: 4px; }
QToolButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 5px 10px;
}
QToolButton:hover { background-color: #2f2f2f; border-color: #444; }
QToolButton:pressed, QToolButton:checked { background-color: #2d5a8e; border-color: #3399ff; }
QToolButton:disabled { color: #7a7a7a; }
QToolBar QToolButton { border: 1px solid #444; }
QToolBar QToolButton:hover { background-color: #2f2f2f; border-color: #66ccff; }
QToolBar QToolButton:checked { background-color: #2d5a8e; border-color: #3399ff; }

/* Группы настроек и списки */
QGroupBox {
    border: 1px solid #444;
    border-radius: 6px;
    margin-top: 12px;
    padding: 14px 8px 8px 8px;
    font-weight: 600;
}
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #66ccff; }
QListWidget {
    background-color: #202020;
    border: 1px solid #444;
    border-radius: 4px;
    padding: 4px;
}
QListWidget::item { padding: 4px 6px; border-radius: 3px; }
QListWidget::item:selected { background-color: #2d5a8e; color: #ffffff; }
QCheckBox { spacing: 8px; }
QCheckBox::disabled { color: #7a7a7a; }
QRadioButton { spacing: 6px; }

/* Статусная строка и вкладки */
QStatusBar { background-color: #202020; border-top: 1px solid #444; color: #999999; }
QStatusBar::item { border: none; }
QTabWidget::pane { border: none; }
QTabBar::tab {
    background-color: #242424;
    color: #999999;
    padding: 6px 16px;
    margin-right: 2px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
}
QTabBar::tab:selected { color: #3399ff; border-bottom: 2px solid #3399ff; }
QTabBar::tab:hover:!selected { color: #cccccc; }

/* Меню */
QMenu { background-color: #222222; border: 1px solid #444; padding: 4px; }
QMenu::item { padding: 6px 24px; border-radius: 4px; }
QMenu::item:selected { background-color: #3399ff; color: #ffffff; }
QMenu::item:disabled { color: #7a7a7a; }
QMenu::separator { height: 1px; background-color: #444; margin: 4px 8px; }

/* Подсказки и полосы прокрутки */
QToolTip { background-color: #333; color: #f5f5f5; border: 1px solid #555; padding: 4px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #3d3d3d; border-radius: 5px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #3399ff; }
QScrollBar::horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #3d3d3d; border-radius: 5px; min-width: 30px; }
QScrollBar::handle:horizontal:hover { background: #3399ff; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""


def make_palette() -> QPalette:
    """Тёмная палитра в стиле Fusion."""
    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor(C_BG))
    p.setColor(QPalette.ColorRole.WindowText, QColor(C_TEXT))
    p.setColor(QPalette.ColorRole.Base, QColor("#202020"))
    p.setColor(QPalette.ColorRole.AlternateBase, QColor("#262626"))
    p.setColor(QPalette.ColorRole.Text, QColor(C_TEXT))
    p.setColor(QPalette.ColorRole.Button, QColor("#2f2f2f"))
    p.setColor(QPalette.ColorRole.ButtonText, QColor(C_TEXT))
    p.setColor(QPalette.ColorRole.Highlight, QColor(C_ACCENT))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    p.setColor(QPalette.ColorRole.ToolTipBase, QColor("#333333"))
    p.setColor(QPalette.ColorRole.ToolTipText, QColor(C_TEXT))
    p.setColor(QPalette.ColorRole.Link, QColor(C_ACCENT2))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor(C_GRAY))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#7a7a7a"))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#7a7a7a"))
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Highlight, QColor("#3d3d3d"))
    return p


def request_dark_scheme(app) -> None:
    """Программа бывает только тёмной — говорим об этом Qt (нужен Qt 6.8 или новее).

    В Windows полосу заголовка рисует сама система. По этой просьбе Qt делает её
    тёмной у каждого окна, даже если в Windows выбрана светлая тема, — иначе над
    тёмным окном осталась бы белая полоса. Вызывать до установки палитры и
    стилей: просьба заново читает системную тему.
    """
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)


# === Значки ===================================================================

def _canvas(size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    return pm


def _shield(rect: QRectF) -> QPainterPath:
    """Классический щит: прямые плечи и скруглённое острие внизу."""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    path = QPainterPath()
    path.moveTo(x + w * 0.50, y + h * 0.03)
    path.lineTo(x + w * 0.90, y + h * 0.19)
    path.lineTo(x + w * 0.90, y + h * 0.50)
    path.cubicTo(x + w * 0.90, y + h * 0.77, x + w * 0.70, y + h * 0.92, x + w * 0.50, y + h * 0.98)
    path.cubicTo(x + w * 0.30, y + h * 0.92, x + w * 0.10, y + h * 0.77, x + w * 0.10, y + h * 0.50)
    path.lineTo(x + w * 0.10, y + h * 0.19)
    path.closeSubpath()
    return path


def app_pixmap(size: int, top: str = "#4da6ff", bottom: str = "#1d5fc0",
               wave: str = "#2266c4", badge: Optional[str] = None) -> QPixmap:
    """Значок программы: синий квадрат со скруглёнными углами, белый щит и глобус.

    Глобус — круг с меридианом и экватором, который переходит в стрелку: куда бы
    трафик ни шёл, сторож видит путь. badge — «!»: красный кружок в углу.
    """
    pm = _canvas(size)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    full = QRectF(0, 0, size, size)

    grad = QLinearGradient(0, 0, 0, size)
    grad.setColorAt(0.0, QColor(top))
    grad.setColorAt(1.0, QColor(bottom))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(grad))
    p.drawRoundedRect(full.adjusted(0.5, 0.5, -0.5, -0.5), size * 0.22, size * 0.22)

    p.setBrush(QColor("#ffffff"))
    p.drawPath(_shield(QRectF(size * 0.16, size * 0.14, size * 0.68, size * 0.72)))

    # Глобус со стрелкой по экватору: трафик уходит в интернет.
    cx, cy, r = size * 0.50, size * 0.50, size * 0.155
    ink = QColor(wave)
    pen = QPen(ink, size * 0.058)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))              # сам шар
    p.drawEllipse(QRectF(cx - r * 0.45, cy - r, r * 0.90, 2 * r))    # меридиан
    p.drawLine(QLineF(cx - r * 1.22, cy, cx + r * 0.55, cy))         # экватор
    head = QPainterPath()                                             # наконечник
    head.moveTo(cx + r * 1.30, cy)
    head.lineTo(cx + r * 0.72, cy - r * 0.34)
    head.lineTo(cx + r * 0.72, cy + r * 0.34)
    head.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(ink)
    p.drawPath(head)

    if badge == "!":
        r = size * 0.19
        cx, cy = size - r - size * 0.02, size - r - size * 0.02
        p.setPen(QPen(QColor("#ffffff"), size * 0.035))
        p.setBrush(QColor(C_BAD))
        p.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
        pen = QPen(QColor("#ffffff"), size * 0.06)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QLineF(cx, cy - r * 0.52, cx, cy + r * 0.12))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(cx - size * 0.032, cy + r * 0.36 - size * 0.032,
                             size * 0.064, size * 0.064))
    p.end()
    return pm


def _icon(sizes, draw) -> QIcon:
    icon = QIcon()
    for size in sizes:
        icon.addPixmap(draw(size))
    return icon


_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def app_icon() -> QIcon:
    return _icon(_SIZES, app_pixmap)


def tray_icon(state: str = "normal") -> QIcon:
    """Значок в области уведомлений: normal — обычный, paused — серый."""
    if state == "paused":
        return _icon(_SIZES, lambda s: app_pixmap(s, top="#6a6a6a", bottom="#3d3d3d",
                                                  wave="#4a4a4a"))
    return app_icon()


def action_pixmap(name: str, size: int) -> QPixmap:
    """Контурные значки для панели инструментов (сетка 24×24)."""
    pm = _canvas(size)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    k = size / 24.0
    ink = QColor(C_TEXT)
    pen = QPen(ink, max(1.4, 1.9 * k))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if name == "refresh":                      # круговая стрелка
        rect = QRectF(4.4 * k, 4.4 * k, 15.2 * k, 15.2 * k)
        p.drawArc(rect, 40 * 16, 275 * 16)
        cx, cy, rr = 12 * k, 12 * k, 7.6 * k
        angle = math.radians(40)
        px, py = cx + rr * math.cos(angle), cy - rr * math.sin(angle)
        dx, dy = -math.sin(angle), -math.cos(angle)          # куда движется стрелка
        nx, ny = math.cos(angle), -math.sin(angle)           # перпендикуляр к хорде
        head = QPainterPath()
        head.moveTo(px + dx * 3.4 * k, py + dy * 3.4 * k)
        head.lineTo(px + nx * 2.4 * k, py + ny * 2.4 * k)
        head.lineTo(px - nx * 2.4 * k, py - ny * 2.4 * k)
        head.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(ink))
        p.drawPath(head)
    elif name == "pause":
        p.drawLine(QLineF(9 * k, 5.5 * k, 9 * k, 18.5 * k))
        p.drawLine(QLineF(15 * k, 5.5 * k, 15 * k, 18.5 * k))
    elif name == "play":
        path = QPainterPath()
        path.moveTo(8.5 * k, 5 * k)
        path.lineTo(18.5 * k, 12 * k)
        path.lineTo(8.5 * k, 19 * k)
        path.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(ink))
        p.drawPath(path)
    elif name == "settings":                  # три ползунка
        bg = QBrush(QColor(C_BG))
        for y, knob in ((6.5, 15.5), (12.0, 8.5), (17.5, 16.5)):
            p.setPen(pen)
            p.drawLine(QLineF(4 * k, y * k, 20 * k, y * k))
            p.setPen(pen)
            p.setBrush(bg)
            p.drawEllipse(QPointF(knob * k, y * k), 2.3 * k, 2.3 * k)
    elif name == "info":
        p.drawArc(QRectF(3.6 * k, 3.6 * k, 16.8 * k, 16.8 * k), 0, 360 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(ink))
        p.drawEllipse(QPointF(12 * k, 7.6 * k), 1.25 * k, 1.25 * k)
        pen2 = QPen(ink, max(1.4, 2.0 * k), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen2)
        p.drawLine(QLineF(12 * k, 11.2 * k, 12 * k, 17.0 * k))
    elif name == "search":                    # лупа
        p.drawEllipse(QRectF(4.6 * k, 4.6 * k, 10.8 * k, 10.8 * k))
        p.drawLine(QLineF(13.2 * k, 13.2 * k, 19.0 * k, 19.0 * k))
    elif name == "journal":                   # часы со стрелкой истории
        p.drawArc(QRectF(4 * k, 4 * k, 16 * k, 16 * k), 30 * 16, 300 * 16)
        p.drawLine(QLineF(12 * k, 7.5 * k, 12 * k, 12 * k))
        p.drawLine(QLineF(12 * k, 12 * k, 15.6 * k, 13.8 * k))
    p.end()
    return pm


_ACTION_ICONS: Dict[str, QIcon] = {}


def action_icon(name: str) -> QIcon:
    if name not in _ACTION_ICONS:
        _ACTION_ICONS[name] = _icon((16, 20, 24, 32), lambda s: action_pixmap(name, s))
    return _ACTION_ICONS[name]
