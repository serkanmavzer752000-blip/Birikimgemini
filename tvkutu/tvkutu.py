"""TV Kutu: TV'de ana ekran, iPhone'da kumanda. Yalnızca Python'un kendisi yeter."""
import hashlib
import hmac
import json
import logging
import logging.handlers
import os
import re
import secrets
import socket
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote_plus, urlsplit

import pc
import qr
from tarayici import Browser, Media, base_domain

PORT = 8765
HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
DATA = os.environ.get("TVKUTU_DATA") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "TVKutu")
HOME_URL = f"http://localhost:{PORT}/tv"
COLORS = ["#c2541b", "#7a3ff2", "#0b7f86", "#c22a63", "#3b7a2a", "#8a6a00"]
DEFAULTS = [
    {"id": "yt", "name": "YouTube", "url": "https://www.youtube.com/tv", "color": "#d3261a", "tv": True},
    {"id": "nf", "name": "Netflix", "url": "https://www.netflix.com/browse", "color": "#8e0f1a"},
    {"id": "tb", "name": "tabii", "url": "https://www.tabii.com", "color": "#08765a"},
    {"id": "pv", "name": "Prime Video", "url": "https://www.primevideo.com", "color": "#1169b3"},
]
FILES = {
    "/ikon.png": ("ikon.png", "image/png"),
    "/rubik.woff2": ("rubik-latin-wght-normal.woff2", "font/woff2"),
    "/rubik-ext.woff2": ("rubik-latin-ext-wght-normal.woff2", "font/woff2"),
}
CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
log = logging.getLogger("tvkutu")


# --- Uyku kuralları

def in_window(start, end, now):
    """now ("SS:DD") başlangıç ile bitiş arasında mı? Bitiş gece yarısını aşabilir."""
    return start <= now < end if start < end else now >= start or now < end


def next_wake(hhmm, now=None):
    now = now or datetime.now()
    h, m = map(int, hhmm.split(":"))
    due = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if due <= now:
        due += timedelta(days=1)
    return due.timestamp()


def should_sleep(now, ready, awake, used, playing, tv_lost):
    """Hazır saatlerin dışında uyuma kararı. Bütün değerler saniye olarak zaman damgasıdır.

    ready: hazır saatlerin içinde miyiz, awake: son uyanış, used: son kumanda ya da girdi,
    playing: videonun son oynadığı an, tv_lost: TV'nin kapandığı an ya da None.
    """
    if ready or now - awake < 600:
        return False
    if tv_lost and now - tv_lost >= 180 and now - used >= 180:
        return True
    return now - max(awake, used, playing) >= 1800


