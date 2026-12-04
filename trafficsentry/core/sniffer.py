# -*- coding: utf-8 -*-
"""Перехват пакетов: ответы DNS, имена TLS-серверов (SNI) и адреса HTTP.

Перехват работает только в Linux и только с правами root: чужие пакеты
система без прав не отдаёт. Зато перехват видит то, чего нет в системном
кэше DNS: имя сервера, названное самим TLS-соединением, и полный адрес
HTTP-запроса — вместе с путём и параметрами, как в старых логах прокси.

В Windows и macOS перехвата нет — там имена адресов берутся из кэша DNS
(Windows) и обратного DNS. Драйверы и библиотеки перехвата (Npcap и
подобные) не требуются нигде: программа рассчитана работать из коробки.
"""

from __future__ import annotations

import collections
import logging
import socket
import struct
import threading
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import psutil

from .net import tidy_ip

log = logging.getLogger(__name__)

ETH_P_ALL = 0x0003
ETHERTYPE_IPV4, ETHERTYPE_IPV6 = 0x0800, 0x86DD
PROTO_TCP, PROTO_UDP = 6, 17

# Каким бывает первая строка HTTP-запроса.
_METHODS = (b"GET ", b"POST ", b"PUT ", b"HEAD ", b"DELETE ", b"OPTIONS ", b"PATCH ")


# === Разбор сообщений ==========================================================

def _read_name(data: bytes, offset: int) -> Tuple[Optional[str], int]:
    """Читает имя из DNS-сообщения; возвращает (имя, смещение после имени).

    Имя собирается из меток-кусков, а чтобы сообщение не раздувалось, метки
    могут ссылаться указателем на уже записанное выше. Возвращается конец
    имени в том месте, где оно встретилось на этот раз, — ответы ссылаются
    указателем на имя из вопроса.
    """
    labels: List[str] = []
    end: Optional[int] = None
    steps = 0
    while True:
        if offset >= len(data) or offset < 0:
            return None, offset
        length = data[offset]
        if length == 0:
            offset += 1
            if end is None:
                end = offset
            break
        if length & 0xC0 == 0xC0:                   # указатель на уже записанное
            if offset + 1 >= len(data):
                return None, offset
            if end is None:
                end = offset + 2
            offset = ((length & 0x3F) << 8) | data[offset + 1]
        elif length & 0xC0:
            return None, offset                    # зарезервировано — пакет повреждён
        else:
            if offset + 1 + length > len(data):
                return None, offset
            labels.append(data[offset + 1: offset + 1 + length].decode("ascii", "replace"))
            offset += 1 + length
        steps += 1
        if steps > 128:                            # защита от порочного круга
            return None, offset
    return ".".join(labels), end if end is not None else offset


@dataclass
class DnsMessage:
    """Разобранное DNS-сообщение: вопросы и ответы."""

    questions: List[str] = field(default_factory=list)
    answers: List[Tuple[str, int, str]] = field(default_factory=list)   # (имя, тип, данные)


def parse_dns_message(payload: bytes) -> Optional[DnsMessage]:
    """Разбирает DNS-сообщение; повреждённое — разбирает насколько хватило."""
    if len(payload) < 12:
        return None
    _ident, _flags, qdcount, ancount = struct.unpack_from(">4H", payload, 0)
    message = DnsMessage()
    offset = 12
    for _ in range(qdcount):
        name, offset = _read_name(payload, offset)
        if name is None or offset + 4 > len(payload):
            break
        message.questions.append(name)
        offset += 4                                # тип и класс вопроса
    for _ in range(ancount):
        name, offset = _read_name(payload, offset)
        if name is None or offset + 10 > len(payload):
            break
        rtype, _rclass, _ttl, rdlength = struct.unpack_from(">HHIH", payload, offset)
        offset += 10
        if offset + rdlength > len(payload):
            break
        rstart = offset
        rdata = payload[offset: offset + rdlength]
        offset += rdlength
        if rtype == 1 and rdlength == 4:            # A — адрес IPv4
            value = ".".join(str(b) for b in rdata)
        elif rtype == 28 and rdlength == 16:        # AAAA — адрес IPv6
            try:
                value = tidy_ip(socket.inet_ntop(socket.AF_INET6, rdata))
            except (OSError, ValueError):
                value = ""
        elif rtype == 5:                            # CNAME — псевдоним
            value = _read_name(payload, rstart)[0] or ""
        else:
            value = ""
        if value:
            message.answers.append((name, rtype, value))
    return message


