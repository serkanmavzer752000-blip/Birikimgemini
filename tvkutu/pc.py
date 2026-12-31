"""Windows tarafı: fare, klavye, pencere ve tarayıcı işleri."""
import os
import shutil
import subprocess
import sys
import threading
import time

WIN = sys.platform == "win32"
KEYS = {
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "enter": 0x0D, "esc": 0x1B,
    "space": 0x20, "backspace": 0x08, "tab": 0x09, "f": 0x46, "w": 0x57, "f11": 0x7A,
    "ctrl": 0x11, "alt": 0x12, "volup": 0xAF, "voldown": 0xAE, "mute": 0xAD, "play": 0xB3,
}
EXTENDED = {"up", "down", "left", "right", "volup", "voldown", "mute", "play"}
TV_AGENT = "Mozilla/5.0 (PS4; Leanback Shell) Cobalt/24.lts.0; compatible"

if WIN:
    import ctypes
    from ctypes import wintypes as w

    user32 = ctypes.WinDLL("user32", use_last_error=True)

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
                    ("time", w.DWORD), ("extra", ctypes.c_size_t)]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD),
                    ("extra", ctypes.c_size_t)]

    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", w.DWORD), ("u", _U)]

    ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.EnumWindows.argtypes = [ENUMPROC, w.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    user32.IsWindowVisible.argtypes = [w.HWND]
    user32.SetForegroundWindow.argtypes = [w.HWND]
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("size", w.UINT), ("tick", w.DWORD)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetTickCount.restype = w.DWORD
    kernel32.CreateWaitableTimerW.argtypes = [ctypes.c_void_p, w.BOOL, w.LPCWSTR]
    kernel32.CreateWaitableTimerW.restype = w.HANDLE
    kernel32.SetWaitableTimer.argtypes = [w.HANDLE, ctypes.POINTER(ctypes.c_longlong), w.LONG,
                                          ctypes.c_void_p, ctypes.c_void_p, w.BOOL]
    kernel32.CancelWaitableTimer.argtypes = [w.HANDLE]
    user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
    user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]


def _send(*items):
    if WIN:
        user32.SendInput(len(items), (INPUT * len(items))(*items), ctypes.sizeof(INPUT))


def _mouse(flags, dx=0, dy=0, data=0):
    if WIN:
        _send(INPUT(0, _U(mi=MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0))))


def move(x, y):
    _mouse(0x0001, x, y)


def click(right=False):
    _mouse(0x0008 if right else 0x0002)
    _mouse(0x0010 if right else 0x0004)


def scroll(y):
    _mouse(0x0800, data=y)


def keys(*names):
    """Tuşlara birlikte basar: keys("ctrl", "w")."""
    if WIN:
        def ev(n, up):
            flags = (1 if n in EXTENDED else 0) | (2 if up else 0)
            return INPUT(1, _U(ki=KEYBDINPUT(KEYS[n], 0, flags, 0, 0)))
        _send(*[ev(n, False) for n in names], *[ev(n, True) for n in reversed(names)])


def text(s):
    if WIN:
        raw = s.encode("utf-16-le")
        for i in range(0, len(raw), 2):
            code = int.from_bytes(raw[i:i + 2], "little")
            _send(INPUT(1, _U(ki=KEYBDINPUT(0, code, 4, 0, 0))),
                  INPUT(1, _U(ki=KEYBDINPUT(0, code, 6, 0, 0))))


def windows(pid):
    found = []
    if WIN:
        def each(hwnd, _):
            owner = w.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
            return True
        user32.EnumWindows(ENUMPROC(each), 0)
    return found


def front(pid, wait=0.0):
    """Sürecin penceresini öne getirir; açılması için bir süre bekleyebilir."""
    end = time.time() + wait
    while True:
        hw = windows(pid)
        if hw:
            keys("alt")  # Windows, girdi almayan sürecin pencere öne almasına izin vermez
            user32.SetForegroundWindow(hw[0])
            return
        if time.time() >= end:
            return
        time.sleep(0.2)


def keep_awake():
    if WIN:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000003)


def input_idle():
    """Son fare ya da klavye girdisinden beri geçen saniye."""
    if not WIN:
        return 0.0
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    user32.GetLastInputInfo(ctypes.byref(info))
    return ((kernel32.GetTickCount() - info.tick) & 0xFFFFFFFF) / 1000


class WakeTimer:
    """Laptopu uykudan uyandıran Windows zamanlayıcısı."""

    def __init__(self):
        self.handle = kernel32.CreateWaitableTimerW(None, True, None) if WIN else None

    def set(self, when):
        """when: uyanma anı (time.time() türünden) ya da kapatmak için None."""
        if not WIN:
            return
        if when is None:
            kernel32.CancelWaitableTimer(self.handle)
            return
        # Uyandırma zamanlayıcıları güç planında kapalı olabilir
        for args in (["/setacvalueindex", "SCHEME_CURRENT", "SUB_SLEEP", "RTCWAKE", "1"],
                     ["/setactive", "SCHEME_CURRENT"]):
            subprocess.run(["powercfg", *args], creationflags=subprocess.CREATE_NO_WINDOW)
        due = ctypes.c_longlong(int((when + 11644473600) * 10_000_000))
        if not kernel32.SetWaitableTimer(self.handle, ctypes.byref(due), 0, None, None, True):
            raise ctypes.WinError(ctypes.get_last_error())


def power(action):
    if not WIN:
        return
    if action == "sleep":
        ctypes.windll.powrprof.SetSuspendState(0, 0, 0)
    else:
        subprocess.Popen(["shutdown", "/r" if action == "restart" else "/s", "/t", "3"])


def find_browser():
    roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
        for root in roots:
            if root and os.path.exists(os.path.join(root, rel)):
                return os.path.join(root, rel)
    return shutil.which("msedge") or shutil.which("chrome")


class Browser:
    """Ana ekran, siteler ve YouTube TV için ayrı profiller kullanır."""

    def __init__(self, data_dir):
        self.dir, self.exe = data_dir, find_browser()
        self.procs, self.lock, self.current = {}, threading.Lock(), "home"

    def _run(self, profile, url, *extra):
        if not self.exe:
            return
        p = subprocess.Popen([
            self.exe, "--user-data-dir=" + os.path.join(self.dir, profile), "--no-first-run",
            "--no-default-browser-check", "--disable-background-mode", "--start-fullscreen",
            *extra, url])
        old = self.procs.get(profile)
        if old is None or old.poll() is not None:
            self.procs[profile] = p
        front(self.procs[profile].pid, 10)

    def _close(self):
        for name in ("site", "yt"):
            p = self.procs.get(name)
            if p and p.poll() is None and WIN:
                for hwnd in windows(p.pid):
                    user32.PostMessageW(hwnd, 0x0010, 0, 0)
                try:
                    p.wait(4)
                except subprocess.TimeoutExpired:
                    pass

    def _home(self, url):
        p = self.procs.get("home")
        if p and p.poll() is None and windows(p.pid):
            front(p.pid)
        else:
            self._run("home", "--app=" + url)

    def home(self, url):
        self.current = "home"
        self._bg(lambda: (self._close(), self._home(url)))

    def open(self, url, tv=False):
        self.current = "yt" if tv else "site"
        extra = ["--user-agent=" + TV_AGENT] if tv else ["--new-window"]
        self._bg(lambda: (self._close(), self._run("yt" if tv else "site", url, *extra)))

    def _bg(self, job):
        def run():
            with self.lock:
                job()
        threading.Thread(target=run, daemon=True).start()
