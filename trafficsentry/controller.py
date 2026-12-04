# -*- coding: utf-8 -*-
"""Связь между мониторингом и окном: настройки, отчёты, пауза.

Окно разговаривает только с этим классом: вызывает методы и ловит сигналы.
Само наблюдение идёт в отдельном потоке и интерфейса не задерживает.
"""

from __future__ import annotations

import logging
import time
from typing import List, Optional

from PyQt6.QtCore import QObject, QSettings, pyqtSignal

from .core.collector import DEFAULT_INTERVAL, Engine
from .core.models import DomainSummary, EngineReport, Event
from .core.store import Store
from . import demo

log = logging.getLogger(__name__)

MIN_INTERVAL, MAX_INTERVAL = 1, 60            # секунды между опросами

_TRUE = {"1", "true", "yes", "on", "y", "t", "да"}
_FALSE = {"0", "false", "no", "off", "n", "f", "нет"}


def _as_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
    return default


def _as_int(value, default: int, low: int, high: int) -> int:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


class Config:
    """Настройки программы — тонкая обёртка над QSettings (в Windows это реестр).

    Значения читаются каждый раз заново: их немного, зато окно, настройки и
    монитор всегда видят одно и то же.
    """

    def __init__(self, settings: QSettings):
        self.settings = settings

    def _get(self, key: str, default):
        try:
            value = self.settings.value(key, default)
        except Exception:
            return default
        return default if value is None else value

    def _set(self, key: str, value) -> None:
        self.settings.setValue(key, value)
        self.settings.sync()

    # --- мониторинг ----------------------------------------------------------

    @property
    def interval_sec(self) -> int:
        """Как часто опрашивать систему, в секундах."""
        return _as_int(self._get("monitor/interval_sec", DEFAULT_INTERVAL),
                      DEFAULT_INTERVAL, MIN_INTERVAL, MAX_INTERVAL)

    @interval_sec.setter
    def interval_sec(self, seconds: int) -> None:
        self._set("monitor/interval_sec", _as_int(seconds, DEFAULT_INTERVAL,
                                                  MIN_INTERVAL, MAX_INTERVAL))

    @property
    def include_local(self) -> bool:
        """Показывать и локальную сеть (192.168.x, 10.x), а не только интернет."""
        return _as_bool(self._get("monitor/include_local", False), False)

    @include_local.setter
    def include_local(self, value: bool) -> None:
        self._set("monitor/include_local", bool(value))

    # --- имена адресов ---------------------------------------------------------

    @property
    def reverse_dns(self) -> bool:
        """Искать имена адресов по обратному DNS — медленно, зато находит и те,
        что браузеры спрашивают мимо системы."""
        return _as_bool(self._get("names/reverse_dns", True), True)

    @reverse_dns.setter
    def reverse_dns(self, value: bool) -> None:
        self._set("names/reverse_dns", bool(value))

    # --- общие ------------------------------------------------------------------

    @property
    def close_to_tray(self) -> bool:
        return _as_bool(self._get("general/close_to_tray", True), True)

    @close_to_tray.setter
    def close_to_tray(self, value: bool) -> None:
        self._set("general/close_to_tray", bool(value))


class Controller(QObject):
    """Мониторинг и окно встречаются здесь: окно зовёт методы, ловит сигналы."""

    report_ready = pyqtSignal(object)      # EngineReport — снимок для «Куда идёт»
    events_changed = pyqtSignal()          # в журнале появились записи
    paused_changed = pyqtSignal(bool)      # мониторинг поставили на паузу
    notice = pyqtSignal(str, str)           # заголовок и текст предупреждения

    def __init__(self, config: Config, store: Store, *, demo_mode: bool = False):
        super().__init__()
        self.config, self.store = config, store
        self.demo = demo_mode
        self._paused = False
        self._last: Optional[EngineReport] = None
        self._last_fail_notice = 0.0
        if demo_mode:
            demo.seed(store)
            self._engine = demo.DemoEngine(store, lambda: float(self.config.interval_sec),
                                           on_report=self._on_report)
        else:
            self._engine = Engine(store, lambda: float(self.config.interval_sec),
                                  lambda: self.config.include_local,
                                  lambda: self.config.reverse_dns,
                                  on_report=self._on_report, on_fail=self._on_fail)

    # --- поток мониторинга ----------------------------------------------------

    def _on_report(self, report: EngineReport) -> None:
        """Отчёт пришёл из потока: показать его и обновить журнал, если есть новое."""
        self._last = report
        self.report_ready.emit(report)
        if report.events:
            self.events_changed.emit()

    def _on_fail(self, text: str) -> None:
        """Опрос не удался: ругаемся в журнал всегда, окно предупреждаем не чаще
        раза в минуту — чтобы неудача раз в две секунды не засыпала экран окнами."""
        log.error("опрос не удался:\n%s", text)
        now = time.time()
        if now - self._last_fail_notice < 60.0:
            return
        self._last_fail_notice = now
        last = text.strip().splitlines()[-1] if text.strip() else ""
        self.notice.emit("Опрос не удался", last or "подробности — в журнале программы")

    def start(self) -> None:
        self._engine.start()

    def shutdown(self, wait: float = 3.0) -> None:
        self._engine.shutdown(wait)

    def refresh_now(self) -> None:
        """Опросить сейчас, не дожидаясь своего часа (работает и на паузе)."""
        self._engine.refresh_now()

    def set_paused(self, paused: bool) -> None:
        """Пауза: мониторинг останавливается, «Обновить» всё равно работает."""
        if self._paused == paused:
            return
        self._paused = paused
        self._engine.set_paused(paused)
        self.paused_changed.emit(paused)

    @property
    def paused(self) -> bool:
        return self._paused

    def last_report(self) -> Optional[EngineReport]:
        return self._last

    # --- данные для окна --------------------------------------------------------

    def events(self, limit: int = 2000, domain: str = "") -> List[Event]:
        return self.store.events(limit=limit, domain=domain)

    def domains(self, limit: int = 2000) -> List[DomainSummary]:
        return self.store.domains(limit=limit)

    def clear_journal(self) -> int:
        count = self.store.clear_events()
        self.events_changed.emit()
        return count
