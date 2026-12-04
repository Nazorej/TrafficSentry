# -*- coding: utf-8 -*-
"""Таблица «Куда идёт»: программы и адреса, самые свежие обращения — наверху."""

from __future__ import annotations

from typing import List, Optional

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush, QColor, QFont

from ..core.models import Target, format_short_ts
from .theme import C_ACCENT2, C_GRAY, C_MINT


class TargetTableModel(QAbstractTableModel):
    """Строки «Куда идёт»: по строке на программу и адрес.

    Самые свежие — наверху; у имени адреса цвет мягче, чем у голого IP,
    а полный перехваченный адрес виден в подсказке строки.
    """

    COL_PROCESS, COL_HOST, COL_KIND, COL_IP, COL_ACTIVE, COL_LAST, COL_FIRST = range(7)
    HEADERS = ["Программа", "Куда", "Вид", "IP-адрес", "Соединений",
               "Последний раз", "Первый раз"]
    WIDTHS = {COL_PROCESS: 130, COL_HOST: 250, COL_KIND: 100, COL_IP: 150,
              COL_ACTIVE: 110, COL_LAST: 105, COL_FIRST: 105}
    SAMPLES = {COL_PROCESS: ["Notepad++.exe"],
               COL_HOST: ["files.pythonhosted.org", "cdn.akamai.steamstatic.com"],
               COL_KIND: ["HTTPS", "TCP 5228", "QUIC"],
               COL_IP: ["142.250.185.78", "2606:4700::6810:85e5"],
               COL_ACTIVE: ["12"], COL_LAST: ["23:59:59"], COL_FIRST: ["31.12 23:59"]}

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: List[Target] = []

    def set_rows(self, rows: List[Target]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def __len__(self) -> int:
        return len(self._rows)

    def target_at(self, row: int) -> Optional[Target]:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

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
        row = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == self.COL_PROCESS:
                return row.process
            if col == self.COL_HOST:
                return row.host
            if col == self.COL_KIND:
                return row.kind
            if col == self.COL_IP:
                return row.ips[0] if row.ips else ""
            if col == self.COL_ACTIVE:
                return str(row.active)
            if col == self.COL_LAST:
                return format_short_ts(row.last)
            if col == self.COL_FIRST:
                return format_short_ts(row.first)
        elif role == Qt.ItemDataRole.UserRole:      # время — для сортировки по дате
            if col == self.COL_LAST:
                return row.last
            if col == self.COL_FIRST:
                return row.first
        elif role == Qt.ItemDataRole.ForegroundRole:
            if col == self.COL_HOST:
                return QBrush(QColor(C_ACCENT2 if row.is_named else C_GRAY))
            if col == self.COL_KIND:
                return QBrush(QColor(C_MINT))
        elif role == Qt.ItemDataRole.FontRole and col == self.COL_HOST and row.url:
            font = QFont()
            font.setBold(True)
            return font
        elif role == Qt.ItemDataRole.ToolTipRole:
            lines = [f"Куда: {row.host}",
                     f"Вид: {row.kind}",
                     f"Программа: {row.process}",
                     "Адреса: " + (", ".join(row.ips) if row.ips else "неизвестны")]
            if row.ports:
                lines.append("Порты: " + ", ".join(str(p) for p in sorted(row.ports)))
            if row.url:
                lines.append(f"Полный адрес: {row.url}")
            return "\n".join(lines)
        return None