class Box:
    def __init__(self):
        os.makedirs(DATA, exist_ok=True)
        self.path = os.path.join(DATA, "ayarlar.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                conf = json.load(f)
        except (OSError, ValueError):
            conf = {}
        self.conf = {"key": secrets.token_urlsafe(9), "tiles": DEFAULTS, "wake": "18:00",
                     "until": "00:00", "recent": [], **conf}
        self.lock = threading.RLock()
        self.save()
        self.seen = self.used = 0.0
        self.tv = None
        self.sleep_now = threading.Event()
        self.browser = Browser(DATA)
        self.media = Media(self.browser)
        self.version = hashlib.sha1(page("kumanda.html")).hexdigest()[:10]

    def save(self):
        with self.lock:
            tmp = self.path + ".yeni"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.conf, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)

    def state(self):
        m = self.media.now
        return {
            "tiles": self.conf["tiles"], "phone": time.time() - self.seen < 15,
            "now": self.browser.current, "busy": self.browser.busy, "v": self.version,
            "wake": self.conf["wake"], "until": self.conf["until"], "plugged": pc.plugged(),
            "media": m and {k: m[k] for k in ("t", "d", "paused", "title")},
            "recent": [{k: r[k] for k in ("id", "title", "t", "d", "site")} for r in self.conf["recent"]],
            "lan": read_json(os.path.join(DATA, "uyandirma.json")),
        }

    # --- Kaldığın yer
    def remember(self, m):
        """Beş dakikadan uzun videoları adresi ve dakikasıyla saklar, bitince siler."""
        if self.browser.current != "site" or not m["d"] or m["d"] < 300 or m["t"] < 60:
            return
        url = m["url"]
        rid = hashlib.sha1(url.encode()).hexdigest()[:10]
        with self.lock:
            rest = [r for r in self.conf["recent"] if r["id"] != rid]
            if m["t"] < m["d"] * 0.95:
                title = re.sub(r"^\(\d+\)\s*", "", m["title"]).strip()[:90]
                rest.insert(0, {"id": rid, "url": url, "title": title or base_domain(url),
                                "site": base_domain(url), "t": int(m["t"]), "d": int(m["d"])})
            self.conf["recent"] = rest[:8]
            self.save()

    def leave(self):
        """Siteden çıkmadan önce dakikayı kaydeder."""
        m = self.media.refresh()
        if m:
            self.remember(m)
        self.media.now = None

    def background(self, job, *args, **kw):
        def run():
            try:
                self.leave()
                job(*args, **kw)
            except Exception:
                log.exception("Tarayıcı işi yapılamadı")
        threading.Thread(target=run, daemon=True).start()

    def open(self, url, tv=False, resume=None):
        if self.browser.busy:
            raise ValueError("Bir saniye, önceki açılıyor")
        self.media.resume = resume
        self.background(self.browser.go, url, tv)

    # --- Sürekli çalışan işler
    def watch_media(self):
        saved = 0.0
        while True:
            try:
                m = self.media.refresh()
                if m and not m["paused"] and time.time() - saved > 20:
                    saved = time.time()
                    self.remember(m)
                b = self.browser
                if b.current != "desktop" and not b.busy and b.exe and not b.alive(b.current):
                    log.info("%s penceresi kapanmış, ana ekrana dönülüyor", b.current)
                    time.sleep(1)
                    if not b.busy and b.current != "desktop":
                        b.go_home(HOME_URL)
            except Exception:
                log.exception("Video izlenemedi")
                time.sleep(10)
            time.sleep(2)

    def watch_power(self):
        """Saatinde uyandırır, iş bitince uyutur, TV açılınca ana ekranı öne getirir."""
        timer, armed = pc.WakeTimer(), None
        awake = last = time.time()
        playing, lost, hold = 0.0, None, False
        while True:
            try:
                now = time.time()
                if now - last > 30:
                    log.info("Uyandı")
                    awake, lost, hold, self.tv = now, None, False, None
                    pc.move(1, 0)  # saatinde uyanınca ekran kapalı kalır, girdi onu açar
                    pc.move(-1, 0)
                if hold and pc.input_idle() < 5:
                    hold = False
                pc.keep_awake(not hold)

                wake = self.conf["wake"]
                due = next_wake(wake) if wake else None
                if due != armed:
                    timer.set(due)
                    armed = due

                tv = pc.tv_connected()
                if tv and self.tv is not True:
                    log.info("TV bağlı")
                    pc.use_tv_only()
                    if self.tv is False and self.browser.current == "home" and not self.browser.busy:
                        self.browser.go_home(HOME_URL)
                if tv is False and self.tv:
                    log.info("TV kapandı")
                    lost = now
                elif tv:
                    lost = None
                self.tv = tv

                m = self.media.now
                if m and not m["paused"] and not m["quiet"]:
                    playing = now
                used = max(self.used, now - pc.input_idle())
                ready = not wake or in_window(wake, self.conf["until"], datetime.now().strftime("%H:%M"))
                if self.sleep_now.is_set() or not hold and should_sleep(now, ready, awake, used, playing, lost):
                    log.info("Uyuyor")
                    self.sleep_now.clear()
                    self.media.pause()
                    self.leave()
                    self.browser.go_home(HOME_URL)
                    pc.keep_awake(False)
                    last = time.time()
                    hold = not pc.suspend()
                    if hold:
                        log.info("Uyku modu kullanılamadı, ekran kapatıldı")
                    if time.time() - last < 30:
                        # Uyanış buradan anlaşılmadı: yeniden denemeden önce süre tanı
                        awake = time.time()
                    continue
                last = now
            except Exception:
                log.exception("Uyku takibinde hata")
                last = time.time()
            self.sleep_now.wait(5)

    # --- Kumandadan gelenler
    def run(self, m):
        c, b = m.get("c"), self.browser
        if c == "move":
            pc.move(clamp(m["x"], 2000), clamp(m["y"], 2000))
        elif c == "click":
            pc.click(bool(m.get("right")))
        elif c == "scroll":
            pc.scroll(clamp(m["y"], 2400))
        elif c == "key" and m.get("k") in pc.KEYS:
            pc.keys(m["k"])
        elif c == "back":
            pc.keys(*(("alt", "left") if b.current == "site" else ("esc",)))
        elif c == "toggle":
            self.media.toggle()
            self.media.refresh()
        elif c == "seek":
            self.media.seek(clamp(m["s"], 600))
            self.media.refresh()
        elif c == "seekto":
            self.media.seek_to(clamp(m["t"], 360000))
            self.media.refresh()
        elif c == "full":
            self.media.full()
        elif c == "ads":
            n = b.close_ads() if b.current == "site" else 0
            if not n:
                raise ValueError("Açık reklam sekmesi yok")
        elif c == "text":
            pc.text(str(m["t"])[:500])
            if m.get("enter"):
                pc.keys("enter")
        elif c == "home":
            self.background(b.go_home, HOME_URL)
        elif c == "desktop":
            self.background(b.close_all)
        elif c == "open":
            t = self.find("tiles", m)
            self.open(t["url"], bool(t.get("tv")))
        elif c == "resume":
            r = self.find("recent", m)
            self.open(r["url"], resume=(r["t"], r["d"], time.time() + 600)
                      if base_domain(r["url"]) != "netflix.com" else None)
        elif c == "yt":
            self.open("https://www.youtube.com/results?search_query=" + quote_plus(str(m["q"])))
        elif c == "web":
            q = str(m["q"]).strip()
            self.open(address(q) or "https://www.google.com/search?q=" + quote_plus(q))
        elif c == "add":
            url, name = address(str(m["url"])), str(m.get("name", "")).strip()[:24]
            if not url:
                raise ValueError("Adres geçerli değil. Örnek: site.com")
            with self.lock:
                tiles = self.conf["tiles"]
                name = name or urlsplit(url).hostname.removeprefix("www.")[:24]
                self.conf["tiles"] = tiles + [{"id": secrets.token_hex(4), "name": name, "url": url,
                                               "color": COLORS[len(tiles) % len(COLORS)]}]
                self.save()
        elif c in ("del", "first", "forget"):
            key = "recent" if c == "forget" else "tiles"
            with self.lock:
                item = self.find(key, m)
                rest = [x for x in self.conf[key] if x is not item]
                self.conf[key] = [item] + rest if c == "first" else rest
                self.save()
        elif c == "ready":
            start, end = str(m["from"]), str(m["until"])
            if start and not (CLOCK.fullmatch(start) and CLOCK.fullmatch(end) and start != end):
                raise ValueError("Başlangıç ve bitiş saatini farklı seç")
            with self.lock:
                self.conf["wake"] = start
                if start:
                    self.conf["until"] = end
                self.save()
        elif c == "power" and m.get("a") == "sleep":
            self.sleep_now.set()
        elif c == "power" and m.get("a") in ("off", "restart"):
            threading.Thread(target=self.stop, args=[m["a"] == "restart"], daemon=True).start()
        elif c == "quit":
            threading.Timer(0.3, self.end).start()

    def find(self, key, m):
        item = next((x for x in self.conf[key] if x["id"] == m.get("id")), None)
        if not item:
            raise ValueError("Bu kayıt artık yok")
        return item

    def stop(self, restart):
        self.leave()
        self.browser.close_all()
        pc.shutdown(restart)

    def end(self):
        try:
            self.leave()
            self.browser.close_all()
        finally:
            os._exit(0)


