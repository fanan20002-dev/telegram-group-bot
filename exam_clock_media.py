"""Render the existing exam card with the real elapsed time inside its display."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image

ATLAS = Path(__file__).with_name("exam_clock_atlas.png")
COLOR = "#ff7779"
DIGITS = "0123456789:"


def elapsed_label(minute):
    h, m = divmod(max(0, minute), 60)
    return f"{h:02d}:{m:02d}"


@lru_cache(maxsize=1)
def assets():
    with Image.open(ATLAS) as atlas:
        bg = atlas.crop((0, 0, 1280, 720)).convert("RGB")
        glyphs = {}
        for index, c in enumerate(DIGITS):
            glyph = atlas.crop((index*100, 720, (index+1)*100, 880)).convert("L")
            glyphs[c] = glyph
    return bg, glyphs


def card_image(minute):
    """Creates a small JPEG; callers reuse the Telegram file ID within each tick."""
    bg, glyphs = assets()
    out = bg.copy()
    label = elapsed_label(minute)
    width = sum(56 if c == ":" else 88 for c in label)
    mask = Image.new("L", (width, 160))
    x = 0
    for c in label:
        col = 56 if c == ":" else 88
        left = (100-col)//2
        mask.paste(glyphs[c].crop((left, 0, left+col, 160)), (x, 0))
        x += col
    scale = min(1.22, 396/width)
    mask = mask.resize((round(width*scale), round(160*scale)), Image.Resampling.LANCZOS)
    x = (1280-mask.width)//2
    y = 474-mask.height//2
    out.paste(COLOR, (x, y, x+mask.width, y+mask.height), mask)
    return out

def card_jpeg(minute):
    buf = BytesIO()
    card_image(minute).save(buf, "JPEG", quality=86, optimize=True)
    return buf.getvalue()

def card_gif(minute):
    """Two same-media animation frames: the measured number stays red and steady."""
    still = card_image(minute)
    alternate = still.copy()
    # Subtle status-accent pulse, without simulating elapsed seconds in a loop.
    from PIL import ImageDraw
    for canvas, shade in ((still, "#a2f3d2"), (alternate, "#3d786a")):
        ImageDraw.Draw(canvas).ellipse((634, 657, 646, 669), fill=shade)
    buf = BytesIO()
    still.save(buf, "GIF", save_all=True, append_images=[alternate],
               duration=[1250, 750], loop=0, optimize=True)
    return buf.getvalue()
