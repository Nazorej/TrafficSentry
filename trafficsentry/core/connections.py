# -*- coding: utf-8 -*-
"""Снимок сетевых соединений: psutil — кто с кем разговаривает прямо сейчас.

Вместе с каждым соединением показывается и его программа: у соединения в
системе записан номер программы (PID), а по нему psutil называет имя.
"""

from __future__ import annotations

import socket
import threading
from typing import Dict, List

import psutil

from . import net
from .models import Conn

# Слушающие порты не показываем: они не про «куда уходит трафик», а про «кто
# слушает порт на этом компьютере». У UDP статуса нет (CONN_NONE) — это не
# пропуск: UDP-соединения показываются наравне с TCP.
_SKIP_STATUS = {psutil.CONN_LISTEN}

_lock = threading.Lock()
_names: Dict[int, str] = {}        # имя программы дорого спрашивать на каждый опрос


def process_name(pid: int) -> str:
    """Имя программы по номеру: спрашиваем один раз и запоминаем.

    Имя может не найтись (программа уже закрылась, чужая программа в Linux
    без прав root) — тогда говорим «PID 1234».
    """
    with _lock:
        known = _names.get(pid)
        if known is not None:
            return known
    try:
        name = psutil.Process(pid).name()
    except (psutil.Error, OSError):
        name = ""
    if not name:
        name = f"PID {pid}" if pid else "—"
    with _lock:
        _names[pid] = name
    return name


def _endpoint(value) -> tuple:
    """(адрес, порт) из psutil: адрес бывает кортежем с именами и пустым кортежем.

    Адрес сразу приводится к короткому виду: «::ffff:1.2.3.4» и нули в IPv6
    в таблице не показываются.
    """
    if not value:
        return "", 0
    ip = getattr(value, "ip", None)
    port = getattr(value, "port", None)
    if ip is None and len(value) >= 1:
        ip = value[0]
    if port is None and len(value) >= 2:
        port = value[1]
    return net.tidy_ip(ip), int(port or 0)


def snapshot(include_local: bool = False) -> List[Conn]:
    """Все интернет-соединения системы одним списком.

    Локальная сеть (192.168.x, 10.x) и разговор компьютера с собой (127.x)
    по умолчанию спрятаны: они не про интернет, и в таблице только мешали бы.
    """
    rows: List[Conn] = []
    for conn in psutil.net_connections(kind="inet"):
        rip, rport = _endpoint(conn.raddr)
        if not rip or conn.status in _SKIP_STATUS:
            continue
        if not include_local and not net.is_internet_ip(rip):
            continue
        rows.append(Conn(
            pid=conn.pid or 0,
            process=process_name(conn.pid) if conn.pid else "—",
            lport=_endpoint(conn.laddr)[1],
            rip=rip,
            rport=rport,
            proto="tcp" if conn.type == socket.SOCK_STREAM else "udp"))
    return rows
