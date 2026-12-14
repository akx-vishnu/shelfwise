"""Original, generated cover art for books that have no cover image."""

import hashlib
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

PALETTES = [
    ("#1f3a5f", "#f2c14e"),
    ("#0f5e59", "#f4e1b5"),
    ("#6b2d5c", "#f7b2a0"),
    ("#8c2f1b", "#f6d9a8"),
    ("#26413c", "#b7e4c7"),
    ("#33305c", "#c9bff5"),
    ("#4a3728", "#e9c9a1"),
    ("#123c69", "#ffb7a5"),
]


@lru_cache(maxsize=32)
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for name in ("segoeuib.ttf" if bold else "segoeui.ttf", "DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _wrap(draw, text: str, face, width: int, max_lines: int) -> list[str]:
    lines: list[str] = []
    for word in text.split():
        trial = f"{lines[-1]} {word}" if lines else word
        if lines and draw.textlength(trial, font=face) <= width:
            lines[-1] = trial
        else:
            lines.append(word)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] += "…"
    return lines


def generate_cover(title: str, author: str, size: tuple[int, int] = (320, 480)) -> Image.Image:
    """Deterministic: the same book always gets the same colours and pattern."""
    seed = hashlib.sha256(f"{title}|{author}".encode()).digest()
    background, ink = PALETTES[seed[0] % len(PALETTES)]
    width, height = 320, 480
    image = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(image)
    motif = seed[1] % 3
    for i in range(6):
        x, y = seed[2 + i] * width // 255, 300 + seed[8 + i] * 170 // 255
        radius = 18 + seed[14 + i] % 55
        box = (x - radius, y - radius, x + radius, y + radius)
        if motif == 0:
            draw.ellipse(box, outline=ink, width=3)
        elif motif == 1:
            draw.arc(box, 180, 360, fill=ink, width=8)
        else:
            draw.line((0, y, width, y - radius), fill=ink, width=3)
    draw.rectangle((0, 0, 14, height), fill=ink)
    face = font(34, bold=True)
    y = 40
    for line in _wrap(draw, title, face, width - 60, 5):
        draw.text((36, y), line, font=face, fill="white")
        y += 42
    small = font(19)
    for line in _wrap(draw, author, small, width - 60, 2):
        draw.text((36, y + 10), line, font=small, fill=ink)
        y += 26
    return image if size == (width, height) else image.resize(size, Image.Resampling.LANCZOS)
