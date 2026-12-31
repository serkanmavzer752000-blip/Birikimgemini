"""TV Kutu: TV'de ana ekran, iPhone'da kumanda. Yalnızca Python'un kendisi yeter."""
import hmac
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote_plus, urlsplit

import pc
import qr

PORT = 8765
HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
DATA = os.environ.get("TVKUTU_DATA") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "TVKutu")
CONF = os.path.join(DATA, "ayarlar.json")
HOME_URL = f"http://localhost:{PORT}/tv"
COLORS = ["#e8702a", "#7a3ff2", "#0fa3a3", "#d6336c", "#3b7a2a", "#c99700"]
DEFAULTS = [
    {"id": "yt", "name": "YouTube", "url": "https://www.youtube.com/tv", "color": "#e62b1e", "tv": True},
    {"id": "nf", "name": "Netflix", "url": "https://www.netflix.com/browse", "color": "#8e0f1a"},
    {"id": "tb", "name": "tabii", "url": "https://www.tabii.com", "color": "#0b8f6a"},
    {"id": "pv", "name": "Prime Video", "url": "https://www.primevideo.com", "color": "#1277c9"},
]
FILES = {
    "/": ("kumanda.html", "text/html; charset=utf-8"),
    "/ikon.png": ("ikon.png", "image/png"),
    "/rubik.woff2": ("rubik-latin-wght-normal.woff2", "font/woff2"),
    "/rubik-ext.woff2": ("rubik-latin-ext-wght-normal.woff2", "font/woff2"),
}


class Box:
    def __init__(self):
        os.makedirs(DATA, exist_ok=True)
        try:
            with open(CONF, encoding="utf-8") as f:
                self.conf = json.load(f)
        except (OSError, ValueError):
            self.conf = {"key": secrets.token_urlsafe(9), "tiles": DEFAULTS}
            self.save()
        self.lock = threading.Lock()
        self.seen = 0.0
        self.browser = pc.Browser(DATA)

    def save(self):
        tmp = CONF + ".yeni"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.conf, f, ensure_ascii=False, indent=1)
        os.replace(tmp, CONF)

    def state(self):
        return {"tiles": self.conf["tiles"], "phone": time.time() - self.seen < 15,
                "now": self.browser.current, "wake": self.conf.get("wake", "")}

    def watch(self):
        """Uyanma saatini kurar, laptop unutulursa uyutur."""
        timer, armed, awake = pc.WakeTimer(), None, time.time()
        while True:
            wake = self.conf.get("wake", "")
            due = next_wake(wake) if wake else None
            if due != armed:
                try:
                    timer.set(due)
                    armed = due
                except OSError:
                    pass  # sonraki turda yeniden denenir
            before = time.time()
            time.sleep(10)
            now = time.time()
            if now - before > 60:  # uykudan yeni kalkıldı, ekranı da aç
                awake = now
                pc.move(1, 0)
                pc.move(-1, 0)
            idle = min(now - max(self.seen, awake), pc.input_idle())
            if wake and armed and idle > idle_limit(self.browser.current, self.seen > awake):
                awake = now
                pc.power("sleep")

    def run(self, m):
        c = m.get("c")
        if c == "move":
            pc.move(clamp(m["x"], 2000), clamp(m["y"], 2000))
        elif c == "click":
            pc.click(bool(m.get("right")))
        elif c == "scroll":
            pc.scroll(clamp(m["y"], 2400))
        elif c == "key" and m.get("k") in pc.KEYS:
            pc.keys(m["k"])
        elif c == "back":
            if self.browser.current == "site":
                pc.keys("alt", "left")
            else:
                pc.keys("esc")
        elif c == "closetab" and self.browser.current == "site":
            pc.keys("ctrl", "w")
        elif c == "text":
            pc.text(str(m["t"])[:500])
            if m.get("enter"):
                pc.keys("enter")
        elif c == "home":
            self.browser.home(HOME_URL)
        elif c == "open":
            t = next((t for t in self.conf["tiles"] if t["id"] == m.get("id")), None)
            if t:
                self.browser.open(t["url"], bool(t.get("tv")))
        elif c == "yt":
            self.browser.open("https://www.youtube.com/results?search_query=" + quote_plus(str(m["q"])))
        elif c == "web":
            q = str(m["q"]).strip()
            self.browser.open(address(q) or "https://www.google.com/search?q=" + quote_plus(q))
        elif c == "add":
            url, name = address(str(m["url"])), str(m.get("name", "")).strip()[:24]
            if not url:
                raise ValueError("Adres geçerli değil. Örnek: site.com")
            with self.lock:
                tiles = self.conf["tiles"]
                tiles.append({"id": secrets.token_hex(4), "name": name or urlsplit(url).hostname.removeprefix("www."),
                              "url": url, "color": COLORS[len(tiles) % len(COLORS)]})
                self.save()
        elif c == "del":
            with self.lock:
                self.conf["tiles"] = [t for t in self.conf["tiles"] if t["id"] != m.get("id")]
                self.save()
        elif c == "wake":
            t = str(m["t"])
            if t and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
                raise ValueError("Saat geçerli değil")
            with self.lock:
                self.conf["wake"] = t
                self.save()
        elif c == "power" and m.get("a") in ("sleep", "off", "restart"):
            threading.Timer(0.5, pc.power, [m["a"]]).start()


