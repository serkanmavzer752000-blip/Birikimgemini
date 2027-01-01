"""Çalıştır: python -m unittest (bu klasörde)"""
import os
import struct
import tempfile
import unittest
from datetime import datetime
from unittest import mock

os.environ["TVKUTU_DATA"] = tempfile.mkdtemp()

import pc
import qr
import tvkutu as t
from tarayici import base_domain

H = 3600


class Kurallar(unittest.TestCase):
    def test_hazir_saatler(self):
        for start, end, now, want in (
                ("18:00", "00:00", "17:59", False), ("18:00", "00:00", "18:00", True),
                ("18:00", "00:00", "23:59", True), ("18:00", "00:00", "00:00", False),
                ("20:00", "02:00", "01:59", True), ("20:00", "02:00", "02:00", False),
                ("09:00", "17:00", "12:00", True), ("09:00", "17:00", "18:00", False)):
            self.assertEqual(t.in_window(start, end, now), want, (start, end, now))

    def test_sonraki_uyanma(self):
        at = lambda now: datetime.fromtimestamp(t.next_wake("18:00", now))
        self.assertEqual(at(datetime(2026, 12, 31, 17, 59)), datetime(2026, 12, 31, 18))
        self.assertEqual(at(datetime(2026, 12, 31, 18, 0)), datetime(2027, 1, 1, 18))

    def test_uyuma_karari(self):
        s = lambda **k: t.should_sleep(**{**dict(now=10 * H, ready=False, awake=0, used=0, playing=0, tv_lost=None), **k})
        self.assertTrue(s())
        self.assertFalse(s(ready=True), "hazır saatlerde uyumaz")
        self.assertFalse(s(ready=True, tv_lost=5 * H))
        self.assertFalse(s(playing=10 * H - 60), "film oynarken uyumaz")
        self.assertFalse(s(used=10 * H - 60))
        self.assertFalse(s(awake=10 * H - 300), "yeni uyandıysa bekler")
        self.assertTrue(s(playing=10 * H - 200, used=10 * H - 200, tv_lost=10 * H - 180), "TV kapanınca uyur")
        self.assertFalse(s(playing=10 * H, tv_lost=10 * H - 60), "TV kısa süre kapandıysa bekler")
        self.assertFalse(s(used=10 * H - 10, tv_lost=10 * H - 500), "kumanda kullanılıyorsa bekler")

    def test_adres(self):
        self.assertEqual(t.address("site.com/a"), "https://site.com/a")
        self.assertEqual(t.address("http://site.com"), "http://site.com")
        for bad in ("", "iki kelime", "--flag", "file:///c:/x", "javascript:alert(1)", "https://", "http://[x", "."):
            self.assertIsNone(t.address(bad), bad)

    def test_alan_adi(self):
        self.assertEqual(base_domain("https://www.a.site.com/x"), "site.com")
        self.assertEqual(base_domain("https://film.site.com.tr"), "site.com.tr")
        self.assertEqual(base_domain("http://192.168.1.5:80"), "192.168.1.5")

    def test_tv_bulma(self):
        def path(tech, available):
            raw = bytearray(72)
            struct.pack_into("<I", raw, 36, tech)
            struct.pack_into("<I", raw, 60, available)
            return bytes(raw)
        ic, hdmi = 0x80000000, 5
        self.assertFalse(pc.has_tv(path(ic, 1) + path(hdmi, 0), 2))
        self.assertTrue(pc.has_tv(path(ic, 1) + path(hdmi, 1), 2))

    def test_qr(self):
        self.assertEqual(len(qr.make("http://192.168.100.200:8765/?k=abcdefghijkl")), 29)
        with self.assertRaises(ValueError):
            qr.make("x" * 79)


class Kutu(unittest.TestCase):
    def setUp(self):
        self.box = t.Box()
        self.box.conf["recent"] = []
        self.box.browser.current = "site"

    def film(self, **k):
        return {**dict(url="https://site.com/film", title="(3) Film", t=600, d=6000, paused=False, quiet=False), **k}

    def test_yarim_kalan(self):
        b = self.box
        b.remember(self.film())
        b.remember(self.film(t=900))
        self.assertEqual([(r["title"], r["t"]) for r in b.conf["recent"]], [("Film", 900)])
        b.remember(self.film(url="https://site.com/reklam", d=30, t=20))
        self.assertEqual(len(b.conf["recent"]), 1, "kısa video saklanmaz")
        b.remember(self.film(t=5900))
        self.assertEqual(b.conf["recent"], [], "biten film silinir")
        for i in range(12):
            b.remember(self.film(url=f"https://site.com/{i}"))
        self.assertEqual(len(b.conf["recent"]), 8)
        self.assertEqual(t.Box().conf["recent"], b.conf["recent"], "yeniden açılınca durur")

    def test_hazir_saat_komutu(self):
        for a, z in (("18:00", "18:00"), ("25:00", "01:00"), ("18:00", "")):
            with self.assertRaises(ValueError):
                self.box.run({"c": "ready", "from": a, "until": z})
        self.box.run({"c": "ready", "from": "19:30", "until": "01:00"})
        self.assertEqual((self.box.conf["wake"], self.box.conf["until"]), ("19:30", "01:00"))
        self.box.run({"c": "ready", "from": "", "until": ""})
        self.assertEqual((self.box.conf["wake"], self.box.conf["until"]), ("", "01:00"))

    def test_guc_dongusu(self):
        """Saat ilerletilerek: film biter, TV kapanır, uyur, 18:00'de uyanır ve hazır kalır."""
        b, log = self.box, []
        clock = [datetime(2027, 1, 1, 0, 30).timestamp()]
        b.conf.update(wake="18:00", until="00:00")
        b.browser.current = "home"
        b.used = clock[0]
        tv = lambda: clock[0] < datetime(2027, 1, 1, 1, 0).timestamp()

        def sleep():
            log.append(("uyudu", datetime.fromtimestamp(clock[0]).strftime("%H:%M")))
            clock[0] = datetime(2027, 1, 1, 18, 0).timestamp()
            return True

        class Son(BaseException):
            pass

        def wait(_):
            clock[0] += 5
            b.media.now = {"paused": False, "quiet": False} if tv() else None
            if clock[0] > datetime(2027, 1, 1, 23, 50).timestamp():
                raise Son

        class Saat(datetime):
            @classmethod
            def now(cls):
                return datetime.fromtimestamp(clock[0])

        with mock.patch.object(t.time, "time", lambda: clock[0]), mock.patch.object(t, "datetime", Saat), \
                mock.patch.object(pc, "tv_connected", tv), mock.patch.object(pc, "suspend", sleep), \
                mock.patch.object(pc, "input_idle", lambda: 1e9), \
                mock.patch.object(pc.WakeTimer, "set", lambda s, d: log.append(
                    ("kuruldu", datetime.fromtimestamp(d).strftime("%d %H:%M")))), \
                mock.patch.object(b.browser, "go_home", lambda u: log.append(("ana ekran",))), \
                mock.patch.object(b.sleep_now, "wait", wait):
            with self.assertRaises(Son):
                b.watch_power()
        self.assertEqual(log, [("kuruldu", "01 18:00"), ("ana ekran",), ("uyudu", "01:03"), ("kuruldu", "02 18:00")])


if __name__ == "__main__":
    unittest.main()
