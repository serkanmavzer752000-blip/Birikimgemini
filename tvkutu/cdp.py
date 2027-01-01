"""Tarayıcının yerel geliştirici kapısına bağlanan küçük istemci (yalnızca 127.0.0.1)."""
import base64
import json
import os
import socket
import struct
import urllib.request

_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


def http(port, path, method="GET"):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
    with _open(req, timeout=3) as r:
        return r.read()


def targets(port):
    return json.loads(http(port, "/json/list"))


class Conn:
    """Tek bir hedefe WebSocket bağlantısı."""

    def __init__(self, url, timeout=3):
        host, path = url.removeprefix("ws://").split("/", 1)
        name, port = host.rsplit(":", 1)
        self.s = socket.create_connection(("127.0.0.1", int(port)), timeout)
        self.buf, self.n = b"", 0
        try:
            key = base64.b64encode(os.urandom(16)).decode()
            self.s.sendall((f"GET /{path} HTTP/1.1\r\nHost: {name}:{port}\r\nUpgrade: websocket\r\n"
                            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                            "Sec-WebSocket-Version: 13\r\n\r\n").encode())
            while b"\r\n\r\n" not in self.buf:
                self._more()
            head, self.buf = self.buf.split(b"\r\n\r\n", 1)
            if b" 101 " not in head.split(b"\r\n")[0]:
                raise OSError("Tarayıcı bağlantıyı kabul etmedi")
        except BaseException:
            self.s.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.s.close()

    def _more(self):
        chunk = self.s.recv(65536)
        if not chunk:
            raise OSError("Tarayıcı bağlantıyı kapattı")
        self.buf += chunk

    def _take(self, n):
        while len(self.buf) < n:
            self._more()
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send(self, op, data):
        size, mask = len(data), os.urandom(4)
        if size < 126:
            head = struct.pack("!BB", 0x80 | op, 0x80 | size)
        elif size < 65536:
            head = struct.pack("!BBH", 0x80 | op, 0xFE, size)
        else:
            head = struct.pack("!BBQ", 0x80 | op, 0xFF, size)
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _message(self):
        parts = []
        while True:
            a, b = self._take(2)
            size = b & 0x7F
            if size == 126:
                size = struct.unpack("!H", self._take(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self._take(8))[0]
            data, op = self._take(size), a & 0x0F
            if op == 8:
                raise OSError("Tarayıcı bağlantıyı kapattı")
            if op == 9:
                self._send(10, data)
            elif op in (0, 1, 2):
                parts.append(data)
                if a & 0x80:
                    return json.loads(b"".join(parts))

    def call(self, method, **params):
        self.n += 1
        self._send(1, json.dumps({"id": self.n, "method": method, "params": params}).encode())
        while True:
            m = self._message()
            if m.get("id") == self.n:
                if "error" in m:
                    raise OSError(m["error"].get("message", "Tarayıcı hatası"))
                return m.get("result", {})

    def js(self, code):
        """Kodu kullanıcı hareketi sayılacak biçimde çalıştırır, değerini döndürür."""
        r = self.call("Runtime.evaluate", expression=code, returnByValue=True,
                      userGesture=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise OSError("Sayfadaki kod hata verdi")
        return r.get("result", {}).get("value")
