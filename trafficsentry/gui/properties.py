# -*- coding: utf-8 -*-
"""Карточка адреса: всё, что известно о том, куда ходит трафик."""

from __future__ import annotations

from typing import List, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout,
                             QLabel, QTableView, QVBoxLayout, QWidget)

from ..controller import Controller
from ..core.models import Target, format_ts, plural
from .history_model import HistoryTableModel
from .tables import style_table
from .theme import app_pixmap

IP_LIST = 8                 # сколько адресов показывать в карточке


def _value(text: str) -> QLabel:
    """Значение в карточке: можно выделить и скопировать мышью."""
    label = QLabel(text or "—")
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setWordWrap(True)
    return label


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("hint")
    label.setWordWrap(True)
    return label


class PropertiesDialog(QDialog):
    """Карточка адреса: кто ходил, когда, по каким адресам и что было в журнале."""

    def __init__(self, parent: QWidget, host: str, live_rows: List[Target],
                 controller: Controller):
        super().__init__(parent)
        self.setWindowTitle(host)
        self.setMinimumWidth(720)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(16)
        icon = QLabel()
        pixmap = app_pixmap(96)
        pixmap.setDevicePixelRatio(2.0)
        icon.setPixmap(pixmap)
        icon.setFixedSize(48, 48)
        title = QLabel(host)
        title.setObjectName("title")
        head.addWidget(icon)
        head.addWidget(title, 1)
        root.addLayout(head)

        # --- что происходит прямо сейчас ------------------------------------
        rows = live_rows
        summary = controller.store.domain_summary(host)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(7)

        if rows:
            kinds = ", ".join(sorted({row.kind for row in rows}))
            active = sum(row.active for row in rows)
            programs = sorted({row.process for row in rows})
            form.addRow("Вид:", _value(kinds))
            form.addRow("Программа:", _value(", ".join(programs)))
            form.addRow("Сейчас соединений:",
                       _value(f"{active} {plural(active, ('штука', 'штуки', 'штук'))}"))
            ips = []
            for row in rows:
                for ip in row.ips:
                    if ip not in ips:
                        ips.append(ip)
            shown = ", ".join(ips[:IP_LIST])
            if len(ips) > IP_LIST:
                shown += f" и ещё {len(ips) - IP_LIST}"
            form.addRow("Адреса:", _value(shown or "—"))
            for row in rows:
                if row.url:
                    form.addRow("Полный адрес:", _value(row.url))
                    break
        if summary is not None:
            hits = summary.hits
            form.addRow("Соединений замечено:",
                        _value(f"{hits:,}".replace(",", "\u00a0")))
            form.addRow("Программы за всё время:",
                        _value(", ".join(summary.processes)))
            form.addRow("Первый раз:", _value(format_ts(summary.first_seen)))
            form.addRow("Последний раз:", _value(format_ts(summary.last_seen)))
        if rows and summary is None:
            form.addRow("Первый раз:", _value(format_ts(min(row.first for row in rows))))
            form.addRow("Последний раз:", _value(format_ts(max(row.last for row in rows))))
        if not rows and summary is None:
            root.addWidget(_hint("По этому адресу пока ничего не известно."))
        root.addLayout(form)

        # --- журнал по этому адресу ------------------------------------------
        events = controller.events(domain=host, limit=50)
        if events:
            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            line.setStyleSheet("color: #444;")
            root.addWidget(line)
            self.model = HistoryTableModel(self)
            self.model.set_events(events)
            self.table = QTableView(self)
            self.table.setModel(self.model)
            columns = [self.model.COL_TIME, self.model.COL_KIND, self.model.COL_PROCESS,
                       self.model.COL_IP, self.model.COL_PORT, self.model.COL_DETAIL]
            widths = {column: width for column, width in self.model.WIDTHS.items()
                      if column in columns}
            samples = {column: sample for column, sample in self.model.SAMPLES.items()
                       if column in columns}
            style_table(self.table, widths, samples)
            root.addWidget(_hint(f"Журнал по этому адресу, последние "
                                 f"{len(events)} {plural(len(events), ('запись', 'записи', 'записей'))}:"))
            root.addWidget(self.table, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.clicked.connect(self.accept)
        root.addWidget(buttons)

    @classmethod
    def for_target(cls, parent: QWidget, target: Target, same_host: List[Target],
                   controller: Controller) -> "PropertiesDialog":
        """Карточка по строке «Куда идёт»: передаём и её соседей по адресу."""
        return cls(parent, target.host, same_host, controller)

    @classmethod
    def for_domain(cls, parent: QWidget, domain: str, controller: Controller,
                   live_rows: Optional[List[Target]] = None) -> "PropertiesDialog":
        """Карточка по домену из журнала или сводки."""
        report = controller.last_report()
        rows = live_rows if live_rows is not None else (
            [row for row in report.rows if row.host == domain]
            if report is not None else [])
        return cls(parent, domain, rows, controller)
