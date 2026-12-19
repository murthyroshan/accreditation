"""The phone pre-check: pairing codes, the QR code that carries one, and the feed the desk shows.

A code lets a phone do one thing: check a document for one college. It changes nothing, reads nothing else, and
expires. Codes live in this process only, so a restart ends them all.
"""
from __future__ import annotations

import secrets
import threading
import time

TTL = 60 * 60          # a code works for an hour
MAX_CHECKS = 40        # and for this many checks
_lock = threading.Lock()
_pairs: dict[str, dict] = {}


def pair(institution: str, department: str, metric: str) -> str:
    code = secrets.token_urlsafe(9)
    now = time.time()
    with _lock:
        for c in [c for c, p in _pairs.items() if p["expires"] < now]:
            del _pairs[c]
        _pairs[code] = {"institution": institution, "department": department, "metric": metric,
                        "expires": now + TTL, "left": MAX_CHECKS, "feed": []}
    return code


def get(code: str) -> dict | None:
    with _lock:
        p = _pairs.get(code or "")
        return p if p and p["expires"] > time.time() else None


def take(code: str) -> dict:
    """Use one check of a code. Raises when the code is unknown, expired or used up."""
    p = get(code)
    if p is None:
        raise PermissionError("This link has expired. Scan the code on the desk again.")
    with _lock:
        if p["left"] <= 0:
            raise PermissionError("This link has been used up. Ask the desk for a new code.")
        p["left"] -= 1
    return p


def push(code: str, entry: dict) -> None:
    p = get(code)
    if p is not None:
        with _lock:
            p["feed"].append({"n": len(p["feed"]) + 1, "at": time.time(), **entry})


# ---------------- a QR code, drawn here so the app needs no extra package ----------------
# Byte mode, error correction level L, versions 1 to 5 (one block each): up to 106 characters.
_DATA = {1: 19, 2: 34, 3: 55, 4: 80, 5: 108}
_ECC = {1: 7, 2: 10, 3: 15, 4: 20, 5: 26}
_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _EXP[_i + 255] = _x
    _LOG[_x] = _i
    _x = (_x << 1) ^ (0x11D if _x & 0x80 else 0)


def _ecc(data: list[int], n: int) -> list[int]:
    gen = [1]
    for i in range(n):
        out = [0] * (len(gen) + 1)
        for j, g in enumerate(gen):
            out[j] ^= g
            if g:
                out[j + 1] ^= _EXP[_LOG[g] + i]
        gen = out
    rem = list(data) + [0] * n
    for i in range(len(data)):
        if rem[i]:
            lead = _LOG[rem[i]]
            for j, g in enumerate(gen):
                if g:
                    rem[i + j] ^= _EXP[_LOG[g] + lead]
    return rem[len(data):]


_MASKS = [lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0,
          lambda r, c: (r + c) % 3 == 0, lambda r, c: (r // 2 + c // 3) % 2 == 0,
          lambda r, c: (r * c) % 2 + (r * c) % 3 == 0, lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
          lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0]


def _penalty(m: list[list[int]]) -> int:
    n, score = len(m), 0
    for grid in (m, [list(x) for x in zip(*m)]):
        for row in grid:
            run = 1
            for a, b in zip(row, row[1:] + [None]):
                if a == b:
                    run += 1
                else:
                    score += run - 2 if run >= 5 else 0
                    run = 1
            s = "".join(map(str, row))
            score += 40 * sum(s.startswith(p, i) for i in range(n - 10) for p in ("10111010000", "00001011101"))
    score += 3 * sum(m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1]
                     for r in range(n - 1) for c in range(n - 1))
    dark = sum(map(sum, m)) * 100 / (n * n)
    return score + 10 * int(abs(dark - 50) // 5)


def qr_matrix(text: str) -> list[list[int]]:
    raw = text.encode()
    ver = next((v for v in _DATA if len(raw) + 2 <= _DATA[v]), None)
    if ver is None:
        raise ValueError("That address is too long for the QR code.")
    bits = "0100" + f"{len(raw):08b}" + "".join(f"{b:08b}" for b in raw)
    bits += "0" * min(4, _DATA[ver] * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [0xEC if i % 2 == 0 else 0x11 for i in range(_DATA[ver] - len(data))]
    stream = "".join(f"{b:08b}" for b in data + _ecc(data, _ECC[ver])) + "0" * 7
    n = 17 + 4 * ver
    m: list[list] = [[None] * n for _ in range(n)]
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):                     # finder patterns and their white border
        for r in range(r0 - 1, r0 + 8):
            for c in range(c0 - 1, c0 + 8):
                if 0 <= r < n and 0 <= c < n:
                    d = max(abs(r - r0 - 3), abs(c - c0 - 3))
                    m[r][c] = int(d in (0, 1, 3))
    if ver > 1:                                                         # alignment pattern
        a = n - 7
        for r in range(a - 2, a + 3):
            for c in range(a - 2, a + 3):
                m[r][c] = int(max(abs(r - a), abs(c - a)) != 1)
    for i in range(8, n - 8):                                           # timing patterns
        m[6][i] = m[i][6] = int(i % 2 == 0)
    m[n - 8][8] = 1
    fmt = ([(8, c) for c in (0, 1, 2, 3, 4, 5, 7, 8)] + [(r, 8) for r in (7, 5, 4, 3, 2, 1, 0)],
           [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)])
    for cells in fmt:
        for r, c in cells:
            m[r][c] = 0
    free, col, up = [], n - 1, True
    while col > 0:
        col -= col == 6
        for r in (range(n - 1, -1, -1) if up else range(n)):
            free += [(r, c) for c in (col, col - 1) if m[r][c] is None]
        col, up = col - 2, not up
    best = None
    for k, mask in enumerate(_MASKS):
        t = [row[:] for row in m]
        for (r, c), b in zip(free, stream):
            t[r][c] = int(b) ^ int(mask(r, c))
        info = (0b01 << 3) | k
        rem = info << 10
        for i in range(4, -1, -1):
            if rem >> (10 + i) & 1:
                rem ^= 0b10100110111 << i
        word = f"{((info << 10) | rem) ^ 0b101010000010010:015b}"
        for cells in fmt:
            for (r, c), b in zip(cells, word):
                t[r][c] = int(b)
        p = _penalty(t)
        if best is None or p < best[0]:
            best = (p, t)
    return best[1]


def qr_svg(text: str) -> str:
    m = qr_matrix(text)
    n = len(m) + 8
    path = "".join(f"M{c + 4},{r + 4}h1v1h-1z" for r, row in enumerate(m) for c, v in enumerate(row) if v)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges" role="img" '
            f'aria-label="QR code for the phone check"><rect width="{n}" height="{n}" fill="#fff"/>'
            f'<path d="{path}" fill="#131926"/></svg>')
