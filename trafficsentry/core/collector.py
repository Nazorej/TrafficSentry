# -*- coding: utf-8 -*-
"""Мониторинг: снимки соединений -> имена адресов -> таблица «Куда идёт» и журнал.

Всё собирается в отдельном потоке; окно получает готовые строки и само ничего
не опрашивает. Каждый опрос делает одно и то же:

1. спросить у системы список соединений (psutil);
2. собрать находки перехвата: имена TLS-серверов, адреса HTTP, ответы DNS;
3. превратить адреса в имена: перехват -> кэш DNS -> обратный DNS -> адрес;
4. слить обращения в строки таблицы и записать новое в журнал.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
import traceback
from typing import Callable, Dict, List, Optional, Tuple

from . import connections
from .dnsview import DnsView
from .models import Conn, EngineReport, Sighting, Target
from .net import kind_for_port, normalize_host
from .ptr import ReverseDns
from .sniffer import Sniffer, SnifferFeed
from .store import Store

log = logging.getLogger(__name__)

DEFAULT_INTERVAL = 2             # секунды между опросами
DNS_EVERY = 5.0                  # кэш DNS меняется редко — чаще незачем
LIVE_WINDOW = 600.0              # сколько секунд строка живёт на вкладке «Куда идёт»
MAX_LIVE_ROWS = 2000             # и не больше этого числа строк


def http_url(host: str, target: str) -> str:
    """Полный адрес из HTTP-запроса: имя сервера и путь вместе."""
    if target.startswith("http://") or target.startswith("https://"):
        return target
    return f"http://{host}{target}"


class NameBook:
    """Ищет имя адреса: перехват -> кэш DNS -> обратный DNS -> сам адрес.

    Перехват знает имя для конкретного соединения — это точнее всех; кэш DNS
    знает имя для адреса; обратный DNS спрашивает у самого адреса и отвечает
    медленно. Всё, что нашлось, живёт в этой книге, пока не устареет.
    """

    TTL = 600.0                  # десять минут — дольше, чем живёт соединение

    def __init__(self, dns: DnsView, ptr: Optional[ReverseDns] = None):
        self.dns = dns
        self.ptr = ptr
        self._tls: Dict[Tuple[int, str, int], Tuple[str, float]] = {}
        self._http: Dict[Tuple[int, str, int], Tuple[str, str, float]] = {}

    def note_tls(self, lport: int, rip: str, rport: int, name: str, now: float) -> None:
        """Перехвачено имя TLS-сервера для соединения (лпорт, адрес, порт)."""
        self._tls[(lport, rip, rport)] = (normalize_host(name), now)

    def note_http(self, lport: int, rip: str, rport: int,
                  host: str, target: str, now: float) -> None:
        """Перехвачен HTTP-запрос: у соединения есть и имя, и полный адрес."""
        self._http[(lport, rip, rport)] = (normalize_host(host), http_url(host, target), now)

    def expire(self, now: float) -> None:
        for book in (self._tls, self._http):
            stale = [key for key, entry in book.items() if now - entry[-1] > self.TTL]
            for key in stale:
                book.pop(key, None)

    def lookup(self, conn: Conn, now: float = 0.0) -> Tuple[str, str]:
        """(имя адреса, полный адрес); имени нет — сам адрес и пустой полный адрес."""
        key = (conn.lport, conn.rip, conn.rport)
        http = self._http.get(key)
        if http is not None:
            return http[0], http[1]
        tls = self._tls.get(key)
        if tls is not None:
            return tls[0], ""
        host = self.dns.host_for(conn.rip)
        if host:
            return host, ""
        if self.ptr is not None:
            host = self.ptr.host_for(conn.rip)
            if host:
                return host, ""
        return conn.rip, ""


def sightings(conns: List[Conn], book: NameBook, now: float) -> List[Sighting]:
    """Соединения + имена -> обращения: то, что попадёт в таблицу и журнал."""
    result = []
    for conn in conns:
        host, url = book.lookup(conn, now)
        result.append(Sighting(
            process=conn.process or "—", host=host, ip=conn.rip,
            port=conn.rport, kind=kind_for_port(conn.proto, conn.rport, url), url=url))
    return result


# === Движок мониторинга =========================================================

class BaseEngine:
    """Общая часть мониторинга: поток, слияние строк, журнал, пауза.

    Чему именно следить, решает наследник: настоящий движок спрашивает
    систему, демонстрационный — выдумывает (так программу можно посмотреть
    без интернета и даже без сети).
    """

    def __init__(self, store: Store, interval: Callable[[], float], *,
                 on_report: Callable[[EngineReport], None],
                 on_fail: Optional[Callable[[str], None]] = None):
        self.store = store
        self._interval = interval
        self._on_report = on_report
        self._on_fail = on_fail or (lambda text: log.error("ошибка мониторинга:\n%s", text))
        self._stop = threading.Event()
        self._wake = threading.Event()       # «Обновить»: опрос, не дожидаясь времени
        self._thread: Optional[threading.Thread] = None
        self._paused = False
        self._rows: Dict[tuple, Target] = {}
        self._seen: set = set()               # что уже писали в журнал в этом сеансе
        self._seen_urls: set = set()

    # --- жизненный цикл ---------------------------------------------------------

    def start(self) -> None:
        """Запустить поток мониторинга; первый опрос — почти сразу."""
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, name="trafficsentry-engine",
                                        daemon=True)
        self._stop.clear()
        self._thread.start()

    def shutdown(self, wait: float = 3.0) -> None:
        """Остановить мониторинг и закрыть базу (не дольше wait секунд)."""
        self._stop.set()
        self._wake.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=wait)
        if thread is None or not thread.is_alive():   # иначе базу закроет конец процесса
            self.store.close()

    def refresh_now(self) -> None:
        """Опросить сразу, не дожидаясь своего часа (работает и на паузе)."""
        self._wake.set()

    def set_paused(self, paused: bool) -> None:
        if self._paused == paused:
            return
        self._paused = paused
        if not paused:
            self._wake.set()                     # вернулись из паузы — опросить сразу

    @property
    def paused(self) -> bool:
        return self._paused

    def _loop(self) -> None:
        while not self._stop.is_set():
            forced = self._wake.wait(max(0.2, self._interval()))
            self._wake.clear()
            if self._stop.is_set():
                break
            if self._paused and not forced:
                continue                          # на паузе опрашивает только «Обновить»
            self._tick()

    # --- один опрос --------------------------------------------------------------

    def _tick(self) -> None:
        now = time.time()
        try:
            sights = self.gather(now)
        except Exception:
            self._on_fail(traceback.format_exc())
            return
        touched = self._merge(sights, now)
        self._prune(now)
        fresh = self._journal(touched, sights, now)
        rows = sorted(self._rows.values(), key=lambda row: (-row.last, row.host, row.process))
        report = EngineReport(rows=rows, sources=self.sources(),
                              active=sum(row.active for row in rows),
                              events=fresh, now=now)
        self._on_report(report)

    def _merge(self, sights: List[Sighting], now: float) -> set:
        """Влить обращения в строки таблицы; возвращает ключи строк этого опроса."""
        for row in self._rows.values():
            row.active = 0                       # прошлый опрос устарел
        touched = set()
        for sight in sights:
            key = (sight.process, sight.host, sight.kind)
            row = self._rows.get(key)
            if row is None:
                row = self._rows[key] = Target(process=sight.process, host=sight.host,
                                               kind=sight.kind)
            row.add(sight, now)
            touched.add(key)
        return touched

    def _prune(self, now: float) -> None:
        """Строки, по которым давно ничего не было, уходят из таблицы — журнал помнит."""
        self._rows = {key: row for key, row in self._rows.items()
                      if now - row.last <= LIVE_WINDOW}
        if len(self._rows) > MAX_LIVE_ROWS:
            keep = sorted(self._rows.values(), key=lambda row: -row.last)[:MAX_LIVE_ROWS]
            self._rows = {row.key: row for row in keep}

    def _journal(self, touched: set, sights: List[Sighting], now: float) -> int:
        """Записать новое в журнал; возвращает, сколько появилось записей.

        В журнал попадает только то, чего не было в этом сеансе: каждое
        обращение программы по новому для неё адресу. Полные адреса HTTP
        пишутся с путём целиком — это то, ради чего и нужен перехват.
        """
        fresh = 0
        touches: List[Tuple[str, str, float, int]] = []
        for key in touched:
            row = self._rows[key]
            if key not in self._seen:
                self._seen.add(key)
                kind = "seen" if self.store.seen_before(row.process, row.host) else "first"
                if self.store.add_event(kind, row.process, row.host,
                                         row.ips[0] if row.ips else "",
                                         row.ports[0] if row.ports else 0, ts=now):
                    fresh += 1
                if kind == "first":
                    log.info("впервые: %s -> %s", row.process, row.host)
            touches.append((row.process, row.host, now, row.active))
        for sight in sights:
            if not sight.url or not sight.url.startswith("http:"):
                continue
            url_key = (sight.process, sight.url)
            if url_key in self._seen_urls:
                continue
            self._seen_urls.add(url_key)
            if self.store.add_event("url", sight.process, sight.host, sight.ip, sight.port,
                                    detail=sight.url, ts=now):
                fresh += 1
        if touches:
            self.store.touch(touches)
        return fresh

    # --- чем наследник отличается --------------------------------------------------

    def gather(self, now: float) -> List[Sighting]:
        """Что происходит в сети прямо сейчас."""
        raise NotImplementedError

    def sources(self) -> List[str]:
        """Чем собирали адреса — показывается в строке состояния."""
        return []


class Engine(BaseEngine):
    """Настоящий мониторинг: система, кэш DNS, обратный DNS и перехват."""

    def __init__(self, store: Store, interval: Callable[[], float],
                 include_local: Callable[[], bool], reverse: Callable[[], bool], *,
                 on_report: Callable[[EngineReport], None],
                 on_fail: Optional[Callable[[str], None]] = None):
        super().__init__(store, interval, on_report=on_report, on_fail=on_fail)
        self._include_local = include_local
        self._reverse = reverse
        self.dns = DnsView()
        self.ptr: Optional[ReverseDns] = None
        self.book = NameBook(self.dns)
        self.feed = SnifferFeed()
        self.sniffer = Sniffer(self.feed)
        self._dns_when = 0.0
        self._unnamed = 0

    def start(self) -> None:
        super().start()
        self.sniffer.start()

    def shutdown(self, wait: float = 3.0) -> None:
        self.sniffer.close()
        ptr, self.ptr = self.ptr, None
        if ptr is not None:
            ptr.shutdown()
        super().shutdown(wait)

    def gather(self, now: float) -> List[Sighting]:
        include_local = self._include_local()
        conns = connections.snapshot(include_local)
        self._unnamed = sum(1 for conn in conns if conn.process == "—" or not conn.process)
        self._drain_sniffer(now)
        if sys.platform == "win32" and now - self._dns_when >= DNS_EVERY:
            self._dns_when = now
            self.dns.refresh()                   # больше нигде в Windows кэш не прочитать
        self.book.ptr = self._ensure_ptr()
        self.book.expire(now)
        return sightings(conns, self.book, now)

    def _drain_sniffer(self, now: float) -> None:
        """Забрать находки перехвата и разложить по своим книгам."""
        dns_records, tls, http = self.feed.drain()
        if dns_records:
            self.dns.apply_records([(name, rtype, value, 0.0)
                                    for name, rtype, value in dns_records])
        for lport, rip, rport, name in tls:
            self.book.note_tls(lport, rip, rport, name, now)
        for lport, rip, rport, method, host, target in http:
            if host:
                self.book.note_http(lport, rip, rport, host, target, now)

    def _ensure_ptr(self) -> Optional[ReverseDns]:
        """Обратный DNS включается и выключается в настройках на ходу."""
        want = self._reverse()
        if want and self.ptr is None:
            self.ptr = ReverseDns()
        elif not want and self.ptr is not None:
            self.ptr.shutdown()
            self.ptr = None
        return self.ptr

    def sources(self) -> List[str]:
        lines = []
        line = "Соединения: psutil"
        if self._unnamed:
            line += f", без имени программы: {self._unnamed}"
        lines.append(line)
        if sys.platform == "win32":
            line = f"Имена: кэш DNS Windows ({self.dns.source})" if self.dns.source \
                else "Имена: кэш DNS Windows"
            if self.dns.error:
                line += f" — {self.dns.error}"
            lines.append(line)
            lines.append("Перехват: в Windows не используется — имена даёт кэш DNS")
        else:
            names = []
            if self.dns.source:
                names.append(self.dns.source)
            if self.ptr is not None:
                names.append("обратный DNS")
            lines.append("Имена: " + (", ".join(names) if names else "только адреса"))
            if self.sniffer.running:
                lines.append(f"Перехват: работает, находок — {self.sniffer.found}")
            else:
                lines.append(f"Перехват выключен — {self.sniffer.error}")
        return lines
