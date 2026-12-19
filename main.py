import asyncio
import base64
import json
import logging
import os
import re
from urllib.parse import parse_qs, urlparse

import aiohttp
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler

# --- تنظیمات لاگینگ ---
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# --- مقادیر پیکربندی ---
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
if not BOT_TOKEN:
    raise RuntimeError("متغیر محیطی BOT_TOKEN تنظیم نشده است!")

CHANNEL_ID = "@proxyDailyIR"

# لیست منابع عمومی (لینک‌های RAW، فایل‌های متنی یا سابسکریپشن‌ها)
SOURCE_URLS = [
    "https://raw.githubusercontent.com/Alirewa/V2ray-Configs/main/config.txt",
    "https://raw.githubusercontent.com/Alirewa/V2ray-Configs/main/sub1.txt",
    "https://github.com/Au1rxx/free-vpn-subscriptions/raw/main/output/v2ray-base64.txt",
    "https://raw.githubusercontent.com/rtwo2/FastNodes/outputs/sub/top.txt",
]

# مخزن موارد سالم و بدون تکرار
healthy_pool: list[str] = []
seen_items: set[str] = set()
pool_lock = asyncio.Lock()

# الگوی شناسایی پروکسی‌های تلگرام و کانفیگ‌ها
PROXY_REGEX = re.compile(
    r"(?:https?://t\.me/proxy\?[^\s]+|tg://proxy\?[^\s]+|(?:vmess|vless|trojan|ss|ssr|socks5?|http)://[^\s]+)",
    re.IGNORECASE,
)


def decode_if_base64(text: str) -> str:
    """باز کردن متن Base64 در صورت وجود."""
    cleaned = "".join(text.strip().split())
    if len(cleaned) < 20 or re.search(r"[^\w+/=]", cleaned):
        return text
    try:
        padded = cleaned + "=" * (-len(cleaned) % 4)
        decoded = base64.b64decode(padded, validate=True).decode("utf-8", errors="ignore")
        if any(
            proto in decoded.lower()
            for proto in ("vmess://", "vless://", "trojan://", "ss://", "t.me/proxy")
        ):
            return f"{text}\n{decoded}"
    except Exception:
        pass
    return text


def extract_host_port(item: str) -> tuple[str, int] | None:
    """استخراج هاست و پورت برای تست اتصال."""
    try:
        lower = item.lower()
        if lower.startswith("vmess://"):
            raw_b64 = item[8:].split("#", 1)[0].strip()
            padded = raw_b64 + "=" * (-len(raw_b64) % 4)
            data = json.loads(base64.b64decode(padded).decode("utf-8", errors="ignore"))
            host = str(data.get("add", "")).strip()
            port = int(data.get("port", 0))
            return (host, port) if host and 1 <= port <= 65535 else None

        parsed = urlparse(item)
        if "t.me/proxy" in lower or lower.startswith("tg://proxy"):
            qs = parse_qs(parsed.query)
            host = (qs.get("server") or [""])[0].strip()
            port = int((qs.get("port") or [0])[0])
            return (host, port) if host and 1 <= port <= 65535 else None

        host = (parsed.hostname or "").strip()
        port = parsed.port or 0
        return (host, port) if host and 1 <= port <= 65535 else None
    except Exception:
        return None


async def is_item_healthy(session: aiohttp.ClientSession, item: str) -> bool:
    """تست واقعی اتصال (HTTP یا TCP)."""
    lower = item.lower()
    if lower.startswith(("http://", "https://")) and "t.me/proxy" not in lower:
        try:
            async with session.head(
                item, timeout=aiohttp.ClientTimeout(total=5), allow_redirects=True
            ) as resp:
                return 200 <= resp.status < 500
        except Exception:
            return False

    target = extract_host_port(item)
    if not target:
        return False
    host, port = target

    try:
        conn = asyncio.open_connection(host, port)
        _, writer = await asyncio.wait_for(conn, timeout=4)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True
    except Exception:
        return False


async def fetch_from_url(session: aiohttp.ClientSession, url: str) -> list[str]:
    """دریافت محتوا از یک منبع و استخراج موارد."""
    found: list[str] = []
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            if resp.status != 200:
                return found
            raw_text = await resp.text(errors="ignore")
            expanded_text = decode_if_base64(raw_text)
            for match in PROXY_REGEX.findall(expanded_text):
                cleaned = match.rstrip(".,);]}>\"'")
                if cleaned:
                    found.append(cleaned)
    except Exception as exc:
        logger.warning("خطا در خواندن منبع %s: %s", url, exc)
    return found


