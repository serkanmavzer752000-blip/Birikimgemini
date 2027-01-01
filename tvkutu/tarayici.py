"""Tarayıcı pencereleri ve sayfada oynayan video."""
import json
import logging
import os
import subprocess
import threading
import time
from urllib.parse import urlsplit

import cdp
import pc

log = logging.getLogger("tvkutu")
TV_AGENT = "Mozilla/5.0 (PS4; Leanback Shell) Cobalt/24.lts.0; compatible"
# Kendi kısayolları düzgün çalışan oynatıcılar: tam ekranı F tuşuyla açılır
KEY_SITES = ("youtube.com", "netflix.com", "primevideo.com", "disneyplus.com")

# En büyük görünür videoyu bulur, oynayana öncelik verir
FIND = """(()=>{const all=[];const walk=d=>{all.push(...d.querySelectorAll('video'));
for(const f of d.querySelectorAll('iframe')){try{if(f.contentDocument)walk(f.contentDocument)}catch{}}};
walk(document);let best=null,top=0;for(const v of all){const r=v.getBoundingClientRect(),
s=r.width*r.height*(v.paused?1:3);if(r.width*r.height>20000&&v.readyState>0&&s>top){top=s;best=v}}return best})()"""
PROBE = f"""(()=>{{const v={FIND};if(!v)return null;const r=v.getBoundingClientRect();
return {{t:v.currentTime,d:isFinite(v.duration)?v.duration:null,paused:v.paused||v.ended,
quiet:v.muted||v.volume===0,size:r.width*r.height}}}})()"""
TOGGLE = f"(()=>{{const v={FIND};if(!v)return false;v.paused?v.play().catch(()=>{{}}):v.pause();return true}})()"
SEEK = ("(()=>{const v=%s;if(!v)return false;const d=isFinite(v.duration)?v.duration:1e9;"
        "v.currentTime=Math.max(0,Math.min(d-1,%s));return true})()")
PAUSE = f"(()=>{{const v={FIND};if(v)v.pause();return true}})()"
# Oynatıcının kendi düğmeleri kalsın diye videoyu saran kutuyu büyütür, olmazsa videoyu
FULL = f"""(async()=>{{const v={FIND};if(!v)return false;const doc=v.ownerDocument;
if(doc.fullscreenElement){{await doc.exitFullscreen();return true}}
const a=v.getBoundingClientRect();let box=v;for(let e=v.parentElement;e&&e!==doc.body;e=e.parentElement){{
const r=e.getBoundingClientRect();if(r.width>a.width*1.1||r.height>a.height*1.25||r.height<a.height*.9)break;box=e}}
const wait=()=>new Promise(r=>setTimeout(r,350));
try{{await box.requestFullscreen()}}catch{{try{{await v.requestFullscreen()}}catch{{return false}}return true}}
await wait();const r=v.getBoundingClientRect(),w=doc.defaultView;
if(box!==v&&r.width<w.innerWidth*.9&&r.height<w.innerHeight*.9){{
await doc.exitFullscreen();await v.requestFullscreen().catch(()=>{{}})}}return true}})()"""


def base_domain(url):
    host = urlsplit(url).hostname or ""
    parts = host.split(".")
    if parts[-1].isdigit():
        return host
    n = 3 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in ("com", "org", "net", "gov", "edu", "co") else 2
    return ".".join(parts[-n:])


