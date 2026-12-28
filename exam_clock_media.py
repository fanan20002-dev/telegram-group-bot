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
    hours, minutes = elapsed_label(minute).split(":")
    for text, center in ((hours,517), (minutes,763)):
        width = len(text)*88
        mask = Image.new("L", (width, 160))
        for i, c in enumerate(text):
            mask.paste(glyphs[c].crop((6, 0, 94, 160)), (i*88,0))
        scale = min(1.06, 180/width)
        mask = mask.resize((round(width*scale), round(160*scale)), Image.Resampling.LANCZOS)
        x = center-mask.width//2
        y = 478-mask.height//2
        out.paste(COLOR, (x, y, x+mask.width, y+mask.height), mask)
    from PIL import ImageDraw
    d = ImageDraw.Draw(out)
    for y in (455, 499):
        d.ellipse((635, y-5, 645, y+5),fill=COLOR)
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
    for y in (455, 499):
        ImageDraw.Draw(alternate).ellipse((635,y-5,645,y+5), fill="#7e4951")
    buf = BytesIO()
    still.save(buf, "GIF", save_all=True, append_images=[alternate],
               duration=[1250, 750], loop=0, optimize=True)
    return buf.getvalue()
