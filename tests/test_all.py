# -*- coding: utf-8 -*-
"""Тесты:  python -m unittest discover -s tests -v

Графическая часть проверяется без экрана (QT_QPA_PLATFORM=offscreen), поэтому
тесты идут одинаково на любой машине — окно программы открывать не нужно.
"""

import collections
import ctypes
import os
import socket
import struct
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PyQt6.QtCore import Qt                              # noqa: E402
from trafficsentry import demo                           # noqa: E402
from trafficsentry.controller import Config, Controller            # noqa: E402
from trafficsentry.core import connections, dnsview, net, ptr, sniffer   # noqa: E402
from trafficsentry.core.collector import (BaseEngine, NameBook,    # noqa: E402
                                          http_url, sightings)
from trafficsentry.core.dnsview import DnsView                     # noqa: E402
from trafficsentry.core.dnsview import parse_ipconfig   # noqa: E402
from trafficsentry.core.models import (Conn, Sighting, Target,    # noqa: E402
                                       format_short_ts, plural)
from trafficsentry.core.store import Store                         # noqa: E402
from trafficsentry.gui.domain_model import DomainTableModel        # noqa: E402
from trafficsentry.gui.history_model import HistoryTableModel     # noqa: E402
from trafficsentry.gui.tables import SearchFilterModel             # noqa: E402
from trafficsentry.gui.target_model import TargetTableModel        # noqa: E402
from trafficsentry import paths                                    # noqa: E402

# Сетевые мелочи ---------------------------------------------------------------


class TestNet(unittest.TestCase):
    def test_is_internet_ip(self):
        yes = ["8.8.8.8", "93.184.216.34", "2606:4700::6810", "2606:4700:4700::1111"]
        no = ["192.168.1.1", "10.0.0.1", "172.16.0.1", "127.0.0.1", "::1",
              "169.254.1.1", "fe80::1", "0.0.0.0", "224.0.0.1", "не адрес", ""]
        for ip in yes:
            self.assertTrue(net.is_internet_ip(ip), ip)
        for ip in no:
            self.assertFalse(net.is_internet_ip(ip), ip)

    def test_kind_for_port(self):
        self.assertEqual(net.kind_for_port("tcp", 443), "HTTPS")
        self.assertEqual(net.kind_for_port("udp", 443), "QUIC")
        self.assertEqual(net.kind_for_port("udp", 53), "DNS")
        self.assertEqual(net.kind_for_port("tcp", 80), "HTTP")
        self.assertEqual(net.kind_for_port("tcp", 5228), "TCP 5228")
        self.assertEqual(net.kind_for_port("udp", 123), "NTP")
        self.assertEqual(net.kind_for_port("tcp", 8080, "http://x/y"), "HTTP")

    def test_strip_port(self):
        self.assertEqual(net.strip_port("example.com:443"), "example.com")
        self.assertEqual(net.strip_port("[2606:4700::1]:443"), "2606:4700::1")
        self.assertEqual(net.strip_port("2606:4700::1"), "2606:4700::1")
        self.assertEqual(net.strip_port("example.com"), "example.com")

    def test_normalize_host(self):
        self.assertEqual(net.normalize_host("Example.COM."), "example.com")
        self.assertEqual(net.normalize_host(" example.com:443 "), "example.com")
        self.assertEqual(net.normalize_host(""), "")

    def test_tidy_ip(self):
        self.assertEqual(net.tidy_ip("::ffff:93.184.216.34"), "93.184.216.34")
        self.assertEqual(net.tidy_ip("2A00:1450:0000:0000:0000:0000:0000:200E"),
                         "2a00:1450::200e")
        self.assertEqual(net.tidy_ip("fe80::1%12"), "fe80::1")    # зона интерфейса
        self.assertEqual(net.tidy_ip("93.184.216.34"), "93.184.216.34")
        self.assertEqual(net.tidy_ip("не адрес"), "не адрес")
        self.assertEqual(net.tidy_ip(""), "")


# Кэш DNS Windows ---------------------------------------------------------------