def parse_sni(payload: bytes) -> Optional[str]:
    """Имя сервера из TLS ClientHello (SNI).

    Первые пакеты HTTPS-соединения не зашифрованы: клиент называет сервер,
    к которому идёт, — и это имя видит каждый на пути пакета, включая нашу
    программу. В отличие от полного адреса HTTP, путь и параметры HTTPS
    зашифрованы — их без согласия не увидеть, и это правильно.
    """
    if len(payload) < 43 or payload[0] != 0x16 or payload[1] != 0x03:
        return None
    offset = 5                                     # запись: тип, версия, длина
    if payload[offset] != 0x01:                     # рукопожатие: ClientHello
        return None
    offset += 4                                     # тип и длина рукопожатия
    if offset + 35 > len(payload):                  # версия, random, длина session id
        return None
    offset += 2 + 32
    offset += 1 + payload[offset]                   # session id
    if offset + 2 > len(payload):                   # шифры
        return None
    offset += 2 + ((payload[offset] << 8) | payload[offset + 1])
    if offset >= len(payload):                      # сжатие
        return None
    offset += 1 + payload[offset]
    if offset + 2 > len(payload):                   # блок расширений
        return None
    end = min(offset + 2 + ((payload[offset] << 8) | payload[offset + 1]), len(payload))
    offset += 2
    while offset + 4 <= end:
        ext_type = (payload[offset] << 8) | payload[offset + 1]
        ext_len = (payload[offset + 2] << 8) | payload[offset + 3]
        offset += 4
        if ext_type == 0x0000 and offset + 5 <= len(payload):   # само имя сервера
            name_type = payload[offset + 2]
            name_len = (payload[offset + 3] << 8) | payload[offset + 4]
            if name_type == 0 and offset + 5 + name_len <= len(payload):
                try:
                    return payload[offset + 5: offset + 5 + name_len].decode("ascii").lower()
                except UnicodeDecodeError:
                    return None
        offset += ext_len
    return None


def parse_http_request(payload: bytes) -> Optional[Tuple[str, str, str]]:
    """HTTP-запрос из пакета: (метод, имя сервера, путь)."""
    for method in _METHODS:
        if payload.startswith(method):
            break
    else:
        return None
    head = payload.split(b"\r\n\r\n", 1)[0]
    try:
        text = head.decode("iso-8859-1")
    except UnicodeDecodeError:
        return None
    lines = text.split("\r\n")
    parts = lines[0].split(" ")
    if len(parts) < 3:
        return None
    host = ""
    for line in lines[1:]:
        name, sep, value = line.partition(":")
        if sep and name.strip().lower() == "host":
            host = value.strip()
            break
    return parts[0], host, parts[1]


# === Перехватчик ===============================================================

@dataclass
class SnifferFeed:
    """Находки перехватчика; сборщик забирает их при каждом опросе."""

    dns: collections.deque = field(default_factory=collections.deque)    # ответы DNS
    tls: collections.deque = field(default_factory=collections.deque)    # (лпорт, адрес, порт, имя)
    http: collections.deque = field(default_factory=collections.deque)   # (лпорт, адрес, порт, метод, имя, путь)

    def drain(self) -> Tuple[list, list, list]:
        dns, tls, http = list(self.dns), list(self.tls), list(self.http)
        self.dns.clear()
        self.tls.clear()
        self.http.clear()
        return dns, tls, http


