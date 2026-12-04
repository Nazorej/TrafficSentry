# -*- coding: utf-8 -*-
"""Имена адресов из системного кэша DNS — главный источник имён в Windows.

Когда программа ходит на сайт, система сначала спрашивает у DNS имя сайта и
запоминает ответ: «youtube.com — это 142.250.185.78». Программа читает этот
кэш целиком и подставляет имена к соединениям — ничего настраивать не нужно,
имена появляются сами. Кэш спрашивается у Windows напрямую, через её же
библиотеку dnsapi.dll: PowerShell и другие программы не запускаются вовсе.
Запасной путь на случай экзотической сборки — «ipconfig /displaydns».

Кэш знает и цепочки псевдонимов: «www.example.com — это example.netlify.app,
а тот — 1.2.3.4». Соединение идёт на адрес, а человеку показывается корень
цепочки — то имя, которое спрашивала программа.
"""

from __future__ import annotations

import ctypes
import logging
import socket
import subprocess
import sys
from ctypes import wintypes
from typing import Dict, List, Optional, Tuple

from .net import normalize_host, tidy_ip

log = logging.getLogger(__name__)

IPCONFIG_TIMEOUT = 25            # ipconfig бывает задумчив при первом запуске
TYPE_A, TYPE_CNAME, TYPE_AAAA = 1, 5, 28

DNS_QUERY_CACHE_ONLY = 0x10     # DnsQuery: спросить только кэш, в сеть не ходить
DNS_FREE_FLAT = 0               # DnsFree: отпустить таблицу целиком, одним куском
DNS_FREE_RECORD_LIST = 1        # DnsRecordListFree: отпустить список записей

# ipconfig — единственный внешний запуск, и тот запасной, поэтому без своего
# окна консоли: у программы консоли нет (pythonw), а мелькающее каждые
# несколько секунд чёрное окно бросалось бы в глаза. Флаг есть только в
# Windows, в других системах — ноль.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class _CacheEntry(ctypes.Structure):
    """Строка оглавления кэша (DNS_CACHE_ENTRY): имя и тип записи.

    Самих данных в оглавлении нет — по имени и типу их отдаёт DnsQuery.
    Строки связаны указателем next, как бусы.
    """


_CacheEntry._fields_ = [
    ("next", ctypes.POINTER(_CacheEntry)),
    ("name", ctypes.c_wchar_p),
    ("wtype", ctypes.c_uint16),
    ("length", ctypes.c_uint16),
    ("flags", ctypes.c_uint32),
]


class _RecordData(ctypes.Union):
    """Данные записи: адрес — байтами, у псевдонима — имя, на которое он смотрит."""

    _fields_ = [("bytes", ctypes.c_ubyte * 16),    # адрес IPv4 или IPv6
                ("cname", ctypes.c_wchar_p)]        # на кого ссылается псевдоним


class _CacheRecord(ctypes.Structure):
    """Запись кэша (DNS_RECORD): тип, время жизни и сами данные."""


_CacheRecord._fields_ = [
    ("next", ctypes.POINTER(_CacheRecord)),
    ("name", ctypes.c_wchar_p),
    ("wtype", ctypes.c_uint16),
    ("length", ctypes.c_uint16),
    ("flags", ctypes.c_uint32),
    ("ttl", ctypes.c_uint32),
    ("reserved", ctypes.c_uint32),
    ("data", _RecordData),
]


def _record_value(record: _CacheRecord) -> str:
    """Что стоит в записи: адрес или имя, на которое ссылается псевдоним."""
    if record.wtype == TYPE_A:
        return socket.inet_ntop(socket.AF_INET, bytes(record.data.bytes)[:4])
    if record.wtype == TYPE_AAAA:
        return socket.inet_ntop(socket.AF_INET6, bytes(record.data.bytes))
    if record.wtype == TYPE_CNAME:
        return normalize_host(record.data.cname or "")
    return ""


_dnsapi_dll: Optional[ctypes.CDLL] = None    # загружается один раз за программу