class TestDnsView(unittest.TestCase):
    def test_dnsapi_struct_layout(self):
        # налажено по заголовку windns.h: перепутанный порядок полей портил бы память
        ptr = ctypes.sizeof(ctypes.c_void_p)
        self.assertEqual(ctypes.sizeof(dnsview._CacheEntry), 2 * ptr + 8)
        self.assertEqual(dnsview._CacheRecord.data.offset, 2 * ptr + 16)
        self.assertEqual(ctypes.sizeof(dnsview._CacheRecord), 2 * ptr + 32)

    def test_record_value(self):
        record = dnsview._CacheRecord()
        record.wtype = dnsview.TYPE_A
        record.data.bytes = (ctypes.c_ubyte * 16).from_buffer_copy(
            bytes([93, 184, 216, 34]) + b"\x00" * 12)
        self.assertEqual(dnsview._record_value(record), "93.184.216.34")
        record = dnsview._CacheRecord()
        record.wtype = dnsview.TYPE_AAAA
        record.data.bytes = (ctypes.c_ubyte * 16).from_buffer_copy(
            socket.inet_pton(socket.AF_INET6, "2a00:1450:400e:80b::200e"))
        self.assertEqual(dnsview._record_value(record), "2a00:1450:400e:80b::200e")
        record = dnsview._CacheRecord()
        record.wtype = dnsview.TYPE_CNAME
        record.data.cname = "Example.NET."
        self.assertEqual(dnsview._record_value(record), "example.net")
        record.wtype = 6                                # SOA и прочее — не про адреса
        self.assertEqual(dnsview._record_value(record), "")

    def test_dnsapi_records_off_windows(self):
        # вне Windows кэша нет: тихо «не спросился», без падения
        if sys.platform == "win32":
            self.skipTest("здесь проверяем обратное поведение")
        self.assertIsNone(dnsview._dnsapi_records())

    def test_parse_ipconfig_russian(self):
        text = ("\nНастройка протокола IP для Windows\n\n"
                "    Запись . . . . . . . . : example.com\n"
                "    Запись типа . . . . . . : 1\n"
                "    Время жизни . . . . . . : 254\n"
                "    Длина данных . . . . . : 4\n"
                "    Раздел . . . . . . . . : Ответ\n"
                "    A (узел) Запись . . . . : 93.184.216.34\n\n"
                "    Запись . . . . . . . . : www.example.com\n"
                "    Запись типа . . . . . . : 5\n"
                "    Время жизни . . . . . . : 120\n"
                "    Длина данных . . . . . : 8\n"
                "    Раздел . . . . . . . . : Ответ\n"
                "    Запись CNAME . . . . . : example.netlify.app\n\n")
        records = parse_ipconfig(text)
        self.assertEqual(records[0], ("example.com", 1, "93.184.216.34", 0))
        self.assertEqual(records[1], ("www.example.com", 5, "example.netlify.app", 0))

    def test_parse_ipconfig_english_two_addresses(self):
        text = ("\nWindows IP Configuration\n\n"
                "    Record Name . . . . . : example.com\n"
                "    Record Type  . . . . . : 1\n"
                "    Time to Live  . . . . : 254\n"
                "    Data Length . . . . . : 4\n"
                "    Section . . . . . . . : Answer\n"
                "    A (Host) Record . . . : 93.184.216.34\n"
                "    A (Host) Record . . . : 93.184.216.35\n\n")
        records = parse_ipconfig(text)
        self.assertEqual(records, [("example.com", 1, "93.184.216.34", 0),
                                   ("example.com", 1, "93.184.216.35", 0)])

    def test_host_for_cname_chain(self):
        view = DnsView()
        view.apply_records([
            ("www.example.com", 5, "example.netlify.app", 200),
            ("example.netlify.app", 1, "75.2.60.5", 200),
        ])
        # показываем корень цепочки — то имя, которое спрашивала программа
        self.assertEqual(view.host_for("75.2.60.5"), "www.example.com")
        self.assertIsNone(view.host_for("8.8.8.8"))

    def test_host_for_prefers_fresh(self):
        view = DnsView()
        view.apply_records([
            ("youtube.com", 1, "142.250.185.78", 200),        # спрашивали только что
            ("old-cdn.com", 1, "142.250.185.78", 5),          # уже почти забылось
        ])
        self.assertEqual(view.host_for("142.250.185.78"), "youtube.com")

    def test_refresh_on_linux_is_noop(self):
        view = DnsView()
        view.refresh()                          # в Linux кэша нет — и ошибки нет
        self.assertEqual(view.source, "")
        view.apply_records([("x.com", 1, "1.2.3.4", 60)])
        self.assertEqual(view.source, "перехват DNS-ответов")
        self.assertEqual(view.host_for("1.2.3.4"), "x.com")

    def test_host_for_tidy_ipv6(self):
        view = DnsView()
        view.apply_records([("v6.example.com", 28,
                             "2A00:1450:0000:0000:0000:0000:0000:200E", 60)])
        self.assertEqual(view.host_for("2a00:1450::200e"), "v6.example.com")

    def test_subprocess_without_window(self):
        ok = SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        with mock.patch.object(dnsview.subprocess, "run", return_value=ok) as run:
            self.assertEqual(dnsview.DnsView._run_ipconfig(), "")
        self.assertEqual(run.call_args.kwargs["creationflags"], dnsview._NO_WINDOW)

    def test_refresh_uses_dnsapi(self):
        view = DnsView()
        records = [("youtube.com", 1, "142.250.185.78", 118)]
        with mock.patch.object(sys, "platform", "win32"), \
             mock.patch.object(dnsview, "_dnsapi_records", return_value=records):
            view.refresh()
        self.assertEqual(view.source, "dnsapi.dll")
        self.assertEqual(view.error, "")
        self.assertEqual(view.host_for("142.250.185.78"), "youtube.com")

    def test_refresh_falls_back_to_ipconfig(self):
        view = DnsView()
        text = ("    Record Name . . . . . : example.netlify.app\n"
                "    Record Type  . . . . . : 1\n"
                "    Time to Live  . . . . : 254\n"
                "    A (Host) Record . . . : 75.2.60.5\n")
        with mock.patch.object(sys, "platform", "win32"), \
             mock.patch.object(dnsview, "_dnsapi_records", return_value=None), \
             mock.patch.object(dnsview.DnsView, "_run_ipconfig", return_value=text):
            view.refresh()
        self.assertEqual(view.source, "ipconfig /displaydns")
        self.assertEqual(view.host_for("75.2.60.5"), "example.netlify.app")


