# -*- coding: utf-8 -*-
"""Модели данных: соединение, строка «Куда идёт», событие журнала, сводка по домену."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import List, Sequence


@dataclass
class Conn:
    """Одно сетевое соединение из снимка системы (psutil)."""

    pid: int = 0
    process: str = ""              # имя программы; «—», если имя недоступно (чужая программа в Linux)
    lport: int = 0                # локальный порт — по нему перехваченный пакет относят к программе
    rip: str = ""                 # куда соединились
    rport: int = 0
    proto: str = "tcp"            # tcp | udp


@dataclass
class Sighting:
    """Увиденное обращение программы по адресу — то, из чего собирается таблица."""

    process: str
    host: str                      # домен или адрес: куда идёт обращение
    ip: str = ""
    port: int = 0
    kind: str = ""                # HTTPS / HTTP / QUIC / DNS / «TCP 5228» …
    url: str = ""                 # полный адрес, если удалось поймать (незашифрованный HTTP)
    active: int = 1               # сколько соединений в этом обращении прямо сейчас


@dataclass
class Target:
    """Строка вкладки «Куда идёт»: программа и адрес, сведённые вместе.

    Ключ строки — программа, адрес и вид обращения: сколько бы соединений
    программа ни открыла к одному сайту, в таблице одна строка, а не сто —
    иначе список тонул бы в повторах, и пришлось бы, как в некоторых
    программах, сначала строить фильтры, чтобы просто увидеть адреса.
    """

    process: str
    host: str
    kind: str
    ips: List[str] = field(default_factory=list)
    ports: List[int] = field(default_factory=list)
    active: int = 0               # соединений прямо сейчас
    hits: int = 0                 # соединений за всё время наблюдения в этом сеансе
    first: float = 0.0
    last: float = 0.0
    url: str = ""                 # последний полный адрес, если удавалось поймать

    @property
    def key(self) -> tuple:
        return (self.process, self.host, self.kind)

    @property
    def is_named(self) -> bool:
        """У адреса есть имя: домен, а не голый IP."""
        return bool(self.host) and (not self.ips or self.host not in self.ips)

    def add(self, sight: Sighting, now: float) -> None:
        """Влить обращение в строку (вызывается из потока мониторинга)."""
        if sight.ip and sight.ip not in self.ips:
            self.ips.append(sight.ip)
        if sight.port and sight.port not in self.ports:
            self.ports.append(sight.port)
        self.active += sight.active
        self.hits += sight.active
        self.first = min(self.first, now) if self.first else now
        self.last = max(self.last, now)
        if sight.url:
            self.url = sight.url


@dataclass
class Event:
    """Строка журнала."""

    id: int
    ts: float
    kind: str                     # seen | first | url
    process: str = ""
    domain: str = ""
    ip: str = ""
    port: int = 0
    detail: str = ""


@dataclass
class DomainSummary:
    """Строка вкладки «По доменам»: всё, что известно об адресе за всё время."""

    domain: str
    processes: List[str] = field(default_factory=list)
    hits: int = 0
    first_seen: float = 0.0
    last_seen: float = 0.0


@dataclass
class EngineReport:
    """Что монитор увидел за один опрос — снимок для окна."""

    rows: List[Target] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)   # чем собирали адреса — для строки состояния
    active: int = 0                                    # активных соединений всего
    events: int = 0                                    # сколько записей появилось в журнале
    now: float = 0.0


def format_ts(ts: float) -> str:
    """Unix-время -> «24.11.2026 14:02» (пусто, если времени нет)."""
    if not ts:
        return ""
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts))


def format_short_ts(ts: float) -> str:
    """Unix-время -> «14:02:33» за сегодня, «24.11 14:02» — если сутки уже прошли."""
    if not ts:
        return ""
    if time.strftime("%d.%m.%Y") == time.strftime("%d.%m.%Y", time.localtime(ts)):
        return time.strftime("%H:%M:%S", time.localtime(ts))
    return time.strftime("%d.%m %H:%M", time.localtime(ts))


def plural(number: int, forms: Sequence[str]) -> str:
    """Слово в нужной форме: plural(3, («соединение», «соединения», «соединений»))."""
    n = abs(int(number)) % 100
    if 11 <= n <= 14:
        return forms[2]
    n %= 10
    if n == 1:
        return forms[0]
    return forms[1] if 2 <= n <= 4 else forms[2]
