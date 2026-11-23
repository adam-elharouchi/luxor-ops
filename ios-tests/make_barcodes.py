"""Write barcode photos for the Simulator's photo library (no extra packages).
diet_coke_upce.png: the short UPC-E on a Diet Coke 12 oz can (0 496580 2),
small on a grey "can", slightly soft and noisy like a phone photo."""
import random
import struct
import sys
import zlib
from pathlib import Path

L = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"]
R = ["".join("1" if c == "0" else "0" for c in p) for p in L]
G = [p[::-1] for p in R]
PARITY = ["EEEOOO", "EEOEOO", "EEOOEO", "EEOOOE", "EOEEOO", "EOOEEO", "EOOOEE", "EOEOEO", "EOEOOE", "EOOEOE"]


def upce_bits(six: str, check: int) -> str:
    return "101" + "".join((G if PARITY[check][i] == "E" else L)[int(d)] for i, d in enumerate(six)) + "010101"


def photo(bits: str, module: int, width: int, height: int, seed: int = 7):
    rnd = random.Random(seed)
    px = [[0] * width for _ in range(height)]
    for y in range(height):                                   # brushed-metal grey, lighter in the middle
        shade = 150 + int(60 * (1 - abs(y - height / 2) / (height / 2)))
        for x in range(width):
            px[y][x] = shade
    bw, bh = (len(bits) + 18) * module, 46 * module
    x0, y0 = (width - bw) // 2, (height - bh) // 2
    for y in range(y0 - module * 3, y0 + bh + module * 3):      # white label with a quiet zone
        for x in range(x0, x0 + bw):
            px[y][x] = 245
    for i, b in enumerate(bits):
        if b == "1":
            for y in range(y0, y0 + bh):
                for x in range(x0 + 9 * module + i * module, x0 + 9 * module + (i + 1) * module):
                    px[y][x] = 25
    out = [[0] * width for _ in range(height)]                 # soft focus (3x3 box blur) + sensor noise
    for y in range(height):
        for x in range(width):
            s = n = 0
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < height and 0 <= xx < width:
                        s += px[yy][xx]; n += 1
            out[y][x] = max(0, min(255, s // n + rnd.randint(-12, 12)))
    return out


def write_png(path: Path, gray) -> None:
    h, w = len(gray), len(gray[0])
    raw = b"".join(b"\x00" + bytes(v for v in row for _ in range(3)) for row in gray)
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "fixtures")
    out.mkdir(parents=True, exist_ok=True)
    write_png(out / "diet_coke_upce.png", photo(upce_bits("496580", 2), module=5, width=1200, height=900))
    print(out / "diet_coke_upce.png")