def _dnsapi() -> ctypes.CDLL:
    """dnsapi.dll с настроенными типами аргументов всех вызовов."""
    global _dnsapi_dll
    if _dnsapi_dll is None:
        api = ctypes.WinDLL("dnsapi")
        api.DnsGetCacheDataTable.argtypes = [
            ctypes.POINTER(ctypes.POINTER(_CacheEntry))]
        api.DnsGetCacheDataTable.restype = wintypes.BOOL
        api.DnsQuery_W.argtypes = [
            wintypes.LPCWSTR, wintypes.WORD, wintypes.DWORD, ctypes.c_void_p,
            ctypes.POINTER(ctypes.POINTER(_CacheRecord)), ctypes.c_void_p]
        api.DnsQuery_W.restype = wintypes.LONG    # код ошибки: ноль — хорошо
        api.DnsRecordListFree.argtypes = [
            ctypes.POINTER(_CacheRecord), wintypes.INT]
        api.DnsRecordListFree.restype = None
        api.DnsFree.argtypes = [ctypes.c_void_p, wintypes.INT]
        api.DnsFree.restype = None
        _dnsapi_dll = api
    return _dnsapi_dll


def _cached_records(name: str, wtype: int) -> List[Tuple[str, int, str, float]]:
    """Записи одного имени — без сети, у самого кэша и спрашиваем.

    Ответ бывает списком (у имени несколько адресов) — забираем все и сразу
    отпускаем, как положено по правилам DnsQuery.
    """
    api = _dnsapi()
    result = ctypes.POINTER(_CacheRecord)()
    status = api.DnsQuery_W(name, wtype, DNS_QUERY_CACHE_ONLY, None,
                            ctypes.byref(result), None)
    if status != 0 or not result:
        return []                      # записи уже нет — время вышло
    try:
        found: List[Tuple[str, int, str, float]] = []
        node = result
        while node:
            record = node.contents
            node = record.next
            value = _record_value(record)
            if value:
                found.append((name, record.wtype, value, float(record.ttl)))
        return found
    finally:
        api.DnsRecordListFree(result, DNS_FREE_RECORD_LIST)


def _dnsapi_records() -> Optional[List[Tuple[str, int, str, float]]]:
    """Прочитать кэш DNS напрямую из Windows — без PowerShell и процессов.

    DnsGetCacheDataTable отдаёт оглавление кэша — какие имена в нём стоят, а
    DnsQuery с флагом «только кэш» — сами записи: адрес или псевдоним и время
    жизни. Это те же данные, что показывают Get-DnsClientCache и «ipconfig
    /displaydns». None — спросить кэш не вышло.
    """
    if sys.platform != "win32":
        return None
    try:
        api = _dnsapi()
        table = ctypes.POINTER(_CacheEntry)()
        if not api.DnsGetCacheDataTable(ctypes.byref(table)):
            return None
        records: List[Tuple[str, int, str, float]] = []
        try:
            entry = table
            while entry:
                name = normalize_host(entry.contents.name or "")
                wtype = entry.contents.wtype
                entry = entry.contents.next
                if not name or wtype not in (TYPE_A, TYPE_CNAME, TYPE_AAAA):
                    continue
                records.extend(_cached_records(name, wtype))
        finally:
            api.DnsFree(ctypes.cast(table, ctypes.c_void_p), DNS_FREE_FLAT)
        return records
    except Exception as exc:       # чужая библиотека: любое недоразумение не смертельно
        log.info("Кэш DNS не прочитался: %s", exc)
        return None


def parse_ipconfig(text: str) -> List[Tuple[str, int, str, float]]:
    """Ответ «ipconfig /displaydns» -> тот же список записей.

    Вывод бывает русским и английским, поэтому надписи не разбираются вовсе:
    запись — это блок строк между пустыми, в первой строке имя, во второй
    тип (1, 5, 28), а адрес — единственное число из четырёх точек в блоке.
    """
    records: List[Tuple[str, int, str, float]] = []
    blocks = text.replace("\r\n", "\n").split("\n\n")
    for block in blocks:
        lines = [line for line in block.split("\n") if line.strip()]
        if len(lines) < 3:
            continue
        name = normalize_host(lines[0].split()[-1] if lines[0].split() else "")
        if not name:
            continue
        try:
            rtype = int(lines[1].split()[-1])
        except ValueError:
            continue
        if rtype == TYPE_CNAME:
            value = normalize_host(lines[-1].split()[-1] if lines[-1].split() else "")
            if value and value != name:
                records.append((name, rtype, value, 0))
        else:
            for line in lines[2:]:
                token = line.split()[-1] if line.split() else ""
                if _is_ip(token):
                    records.append((name, rtype, tidy_ip(token), 0))
    return records


def _is_ip(token: str) -> bool:
    import ipaddress

    try:
        ipaddress.ip_address(token)
    except ValueError:
        return False
    return True


