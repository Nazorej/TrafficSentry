# -*- coding: utf-8 -*-
"""Сетевые мелочи: какой адрес «местный», каким бывает порт, как показать адрес коротко.

Программа показывает, куда уходит трафик в интернет, поэтому соединения с
собой (127.0.0.1) и с домашней сетью (192.168.x, 10.x) по умолчанию
прячутся — их можно включить в настройках.
"""

from __future__ import annotations

import ipaddress

# Известные порты -> как обращение подписано в колонке «Вид».
# HTTPS и QUIC — два разных протокола на одном порту 443, поэтому решает
# ещё и транспорт: TCP 443 — HTTPS, UDP 443 — QUIC (так ходит HTTP/3).
PORT_LABELS = {
    ("tcp", 443): "HTTPS",
    ("udp", 443): "QUIC",
    ("tcp", 80): "HTTP",
    ("tcp", 8080): "HTTP",
    ("tcp", 53): "DNS",
    ("udp", 53): "DNS",
    ("udp", 123): "NTP",
    ("tcp", 22): "SSH",
    ("tcp", 853): "DoT",          # DNS over TLS
}


def is_internet_ip(ip: str) -> bool:
    """True — адрес из интернета, а не из дома и не этот же компьютер."""
    try:
        parsed = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return not (parsed.is_loopback or parsed.is_private or parsed.is_link_local
                or parsed.is_multicast or parsed.is_unspecified or parsed.is_reserved)


def tidy_ip(ip: str) -> str:
    """Адрес в коротком виде для таблицы: «::ffff:93.184.216.34» -> «93.184.216.34».

    Система называет один и тот же адрес по-разному: IPv4 внутри IPv6-обёртки
    («::ffff:1.2.3.4») — так выглядят соединения из двух стеков, длинный IPv6
    («2a00:1450:0000:0000:0000:0000:0000:200e»), адрес с номером интерфейса
    («fe80::1%12»). В таблице адреса короткие, как их пишет человек.
    """
    text = str(ip or "").strip()
    if "%" in text:                                 # зона: %12 — номер интерфейса
        text = text.split("%", 1)[0]
    try:
        parsed = ipaddress.ip_address(text)
    except ValueError:
        return text                                 # не адрес — вернуть как есть
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped:
        return str(parsed.ipv4_mapped)
    return parsed.compressed


def kind_for_port(proto: str, port: int, url: str = "") -> str:
    """Подпись вида обращения: HTTPS, HTTP, DNS…; для остальных — «TCP 5228».

    Полный адрес перехваченного HTTP-запроса говорит точнее порта: если виден
    путь — это точно HTTP, каким бы портом он ни шёл.
    """
    if url.startswith("http:"):
        return "HTTP"
    label = PORT_LABELS.get((proto, port))
    if label:
        return label
    return f"{proto.upper()} {port}"


def strip_port(host: str) -> str:
    """«example.com:443» -> «example.com» (порт в адресе мешает только сравнивать)."""
    if host.startswith("["):                        # IPv6 в квадратных скобках
        end = host.find("]")
        return host[1:end] if end > 0 else host
    cut = host.rfind(":")
    if cut > 0 and host.count(":") == 1:            # ровно одно двоеточие — это порт
        return host[:cut]
    return host


def normalize_host(host: str) -> str:
    """Чистит имя из сети: без точки на конце, без порта, маленькими буквами."""
    text = str(host or "").strip().rstrip(".")
    return strip_port(text).lower()
