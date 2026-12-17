"""Make degraded 'scanned' copies of batch 3: each page is rendered to an image, tilted, blurred, given
noise and saved as a low-quality greyscale JPEG. Same content and the same answer sheet as batch 3, so any
difference in the result comes from the scan quality alone.   Run:  python data/make_scanned.py
"""
import csv
import io
import random
from pathlib import Path

import pymupdf
from PIL import Image, ImageFilter

ROOT = Path(__file__).parent
SRC, OUT = ROOT / "batch3", ROOT / "scanned_batch3"


def scan(pdf: Path, rng: random.Random) -> Image.Image:
    page = pymupdf.open(pdf)[0]
    im = Image.open(io.BytesIO(page.get_pixmap(dpi=110).tobytes("png"))).convert("L")
    im = im.rotate(rng.uniform(-3.5, 3.5), expand=True, fillcolor=235)
    im = im.filter(ImageFilter.GaussianBlur(rng.uniform(0.7, 1.2)))
    px = im.load()
    for _ in range(im.width * im.height // 22):                      # speckle
        x, y = rng.randrange(im.width), rng.randrange(im.height)
        px[x, y] = max(0, min(255, px[x, y] + rng.randint(-70, 40)))
    return im.point(lambda v: int(v * 0.93 + 8))                     # flat, slightly grey paper


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.jpg"):
        old.unlink()
    rng = random.Random(3)
    rows = list(csv.DictReader(open(SRC / "truth.csv", encoding="utf-8")))
    for r in rows:
        name = Path(r["file"]).stem + "_scan.jpg"
        scan(SRC / r["file"], rng).save(OUT / name, quality=38)
        r["file"] = name
    with open(OUT / "truth.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"{OUT.name}: {len(rows)} scanned pages")


if __name__ == "__main__":
    main()