# Разбор пакетов -----------------------------------------------------------------

def dns_name(name: str) -> bytes:
    out = b""
    for label in name.split("."):
        out += bytes([len(label)]) + label.encode("ascii")
    return out + b"\x00"


def dns_query(ident: int, name: str) -> bytes:
    return (struct.pack(">6H", ident, 0x0100, 1, 0, 0, 0)
            + dns_name(name) + struct.pack(">HH", 1, 1))


def dns_response(ident: int, name: str, answers) -> bytes:
    """answers: [(тип, данные-байты[, чьё имя])].

    Имя ответа по умолчанию сжато указателем на вопрос; у ответа на цепочку
    CNAME имя своё — настоящее имя сервера, как в жизни.
    """
    question = dns_name(name) + struct.pack(">HH", 1, 1)
    body = b""
    for answer in answers:
        rtype, rdata = answer[0], answer[1]
        owner = dns_name(answer[2]) if len(answer) > 2 else b"\xc0\x0c"
        body += (owner + struct.pack(">HHIH", rtype, 1, 300, len(rdata)) + rdata)
    return struct.pack(">6H", ident, 0x8400, 1, len(answers), 0, 0) + question + body


def client_hello(sni: str) -> bytes:
    """TLS-запись с ClientHello и именем сервера (SNI)."""
    sni_bytes = b"\x00" + struct.pack(">H", len(sni)) + sni.encode("ascii")
    ext = struct.pack(">HH", 0x0000, len(sni_bytes) + 2) + struct.pack(">H", len(sni_bytes)) + sni_bytes
    body = (b"\x03\x03" + b"\x11" * 32               # версия, random
            + b"\x00"                                # session id пустой
            + struct.pack(">H", 2) + b"\x13\x01"    # один шифр
            + b"\x01\x00"                            # сжатие: ничего
            + struct.pack(">H", len(ext)) + ext)
    handshake = b"\x01" + struct.pack(">I", len(body))[1:] + body
    return b"\x16\x03\x01" + struct.pack(">H", len(handshake)) + handshake


