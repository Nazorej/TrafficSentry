# -*- coding: utf-8 -*-
"""Главное окно: таблица «Куда идёт», журнал, сводка и значок в области уведомлений.

Окно ничего не опрашивает и не решает само — оно показывает то, что присылает
Controller, и передаёт ему действия пользователя.
"""

from __future__ import annotations

from typing import List, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (QApplication, QLabel, QLineEdit, QMainWindow, QMenu,
                             QMessageBox, QSizePolicy, QTableView, QTabWidget, QToolButton,
                             QSystemTrayIcon, QVBoxLayout, QWidget)

from .. import APP_TITLE, autostart
from ..controller import Config, Controller
from ..core.models import Target, plural
from .about import AboutDialog
from .domain_model import DomainTableModel
from .history_model import HistoryTableModel
from .properties import PropertiesDialog
from .settings_dialog import SettingsDialog
from .tables import SearchFilterModel, style_table
from .target_model import TargetTableModel
from .theme import action_icon, app_icon, tray_icon

HINT_TEXT = ("Адреса появляются сами — ничего настраивать и настраивать фильтры не нужно. "
             "Поиск справа ищет по домену, программе и адресу. <b>Серым</b> показан адрес, "
             "у которого не нашлось имени; двойной щелчок по строке открывает карточку.")
PAUSE_TEXT, RESUME_TEXT = "Пауза", "Продолжить"

def _plural_connections(number: int) -> str:
    return f"{number} {plural(number, ('соединение', 'соединения', 'соединений'))}"


class TableView(QTableView):
    """Таблица с привычными клавишами: Enter — карточка, Ctrl+C — копировать."""

    def __init__(self, window: "MainWindow"):
        super().__init__(window)
        self.window = window

    def keyPressEvent(self, event) -> None:
        key, modifiers = event.key(), event.modifiers()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.window.open_properties()
        elif key == Qt.Key.Key_C and modifiers & Qt.KeyboardModifier.ControlModifier:
            self.window.copy_selected("row")
        else:
            super().keyPressEvent(event)


