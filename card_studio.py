"""Static Bitaqatak editor. Drafts are local to the client; there is no data API."""
import os
from pathlib import Path
from urllib.parse import urljoin

ASSET_ROOT = Path(__file__).resolve().parent / "card_studio_assets"
ASSETS = {
    "/cards/": ("index.html", "text/html; charset=utf-8"),
    "/cards/index.html": ("index.html", "text/html; charset=utf-8"),
    "/cards/catalog.js": ("catalog.js", "text/javascript; charset=utf-8"),
    "/cards/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/cards/app.css": ("app.css", "text/css; charset=utf-8"),
    "/cards/qr.js": ("qr.js", "text/javascript; charset=utf-8"),
    "/cards/gallery.js": ("gallery.js", "text/javascript; charset=utf-8"),
    "/cards/extra-cards.js": ("extra-cards.js", "text/javascript; charset=utf-8"),
    "/cards/flags-atlas.webp": ("flags-atlas.webp", "image/webp"),
    "/cards/FLAG-LICENSE.txt": ("FLAG-LICENSE.txt", "text/plain; charset=utf-8"),
    "/cards/scenes-nature.webp": ("scenes-nature.webp", "image/webp"),
    "/cards/scenes-occasion.webp": ("scenes-occasion.webp", "image/webp"),
    "/cards/scenes-modern.webp": ("scenes-modern.webp", "image/webp"),
    "/cards/scenes-season.webp": ("scenes-season.webp", "image/webp"),
    "/cards/scenes-bouquets.webp": ("scenes-bouquets.webp", "image/webp"),
    "/cards/scenes-babies.webp": ("scenes-babies.webp", "image/webp"),
    "/cards/scenes-places.webp": ("scenes-places.webp", "image/webp"),
    "/cards/scenes-cities.webp": ("scenes-cities.webp", "image/webp"),
    "/cards/scenes-weds.webp": ("scenes-weds.webp", "image/webp"),
    "/cards/scenes-rings.webp": ("scenes-rings.webp", "image/webp"),
    "/cards/scenes-baby-portraits.webp": ("scenes-baby-portraits.webp", "image/webp"),
    "/cards/NotoNaskhArabic.woff": ("NotoNaskhArabic.woff", "font/woff"),
    "/cards/NotoSansArabic.woff": ("NotoSansArabic.woff", "font/woff"),
    "/cards/NotoSansArabicBold.woff": ("NotoSansArabicBold.woff", "font/woff"),
    "/cards/NotoKufiArabic.woff": ("NotoKufiArabic.woff", "font/woff"),
}
CSP = (
    "default-src 'none'; script-src 'self' https://telegram.org; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' blob: data:; font-src 'self' blob: data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'self' https://web.telegram.org"
)


def handle_get(handler, path):
    """Handle only the editor and an exact allowlist of its bundled assets."""
    if path == "/cards":
        handler.send_response(308)
        handler.send_header("Location", "/cards/")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return True
    asset = ASSETS.get(path)
    if not asset:
        return False
    name, kind = asset
    try:
        raw = (ASSET_ROOT / name).read_bytes()
    except FileNotFoundError:
        handler.send_error(404)
        return True
    handler.send_response(200)
    handler.send_header("Content-Type", kind)
    handler.send_header("Content-Length", str(len(raw)))
    handler.send_header("Cache-Control", "no-cache")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Content-Security-Policy", CSP)
    handler.end_headers()
    handler.wfile.write(raw)
    return True


async def launch(update, context):
    # Telegram's Web App inline buttons are valid only in a private bot chat.
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
    import member_services

    chat = update.effective_chat
    user = update.effective_user
    message = update.effective_message
    if not chat or not user or user.is_bot or not message:
        return
    review_button = None
    if member_services.student_services.private(update):
        base = member_services.hub_button().web_app.url
        button = InlineKeyboardButton("🎨 افتح بطاقتك", web_app=WebAppInfo(urljoin(base, "/cards/")))
        caption = "🎨 بطاقتك: صمّم بطاقتك واحفظها على جهازك."
        try:
            owner_id = int(os.getenv("OWNER_ID", "0") or "0")
        except ValueError:
            owner_id = 0
        if user.id == owner_id:
            review_button = InlineKeyboardButton(
                "📋 مراجعة تصاميم الأعضاء", web_app=WebAppInfo(urljoin(base, "/cards/?view=review"))
            )
    elif member_services.groupchat(chat) and context.bot.username:
        button = InlineKeyboardButton("🎨 افتح بطاقتك في الخاص", url=f"https://t.me/{context.bot.username}?start=cards")
        caption = "بطاقتك متاحة في المحادثة الخاصة مع البوت."
    else:
        return
    rows = [[button]]
    if review_button is not None:
        rows.append([review_button])
    return await message.reply_text(caption, reply_markup=InlineKeyboardMarkup(rows))
