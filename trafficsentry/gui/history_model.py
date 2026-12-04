# -*- coding: utf-8 -*-
"""Журнал: что и когда ходило по сети, самое свежее — наверху."""

from __future__ import annotations

from typing import List, Optional

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush, QColor, QFont

from ..core.models import Event, format_ts
from .theme import C_ACCENT2, C_GRAY, C_MINT, C_WARN

# вид события -> (текст в таблице, цвет)
KINDS = {
    "first": ("Впервые за всё время", C_MINT),
    "seen": ("Новое обращение", C_ACCENT2),
    "url": ("Перехвачен адрес", C_WARN),
}


def event_title(kind: str) -> str:
    return KINDS.get(kind, (kind, C_GRAY))[0]


class HistoryTableModel(QAbstractTableModel):
    """Записи журнала, самые свежие наверху."""

    COL_TIME, COL_KIND, COL_PROCESS, COL_DOMAIN, COL_IP, COL_PORT, COL_DETAIL = range(7)
    HEADERS = ["Время", "Событие", "Программа", "Куда", "IP-адрес", "Порт", "Подробности"]
    WIDTHS = {COL_TIME: 132, COL_KIND: 200, COL_PROCESS: 130, COL_DOMAIN: 240,
              COL_IP: 150, COL_PORT: 70, COL_DETAIL: 420}
    SAMPLES = {COL_TIME: ["31.12.2026 23:59"], COL_KIND: ["Впервые за всё время"],
               COL_PROCESS: ["Notepad++.exe"], COL_DOMAIN: ["files.pythonhosted.org"],
               COL_IP: ["142.250.185.78"], COL_DETAIL: ["http://get.videolan.org/vlc/…"]}

    def __init__(self, parent=None):
        super().__init__(parent)
        self._events: List[Event] = []

    def set_events(self, events: List[Event]) -> None:
        self.beginResetModel()
        self._events = list(events)
        self.endResetModel()

    def __len__(self) -> int:
        return len(self._events)

    def event_at(self, row: int) -> Optional[Event]:
        if 0 <= row < len(self._events):
            return self._events[row]
        return None

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._events)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        event = self._events[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == self.COL_TIME:
                return format_ts(event.ts)
            if col == self.COL_KIND:
                return event_title(event.kind)
            if col == self.COL_PROCESS:
                return event.process
            if col == self.COL_DOMAIN:
                return event.domain
            if col == self.COL_IP:
                return event.ip
            if col == self.COL_PORT:
                return str(event.port) if event.port else ""
            if col == self.COL_DETAIL:
                return event.detail
        elif role == Qt.ItemDataRole.UserRole:
            return event.ts
        elif role == Qt.ItemDataRole.ForegroundRole and col == self.COL_KIND:
            return QBrush(QColor(KINDS.get(event.kind, (event.kind, C_GRAY))[1]))
        elif role == Qt.ItemDataRole.FontRole and col == self.COL_KIND:
            font = QFont()
            font.setBold(event.kind in ("first", "url"))
            return font
        elif role == Qt.ItemDataRole.ToolTipRole and col == self.COL_DETAIL and event.detail:
            return event.detail
        return None