def next_wake(hhmm, now=None):
    now = now or datetime.now()
    h, m = map(int, hhmm.split(":"))
    due = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if due <= now:
        due += timedelta(days=1)
    return due.timestamp()


def idle_limit(current, used):
    """Kullanılıp ana ekranda bırakıldıysa 30 dakika.

    Film açıkken kumandaya dokunulmaz, yeni uyanınca da sahibi beklenir: 4 saat.
    """
    return 30 * 60 if current == "home" and used else 4 * 3600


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
        ok = p.scheme in ("http", "https") and p.hostname and "." in p.hostname
    except ValueError:
        return None
    return s if ok else None


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # paket göndermez, yalnızca çıkış adresini öğrenir
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    timeout = 60
    box = None

    def log_message(self, *a):
        pass

    def reply(self, code, body=b"", kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=86400" if kind == "font/woff2" else "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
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

    def page(self, name):
        with open(os.path.join(WEB, name), "rb") as f:
            return f.read()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in FILES:
            name, kind = FILES[path]
            self.reply(200, self.page(name), kind)
        elif path == "/tv" and self.local():
            key = json.dumps(self.box.conf["key"]).encode()
            self.reply(200, self.page("tv.html").replace(b'"__KEY__"', key), "text/html; charset=utf-8")
        elif path == "/api/state" and self.allowed():
            s = self.box.state()
            if self.local():
                base = f"{lan_ip()}:{PORT}"
                s["qr"] = qr.make(f"http://{base}/?k={self.box.conf['key']}")
                s["address"] = base
            self.reply(200, s)
        else:
            self.reply(403 if path.startswith("/api") else 404, {"error": "İzin yok"})

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if size > 20000:
            self.close_connection = True
            return self.reply(413, {"error": "Çok büyük"})
        raw = self.rfile.read(size)
        if self.path != "/api/cmd" or not self.allowed():
            return self.reply(403, {"error": "İzin yok"})
        try:
            for m in json.loads(raw):
                self.box.run(m)
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as e:
            msg = str(e) if type(e) is ValueError else "Komut anlaşılmadı"
            return self.reply(400, {"error": msg})
        self.reply(200, self.box.state())


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = not pc.WIN  # Windows'ta aynı kapıyı iki kez açtırır


def install():
    """Windows açılınca başlasın diye Başlangıç klasörüne kısayol koyar."""
    env = dict(os.environ, KUTU_PY=os.path.join(os.path.dirname(sys.executable), "pythonw.exe"),
               KUTU_APP=os.path.join(HERE, "tvkutu.py"), KUTU_DIR=HERE)
    ps = ("$l=(New-Object -ComObject WScript.Shell).CreateShortcut("
          "(Join-Path ([Environment]::GetFolderPath('Startup')) 'TV Kutu.lnk'));"
          "$l.TargetPath=$env:KUTU_PY;$l.Arguments='\"'+$env:KUTU_APP+'\"';"
          "$l.WorkingDirectory=$env:KUTU_DIR;$l.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, check=True)


def main():
    if "--kur" in sys.argv:
        install()
        return
    box = Handler.box = Box()
    try:
        server = Server(("0.0.0.0", PORT), Handler)
    except OSError:
        return  # zaten çalışıyor
    pc.keep_awake()
    threading.Thread(target=box.watch, daemon=True).start()
    if "--ekransiz" not in sys.argv:
        box.browser.home(HOME_URL)
    server.serve_forever()


if __name__ == "__main__":
    main()
