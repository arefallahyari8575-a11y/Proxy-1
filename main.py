import os
import re
import html
import time
import threading
import requests
from bs4 import BeautifulSoup
from deep_translator import GoogleTranslator
from telebot import TeleBot
from flask import Flask

# ==========================================
# تنظیمات اصلی و بررسی متغیرهای محیطی
# ==========================================
TOKEN = os.environ.get("BOT_TOKEN")
CHANNEL_ID = "@shoot_and_goal"

if not TOKEN or ":" not in TOKEN:
    raise ValueError("BOT_TOKEN is missing or invalid in environment variables.")

bot = TeleBot(TOKEN)

# لیست منابع خبری فوتبال (RSS / XML) - انگلیسی و عربی
RSS_FEEDS = [
    {"name": "BBC Sport Football", "url": "https://feeds.bbci.co.uk/sport/football/rss.xml", "lang": "en"},
    {"name": "Sky Sports Football", "url": "https://www.skysports.com/rss/11095", "lang": "en"},
    {"name": "The Guardian Football", "url": "https://www.theguardian.com/football/rss", "lang": "en"},
    {"name": "Kooora", "url": "https://www.kooora.com/?rss=true", "lang": "ar"},
    {"name": "Al Jazeera Sport", "url": "https://www.aljazeera.net/aljazeerarss/RssFeed/Sport/rss.xml", "lang": "ar"},
]

# نگهداری لینک خبرهای ارسال‌شده برای جلوگیری از تکرار دقیق
sent_links = set()

# نگهداری مجموعه کلمات کلیدی تیترهای اخیراً ارسال‌شده برای تشخیص خبرهای هم‌موضوع
recent_title_tokens = []
MAX_RECENT_TITLES = 120
SIMILARITY_THRESHOLD = 0.55

# کلمات رایج و کم‌اهمیت برای حذف هنگام مقایسه شباهت تیترها
STOP_WORDS = {
    "در", "به", "از", "با", "که", "را", "و", "یا", "برای", "تا", "بر", "روی",
    "این", "آن", "یک", "هم", "شد", "شود", "شده", "است", "بود", "دارد", "داشت",
    "خبر", "اخبار", "فوتبال", "رسمی", "جدید", "تازه", "درباره", "پس", "قبل",
    "میان", "بین", "گفت", "کرد", "کند", "مورد", "طور", "سوی", "طرف"
}

# بازه زمانی بررسی خبرها (هر ۳۰ دقیقه = ۱۸۰۰ ثانیه)
CHECK_INTERVAL = 1800


# ==========================================
# سرور سبک برای فعال نگه داشتن در Railway
# ==========================================
app = Flask(__name__)


@app.route("/")
def home():
    return "Football News Bot is alive and running!"


def run_web_server():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)


# ==========================================
# ترجمه اجباری و چندمرحله‌ای رایگان به فارسی
# ==========================================
def _translate_via_google(text: str, source_lang: str) -> str:
    src_lang = source_lang if source_lang in ("en", "ar") else "auto"
    translated = GoogleTranslator(source=src_lang, target="fa").translate(text)
    return html.unescape(translated).strip() if translated else ""