def clamp(v, lim):
    return max(-lim, min(lim, int(v)))


def address(s):
    """'site.com' ya da tam adresi güvenli bir http(s) adresine çevirir, değilse None."""
    s = s.strip()
    if not s or any(ch.isspace() for ch in s):
        return None
    if "://" not in s:
        s = "https://" + s
    try:
        p = urlsplit(s)
        ok = p.scheme in ("http", "https") and p.hostname and "." in p.hostname.strip(".")
    except ValueError:
        return None
    return s if ok else None


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # paket göndermez, yalnızca çıkış adresini öğrenir
            return s.getsockname()[0]
        except OSError:
            return ""


def page(name):
    with open(os.path.join(WEB, name), "rb") as f:
        return f.read()


def read_json(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    timeout = 60
    box = None

    def log_message(self, *a):
        pass

    def reply(self, code, body=b"", kind="application/json", cache="no-store"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return (self.client_address[0] == "127.0.0.1"
                and self.headers.get("Host") == f"localhost:{PORT}")

    def allowed(self):
        given = self.headers.get("X-Kutu", "")
        if not hmac.compare_digest(given.encode(), self.box.conf["key"].encode()):
            return False
        if not self.local():
            self.box.seen = time.time()
        return True

    def do_GET(self):
        path, html = urlsplit(self.path).path, "text/html; charset=utf-8"
        if path == "/":
            # Laptop uyurken de açılabilsin diye telefonda saklanır; sürüm değişince yenilenir
            body = page("kumanda.html").replace(b"__V__", self.box.version.encode())
            self.reply(200, body, html, "max-age=2592000")
        elif path in FILES:
            self.reply(200, page(FILES[path][0]), FILES[path][1], "max-age=2592000")
        elif path == "/tv" and self.local():
            key = json.dumps(self.box.conf["key"]).encode()
            self.reply(200, page("tv.html").replace(b'"__KEY__"', key), html)
        elif path == "/api/state" and self.allowed():
            s = self.box.state()
            if self.local():
                ip = lan_ip()
                s["qr"] = qr.make(f"http://{ip}:{PORT}/?k={self.box.conf['key']}") if ip else []
            self.reply(200, s)
        else:
            self.reply(403 if path.startswith("/api") else 404, {"error": "İzin yok"})

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if not 0 <= size <= 20000:
            self.close_connection = True
            return self.reply(413, {"error": "İstek geçersiz"})
        raw = self.rfile.read(size)
        if self.path != "/api/cmd" or not self.allowed():
            return self.reply(403, {"error": "İzin yok"})
        if not self.local():
            self.box.used = time.time()
        try:
            for m in json.loads(raw):
                self.box.run(m)
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as e:
            return self.reply(400, {"error": str(e) if type(e) is ValueError else "Komut anlaşılmadı"})
        except Exception:
            log.exception("Komut yapılamadı")
            return self.reply(500, {"error": "Laptopta bir hata oldu"})
        self.reply(200, self.box.state())


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = not pc.WIN  # Windows'ta aynı kapıyı iki kez açtırır

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            log.exception("Bağlantı hatası")


def tell_running(command):
    """Çalışan TV Kutu'ya komut gönderir. Ulaşamazsa False."""
    conf = read_json(os.path.join(DATA, "ayarlar.json")) or {}
    req = urllib.request.Request(f"http://localhost:{PORT}/api/cmd", json.dumps([{"c": command}]).encode(),
                                 {"X-Kutu": conf.get("key", "")})
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5).close()
        return True
    except OSError:
        return False


def main():
    if "--kur" in sys.argv or "--kaldir" in sys.argv:
        import kurulum
        return kurulum.run("--kaldir" in sys.argv, DATA, lambda: tell_running("quit"), PORT)
    os.makedirs(DATA, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        os.path.join(DATA, "kayit.txt"), maxBytes=300_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    try:
        server = Server(("0.0.0.0", PORT), Handler)
    except OSError:
        tell_running("home")  # zaten çalışıyor, ana ekranı öne getir
        return 0
    box = Handler.box = Box()
    log.info("Başladı, tarayıcı: %s", box.browser.exe)
    if "--ekransiz" in sys.argv:
        box.browser.exe = None
    else:
        pc.use_tv_only() if pc.tv_connected() else None
        box.background(box.browser.go_home, HOME_URL)
    threading.Thread(target=box.watch_power, daemon=True).start()
    threading.Thread(target=box.watch_media, daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