class MainWindow(QMainWindow):
    """Собирает окно из таблиц, поиска и значка; вся логика — в Controller."""

    quit_requested = pyqtSignal()        # окно закрывается — приложение завершает работу

    def __init__(self, controller: Controller, config: Config, *, demo: bool = False,
                 force_tray: bool = False):
        super().__init__()
        self.controller, self.config = controller, config
        self.demo = demo
        self._targets: List[Target] = []
        self._search = ""
        self._hidden_once = False
        self._force_quit = False
        self.tray: Optional[QSystemTrayIcon] = None
        self.tray_pause: Optional[QAction] = None
        self.tray_autostart: Optional[QAction] = None

        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(app_icon())
        self.resize(1200, 720)

        self.model = TargetTableModel(self)
        self.proxy = SearchFilterModel(list(range(self.model.columnCount())), self)
        self.proxy.setSourceModel(self.model)
        self.history_model = HistoryTableModel(self)
        self.history_proxy = SearchFilterModel(list(range(self.history_model.columnCount())), self)
        self.history_proxy.setSourceModel(self.history_model)
        self.domain_model = DomainTableModel(self)
        self.domain_proxy = SearchFilterModel(list(range(self.domain_model.columnCount())), self)
        self.domain_proxy.setSourceModel(self.domain_model)

        self._build_toolbar()
        self._build_central()
        self._build_statusbar()
        self._build_tray(force_tray)
        self._connect()
        self._on_report(controller.last_report())
        self._reload_history()
        self._on_paused(controller.paused)

    # --- сборка окна ----------------------------------------------------------

    def _build_toolbar(self) -> None:
        bar = self.addToolBar("Панель")
        bar.setMovable(False)

        self.refresh_button = QToolButton()
        self.refresh_button.setText("Обновить")
        self.refresh_button.setIcon(action_icon("refresh"))
        self.refresh_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.refresh_action = QAction("Обновить", self)
        self.refresh_action.setShortcut("F5")
        self.refresh_action.triggered.connect(self.controller.refresh_now)
        self.addAction(self.refresh_action)      # F5 работает в любом месте окна
        self.refresh_button.setDefaultAction(self.refresh_action)
        bar.addWidget(self.refresh_button)
        self.pause_button = QToolButton()
        self.pause_button.setText(PAUSE_TEXT)
        self.pause_button.setIcon(action_icon("pause"))
        self.pause_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.pause_action = QAction(PAUSE_TEXT, self)
        self.pause_action.triggered.connect(
            lambda checked: self.controller.set_paused(not self.controller.paused))
        self.pause_button.setDefaultAction(self.pause_action)
        bar.addWidget(self.pause_button)

        stretch = QWidget()
        stretch.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(stretch)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск: домен, программа, адрес…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(300)
        self.search.addAction(action_icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._set_search)
        bar.addWidget(self.search)

        self.settings_button = QToolButton()
        self.settings_button.setText("Настройки")
        self.settings_button.setIcon(action_icon("settings"))
        self.settings_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.settings_button.clicked.connect(self.open_settings)
        bar.addWidget(self.settings_button)

        self.about_button = QToolButton()
        self.about_button.setText("О программе")
        self.about_button.setIcon(action_icon("info"))
        self.about_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.about_button.clicked.connect(self.open_about)
        bar.addWidget(self.about_button)

    def _build_central(self) -> None:
        self.tabs = QTabWidget()

        live = QWidget()
        live_layout = QVBoxLayout(live)
        live_layout.setContentsMargins(10, 8, 10, 8)
        live_layout.setSpacing(6)
        self.hint = QLabel(HINT_TEXT)
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        live_layout.addWidget(self.hint)
        self.table = TableView(self)
        self.table.setModel(self.proxy)
        self.table.sortByColumn(TargetTableModel.COL_LAST, Qt.SortOrder.DescendingOrder)
        self.table.doubleClicked.connect(lambda _index: self.open_properties())
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._live_menu)
        style_table(self.table, self.model.WIDTHS, self.model.SAMPLES)
        live_layout.addWidget(self.table, 1)
        self.tabs.addTab(live, "Куда идёт")

        self.history_table = TableView(self)
        self.history_table.setModel(self.history_proxy)
        self.history_table.sortByColumn(HistoryTableModel.COL_TIME, Qt.SortOrder.DescendingOrder)
        self.history_table.doubleClicked.connect(lambda _index: self.open_properties())
        self.history_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.history_table.customContextMenuRequested.connect(self._history_menu)
        style_table(self.history_table, self.history_model.WIDTHS, self.history_model.SAMPLES)
        self.tabs.addTab(self.history_table, "История")

        self.domain_table = TableView(self)
        self.domain_table.setModel(self.domain_proxy)
        self.domain_table.sortByColumn(DomainTableModel.COL_LAST, Qt.SortOrder.DescendingOrder)
        self.domain_table.doubleClicked.connect(lambda _index: self.open_properties())
        self.domain_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.domain_table.customContextMenuRequested.connect(self._domain_menu)
        style_table(self.domain_table, self.domain_model.WIDTHS, self.domain_model.SAMPLES)
        self.tabs.addTab(self.domain_table, "По доменам")

        self.setCentralWidget(self.tabs)

    def _build_statusbar(self) -> None:
        self.sources_label = QLabel("Смотрю…")
        self.sources_label.setObjectName("hint")
        self.statusBar().addWidget(self.sources_label)
        self.counts_label = QLabel("")
        self.counts_label.setObjectName("hint")
        self.statusBar().addPermanentWidget(self.counts_label)

    def _build_tray(self, force_tray: bool) -> None:
        self.tray = None
        if not (force_tray or QSystemTrayIcon.isSystemTrayAvailable()):
            return
        self.tray = QSystemTrayIcon(tray_icon(), self)
        self.tray.setToolTip(APP_TITLE)
        menu = QMenu()
        show = menu.addAction("Показать")
        show.triggered.connect(self.activate_window)
        menu.addSeparator()
        self.tray_pause = QAction(PAUSE_TEXT, menu)
        self.tray_pause.triggered.connect(
            lambda: self.controller.set_paused(not self.controller.paused))
        menu.addAction(self.tray_pause)
        settings = menu.addAction("Настройки…")
        settings.triggered.connect(self.open_settings)
        if autostart.supported():
            self.tray_autostart = QAction("Запускать вместе с системой", menu)
            self.tray_autostart.setCheckable(True)
            self.tray_autostart.setChecked(autostart.enabled())
            self.tray_autostart.toggled.connect(self._toggle_autostart)
            menu.addAction(self.tray_autostart)
        about = menu.addAction("О программе…")
        about.triggered.connect(self.open_about)
        menu.addSeparator()
        quit_action = menu.addAction("Выход")
        quit_action.triggered.connect(self.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.activate_window()
            if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                          QSystemTrayIcon.ActivationReason.DoubleClick)
            else None)
        self.tray.show()

    def _connect(self) -> None:
        self.controller.report_ready.connect(self._on_report)
        self.controller.events_changed.connect(self._reload_history)
        self.controller.paused_changed.connect(self._on_paused)
        self.controller.notice.connect(self._on_notice)

    # --- показ данных ----------------------------------------------------------

    def _on_report(self, report) -> None:
        if report is None:
            return
        self._targets = report.rows
        self.model.set_rows(report.rows)
        self.sources_label.setText("  ·  ".join(report.sources))
        self.counts_label.setText(
            f" {_plural_connections(report.active)} · "
            f"{len(report.rows)} {plural(len(report.rows), ('строка', 'строки', 'строк'))}")
        if self.tray is not None:
            self.tray.setToolTip(f"{APP_TITLE} — {_plural_connections(report.active)}")

    def _reload_history(self) -> None:
        self.history_model.set_events(self.controller.events())
        self.domain_model.set_rows(self.controller.domains())

    def _set_search(self, text: str) -> None:
        """Печатаешь — таблицы сразу показывают только совпавшее."""
        self._search = text
        for proxy in (self.proxy, self.history_proxy, self.domain_proxy):
            proxy.set_search(text)

    def _current_table(self) -> QTableView:
        return (self.table, self.history_table, self.domain_table)[self.tabs.currentIndex()]

    def _current_view_model(self):
        return (self.proxy, self.history_proxy, self.domain_proxy)[self.tabs.currentIndex()]

    # --- действия -------------------------------------------------------------

    def open_properties(self) -> None:
        view = self._current_table()
        selection = view.selectionModel().selectedRows(0)
        if not selection:
            return
        row = self._current_view_model().mapToSource(selection[0]).row()
        if view is self.table:
            target = self.model.target_at(row)
            if target is not None:
                PropertiesDialog.for_target(self, target, [t for t in self._targets
                                                           if t.host == target.host],
                                            self.controller).exec()
        elif view is self.history_table:
            event = self.history_model.event_at(row)
            if event is not None and event.domain:
                PropertiesDialog.for_domain(self, event.domain, self.controller).exec()
        else:
            summary = self.domain_model.domain_at(row)
            if summary is not None:
                PropertiesDialog.for_domain(self, summary.domain, self.controller).exec()

    def copy_selected(self, what: str) -> None:
        """Ctrl+C и команды меню: копировать адрес или всю строку."""
        view = self._current_table()
        proxy = self._current_view_model()
        rows = [proxy.mapToSource(index).row()
                for index in view.selectionModel().selectedRows(0)]
        if not rows:
            return
        lines = []
        if view is self.table:
            for row in sorted(rows):
                target = self.model.target_at(row)
                if target is None:
                    continue
                if what == "host":
                    lines.append(target.host)
                else:
                    lines.append("\t".join([target.process, target.host, target.kind,
                                             (target.ips[0] if target.ips else "")]))
        elif view is self.history_table:
            for row in sorted(rows):
                event = self.history_model.event_at(row)
                if event is None:
                    continue
                lines.append("\t".join([str(event.id), event.domain]) if what == "host"
                             else "\t".join([event.process, event.domain, event.ip]))
        else:
            for row in sorted(rows):
                summary = self.domain_model.domain_at(row)
                if summary is None:
                    continue
                lines.append(summary.domain if what == "host"
                             else "\t".join([summary.domain,
                                             ", ".join(summary.processes)]))
        if lines:
            QApplication.clipboard().setText("\n".join(lines))

    def open_settings(self) -> None:
        SettingsDialog(self.config, self.controller, self, demo=self.demo).exec()

    def open_about(self) -> None:
        AboutDialog(self, demo=self.demo).exec()

    def _toggle_autostart(self, on: bool) -> None:
        ok, note = autostart.set_enabled(on)
        if not ok:
            QMessageBox.warning(self, APP_TITLE, f"Автозапуск не удался:\n{note}")
            if self.tray_autostart is not None:
                self.tray_autostart.setChecked(autostart.enabled())

    def _confirm_clear_journal(self) -> None:
        count = len(self.history_model)
        if not count:
            return
        answer = QMessageBox.question(
            self, APP_TITLE,
            f"Стереть журнал ({count} {plural(count, ('запись', 'записи', 'записей'))})? "
            "Сводка «По доменам» останется.")
        if answer == QMessageBox.StandardButton.Yes:
            self.controller.clear_journal()

    # --- меню таблиц ------------------------------------------------------------

    def _menu_at(self, pos, view: QTableView):
        menu = QMenu(self)
        menu.addAction("Копировать адрес", lambda: self.copy_selected("host"))
        menu.addAction("Копировать строку", lambda: self.copy_selected("row"))
        return menu, view

    def _live_menu(self, pos) -> None:
        menu, view = self._menu_at(pos, self.table)
        menu.addAction("Карточка…", self.open_properties)
        menu.exec(view.viewport().mapToGlobal(pos))

    def _history_menu(self, pos) -> None:
        menu, view = self._menu_at(pos, self.history_table)
        menu.addSeparator()
        menu.addAction("Очистить журнал…", self._confirm_clear_journal)
        menu.exec(view.viewport().mapToGlobal(pos))

    def _domain_menu(self, pos) -> None:
        menu, view = self._menu_at(pos, self.domain_table)
        menu.addAction("Карточка…", self.open_properties)
        menu.exec(view.viewport().mapToGlobal(pos))

    # --- пауза и значок -----------------------------------------------------------

    def _on_paused(self, paused: bool) -> None:
        self.pause_action.setText(RESUME_TEXT if paused else PAUSE_TEXT)
        self.pause_action.setIcon(action_icon("play" if paused else "pause"))
        if self.tray_pause is not None:
            self.tray_pause.setText(RESUME_TEXT if paused else PAUSE_TEXT)
        if self.tray is not None:
            self.tray.setIcon(tray_icon("paused" if paused else "normal"))

    def _on_notice(self, title: str, text: str) -> None:
        if text:
            QMessageBox.warning(self, title, text)

    # --- окно -------------------------------------------------------------------

    def activate_window(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()

    def start_in_tray(self) -> None:
        if self.tray is not None:
            self._hidden_once = True
        else:
            self.show()

    def quit(self) -> None:
        self._force_quit = True
        self.close()

    def closeEvent(self, event) -> None:
        if (not self._force_quit and self.config.close_to_tray and self.tray is not None):
            event.ignore()
            self.hide()
            if not self._hidden_once:
                self._hidden_once = True
                if self.tray is not None:
                    self.tray.showMessage(APP_TITLE, "Программа продолжит работу в области "
                                                      "уведомлений.")
            return
        event.accept()
        self.quit_requested.emit()