def _translate_via_mymemory(text: str, source_lang: str) -> str:
    lang_pair = f"{source_lang}|fa" if source_lang in ("en", "ar") else "auto|fa"
    resp = requests.get(
        "https://api.mymemory.translated.net/get",
        params={"q": text, "langpair": lang_pair},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    translated = data.get("responseData", {}).get("translatedText", "")
    if translated and "MYMEMORY WARNING" not in translated.upper():
        return html.unescape(translated).strip()
    return ""


def _has_persian_chars(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06FF" for ch in text)


def force_translate_to_fa(text: str, source_lang: str, max_attempts: int = 3):
    clean_text = html.unescape((text or "").strip())
    if not clean_text:
        return ""

    if source_lang == "fa" and _has_persian_chars(clean_text):
        return clean_text

    for attempt in range(1, max_attempts + 1):
        time.sleep(2.5)
        try:
            translated = _translate_via_google(clean_text, source_lang)
            if translated and translated.lower() != clean_text.lower() and _has_persian_chars(translated):
                return translated
        except Exception as e:
            print(f"[google attempt {attempt}] error: {e}")

        time.sleep(2.5)
        try:
            translated_alt = _translate_via_mymemory(clean_text, source_lang)
            if translated_alt and translated_alt.lower() != clean_text.lower() and _has_persian_chars(translated_alt):
                return translated_alt
        except Exception as e:
            print(f"[mymemory attempt {attempt}] error: {e}")

        time.sleep(4 * attempt)

    return None


# ==========================================
# تشخیص خبرهای هم‌موضوع از چند منبع مختلف
# ==========================================
def extract_keywords(title_fa: str) -> set:
    normalized = (title_fa or "").replace("ي", "ی").replace("ك", "ک")
    words = re.findall(r"[\u0600-\u06FFa-zA-Z0-9]+", normalized.lower())
    return {w for w in words if len(w) > 1 and w not in STOP_WORDS}


def is_similar_to_recent_news(title_fa: str, threshold: float = SIMILARITY_THRESHOLD) -> bool:
    new_tokens = extract_keywords(title_fa)
    if len(new_tokens) < 2:
        return False

    for prev_tokens in recent_title_tokens:
        if len(prev_tokens) < 2:
            continue
        overlap = len(new_tokens & prev_tokens)
        min_len = min(len(new_tokens), len(prev_tokens))
        similarity = overlap / min_len if min_len else 0.0
        if similarity >= threshold:
            return True

    return False


def remember_title_keywords(title_fa: str):
    tokens = extract_keywords(title_fa)
    if tokens:
        recent_title_tokens.append(tokens)
        if len(recent_title_tokens) > MAX_RECENT_TITLES:
            recent_title_tokens.pop(0)


# ==========================================
# قالب‌بندی خبر و ارسال نظرسنجی
# ==========================================
def format_news_post(title_fa: str, summary_fa: str, source_name: str, link: str) -> str:
    clean_title = html.unescape(title_fa).strip()
    clean_summary = html.unescape(summary_fa or "").strip()

    post = (
        f"⚽️ {clean_title}\n"
        f"────────────────────\n"
    )
    if clean_summary and clean_summary != clean_title:
        post += f"📝 {clean_summary}\n\n"

    post += (
        f"🗞 منبع: {source_name}\n"
        f"🔗 مشاهده خبر کامل:\n{link}\n\n"
        f"🆔 @shoot_and_goal\n"
        f"#فوتبال #اخبار_فوتبال #نقل_و_انتقالات"
    )
    return post


def send_poll_for_news(title_fa: str):
    short_title = title_fa[:120] if len(title_fa) > 120 else title_fa
    question = f"نظر شما درباره این خبر چیست؟\n{short_title}"
    options = [
        "🔥 عالی و هیجان‌انگیز",
        "🤔 جای بحث داره",
        "👎 موافق نیستم",
    ]
    try:
        bot.send_poll(
            chat_id=CHANNEL_ID,
            question=question[:300],
            options=options,
            is_anonymous=True,
        )
    except Exception as e:
        print(f"Poll send error: {e}")


def fetch_and_post_news():
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; FootballNewsBot/1.0)"
    }
    new_posts_count = 0

    for feed in RSS_FEEDS:
        try:
            response = requests.get(feed["url"], headers=headers, timeout=15)
            response.raise_for_status()

            soup = BeautifulSoup(response.content, "xml")
            items = soup.find_all("item")[:2]

            for item in items:
                title_el = item.find("title")
                link_el = item.find("link")
                desc_el = item.find("description")

                if not title_el or not link_el:
                    continue

                raw_title = html.unescape(title_el.get_text(strip=True))
                link = link_el.get_text(strip=True)

                if not link or link in sent_links:
                    continue

                raw_desc = ""
                if desc_el:
                    parsed_desc = BeautifulSoup(desc_el.get_text(), "html.parser").get_text(" ", strip=True)
                    raw_desc = html.unescape(parsed_desc)[:220]

                title_fa = force_translate_to_fa(raw_title, feed["lang"])
                if not title_fa:
                    print(f"Skipped (translation failed for title): {raw_title}")
                    continue

                if is_similar_to_recent_news(title_fa):
                    print(f"Skipped (similar topic already posted): {title_fa}")
                    sent_links.add(link)
                    continue

                desc_fa = ""
                if raw_desc:
                    translated_desc = force_translate_to_fa(raw_desc, feed["lang"])
                    if not translated_desc:
                        print(f"Skipped (translation failed for description): {link}")
                        continue
                    desc_fa = translated_desc

                message_text = format_news_post(
                    title_fa=title_fa,
                    summary_fa=desc_fa,
                    source_name=feed["name"],
                    link=link,
                )

                bot.send_message(
                    chat_id=CHANNEL_ID,
                    text=message_text,
                    disable_web_page_preview=False,
                )

                send_poll_for_news(title_fa)

                sent_links.add(link)
                remember_title_keywords(title_fa)
                new_posts_count += 1
                time.sleep(5)

        except Exception as e:
            print(f"Error fetching feed {feed['name']}: {e}")

    print(f"Cycle finished. New posts sent: {new_posts_count}")


def scheduler_loop():
    while True:
        print("Checking football news feeds...")
        fetch_and_post_news()
        time.sleep(CHECK_INTERVAL)


# ==========================================
# دستورات ربات تلگرام
# ==========================================
@bot.message_handler(commands=["start"])
def handle_start(message):
    bot.reply_to(
        message,
        "سلام! ربات خبری فوتبال @shoot_and_goal فعاله و هر ۳۰ دقیقه خبرهای جدید رو ترجمه و منتشر می‌کنه."
    )


@bot.message_handler(commands=["checknow"])
def handle_check_now(message):
    bot.reply_to(message, "در حال بررسی و ترجمه خبرهای جدید...")
    threading.Thread(target=fetch_and_post_news, daemon=True).start()


# ==========================================
# نقطه شروع برنامه
# ==========================================
if __name__ == "__main__":
    print("Starting Flask keep-alive server...")
    threading.Thread(target=run_web_server, daemon=True).start()

    print("Starting news scheduler thread...")
    threading.Thread(target=scheduler_loop, daemon=True).start()

    print("Bot polling started...")
    bot.infinity_polling(skip_pending=True)
