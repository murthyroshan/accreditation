"""Private intake accepts a single bounded PDF or raster image."""

import io
import re

import pymupdf
from PIL import Image

LIMIT = 8 * 1024 * 1024


def envelope(name: str, data: bytes):
    if (
        not re.fullmatch(r"[\w -]{1,96}\.(pdf|jpe?g|png)", name, re.IGNORECASE)
        or not 0 < len(data) <= LIMIT
    ):
        raise ValueError("Invalid filename or size")
    if not data.startswith((b"%PDF-", b"\x89PNG", b"\xff\xd8")):
        raise ValueError("Invalid header")


def validate(name: str, data: bytes):
    envelope(name, data)
    ext = name.lower().split(".")[-1]
    try:
        if ext == "pdf":
            if not data.startswith(b"%PDF-"):
                raise ValueError
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                if pdf.needs_pass or not 1 <= len(pdf) <= 50 or pdf.embfile_count():
                    raise ValueError
        else:
            with Image.open(io.BytesIO(data)) as image:
                if (
                    image.format != ("PNG" if ext == "png" else "JPEG")
                    or image.width * image.height > 16000000
                ):
                    raise ValueError
                image.verify()
    except Exception as exc:
        raise ValueError("Unsupported or unreadable evidence") from exc
