# -*- coding: utf-8 -*-
"""Обратный DNS: запасной способ узнать имя адреса.

Кэш DNS знает только те имена, что система спрашивала сама, — а браузеры
умеют спрашивать DNS в обход системы. Для таких адресов остаётся спросить
у самого адреса: «как тебя зовут?» (обратный DNS, PTR-запись). Спрашивать
приходится по очереди и с таймаутом, поэтому ответы ищут два фоновых
потока, а всё найденное запоминается на полчаса.
"""

from __future__ import annotations

import logging
import queue
import socket
import threading
import time
from typing import Callable, Dict, Optional, Tuple

log = logging.getLogger(__name__)

POSITIVE_TTL = 30 * 60              # найденное имя верно довольно долго
NEGATIVE_TTL = 10 * 60             # «имени нет» тоже запоминаем — не дёргать зря
MAX_QUEUE = 2000                    # больше и не пытаемся: адресов миллионы


def _resolve(ip: str) -> Optional[str]:
    """Спросить имя у адреса (блокируется на секунды — звать только из потока)."""
    try:
        return socket.gethostbyaddr(ip)[0].lower()
    except (socket.herror, socket.gaierror, OSError, UnicodeError) as exc:
        log.debug("обратный DNS для %s не ответил: %s", ip, exc)
        return None


class ReverseDns:
    """Медленные имена адресов — в фоне и с кэшем."""

    def __init__(self, resolver: Callable[[str], Optional[str]] = _resolve,
                 workers: int = 2):
        self._resolver = resolver
        self._cache: Dict[str, Tuple[Optional[str], float]] = {}   # адрес -> (имя, когда)
        self._pending: set = set()
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._stop = threading.Event()
        self._threads = []
        for _ in range(max(0, workers)):              # workers=0 — только в тестах
            thread = threading.Thread(target=self._worker, name="trafficsentry-ptr",
                                      daemon=True)
            thread.start()
            self._threads.append(thread)

    def host_for(self, ip: str) -> Optional[str]:
        """Имя адреса из кэша; если имя ещё не искали — поищут фоновые потоки."""
        key = ip.lower()
        hit = self._cache.get(key)
        if hit is None:
            self._enqueue(key)
            return None
        name, when = hit
        if time.monotonic() - when >= (POSITIVE_TTL if name else NEGATIVE_TTL):
            self._cache.pop(key, None)      # просрочилось — ищем заново
            self._enqueue(key)
            return None
        return name

    def _enqueue(self, key: str) -> None:
        if key in self._pending or self._queue.qsize() >= MAX_QUEUE:
            return
        self._pending.add(key)
        self._queue.put(key)

    def process_pending(self, limit: int = 0) -> int:
        """Разобрать очередь поиска (используется тестами и фоновыми потоками)."""
        done = 0
        while limit <= 0 or done < limit:
            try:
                ip = self._queue.get_nowait()
            except queue.Empty:
                return done
            self._pending.discard(ip)
            self._cache[ip] = (self._ask(ip), time.monotonic())
            done += 1
        return done

    def _ask(self, ip: str) -> Optional[str]:
        """Спросить имя; ответивший ошибкой значит «имени нет»."""
        try:
            name = self._resolver(ip)
        except Exception as exc:
            log.debug("обратный DNS для %s не ответил: %s", ip, exc)
            return None
        return str(name).lower() if name else None

    def _worker(self) -> None:
        while not self._stop.is_set():
            try:
                ip = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            self._pending.discard(ip)
            self._cache[ip] = (self._ask(ip), time.monotonic())

    def shutdown(self, wait: float = 1.0) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=wait)
        self._threads = []