class Sniffer:
    """Слушает сетевой адаптер в отдельном потоке (Linux, права root)."""

    def __init__(self, feed: SnifferFeed):
        self.feed = feed
        self.error = ""               # почему перехват не работает — пусто, если работает
        self.found = 0                # сколько находок перехвачено — для строки состояния
        self._sock: Optional[socket.socket] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._local_ips = set()
        self._local_when = 0.0

    def available(self) -> Tuple[bool, str]:
        """Можно ли перехватывать пакеты в этой системе."""
        if not hasattr(socket, "AF_PACKET"):
            return False, "перехват пакетов возможен только в Linux"
        try:
            probe = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ALL))
        except PermissionError:
            return False, "нет прав: перехват работает от root (sudo)"
        except OSError as exc:
            return False, f"перехват не открылся: {exc}"
        probe.close()
        return True, ""

    def start(self) -> bool:
        ok, why = self.available()
        if not ok:
            self.error = why
            log.info("перехват выключен: %s", why)
            return False
        try:
            self._sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW,
                                       socket.htons(ETH_P_ALL))
            self._sock.settimeout(0.4)              # чтобы поток можно было остановить
        except OSError as exc:
            self.error = f"перехват не открылся: {exc}"
            return False
        self._thread = threading.Thread(target=self._run, name="trafficsentry-sniff",
                                        daemon=True)
        self._thread.start()
        log.info("перехват пакетов запущен")
        return True

    def close(self) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=1.5)
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    @property
    def running(self) -> bool:
        """Работает ли поток перехвата."""
        return self._thread is not None and self._thread.is_alive()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                frame = self._sock.recv(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self._handle(frame, time.monotonic())
            except Exception:                        # испорченный пакет не должен ронять поток
                log.debug("пакет не разобран", exc_info=True)

    # --- адреса этого компьютера -----------------------------------------------

    def _refresh_local(self, now: float) -> None:
        """Свои адреса: без них не отличить уходящий пакет от входящего."""
        if now - self._local_when < 30.0 or self._sock is None:
            return
        ips = set()
        try:
            for addresses in psutil.net_if_addrs().values():
                for address in addresses:
                    ips.add(address.address.split("%")[0].lower())
        except OSError:
            return
        if ips:
            self._local_ips = ips
            self._local_when = now

    # --- разбор пакета -----------------------------------------------------------

    def _handle(self, frame: bytes, now: float) -> None:
        self._refresh_local(now)
        if len(frame) < 34:
            return
        ether = (frame[12] << 8) | frame[13]
        if ether == ETHERTYPE_IPV4:
            ihl = (frame[14] & 0x0F) * 4
            if ihl < 20 or len(frame) < 14 + ihl:
                return
            proto = frame[23]
            src = ".".join(str(b) for b in frame[26:30])
            dst = ".".join(str(b) for b in frame[30:34])
            transport = 14 + ihl
        elif ether == ETHERTYPE_IPV6:
            if len(frame) < 14 + 40:
                return
            proto = frame[20]
            try:
                src = socket.inet_ntop(socket.AF_INET6, frame[22:38]).lower()
                dst = tidy_ip(socket.inet_ntop(socket.AF_INET6, frame[38:54]))
            except (OSError, ValueError):
                return
            transport = 14 + 40
            walk = 0
            while proto in (0, 43, 60) and walk < 4:      # hop-by-hop, маршрутизация, доп. опции
                if len(frame) < transport + 2:
                    return
                proto, transport = frame[transport], transport + (frame[transport + 1] + 1) * 8
                walk += 1
            if proto == 44:                              # фрагмент — пропускаем, случай редкий
                return
        else:
            return
        if proto not in (PROTO_TCP, PROTO_UDP):
            return
        outgoing = (src in self._local_ips) and (dst not in self._local_ips)
        if len(frame) < transport + 4:
            return
        sport = (frame[transport] << 8) | frame[transport + 1]
        dport = (frame[transport + 2] << 8) | frame[transport + 3]

        if proto == PROTO_TCP:
            payload = self._tcp_payload(frame, transport)
            if not payload:
                return
            if sport == 53 or dport == 53:               # DNS по TCP: перед сообщением его длина
                length = (payload[0] << 8) | payload[1]
                self._feed_dns(payload[2: 2 + length])
                return
            if not outgoing:
                return
            if payload[0] == 0x16 and payload[1] == 0x03:  # TLS: рукопожатие начинается записью 0x16
                name = parse_sni(payload)
                if name:
                    self.feed.tls.append((sport, dst, dport, name))
                    self.found += 1
            http = parse_http_request(payload)
            if http is not None and http[1]:
                self.feed.http.append((sport, dst, dport) + http)
                self.found += 1
        else:
            if sport == 53 or dport == 53:               # DNS по UDP
                self._feed_dns(frame[transport + 8:])
            # остальной исходящий UDP зашифрован (QUIC) — смотреть нечего

    @staticmethod
    def _tcp_payload(frame: bytes, transport: int) -> bytes:
        head = transport + 12
        if len(frame) <= head:
            return b""
        offset = ((frame[head] >> 4) & 0x0F) * 4
        start = head + offset
        return frame[start:] if len(frame) > start else b""

    def _feed_dns(self, payload: bytes) -> None:
        message = parse_dns_message(payload)
        if message is not None and message.answers:
            for record in message.answers:
                self.feed.dns.append(record)
            self.found += 1