async def scraper_worker() -> None:
    """جمع‌آوری دوره‌ای، تست اتصال و ذخیره موارد سالم بدون تکرار."""
    async with aiohttp.ClientSession(headers={"User-Agent": "Mozilla/5.0"}) as session:
        while True:
            try:
                candidates: list[str] = []
                for url in SOURCE_URLS:
                    candidates.extend(await fetch_from_url(session, url))

                async with pool_lock:
                    new_candidates = [c for c in candidates if c not in seen_items]

                sem = asyncio.Semaphore(20)

                async def check_one(candidate: str) -> str | None:
                    async with sem:
                        return candidate if await is_item_healthy(session, candidate) else None

                results = await asyncio.gather(*(check_one(c) for c in new_candidates))
                healthy_new = [r for r in results if r is not None]

                async with pool_lock:
                    for item in new_candidates:
                        seen_items.add(item)
                    for item in healthy_new:
                        if item not in healthy_pool:
                            healthy_pool.append(item)

                logger.info(
                    "به‌روزرسانی انجام شد | سالم جدید: %s | کل سالم‌ها: %s",
                    len(healthy_new),
                    len(healthy_pool),
                )
                await asyncio.sleep(600)
            except Exception as exc:
                logger.error("خطا در اسکریپر: %s", exc)
                await asyncio.sleep(60)


async def check_user_membership(bot, user_id: int) -> bool:
    """بررسی عضویت کاربر در کانال."""
    try:
        member = await bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        return member.status in {"member", "administrator", "creator"}
    except Exception as exc:
        logger.error("خطا در بررسی عضویت کاربر %s: %s", user_id, exc)
        return False


def get_glass_keyboard() -> InlineKeyboardMarkup:
    """منوی شیشه‌ای پایین پیام."""
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔄 دریافت لیست سالم جدید", callback_data="get_fresh")],
            [InlineKeyboardButton("🚀 شروع مجدد (/start)", callback_data="restart_hint")],
        ]
    )


async def send_items(update: Update, context, is_callback: bool = False) -> None:
    """ارسال موارد سالم بدون تکرار و بدون شلوغ کردن چت."""
    async with pool_lock:
        if not healthy_pool:
            msg_alert = "در حال حاضر کانفیگ سالم جدیدی موجود نیست؛ چند لحظه بعد دوباره بزن."
            if is_callback and update.callback_query:
                await update.callback_query.answer(msg_alert, show_alert=True)
            elif update.message:
                await update.message.reply_text(msg_alert, reply_markup=get_glass_keyboard())
            return

        batch = healthy_pool[:10]
        del healthy_pool[: len(batch)]

    msg = "✅ کانفیگ‌ها و پروکسی‌های سالم:\n\n" + "\n\n".join(batch)
    markup = get_glass_keyboard()

    if is_callback and update.callback_query and update.callback_query.message:
        try:
            await update.callback_query.message.edit_text(msg, reply_markup=markup)
        except Exception:
            await update.callback_query.message.reply_text(msg, reply_markup=markup)
    elif update.message:
        await update.message.reply_text(msg, reply_markup=markup)


async def start(update: Update, context) -> None:
    """نقطه ورود ربات با دستور /start."""
    user = update.effective_user
    if not user or not update.message:
        return

    if await check_user_membership(context.bot, user.id):
        await send_items(update, context)
    else:
        channel_clean = CHANNEL_ID.lstrip("@")
        keyboard = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("عضویت در کانال", url=f"https://t.me/{channel_clean}")],
                [InlineKeyboardButton("✅ عضو شدم", callback_data="check_membership")],
            ]
        )
        await update.message.reply_text(
            "برای شروع، ابتدا عضو کانال شو و بعد دکمه «✅ عضو شدم» رو بزن.",
            reply_markup=keyboard,
        )


async def callback_router(update: Update, context) -> None:
    """مدیریت کلیک روی دکمه‌های شیشه‌ای."""
    query = update.callback_query
    if not query or not query.from_user:
        return

    data = query.data or ""

    if data == "restart_hint":
        await query.answer("برای شروع مجدد، دستور /start را بفرست.", show_alert=True)
        return

    if data == "check_membership":
        if await check_user_membership(context.bot, query.from_user.id):
            await query.answer("عضویت شما تأیید شد!")
            try:
                if query.message:
                    await query.message.delete()
            except Exception:
                pass
            await send_items(update, context, is_callback=True)
        else:
            await query.answer("هنوز عضو کانال نشدی! اول عضو شو.", show_alert=True)
        return

    if data == "get_fresh":
        if not await check_user_membership(context.bot, query.from_user.id):
            await query.answer("برای دریافت، اول باید عضو کانال باشی.", show_alert=True)
            return
        await query.answer("در حال بروزرسانی لیست سالم...")
        await send_items(update, context, is_callback=True)


async def main() -> None:
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(callback_router))

    asyncio.create_task(scraper_worker())

    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
