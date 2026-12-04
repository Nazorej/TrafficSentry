# -*- coding: utf-8 -*-
"""Окно «О программе»."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QVBoxLayout,
                             QWidget)

from .. import APP_TITLE, APP_NAME, GITHUB_URL, __version__
from .theme import app_pixmap

SOURCES_NOTE = (
    "Соединения спрашивает psutil, имена адресов — системный кэш DNS (Windows), "
    "перехват пакетов и обратный DNS. Полный адрес с путём виден только в "
    "незашифрованном HTTP: у HTTPS показывается имя сервера, а сам путь "
    "зашифрован — так устроен HTTPS, и это хорошо.")


class AboutDialog(QDialog):
    def __init__(self, parent: QWidget = None, *, demo: bool = False):
        super().__init__(parent)
        self.setWindowTitle(f"О программе — {APP_TITLE}")
        self.setMinimumWidth(580)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 18)
        root.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(18)
        icon = QLabel()
        pixmap = app_pixmap(160)
        pixmap.setDevicePixelRatio(2.0)            # чётко на экранах с высоким разрешением
        icon.setPixmap(pixmap)
        icon.setFixedSize(80, 80)
        icon.setAlignment(Qt.AlignmentFlag.AlignTop)
        text_box = QVBoxLayout()
        text_box.setSpacing(3)
        title = QLabel(APP_TITLE)
        title.setObjectName("title")
        name = QLabel(f"{APP_NAME} {__version__}" + (" (демонстрация)" if demo else ""))
        name.setObjectName("hint")
        text_box.addWidget(title)
        text_box.addWidget(name)
        head.addWidget(icon)
        head.addLayout(text_box, 1)
        root.addLayout(head)

        about = QLabel(
            "Показывает, куда уходит интернет-трафик: какая программа к какому адресу "
            "ходит прямо сейчас, и вся история — в базе на этом же компьютере. "
            "Список адресов виден сразу: никаких меню, вкладок и конструкторов "
            "фильтров. Права администратора не нужны, ничего не отправляется в сеть.")
        about.setWordWrap(True)
        root.addWidget(about)

        facts = QLabel(SOURCES_NOTE + "\nИсходный код открыт.")
        facts.setObjectName("hint")
        facts.setWordWrap(True)
        root.addWidget(facts)

        link = QLabel(f'<a href="{GITHUB_URL}">{GITHUB_URL}</a>')
        link.setOpenExternalLinks(True)
        root.addWidget(link)
        root.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.clicked.connect(self.accept)
        root.addWidget(buttons)