class Browser:
    """Ana ekran, siteler ve YouTube TV için ayrı profiller kullanır."""

    def __init__(self, data_dir):
        self.dir, self.exe = data_dir, pc.find_browser()
        self.procs, self.lock = {}, threading.RLock()
        self.current, self.main, self.busy = "home", None, False

    # --- Yerel kapı
    def port(self, profile):
        """Açık profilin (kapı, tarayıcı adresi) çifti, yoksa None."""
        if not self.alive(profile):
            return None
        try:
            with open(self._port_file(profile), encoding="ascii") as f:
                port, path = f.read().split()[:2]
            return int(port), f"ws://127.0.0.1:{port}{path}"
        except (OSError, ValueError):
            return None

    def _port_file(self, profile):
        return os.path.join(self.dir, profile, "DevToolsActivePort")

    def alive(self, profile):
        p = self.procs.get(profile)
        return p is not None and p.poll() is None

    def targets(self, profile=None):
        found = self.port(profile or self.current)
        return cdp.targets(found[0]) if found else []

    def pages(self, profile=None):
        return [t for t in self.targets(profile)
                if t["type"] == "page" and not t["url"].startswith(("devtools:", "chrome-extension:"))]

    # --- Açma ve kapama
    def _run(self, profile, url, *extra):
        if not self.exe:
            raise OSError("Edge ya da Chrome bulunamadı")
        try:
            os.remove(self._port_file(profile))
        except OSError:
            pass
        self._prepare(profile)
        args = [self.exe, "--user-data-dir=" + os.path.join(self.dir, profile), "--no-first-run",
                "--no-default-browser-check", "--disable-background-mode", "--start-fullscreen",
                "--hide-crash-restore-bubble", "--lang=tr", "--autoplay-policy=no-user-gesture-required",
                "--remote-debugging-port=0", *extra, url]
        self.procs[profile] = p = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pc.front(p.pid, 15)
        for _ in range(40):
            pages = self._try(self.pages, profile) or []
            if pages:
                self.main = pages[-1]["id"]
                self._try(self._fullscreen, profile, pages[-1])
                return
            time.sleep(0.25)
        log.warning("%s: tarayıcı kapısı açılmadı", profile)

    def _prepare(self, profile):
        """Yeni profilde çeviri ve parola balonlarını kapatır, TV'de önüne çıkmasınlar."""
        path = os.path.join(self.dir, profile, "Default", "Preferences")
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"translate": {"enabled": False}, "credentials_enable_service": False,
                           "intl": {"accept_languages": "tr,en"}}, f)

    def _fullscreen(self, profile, page):
        with cdp.Conn(self.port(profile)[1]) as c:
            win = c.call("Browser.getWindowForTarget", targetId=page["id"])
            if win["bounds"].get("windowState") != "fullscreen":
                c.call("Browser.setWindowBounds", windowId=win["windowId"],
                       bounds={"windowState": "fullscreen"})

    def _try(self, job, *args):
        try:
            return job(*args)
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.info("%s: %s", getattr(job, "__name__", "iş"), e)
            return None

    def _quit(self, profile):
        if not self.alive(profile):
            return
        p, found = self.procs[profile], self.port(profile)
        try:
            if found:
                with cdp.Conn(found[1]) as c:
                    c.call("Browser.close")
        except OSError:
            pass  # kapanırken bağlantıyı da kesebilir
        for step in (None, lambda: pc.close_windows(p.pid), p.terminate):
            if step:
                step()
            try:
                p.wait(5)
                return
            except subprocess.TimeoutExpired:
                log.info("%s kapanmadı, zorlanıyor", profile)

    def _close_sites(self):
        for profile in ("site", "yt"):
            self._quit(profile)

    def go_home(self, url):
        with self.lock:
            self.current, self.busy = "home", True
            try:
                self._close_sites()
                if self.alive("home") and pc.front(self.procs["home"].pid):
                    return
                self._quit("home")
                self._run("home", "--app=" + url)
            finally:
                self.busy = False

    def go(self, url, tv=False):
        with self.lock:
            profile = "yt" if tv else "site"
            self.current, self.busy = profile, True
            try:
                self._close_sites()
                self._run(profile, url, *(["--user-agent=" + TV_AGENT] if tv else []))
            finally:
                self.busy = False

    def close_all(self):
        """Bütün pencereleri kapatıp masaüstünü bırakır."""
        with self.lock:
            self.current = "desktop"
            for profile in ("site", "yt", "home"):
                self._quit(profile)

    def close_ads(self):
        """Filmin dışındaki sekmeleri kapatır; kapatılan sayısını döndürür."""
        pages = self.pages()
        if len(pages) < 2:
            return 0
        main = next((p for p in pages if p["id"] == self.main), pages[-1])
        others = [p for p in pages if p is not main]
        drop = [p for p in others if base_domain(p["url"]) != base_domain(main["url"])] or others[:1]
        port = self.port(self.current)[0]
        for p in drop:
            cdp.http(port, "/json/close/" + p["id"])
        keep = [p for p in pages if p not in drop]
        cdp.http(port, "/json/activate/" + keep[0]["id"])
        return len(drop)


class Media:
    """Açık sayfadaki videoyu izler ve yönetir."""

    def __init__(self, browser):
        self.b, self.now, self.ws, self.resume = browser, None, None, None

    def _probe(self, target):
        with cdp.Conn(target["webSocketDebuggerUrl"], 2) as c:
            return c.js(PROBE)

    def refresh(self):
        """Videonun durumunu okur. Video yoksa now None olur."""
        best = None
        if self.b.current in ("site", "yt") and not self.b.busy:
            try:
                targets = self.b.targets()
            except (OSError, ValueError):
                targets = []
            pages = {t["id"]: t for t in targets if t["type"] == "page"}
            for t in targets:
                if t["type"] not in ("page", "iframe") or "webSocketDebuggerUrl" not in t:
                    continue
                try:
                    m = self._probe(t)
                except (OSError, ValueError):
                    continue
                if m and (best is None or self._rank(m) > self._rank(best)):
                    page = pages.get(t["id"]) or pages.get(t.get("parentId")) \
                        or pages.get(self.b.main) or next(iter(pages.values()), t)
                    best = dict(m, ws=t["webSocketDebuggerUrl"], url=page["url"], title=page["title"])
        self.now, self.ws = best, best and best["ws"]
        if best and self.resume:
            self._resume(best)
        return best

    @staticmethod
    def _rank(m):
        return m["size"] * (1 if m["paused"] else 3)

    def _resume(self, m):
        """Aynı uzunlukta video açıldıysa kaldığı yere sarar. Öndeki reklam farklı uzunluktadır."""
        t, d, until = self.resume
        if time.time() > until:
            self.resume = None
        elif m["d"] and abs(m["d"] - d) < 3:
            self.resume = None
            if m["t"] < t - 30:
                self._js(SEEK % (FIND, float(t)))

    def _js(self, code):
        if not self.ws:
            return False
        try:
            with cdp.Conn(self.ws) as c:
                return bool(c.js(code))
        except (OSError, ValueError) as e:
            log.info("video komutu: %s", e)
            return False

    def _keyed(self, *sites):
        return bool(self.now) and base_domain(self.now["url"]) in sites

    def toggle(self):
        if not self._js(TOGGLE):
            pc.keys("play")

    def pause(self):
        self._js(PAUSE)

    def seek(self, step):
        # Netflix, videonun dışarıdan sarılmasına hata verir; kendi tuşları 10 saniye sarar
        if self._keyed("netflix.com") or not self._js(SEEK % (FIND, f"v.currentTime+({int(step)})")):
            pc.keys("right" if step > 0 else "left")

    def seek_to(self, t):
        if self._keyed("netflix.com"):
            raise ValueError("Netflix'te yalnızca 10 saniye sarabilirsin")
        self._js(SEEK % (FIND, float(t)))

    def full(self):
        if self._keyed(*KEY_SITES) or not self._js(FULL):
            pc.keys("f")
