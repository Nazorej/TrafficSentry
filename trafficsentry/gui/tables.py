# -*- coding: utf-8 -*-
"""Общий вид таблиц программы: строки целиком, без сетки, колонки подогнаны под шрифт.

Здесь же живёт поиск по таблице: строка, в которую печатаешь, — сразу
фильтр, без конструкторов фильтров и походов по меню.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from PyQt6.QtCore import QAbstractItemModel, QModelIndex, QSortFilterProxyModel, Qt
from PyQt6.QtWidgets import QAbstractItemView, QTableView


def style_table(view: QTableView, widths: Dict[int, int], samples: Dict[int, List[str]]) -> None:
    """Оформляет таблицу и расставляет ширину колонок.

    Ширина — не меньше заданной и не меньше того, что нужно для заголовка и
    самого длинного ожидаемого значения: на разных системах шрифт разный, и
    домен не должен обрезаться.
    """
    view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    view.setAlternatingRowColors(True)
    view.setShowGrid(False)
    view.setWordWrap(False)
    view.verticalHeader().setVisible(False)
    view.verticalHeader().setDefaultSectionSize(26)
    header = view.horizontalHeader()
    header.setHighlightSections(False)
    header.setStretchLastSection(True)
    header.setMinimumSectionSize(28)
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    view.ensurePolished()                    # иначе шрифт берётся ещё без таблицы стилей
    model, metrics = view.model(), view.fontMetrics()
    for column, width in widths.items():
        title = model.headerData(column, Qt.Orientation.Horizontal)
        texts = [str(title)] + list(samples.get(column, []))
        needed = max(metrics.horizontalAdvance(text) for text in texts) + 30
        header.resizeSection(column, max(width, needed))


class SearchFilterModel(QSortFilterProxyModel):
    """Поиск по таблице: строки, где встречается слово — в любой колонке поиска.

    Сортировка понимает и время: колонки кладут его в UserRole, и «Первый
    раз» сортируется по дате, а не по алфавиту.
    """

    def __init__(self, columns: List[int], parent=None):
        super().__init__(parent)
        self._columns = columns              # в каких колонках искать
        self._text = ""

    def set_search(self, text: str) -> None:
        self._text = str(text or "").strip().lower()
        self.invalidateFilter()

    @property
    def search(self) -> str:
        return self._text

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        if not self._text:
            return True
        for column in self._columns:
            value = self.sourceModel().index(row, column, parent).data(
                Qt.ItemDataRole.DisplayRole)
            if value is not None and self._text in str(value).lower():
                return True
        # в подсказке строки бывает то, чего не видно в колонке: адреса и порты
        hint = self.sourceModel().index(row, 0, parent).data(Qt.ItemDataRole.ToolTipRole)
        return bool(hint) and self._text in str(hint).lower()

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        left_ts = left.data(Qt.ItemDataRole.UserRole)
        right_ts = right.data(Qt.ItemDataRole.UserRole)
        if isinstance(left_ts, (int, float)) and isinstance(right_ts, (int, float)):
            return left_ts < right_ts
        return super().lessThan(left, right)


def find_text(model: QAbstractItemModel, text: str,
              role: int = Qt.ItemDataRole.DisplayRole) -> Optional[object]:
    """Первая попавшаяся строка модели, где в первой колонке есть слово."""
    for row in range(model.rowCount()):
        value = model.index(row, 0).data(role)
        if value is not None and text.lower() in str(value).lower():
            return value
    return None