class DnsView:
    """Снимок кэша DNS: по адресу находит имя, которым программа его звала."""

    def __init__(self):
        self.source = ""              # чем спрашивали: кэш DNS / ipconfig / перехват
        self.error = ""               # последняя ошибка опроса — пусто, если всё хорошо
        self.count = 0                # сколько записей в последнем снимке
        self._cname: Dict[str, Tuple[str, float]] = {}    # имя -> (на кого указывает, ttl)
        self._ips: Dict[str, List[str]] = {}              # имя -> [адреса]
        self._ttl: Dict[str, float] = {}                  # имя -> ttl
        self._by_ip: Dict[str, List[str]] = {}             # адрес -> [имена]

    # --- опрос ---------------------------------------------------------------

    def refresh(self) -> None:
        """Перечитать системный кэш DNS (только в Windows)."""
        if sys.platform != "win32":
            return
        records = _dnsapi_records()
        if records is None:            # напрямую не вышло — спрашиваем ipconfig
            try:
                records = parse_ipconfig(self._run_ipconfig())
                source = "ipconfig /displaydns"
            except (OSError, subprocess.SubprocessError) as exc:
                self.error = f"кэш DNS не прочитан: {exc}"
                log.warning("кэш DNS не прочитан: %s", exc)
                return
        else:
            source = "dnsapi.dll"
        self._reset()
        self._apply(records)
        self.source, self.error = source, ""

    def _reset(self) -> None:
        """Прошлый снимок кэша больше не действителен — записи живут секунды."""
        self._cname.clear()
        self._ips.clear()
        self._ttl.clear()
        self._by_ip.clear()
        self.count = 0

    @staticmethod
    def _run_ipconfig() -> str:
        out = subprocess.run(["ipconfig", "/displaydns"], capture_output=True,
                             timeout=IPCONFIG_TIMEOUT, creationflags=_NO_WINDOW)
        if out.returncode != 0:
            raise subprocess.CalledProcessError(out.returncode, "ipconfig")
        return out.stdout.decode("utf-8", errors="replace")

    # --- данные ---------------------------------------------------------------

    def apply_records(self, records: List[Tuple[str, int, str, float]]) -> None:
        """Добавить записи, пойманные перехватчиком (ответы DNS из пакетов)."""
        self._apply(records)
        if not self.source:
            self.source = "перехват DNS-ответов"

    def _apply(self, records: List[Tuple[str, int, str, float]]) -> None:
        count = 0
        for name, rtype, value, ttl in records:
            if not name or not value:
                continue
            if rtype != TYPE_CNAME:
                value = tidy_ip(value)   # адрес из любого источника ищется одинаково
            self._ttl[name] = max(self._ttl.get(name, 0), ttl)
            if rtype == TYPE_CNAME:
                self._cname[name] = (value, ttl)
                count += 1
            elif value not in self._ips.setdefault(name, []):
                self._ips[name].append(value)
                count += 1
        if count:
            self.count += count
            self._rebuild()

    def _rebuild(self) -> None:
        """Индекс «адрес -> имена» — по нему соединение находит своё имя."""
        by_ip: Dict[str, List[str]] = {}
        for name, ips in self._ips.items():
            for ip in ips:
                by_ip.setdefault(ip, []).append(name)
        self._by_ip = by_ip

    # --- поиск ----------------------------------------------------------------

    def host_for(self, ip: str) -> Optional[str]:
        """Имя для адреса или None, если кэш его не знает.

        У одного адреса может быть несколько имён (так бывает у больших
        сайтов) — берётся имя с самым свежим ответом, а из цепочки
        псевдонимов вытаскивается корень: соединение шло на «www.сайт.ru»,
        а не на «srv453.cdn-something.net».
        """
        names = self._by_ip.get(ip.lower())
        if not names:
            return None
        roots = {self._root(name) for name in names}
        return sorted(roots, key=lambda name: (-self._ttl.get(name, 0), len(name), name))[0]

    def _root(self, name: str) -> str:
        """Корень цепочки псевдонимов: «www» -> «сайт» -> адрес."""
        seen = {name}
        while True:
            parent = None
            best = -1.0
            for source, (target, ttl) in self._cname.items():
                if target == name and source not in seen:
                    score = ttl + 1        # из нескольких псевдонимов — самый свежий
                    if score > best:
                        parent, best = source, score
            if parent is None or parent in seen:
                return name
            name = parent
            seen.add(name)
