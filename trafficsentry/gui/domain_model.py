# -*- coding: utf-8 -*-
"""Сводка «По доменам»: куда программы ходили за всё время наблюдения."""

from __future__ import annotations

from typing import List, Optional

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush, QColor

from ..core.models import DomainSummary, format_ts, plural
from .theme import C_ACCENT2, C_GRAY

LISTED = 3          # сколько программ показывать в колонке, остальных — «и ещё N»


def _is_ip(text: str) -> bool:
    import ipaddress

    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


class DomainTableModel(QAbstractTableModel):
    """Адрес за адресом: какие программы, сколько обращений, когда в первый и последний раз."""

    COL_DOMAIN, COL_PROCESS, COL_HITS, COL_FIRST, COL_LAST = range(5)
    HEADERS = ["Куда", "Программы", "Обращений", "Первый раз", "Последний раз"]
    WIDTHS = {COL_DOMAIN: 250, COL_PROCESS: 330, COL_HITS: 120,
              COL_FIRST: 132, COL_LAST: 132}
    SAMPLES = {COL_DOMAIN: ["cdn.akamai.steamstatic.com"],
               COL_PROCESS: ["chrome.exe, steam.exe и ещё 2"],
               COL_HITS: ["1 234"], COL_FIRST: ["31.12.2026 23:59"],
               COL_LAST: ["31.12.2026 23:59"]}

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: List[DomainSummary] = []

    def set_rows(self, rows: List[DomainSummary]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def __len__(self) -> int:
        return len(self._rows)

    def domain_at(self, row: int) -> Optional[DomainSummary]:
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
            if col == self.COL_DOMAIN:
                return row.domain
            if col == self.COL_PROCESS:
                names = row.processes[:LISTED]
                extra = len(row.processes) - LISTED
                text = ", ".join(names)
                if extra > 0:
                    text += f" и ещё {extra} {plural(extra, ('программа', 'программы', 'программ'))}"
                return text
            if col == self.COL_HITS:
                return f"{row.hits:,}".replace(",", "\u00a0")
            if col == self.COL_FIRST:
                return format_ts(row.first_seen)
            if col == self.COL_LAST:
                return format_ts(row.last_seen)
        elif role == Qt.ItemDataRole.UserRole:
            if col == self.COL_FIRST:
                return row.first_seen
            if col == self.COL_LAST:
                return row.last_seen
            return row.hits
        elif role == Qt.ItemDataRole.ForegroundRole and col == self.COL_DOMAIN:
            return QBrush(QColor(C_GRAY if _is_ip(row.domain) else C_ACCENT2))
        elif role == Qt.ItemDataRole.ToolTipRole:
            lines = [row.domain,
                     "Программы: " + (", ".join(row.processes) if row.processes else "—")]
            lines.append(f"Обращений (замечено): {row.hits:,}".replace(",", "\u00a0"))
            return "\n".join(lines)
        return None
