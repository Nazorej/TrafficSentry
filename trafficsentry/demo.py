# -*- coding: utf-8 -*-
"""Демонстрационный интернет: выдуманный компьютер с настоящими программами.

Нужен для режима --demo (посмотреть программу без трафика) и для снимка
экрана в README. Сколько раз ни запускай демо, настоящие база и настройки
не задеваются.
"""

from __future__ import annotations

import time
from typing import List, Optional, Tuple

from .core.collector import BaseEngine
from .core.models import Sighting
from .core.store import Store

# (программа, домен, адрес, порт, вид, соединений, с какого шага, до какого шага,
#  полный адрес, если он был виден)
Entry = Tuple[str, str, str, int, str, int, int, Optional[int], str]

# Адреса выдуманные, программы и домены — те, что встречаются в жизни. pip
# появляется на третьем опросе и уходит на пятом, Notepad++ появляется позже
# всех: у него нет истории, поэтому в журнале он будет «впервые за всё время».
# У двух строк имени нет: у Discord это IPv4, у chrome — IPv6 (браузер спросил
# имя в обход системы, DoH) — такие строки показываются серым адресом.
DEMO: List[Entry] = [
    ("chrome.exe", "youtube.com", "142.250.185.78", 443, "HTTPS", 4, 1, None, ""),
    ("chrome.exe", "googlevideo.com", "74.125.205.91", 443, "QUIC", 5, 1, None, ""),
    ("chrome.exe", "2a00:1450:4017:80b::200e", "2a00:1450:4017:80b::200e", 443,
     "HTTPS", 2, 1, None, ""),
    ("chrome.exe", "mtalk.google.com", "74.125.205.188", 5228, "TCP 5228", 1, 1, None, ""),
    ("msedge.exe", "edge.microsoft.com", "13.107.42.16", 443, "HTTPS", 2, 1, None, ""),
    ("msedge.exe", "www.bing.com", "13.107.21.200", 443, "HTTPS", 1, 1, None, ""),
    ("svchost.exe", "settings-win.data.microsoft.com", "52.165.17.29", 443, "HTTPS", 2, 1, None, ""),
    ("svchost.exe", "ctldl.windowsupdate.com", "88.255.63.116", 80, "HTTP", 1, 1, None, ""),
    ("Discord.exe", "gateway.discord.gg", "162.159.128.233", 443, "HTTPS", 1, 1, None, ""),
    ("Discord.exe", "162.159.130.234", "162.159.130.234", 56028, "UDP 56028", 1, 1, None, ""),
    ("Telegram.exe", "t.me", "149.154.167.51", 443, "HTTPS", 2, 2, None, ""),
    ("steam.exe", "cdn.akamai.steamstatic.com", "184.84.112.116", 443, "HTTPS", 3, 2, None, ""),
    ("vlc.exe", "get.videolan.org", "82.65.209.24", 80, "HTTP", 1, 2, 4,
     "http://get.videolan.org/vlc/3.0.21/win64/vlc-3.0.21-win64.exe"),
    ("python.exe", "pypi.org", "151.101.0.223", 443, "HTTPS", 1, 3, 5, ""),
    ("python.exe", "files.pythonhosted.org", "151.101.193.63", 443, "HTTPS", 2, 3, 5, ""),
    ("Notepad++.exe", "notepad-plus-plus.org", "91.121.79.19", 443, "HTTPS", 1, 3, None, ""),
]


def present(step: int) -> List[Entry]:
    """Что в сети на N-м опросе: между опросами жизнь за компьютером идёт."""
    return [entry for entry in DEMO
            if entry[6] <= step and (entry[7] is None or step < entry[7])]


class DemoEngine(BaseEngine):
    """Ведёт себя как настоящий монитор: те же отчёты, выдуманный интернет."""

    def __init__(self, store: Store, interval, *, on_report):
        super().__init__(store, interval, on_report=on_report)
        self.step = 0

    def gather(self, now: float) -> List[Sighting]:
        self.step += 1
        return [Sighting(process=process, host=host, ip=ip, port=port,
                         kind=kind, url=url, active=active)
                for process, host, ip, port, kind, active, _from, _to, url
                in present(self.step)]

    def sources(self) -> List[str]:
        return ["Соединения: psutil (демонстрация: выдуманный интернет)",
                "Имена: выдуманные — без кэша DNS и перехвата"]


def seed(store: Store, now: Optional[float] = None) -> None:
    """Наполняет пустую базу двухнедельной историей — чтобы журнал и сводка
    не были пустыми при первом взгляде."""
    if not store.ok or store.domains(limit=1) or store.events(limit=1):
        return
    now = time.time() if now is None else now
    day, hour = 86400, 3600
    history: List[Entry] = [entry for entry in DEMO if entry[6] <= 2]
    for index, entry in enumerate(history):
        process, domain = entry[0], entry[1]
        first = now - (4 + index % 11) * day - index % 5 * hour
        last = now - index % 6 * hour - index % 7 * 60
        hits = 4 + index * 7 % 90
        store.touch([(process, domain, first, 1)])          # first_seen не двигается
        store.touch([(process, domain, last, hits - 1)])
        store.add_event("seen", process, domain, entry[2], entry[3], ts=first)
        if entry[8]:
            store.add_event("url", process, domain, entry[2], entry[3],
                            detail=entry[8], ts=last - 3 * hour)
