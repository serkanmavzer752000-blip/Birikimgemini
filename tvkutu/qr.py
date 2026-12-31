"""Küçük QR üretici: bayt modu, hata düzeltme L, sürüm 1-4 (en çok 78 bayt)."""

DATA = {1: 19, 2: 34, 3: 55, 4: 80}
ECC = {1: 7, 2: 10, 3: 15, 4: 20}


def _ecc(data, n):
    exp, log, x = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i], log[x] = x, i
        x <<= 1
        if x & 256:
            x ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    mul = lambda a, b: exp[log[a] + log[b]] if a and b else 0
    gen = [1]
    for i in range(n):
        nxt = gen + [0]
        for j, g in enumerate(gen):
            nxt[j + 1] ^= mul(g, exp[i])
        gen = nxt
    rem = list(data) + [0] * n
    for i in range(len(data)):
        f = rem[i]
        for j, g in enumerate(gen):
            rem[i + j] ^= mul(g, f)
    return rem[-n:]


def make(text):
    """Metnin QR karesini '0'/'1' satırları olarak döndürür."""
    raw = text.encode()
    ver = next((v for v in DATA if len(raw) + 2 <= DATA[v]), None)
    if ver is None:
        raise ValueError("QR için metin çok uzun")
    bits = "0100" + format(len(raw), "08b") + "".join(format(b, "08b") for b in raw)
    bits += "0" * min(4, DATA[ver] * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    pad = 0
    while len(words) < DATA[ver]:
        words.append((0xEC, 0x11)[pad % 2])
        pad += 1
    stream = "".join(format(w, "08b") for w in words + _ecc(words, ECC[ver]))

    n = 17 + 4 * ver
    m = [[None] * n for _ in range(n)]
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= r0 + r < n and 0 <= c0 + c < n:
                    d = max(abs(r - 3), abs(c - 3))
                    m[r0 + r][c0 + c] = int(d in (0, 1, 3))
    if ver > 1:
        p = n - 7
        for r in range(-2, 3):
            for c in range(-2, 3):
                m[p + r][p + c] = int(max(abs(r), abs(c)) != 1)
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = int(i % 2 == 0)

    # Biçim bilgisi: düzey L (01), maske 0
    fmt = 0b01000
    rem = fmt << 10
    for i in range(14, 9, -1):
        if rem >> i & 1:
            rem ^= 0x537 << (i - 10)
    f = ((fmt << 10) | rem) ^ 0x5412
    b = [f >> i & 1 for i in range(15)]
    for i in range(6):
        m[i][8] = b[i]
    m[7][8], m[8][8], m[8][7] = b[6], b[7], b[8]
    for i in range(9, 15):
        m[8][14 - i] = b[i]
    for i in range(8):
        m[8][n - 1 - i] = b[i]
    for i in range(8, 15):
        m[n - 15 + i][8] = b[i]
    m[n - 8][8] = 1

    it, col, up = iter(stream), n - 1, True
    while col > 0:
        if col == 6:
            col -= 1
        for r in (range(n - 1, -1, -1) if up else range(n)):
            for c in (col, col - 1):
                if m[r][c] is None:
                    m[r][c] = int(next(it, "0")) ^ int((r + c) % 2 == 0)
        up = not up
        col -= 2
    return ["".join(map(str, row)) for row in m]
