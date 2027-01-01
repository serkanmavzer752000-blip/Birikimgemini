"""Windows tarafı: fare, klavye, pencere, ekran ve uyku işleri.

Başka sistemlerde içe aktarılabilir ama girdi ve uyku işleri hiçbir şey yapmaz.
"""
import ctypes
import os
import shutil
import struct
import subprocess
import sys
import time

WIN = sys.platform == "win32"
KEYS = {
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "enter": 0x0D, "esc": 0x1B,
    "space": 0x20, "backspace": 0x08, "tab": 0x09, "f": 0x46, "w": 0x57,
    "ctrl": 0x11, "alt": 0x12, "volup": 0xAF, "voldown": 0xAE, "mute": 0xAD, "play": 0xB3,
}
EXTENDED = {"up", "down", "left", "right", "volup", "voldown", "mute", "play"}
# Laptopun kendi ekranı ve sanal ekranlar: bunların dışındaki her çıkış TV sayılır
NOT_TV = {0x80000000, 6, 11, 13, 16, 17}

if WIN:
    from ctypes import wintypes as w

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    powrprof = ctypes.WinDLL("powrprof", use_last_error=True)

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

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("size", w.UINT), ("tick", w.DWORD)]

    ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    PDW = ctypes.POINTER(w.DWORD)
    user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.EnumWindows.argtypes = [ENUMPROC, w.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [w.HWND, PDW]
    user32.IsWindowVisible.argtypes = [w.HWND]
    user32.SetForegroundWindow.argtypes = [w.HWND]
    user32.GetForegroundWindow.restype = w.HWND
    user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
    user32.GetDisplayConfigBufferSizes.argtypes = [w.UINT, PDW, PDW]
    user32.QueryDisplayConfig.argtypes = [w.UINT, PDW, ctypes.c_void_p, PDW, ctypes.c_void_p,
                                          ctypes.c_void_p]
    user32.SetDisplayConfig.argtypes = [w.UINT, ctypes.c_void_p, w.UINT, ctypes.c_void_p, w.UINT]
    kernel32.GetTickCount.restype = w.DWORD
    kernel32.SetThreadExecutionState.argtypes = [w.DWORD]
    kernel32.SetThreadExecutionState.restype = w.DWORD
    kernel32.GetSystemPowerStatus.argtypes = [ctypes.c_void_p]
    kernel32.CreateWaitableTimerW.argtypes = [ctypes.c_void_p, w.BOOL, w.LPCWSTR]
    kernel32.CreateWaitableTimerW.restype = w.HANDLE
    kernel32.SetWaitableTimer.argtypes = [w.HANDLE, ctypes.POINTER(ctypes.c_longlong), w.LONG,
                                          ctypes.c_void_p, ctypes.c_void_p, w.BOOL]
    kernel32.CancelWaitableTimer.argtypes = [w.HANDLE]
    powrprof.SetSuspendState.argtypes = [ctypes.c_ubyte] * 3
    powrprof.SetSuspendState.restype = ctypes.c_ubyte
    powrprof.IsPwrSuspendAllowed.restype = ctypes.c_ubyte


# --- Fare ve klavye

def _send(*items):
    if WIN and items:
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
    """Tuşlara birlikte basar: keys("alt", "left")."""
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


def input_idle():
    """Son fare ya da klavye girdisinden beri geçen saniye."""
    if not WIN:
        return 1e9
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    user32.GetLastInputInfo(ctypes.byref(info))
    return ((kernel32.GetTickCount() - info.tick) & 0xFFFFFFFF) / 1000


# --- Pencereler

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
    while WIN:
        found = windows(pid)
        if found:
            if user32.GetForegroundWindow() not in found:
                # Windows yalnızca son girdiyi gönderen sürece izin verir. Boş fare girdisi
                # bu izni sağlar; Alt tuşu da sağlardı ama tarayıcı menüsünü açar.
                _mouse(0)
                user32.SetForegroundWindow(found[0])
            return True
        if time.time() >= end:
            return False
        time.sleep(0.2)
    return True


def close_windows(pid):
    for hwnd in windows(pid):
        user32.PostMessageW(hwnd, 0x0010, 0, 0)


# --- Ekran

def tv_connected():
    """HDMI'da açık bir TV var mı? Windows söyleyemiyorsa None."""
    if not WIN:
        return None
    paths, modes = w.DWORD(), w.DWORD()
    if user32.GetDisplayConfigBufferSizes(1, ctypes.byref(paths), ctypes.byref(modes)):
        return None
    p = ctypes.create_string_buffer(72 * max(1, paths.value))
    m = ctypes.create_string_buffer(64 * max(1, modes.value))
    if user32.QueryDisplayConfig(1, ctypes.byref(paths), p, ctypes.byref(modes), m, None):
        return None
    return has_tv(p.raw, paths.value)


def has_tv(raw, count):
    """DISPLAYCONFIG_PATH_INFO dizisinde takılı bir dış ekran arar."""
    for i in range(count):
        tech, = struct.unpack_from("<I", raw, i * 72 + 36)
        available, = struct.unpack_from("<I", raw, i * 72 + 60)
        if available and tech not in NOT_TV:
            return True
    return False


def use_tv_only():
    """Win+P > Yalnızca ikinci ekran ile aynı iş."""
    if WIN:
        user32.SetDisplayConfig(0, None, 0, None, 0x80 | 0x08)


# --- Güç

def keep_awake(on):
    """Çağıran iş parçacığı yaşadıkça geçerlidir, hep aynı parçacıktan çağır."""
    if WIN:
        kernel32.SetThreadExecutionState(0x80000003 if on else 0x80000000)


def plugged():
    if not WIN:
        return True
    s = ctypes.create_string_buffer(12)
    kernel32.GetSystemPowerStatus(s)
    return s.raw[0] != 0


def suspend():
    """Uyutur ve uyanınca döner. Modern bekleme kullanan laptopta ekranı kapatıp False döner."""
    if not WIN:
        return True
    old = ctypes.c_ubyte()
    ctypes.WinDLL("ntdll").RtlAdjustPrivilege(19, 1, 0, ctypes.byref(old))  # kapatma ve uyutma izni
    if powrprof.IsPwrSuspendAllowed() and powrprof.SetSuspendState(0, 0, 0):
        return True
    user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)
    return False


def shutdown(restart=False):
    if WIN:
        subprocess.Popen(["shutdown", "/r" if restart else "/s", "/t", "3"],
                         creationflags=subprocess.CREATE_NO_WINDOW)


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
        due = ctypes.c_longlong(int((when + 11644473600) * 10_000_000))
        if not kernel32.SetWaitableTimer(self.handle, ctypes.byref(due), 0, None, None, True):
            raise ctypes.WinError(ctypes.get_last_error())


def find_browser():
    if os.environ.get("TVKUTU_BROWSER"):
        return os.environ["TVKUTU_BROWSER"]
    roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
        for root in roots:
            if root and os.path.exists(os.path.join(root, rel)):
                return os.path.join(root, rel)
    return shutil.which("msedge") or shutil.which("chrome")
