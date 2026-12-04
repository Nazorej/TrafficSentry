# -*- coding: utf-8 -*-
"""Настройки: как часто спрашивать систему, что показывать, автозапуск."""

from __future__ import annotations

from PyQt6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QGroupBox, QHBoxLayout,
                             QLabel, QSpinBox, QVBoxLayout, QWidget)

from .. import APP_TITLE, autostart
from ..controller import MAX_INTERVAL, MIN_INTERVAL, Config, Controller


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("hint")
    label.setWordWrap(True)
    return label


def _group(title: str, *widgets) -> QGroupBox:
    box = QGroupBox(title)
    layout = QVBoxLayout(box)
    layout.setContentsMargins(12, 10, 12, 10)
    layout.setSpacing(8)
    for widget in widgets:
        layout.addWidget(widget)
    return box


def _row(*widgets) -> QWidget:
    """Одна строка из нескольких виджетов."""
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    for widget in widgets:
        layout.addWidget(widget, 0)
    layout.addStretch(1)
    return holder


class SettingsDialog(QDialog):
    """Все настройки на одной странице; применяются по кнопке «ОК»."""

    def __init__(self, config: Config, controller: Controller, parent=None, *,
                 demo: bool = False):
        super().__init__(parent)
        self.config, self.controller, self.demo = config, controller, demo
        self.setWindowTitle(f"Настройки — {APP_TITLE}")
        self.setMinimumWidth(560)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        self.interval = QSpinBox()
        self.interval.setRange(MIN_INTERVAL, MAX_INTERVAL)
        self.interval.setValue(config.interval_sec)
        self.interval.setSuffix(" с")
        monitor = _group(
            "Мониторинг",
            _row(self.interval, _hint("как часто спрашивать систему о соединениях")),
            *( [_hint("Программа показывает, куда уходит интернет-трафик; локальная "
                      "сеть по умолчанию спрятана.")] ))
        self.local = QCheckBox("Показывать и локальную сеть (192.168.x, 10.x, DNS роутера)")
        self.local.setChecked(config.include_local)
        monitor.layout().addWidget(self.local)
        root.addWidget(monitor)

        self.reverse = QCheckBox("Искать имена адресов по обратному DNS")
        self.reverse.setChecked(config.reverse_dns)
        names = _group(
            "Имена адресов",
            self.reverse,
            _hint("Медленно, зато видны и те адреса, что браузеры спрашивают мимо "
                  "системного DNS. Без галочки имя берётся из кэша DNS Windows "
                  "или перехвата."))
        root.addWidget(names)

        self.close_to_tray = QCheckBox("Закрывать окно в область уведомлений")
        self.close_to_tray.setChecked(config.close_to_tray)
        general = _group("Общие", self.close_to_tray)
        self.autostart = QCheckBox("Запускать вместе с системой")
        if autostart.supported() and not demo:
            self.autostart.setChecked(autostart.enabled())
            self.autostart.toggled.connect(self._toggle_autostart)
            general.layout().addWidget(self.autostart)
            general.layout().addWidget(_hint("Записывается в реестр Windows (для текущего "
                                            "пользователя) или в ~/.config/autostart."))
        else:
            self.autostart.setEnabled(False)
            general.layout().addWidget(self.autostart)
            general.layout().addWidget(
                _hint(autostart.MACOS_HINT if not autostart.supported()
                      else "В демонстрации автозапуск не настраивается."))
        root.addWidget(general)
        root.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _toggle_autostart(self, on: bool) -> None:
        ok, note = autostart.set_enabled(on)
        if not ok:
            self.autostart.setChecked(autostart.enabled())

    def _save(self) -> None:
        self.config.interval_sec = self.interval.value()
        self.config.include_local = self.local.isChecked()
        self.config.reverse_dns = self.reverse.isChecked()
        self.config.close_to_tray = self.close_to_tray.isChecked()
        self.accept()
