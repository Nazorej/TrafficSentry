# -*- coding: utf-8 -*-
"""Куда ходил трафик: сводка по доменам и журнал событий в SQLite.

Любая ошибка базы не роняет программу: если файл не открылся, программа
работает дальше, просто ничего не запоминая.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from typing import List, Optional, Sequence, Tuple

from .models import DomainSummary, Event

# Журнал хранит последние события; старые подрезаются.
MAX_EVENTS = 5000

_SCHEMA = """
CREATE TABLE IF NOT EXISTS destinations(
    process    TEXT NOT NULL,     -- программа, которая ходила
    domain     TEXT NOT NULL,     -- куда ходила: домен или адрес
    first_seen REAL NOT NULL,
    last_seen  REAL NOT NULL,
    hits       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(process, domain));
CREATE TABLE IF NOT EXISTS events(
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      REAL NOT NULL,
    kind    TEXT NOT NULL,        -- first | seen | url
    process TEXT NOT NULL DEFAULT '',
    domain  TEXT NOT NULL DEFAULT '',
    ip      TEXT NOT NULL DEFAULT '',
    port    INTEGER NOT NULL DEFAULT 0,
    detail  TEXT NOT NULL DEFAULT '');    -- у перехваченного адреса — сам адрес
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS events_domain ON events(domain);
"""


class Store:
    """Сводка по доменам и журнал обращений в одном файле SQLite."""

    def __init__(self, path: str):
        self.path = path
        self.lock = threading.RLock()
        self.db: Optional[sqlite3.Connection] = None
        try:
            self.db = sqlite3.connect(path, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            with self.lock:
                self.db.executescript(_SCHEMA)
                self.db.commit()
            self.prune_events()
        except sqlite3.Error:
            self.db = None

    @property
    def ok(self) -> bool:
        return self.db is not None

    def close(self) -> None:
        if self.db is not None:
            try:
                self.db.close()
            except sqlite3.Error:
                pass
            self.db = None

    # --- журнал ---------------------------------------------------------------

    @staticmethod
    def _event(row: sqlite3.Row) -> Event:
        return Event(id=row["id"], ts=row["ts"], kind=row["kind"],
                     process=row["process"], domain=row["domain"], ip=row["ip"],
                     port=row["port"], detail=row["detail"])

    def add_event(self, kind: str, process: str, domain: str, ip: str = "",
                  port: int = 0, detail: str = "", ts: Optional[float] = None) -> Optional[Event]:
        """Записать событие и вернуть его же — с номером из базы."""
        if self.db is None:
            return None
        ts = time.time() if ts is None else ts
        try:
            with self.lock:
                cur = self.db.execute(
                    "INSERT INTO events(ts, kind, process, domain, ip, port, detail) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?)",
                    (ts, kind, process, domain, ip, port, detail))
                self.db.commit()
                row_id = cur.lastrowid or 0
        except sqlite3.Error:
            return None
        return Event(id=row_id, ts=ts, kind=kind, process=process, domain=domain,
                     ip=ip, port=port, detail=detail)

    def events(self, limit: int = MAX_EVENTS, domain: str = "") -> List[Event]:
        """Журнал, самое свежее сверху; можно только по одному домену."""
        if self.db is None:
            return []
        query = "SELECT * FROM events"
        params: Tuple = ()
        if domain:
            query += " WHERE domain = ?"
            params = (domain,)
        query += " ORDER BY ts DESC, id DESC LIMIT ?"
        params = params + (int(limit),)
        try:
            with self.lock:
                return [self._event(row) for row in self.db.execute(query, params)]
        except sqlite3.Error:
            return []

    def count_events(self) -> int:
        if self.db is None:
            return 0
        try:
            with self.lock:
                row = self.db.execute("SELECT COUNT(*) FROM events").fetchone()
                return int(row[0]) if row else 0
        except sqlite3.Error:
            return 0

    def clear_events(self) -> int:
        """Стереть журнал; возвращает, сколько было записей."""
        if self.db is None:
            return 0
        try:
            with self.lock:
                count = self.count_events()
                self.db.execute("DELETE FROM events")
                self.db.commit()
            return count
        except sqlite3.Error:
            return 0

    def prune_events(self) -> None:
        """Журнал не растёт вечно: старше MAX_EVENTS записей — удаляются."""
        if self.db is None:
            return
        try:
            with self.lock:
                self.db.execute(
                    "DELETE FROM events WHERE id NOT IN "
                    "(SELECT id FROM events ORDER BY id DESC LIMIT ?)", (MAX_EVENTS,))
                self.db.commit()
        except sqlite3.Error:
            pass

    # --- сводка по доменам -------------------------------------------------------

    def seen_before(self, process: str, domain: str) -> bool:
        """Программа уже ходила по этому адресу когда-нибудь раньше?"""
        if self.db is None:
            return False
        try:
            with self.lock:
                row = self.db.execute(
                    "SELECT 1 FROM destinations WHERE process = ? AND domain = ?",
                    (process, domain)).fetchone()
                return row is not None
        except sqlite3.Error:
            return False

    def touch(self, rows: Sequence[Tuple[str, str, float, int]]) -> None:
        """Отметить обращения: у домена растёт счётчик и сдвигается «последний раз»."""
        if self.db is None or not rows:
            return
        try:
            with self.lock:
                for process, domain, ts, add in rows:
                    self.db.execute(
                        "INSERT INTO destinations(process, domain, first_seen, last_seen, hits) "
                        "VALUES(?, ?, ?, ?, ?) "
                        "ON CONFLICT(process, domain) DO UPDATE SET "
                        "first_seen = min(first_seen, excluded.first_seen), "
                        "last_seen = max(last_seen, excluded.last_seen), "
                        "hits = hits + excluded.hits",
                        (process, domain, ts, ts, max(1, int(add))))
                self.db.commit()
        except sqlite3.Error:
            pass

    def domains(self, limit: int = 2000) -> List[DomainSummary]:
        """Сводка по адресам, самые свежие вверху: программы, счётчик, времена."""
        if self.db is None:
            return []
        try:
            with self.lock:
                rows = self.db.execute(
                    "SELECT process, domain, first_seen, last_seen, hits "
                    "FROM destinations ORDER BY last_seen DESC LIMIT ?",
                    (int(limit) * 8,))          # на домен бывает несколько программ
        except sqlite3.Error:
            return []
        order: List[str] = []
        by_domain = {}
        for row in rows:
            domain = row["domain"]
            if domain not in by_domain:
                by_domain[domain] = DomainSummary(domain=domain,
                                                  first_seen=row["first_seen"],
                                                  last_seen=row["last_seen"])
                order.append(domain)
            item = by_domain[domain]
            item.processes.append(row["process"])
            item.hits += int(row["hits"])
            item.first_seen = min(item.first_seen, row["first_seen"])
            item.last_seen = max(item.last_seen, row["last_seen"])
        result = [by_domain[domain] for domain in order][:limit]
        result.sort(key=lambda item: (-item.last_seen, item.domain))
        return result

    def domain_summary(self, domain: str) -> Optional[DomainSummary]:
        """Сводка по одному домену — для карточки адреса."""
        if self.db is None:
            return None
        try:
            with self.lock:
                rows = self.db.execute(
                    "SELECT process, first_seen, last_seen, hits FROM destinations "
                    "WHERE domain = ?", (domain,)).fetchall()
        except sqlite3.Error:
            return None
        if not rows:
            return None
        item = DomainSummary(domain=domain, first_seen=rows[0]["first_seen"],
                             last_seen=rows[0]["last_seen"])
        for row in rows:
            item.processes.append(row["process"])
            item.hits += int(row["hits"])
            item.first_seen = min(item.first_seen, row["first_seen"])
            item.last_seen = max(item.last_seen, row["last_seen"])
        return item