class TestSniffer(unittest.TestCase):
    def test_dns_query_and_response(self):
        message = sniffer.parse_dns_message(dns_query(0x1234, "youtube.com"))
        self.assertEqual(message.questions, ["youtube.com"])
        self.assertEqual(message.answers, [])

        packet = dns_response(0x1234, "youtube.com", [(1, bytes([142, 250, 185, 78]))])
        message = sniffer.parse_dns_message(packet)
        self.assertEqual(message.answers, [("youtube.com", 1, "142.250.185.78")])

    def test_dns_response_with_cname(self):
        packet = dns_response(0x77, "www.example.com", [
            (5, dns_name("example.netlify.app")),
            (1, bytes([75, 2, 60, 5]), "example.netlify.app")])
        message = sniffer.parse_dns_message(packet)
        self.assertEqual(message.answers[0], ("www.example.com", 5, "example.netlify.app"))
        self.assertEqual(message.answers[1], ("example.netlify.app", 1, "75.2.60.5"))

    def test_dns_response_tidy(self):
        packet = dns_response(0x99, "dual.example.com", [
            (28, socket.inet_pton(socket.AF_INET6, "::ffff:93.184.216.34"))])
        message = sniffer.parse_dns_message(packet)
        self.assertEqual(message.answers,
                         [("dual.example.com", 28, "93.184.216.34")])

    def test_dns_garbage(self):
        self.assertIsNone(sniffer.parse_dns_message(b""))
        self.assertIsNone(sniffer.parse_dns_message(b"\x00" * 5))
        self.assertEqual(sniffer.parse_dns_message(b"\x00" * 12).answers, [])

    def test_parse_sni(self):
        self.assertEqual(sniffer.parse_sni(client_hello("YouTube.com")), "youtube.com")
        self.assertIsNone(sniffer.parse_sni(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n"))
        self.assertIsNone(sniffer.parse_sni(b"\x17\x03\x03\x00\x10" + b"\x00" * 16))
        self.assertIsNone(sniffer.parse_sni(b""))

    def test_parse_http_request(self):
        packet = (b"GET /watch?v=1 HTTP/1.1\r\nHost: www.youtube.com\r\n"
                  b"User-Agent: test\r\n\r\nrest")
        method, host, target = sniffer.parse_http_request(packet)
        self.assertEqual((method, host, target), ("GET", "www.youtube.com", "/watch?v=1"))

        packet = b"POST http://example.com/api HTTP/1.1\r\nHost: example.com\r\n\r\n"
        method, host, target = sniffer.parse_http_request(packet)
        self.assertEqual((method, host, target), ("POST", "example.com", "http://example.com/api"))

        self.assertIsNone(sniffer.parse_http_request(b"\x16\x03\x01\x00\x01\x00"))
        self.assertIsNone(sniffer.parse_http_request(b"GET broken"))
        self.assertEqual(http_url("a.com", "/x?y=1"), "http://a.com/x?y=1")
        self.assertEqual(http_url("a.com", "http://b.com/x"), "http://b.com/x")

    def test_sniffer_feed_drain(self):
        feed = sniffer.SnifferFeed()
        feed.dns.append(("x.com", 1, "1.2.3.4"))
        feed.tls.append((1, "2.3.4.5", 443, "x.com"))
        dns, tls, http = feed.drain()
        self.assertEqual(dns, [("x.com", 1, "1.2.3.4")])
        self.assertEqual(tls, [(1, "2.3.4.5", 443, "x.com")])
        self.assertEqual(feed.drain(), ([], [], []))

    def test_sniffer_availability(self):
        feed = sniffer.SnifferFeed()
        watcher = sniffer.Sniffer(feed)
        ok, why = watcher.available()
        if os.geteuid() == 0:                    # под root перехват открывается
            self.assertTrue(ok)
        else:                                    # обычному пользователю система откажет
            self.assertFalse(ok)
            self.assertIn("прав", why)


# Соединения (psutil) -------------------------------------------------------------

Addr = collections.namedtuple("Addr", "ip port")


class TestConnections(unittest.TestCase):
    def setUp(self):
        connections._names.clear()

    def _conn(self, pid, rip, rport, proto=socket.SOCK_STREAM,
              status="ESTABLISHED", lport=50000):
        return SimpleNamespace(pid=pid, laddr=Addr("192.168.1.10", lport),
                               raddr=Addr(rip, rport), status=status, type=proto)

    def test_snapshot_filters_and_names(self):
        rows = [self._conn(100, "8.8.8.8", 53, proto=socket.SOCK_DGRAM,
                          status=psutil_status_none()),
                self._conn(101, "93.184.216.34", 443),
                self._conn(102, "192.168.1.2", 445),               # локальная сеть
                self._conn(103, "10.0.0.5", 80),                   # тоже локальная
                self._conn(104, "1.1.1.1", 443, status="LISTEN"),  # слушающий порт
                SimpleNamespace(pid=None, laddr=Addr("192.168.1.10", 7),
                                 raddr=None, status="NONE", type=socket.SOCK_DGRAM),
                SimpleNamespace(pid=None, laddr=Addr("192.168.1.10", 8),
                                 raddr=(), status="NONE", type=socket.SOCK_DGRAM),  # так бывает у UDP
                self._conn(105, "2606:4700::6810", 443)]           # IPv6 из интернета
        with mock.patch.object(connections.psutil, "net_connections", return_value=rows), \
             mock.patch.object(connections.psutil, "Process",
                               side_effect=lambda pid: SimpleNamespace(
                                   name=lambda: f"prog{pid}.exe")):
            got = connections.snapshot()
            self.assertEqual([conn.rip for conn in got],
                             ["8.8.8.8", "93.184.216.34", "2606:4700::6810"])
            self.assertEqual([conn.process for conn in got],
                             ["prog100.exe", "prog101.exe", "prog105.exe"])
            self.assertEqual(got[0].proto, "udp")
            self.assertEqual(got[1].lport, 50000)
            local = connections.snapshot(include_local=True)
            self.assertEqual(len(local), 5)    # UDP + 443 + локальные два + IPv6

    def test_process_name_denied(self):
        import psutil

        def refuse(pid):
            raise psutil.NoSuchProcess(pid)

        with mock.patch.object(connections.psutil, "Process", side_effect=refuse):
            self.assertEqual(connections.process_name(4242), "PID 4242")
        self.assertEqual(connections.process_name(0), "—")

    def test_snapshot_tidy_addresses(self):
        rows = [self._conn(201, "::ffff:93.184.216.34", 443),
                self._conn(202, "2A00:1450:0000:0000:0000:0000:0000:200E", 443)]
        with mock.patch.object(connections.psutil, "net_connections", return_value=rows), \
             mock.patch.object(connections.psutil, "Process",
                               side_effect=lambda pid: SimpleNamespace(
                                   name=lambda: f"prog{pid}.exe")):
            got = connections.snapshot()
            self.assertEqual([conn.rip for conn in got],
                             ["93.184.216.34", "2a00:1450::200e"])


def psutil_status_none():
    import psutil

    return psutil.CONN_NONE


# Обратный DNS ---------------------------------------------------------------------

class TestPtr(unittest.TestCase):
    def test_lookup_and_cache(self):
        names = {"8.8.8.8": "dns.google"}

        def resolver(ip):
            if ip not in names:
                raise socket.herror(1, "no name")
            return names[ip].upper()

        book = ptr.ReverseDns(resolver=resolver, workers=0)
        self.assertIsNone(book.host_for("8.8.8.8"))     # сразу не отвечает — ищет
        self.assertIsNone(book.host_for("1.1.1.1"))
        book.process_pending()                          # тест разбирает очередь сам
        self.assertEqual(book.host_for("8.8.8.8"), "dns.google")
        self.assertIsNone(book.host_for("1.1.1.1"))     # «имени нет» тоже запомнилось
        with mock.patch.object(ptr.time, "monotonic", return_value=time.monotonic() + 9999):
            self.assertIsNone(book.host_for("8.8.8.8"))    # через полчаса имя устарело


# Сборка таблицы ---------------------------------------------------------------------

class TestNameBook(unittest.TestCase):
    def _conn(self, rip="1.2.3.4", rport=443, lport=5000, proto="tcp"):
        return Conn(pid=1, process="p.exe", lport=lport, rip=rip, rport=rport, proto=proto)

    def test_priority_and_fallbacks(self):
        view = DnsView()
        view.apply_records([("cache.com", 1, "9.9.9.9", 60)])
        reverse = ptr.ReverseDns(resolver=lambda ip: "reverse.name", workers=0)
        book = NameBook(view, reverse)

        self.assertEqual(book.lookup(self._conn("9.9.9.9")), ("cache.com", ""))
        reverse.host_for("8.8.8.8")               # поставило адрес в очередь поиска
        reverse.process_pending()                 # тест разбирает очередь сам
        self.assertEqual(book.lookup(self._conn("8.8.8.8")), ("reverse.name", ""))
        self.assertEqual(book.lookup(self._conn("5.6.7.8")), ("5.6.7.8", ""))

        book.note_tls(5100, "9.9.9.9", 443, "Sniffed.Name", 100.0)
        self.assertEqual(book.lookup(self._conn("9.9.9.9", lport=5100)), ("sniffed.name", ""))
        # кэш DNS не мешает перехваченному имени — оно про это соединение
        book.note_http(5200, "9.9.9.9", 443, "plain.com", "/index?a=1", 100.0)
        self.assertEqual(book.lookup(self._conn("9.9.9.9", lport=5200)),
                         ("plain.com", "http://plain.com/index?a=1"))

    def test_sightings_kind_and_process(self):
        view = DnsView()
        view.apply_records([("site.com", 1, "3.3.3.3", 60)])
        book = NameBook(view)
        conns = [Conn(pid=1, process="chrome.exe", lport=1, rip="3.3.3.3", rport=443),
                 Conn(pid=2, process="", lport=2, rip="4.4.4.4", rport=5228, proto="tcp"),
                 Conn(pid=3, process="p.exe", lport=3, rip="5.5.5.5", rport=53, proto="udp")]
        sights = sightings(conns, book, now=10.0)
        self.assertEqual((sights[0].host, sights[0].kind), ("site.com", "HTTPS"))
        self.assertEqual((sights[1].host, sights[1].process), ("4.4.4.4", "—"))
        self.assertEqual(sights[1].kind, "TCP 5228")
        self.assertEqual(sights[2].kind, "DNS")


class FakeEngine(BaseEngine):
    """Движок с готовым сценарием: что собрать за N-й опрос."""

    def __init__(self, store, scripted):
        self.reports = []
        super().__init__(store, lambda: 0.2, on_report=self.reports.append)
        self.scripted = scripted
        self.step = 0

    def gather(self, now):
        sights = self.scripted[min(self.step, len(self.scripted) - 1)]
        self.step += 1
        return sights

    def sources(self):
        return ["соединения: подделка"]


class TestBaseEngine(unittest.TestCase):
    def _sights(self, process="chrome.exe", host="youtube.com", ip="142.250.185.78",
                port=443, kind="HTTPS", url="", active=2):
        return [Sighting(process=process, host=host, ip=ip, port=port,
                         kind=kind, url=url, active=active)]

    def test_merge_journal_and_report(self):
        store = Store(tempfile.mktemp(suffix=".db"))
        engine = FakeEngine(store, [self._sights(), self._sights()])
        engine._tick()
        self.assertEqual(len(engine.reports), 1)
        row = engine.reports[0].rows[0]
        self.assertEqual((row.host, row.kind, row.active, row.hits),
                         ("youtube.com", "HTTPS", 2, 2))
        self.assertEqual(engine.reports[0].events, 1)       # первое обращение
        first_events = store.events()
        self.assertEqual(first_events[0].kind, "first")    # базы ещё не было

        engine._tick()                                     # то же самое второй раз
        row = engine.reports[1].rows[0]
        self.assertEqual((row.active, row.hits), (2, 4))   # счётчики растут
        self.assertEqual(engine.reports[1].events, 0)      # нового в журнале нет
        self.assertEqual(len(store.events()), 1)

        # новый запуск (движок, но та же база): то же обращение уже знакомо — «seen»
        second = FakeEngine(store, [self._sights()])
        second._tick()
        self.assertEqual(second.reports[0].events, 1)
        self.assertEqual(store.events()[0].kind, "seen")
        # другая программа на знакомый домен — для пары это впервые
        third = FakeEngine(store, [self._sights(process="msedge.exe")])
        third._tick()
        self.assertEqual(store.events()[0].kind, "first")
        engine.shutdown()
        second.shutdown()
        third.shutdown()

    def test_url_event_written_once(self):
        store = Store(tempfile.mktemp(suffix=".db"))
        url = "http://get.videolan.org/vlc/3.0.21/win64/vlc.exe"
        sights = [Sighting(process="vlc.exe", host="get.videolan.org", ip="82.65.209.24",
                           port=80, kind="HTTP", url=url)]
        engine = FakeEngine(store, [sights, sights])
        engine._tick()
        kinds = [event.kind for event in store.events()]
        self.assertEqual(kinds.count("url"), 1)
        self.assertEqual(store.events()[0].detail, url)
        engine._tick()
        kinds = [event.kind for event in store.events()]
        self.assertEqual(kinds.count("url"), 1)             # тот же адрес — не дублируем
        row = engine.reports[1].rows[0]
        self.assertEqual(row.url, url)
        engine.shutdown()

    def test_prune_old_rows(self):
        store = Store(tempfile.mktemp(suffix=".db"))
        engine = FakeEngine(store, [self._sights()])
        engine._tick()
        self.assertEqual(len(engine.reports[0].rows), 1)
        engine._prune(engine.reports[0].now + 601)          # десять минут прошло
        self.assertEqual(len(engine._rows), 0)              # строка ушла в журнал
        engine.shutdown()

    def test_pause_forces_still_tick(self):
        store = Store(tempfile.mktemp(suffix=".db"))
        engine = FakeEngine(store, [self._sights()])
        engine.set_paused(True)
        self.assertTrue(engine.paused)
        engine.refresh_now()                # «Обновить» работает и на паузе
        engine.shutdown()


# База данных ------------------------------------------------------------------------

class TestStore(unittest.TestCase):
    def setUp(self):
        self.store = Store(tempfile.mktemp(suffix=".db"))
        self.addCleanup(self.store.close)

    def test_events_and_filter(self):
        self.store.add_event("first", "chrome.exe", "youtube.com", "142.250.1.1", 443, ts=100)
        self.store.add_event("seen", "chrome.exe", "pypi.org", "151.101.0.1", 443, ts=200)
        self.store.add_event("url", "vlc.exe", "get.videolan.org", "82.65.1.1", 80,
                             detail="http://get.videolan.org/x", ts=300)
        events = self.store.events()
        self.assertEqual([e.domain for e in events],
                         ["get.videolan.org", "pypi.org", "youtube.com"])   # свежие сверху
        only = self.store.events(domain="pypi.org")
        self.assertEqual(len(only), 1)
        self.assertEqual(only[0].process, "chrome.exe")

    def test_touch_and_domains(self):
        self.store.touch([("chrome.exe", "youtube.com", 100.0, 3)])
        self.store.touch([("chrome.exe", "youtube.com", 200.0, 5),
                          ("steam.exe", "youtube.com", 150.0, 2)])
        self.assertTrue(self.store.seen_before("chrome.exe", "youtube.com"))
        self.assertFalse(self.store.seen_before("chrome.exe", "nope.com"))
        rows = self.store.domains()
        self.assertEqual(len(rows), 1)
        summary = rows[0]
        self.assertEqual(summary.domain, "youtube.com")
        self.assertEqual(summary.hits, 10)
        self.assertEqual(summary.first_seen, 100.0)
        self.assertEqual(summary.last_seen, 200.0)
        self.assertEqual(summary.processes, ["chrome.exe", "steam.exe"])

        one = self.store.domain_summary("youtube.com")
        self.assertEqual(one.hits, 10)
        self.assertIsNone(self.store.domain_summary("nope.com"))

    def test_clear_and_prune(self):
        for i in range(40):
            self.store.add_event("seen", "p.exe", f"d{i}.com", "1.2.3.4", 443, ts=i)
        self.assertEqual(self.store.count_events(), 40)
        with mock.patch("trafficsentry.core.store.MAX_EVENTS", 10):
            self.store.prune_events()
        self.assertEqual(self.store.count_events(), 10)      # остались последние
        self.assertEqual(self.store.clear_events(), 10)
        self.assertEqual(self.store.count_events(), 0)

    def test_broken_db_not_fatal(self):
        broken = Store("/proc/невозможный/путь.db")
        self.assertFalse(broken.ok)
        self.assertEqual(broken.events(), [])
        broken.touch([("a", "b", 1.0, 1)])                    # не падает
        broken.close()


# Модели таблиц -----------------------------------------------------------------------

def setUpModule():
    global APP
    from PyQt6.QtWidgets import QApplication
    APP = QApplication.instance() or QApplication(sys.argv[:1])


class TestGuiModels(unittest.TestCase):
    def _targets(self):
        base = 1700000000.0
        return [
            Target(process="chrome.exe", host="youtube.com", kind="HTTPS",
                   ips=["142.250.185.78"], ports=[443], active=4, hits=9,
                   first=base, last=base + 50),
            Target(process="chrome.exe", host="googlevideo.com", kind="QUIC",
                   ips=["74.125.205.91"], ports=[443], active=5, hits=10,
                   first=base, last=base + 90),
            Target(process="vlc.exe", host="get.videolan.org", kind="HTTP",
                   ips=["82.65.209.24"], ports=[80], active=1, hits=1,
                   first=base, last=base + 10, url="http://get.videolan.org/vlc.exe"),
        ]

    def test_target_model(self):
        model = TargetTableModel()
        model.set_rows(self._targets())
        self.assertEqual(model.rowCount(), 3)
        self.assertEqual(model.columnCount(), 7)
        self.assertEqual(model.data(model.index(0, 1)), "youtube.com")
        self.assertEqual(model.data(model.index(0, 4)), "4")
        self.assertEqual(model.data(model.index(0, 6), Qt.ItemDataRole.UserRole),
                         1700000000.0)                       # UserRole — время
        self.assertIn("Полный адрес",
                      model.data(model.index(2, 1), Qt.ItemDataRole.ToolTipRole))
        self.assertIsNone(model.target_at(99))

    def test_target_search_and_sort(self):
        model = TargetTableModel()
        model.set_rows(self._targets())
        proxy = SearchFilterModel(list(range(model.columnCount())))
        proxy.setSourceModel(model)
        proxy.sort(TargetTableModel.COL_LAST, Qt.SortOrder.DescendingOrder)
        self.assertEqual(proxy.index(0, 1).data(), "googlevideo.com")
        proxy.set_search("youtube")
        self.assertEqual(proxy.rowCount(), 1)
        proxy.set_search("chrome")                            # поиск по программе
        self.assertEqual(proxy.rowCount(), 2)
        proxy.set_search("142.250")                           # поиск по адресу
        self.assertEqual(proxy.rowCount(), 1)
        proxy.set_search("нет такого")
        self.assertEqual(proxy.rowCount(), 0)
        proxy.set_search("")
        self.assertEqual(proxy.rowCount(), 3)

    def test_history_model(self):
        from trafficsentry.core.models import Event
        model = HistoryTableModel()
        events = [Event(id=1, ts=1700000000.0, kind="first", process="chrome.exe",
                        domain="youtube.com", ip="142.250.1.1", port=443),
                  Event(id=2, ts=1700000100.0, kind="url", process="vlc.exe",
                        domain="get.videolan.org", ip="82.65.1.1", port=80,
                        detail="http://get.videolan.org/x")]
        model.set_events(events)
        self.assertEqual(model.data(model.index(0, 1)), "Впервые за всё время")
        self.assertEqual(model.data(model.index(1, 1)), "Перехвачен адрес")
        self.assertEqual(model.data(model.index(1, 6)), "http://get.videolan.org/x")
        self.assertEqual(model.data(model.index(1, 5)), "80")

    def test_domain_model(self):
        from trafficsentry.core.models import DomainSummary
        model = DomainTableModel()
        model.set_rows([DomainSummary(domain="youtube.com",
                                      processes=["a.exe", "b.exe", "c.exe", "d.exe"],
                                      hits=1234, first_seen=1.0, last_seen=2.0)])
        self.assertEqual(model.data(model.index(0, 1)), "a.exe, b.exe, c.exe и ещё 1 программа")
        self.assertEqual(model.data(model.index(0, 2)), "1\u00a0234")
        self.assertEqual(model.data(model.index(0, 0), Qt.ItemDataRole.UserRole), 1234)   # hits

    def test_format_helpers(self):
        self.assertEqual(format_short_ts(0), "")
        self.assertEqual(plural(1, ("а", "б", "в")), "а")
        self.assertEqual(plural(3, ("а", "б", "в")), "б")
        self.assertEqual(plural(11, ("а", "б", "в")), "в")


# Демонстрация и контроллер -------------------------------------------------------------

class TestDemo(unittest.TestCase):
    def test_present_steps(self):
        first = {entry[1] for entry in demo.present(1)}
        third = {entry[1] for entry in demo.present(3)}
        self.assertNotIn("pypi.org", first)
        self.assertIn("pypi.org", third)
        fifth = {entry[1] for entry in demo.present(5)}
        self.assertNotIn("pypi.org", fifth)          # pip закончился и ушёл

    def test_demo_engine_report(self):
        store = Store(tempfile.mktemp(suffix=".db"))
        engine = demo.DemoEngine(store, lambda: 0.1, on_report=lambda report: None)
        sights = engine.gather(100.0)
        self.assertTrue(sights)
        self.assertTrue(all(s.host for s in sights))
        engine.shutdown()

    def test_seed(self):
        store = Store(tempfile.mktemp(suffix=".db"))
        demo.seed(store, now=1700000000.0)
        summaries = store.domains()
        self.assertTrue(summaries)
        self.assertTrue(store.events())
        events_before = store.count_events()
        demo.seed(store, now=1700000001.0)           # второй раз историю не пишет
        self.assertEqual(store.count_events(), events_before)
        store.close()


class TestController(unittest.TestCase):
    def _controller(self, tmp):
        from PyQt6.QtCore import QSettings
        settings = QSettings(os.path.join(tmp, "s.ini"), QSettings.Format.IniFormat)
        store = Store(os.path.join(tmp, "demo.db"))
        config = Config(settings)
        return config, store, Controller(config, store, demo_mode=True)

    def test_config_defaults_and_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            config, _, controller = self._controller(tmp)
            self.assertEqual(config.interval_sec, 2)
            self.assertFalse(config.include_local)
            self.assertTrue(config.reverse_dns)
            self.assertTrue(config.close_to_tray)
            config.interval_sec = 999
            self.assertEqual(config.interval_sec, 60)     # не больше часа
            config.interval_sec = 0
            self.assertEqual(config.interval_sec, 1)
            controller.shutdown()

    def test_controller_reports_and_pause(self):
        with tempfile.TemporaryDirectory() as tmp:
            config, store, controller = self._controller(tmp)
            config.interval_sec = 1
            reports = []
            controller.report_ready.connect(reports.append)
            controller.start()
            deadline = time.monotonic() + 5
            while not reports and time.monotonic() < deadline:
                APP.processEvents()
                time.sleep(0.05)
            self.assertTrue(reports, "отчётов нет — мониторинг не работает")
            self.assertTrue(reports[0].rows)
            self.assertTrue(reports[0].sources)
            self.assertTrue(controller.domains())

            controller.set_paused(True)
            reports.clear()
            controller.refresh_now()               # на паузе «Обновить» работает
            deadline = time.monotonic() + 3
            while not reports and time.monotonic() < deadline:
                APP.processEvents()
                time.sleep(0.05)
            self.assertTrue(reports, "на паузе «Обновить» не работает")
            self.assertTrue(controller.paused)
            controller.shutdown()

    def test_clear_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, controller = self._controller(tmp)
            self.assertGreater(controller.clear_journal(), 0)
            self.assertEqual(controller.events(), [])
            controller.shutdown()


# Пути и автозапуск -----------------------------------------------------------------------

class TestPathsAutostart(unittest.TestCase):
    def test_db_path_env(self):
        with mock.patch.dict(os.environ, {"TRAFFICSENTRY_DB": "/tmp/свои/данные.db"}):
            self.assertEqual(str(paths.db_path()), os.path.join("/tmp/свои", "данные.db"))

    def test_autostart_linux(self):
        from trafficsentry import autostart
        if not autostart.IS_LINUX:
            self.skipTest("проверяется в Linux")
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}):
                self.assertFalse(autostart.enabled())
                ok, _note = autostart.set_enabled(True)
                self.assertTrue(ok)
                self.assertTrue(autostart.enabled())
                self.assertIn("TrafficSentry.pyw", autostart.stored_command())
                ok, _note = autostart.set_enabled(False)
                self.assertFalse(autostart.enabled())


if __name__ == "__main__":
    unittest.main()
