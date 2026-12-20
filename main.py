import re
import threading
import time
import feedparser
import telebot
from deep_translator import GoogleTranslator
from flask import Flask

# --- تنظیمات خودتان را اینجا وارد کنید ---
BOT_TOKEN = "توکن_ربات_شما"
CHANNEL_ID = "@کانال_شما"  # یا آیدی عددی کانال مثل -1001234567890
CHECK_INTERVAL = 300  # فاصله زمانی بررسی فیدها به ثانیه (300 ثانیه = 5 دقیقه)

# منابع خبری ورزشی فارسی و انگلیسی (RSS)
RSS_FEEDS = [
    # منابع فارسی
    "https://www.varzesh3.com/rss/all",
    "https://www.isna.ir/rss/tp/3",
    "https://www.mehrnews.com/rss/tp/13",
    # منابع انگلیسی معروف ورزشی و فوتبالی
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.skysports.com/rss/12040",
    "https://www.espn.com/espn/rss/news",
]

bot = telebot.TeleBot(BOT_TOKEN)
translator = GoogleTranslator(source="auto", target="fa")
app = Flask(__name__)

# نگهداری لینک خبرهای ارسال‌شده برای جلوگیری از تکرار
sent_links = set()


def clean_html(text: str) -> str:
    if not text:
        return ""
    clean = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", clean).strip()


def translate_to_fa(text: str) -> str:
    text = clean_html(text)
    if not text:
        return ""
    try:
        chunks = [text[i : i + 4000] for i in range(0, len(text), 4000)]
        translated_chunks = [translator.translate(chunk) for chunk in chunks]
        return " ".join(part for part in translated_chunks if part)
    except Exception as e:
        print(f"خطا در ترجمه: {e}")
        return text


def send_news_item(title: str, summary: str, link: str) -> None:
    title_fa = translate_to_fa(title)
    summary_fa = translate_to_fa(summary)

    if len(summary_fa) > 600:
        summary_fa = summary_fa[:600].rsplit(" ", 1)[0] + "..."

    message = f"📰 <b>{title_fa}</b>\n\n"
    if summary_fa:
        message += f"{summary_fa}\n\n"
    if link:
        message += f'🔗 <a href="{link}">مشاهده منبع خبر</a>\n'
    message += "\n💬 نظرتان چیست؟ در کامنت‌ها بنویسید!"

    bot.send_message(
        CHANNEL_ID,
        message,
        parse_mode="HTML",
        disable_web_page_preview=False,
    )


def fetch_and_post_news() -> None:
    first_run = True

    while True:
        for feed_url in RSS_FEEDS:
            try:
                feed = feedparser.parse(feed_url)
                for entry in reversed(feed.entries):
                    link = entry.get("link", "").strip()
                    if not link or link in sent_links:
                        continue

                    sent_links.add(link)
                    if first_run:
                        continue

                    title = entry.get("title", "")
                    summary = entry.get("summary", "") or entry.get("description", "")
                    send_news_item(title, summary, link)
                    time.sleep(2)
            except Exception as e:
                print(f"خطا در خواندن فید {feed_url}: {e}")

        first_run = False
        time.sleep(CHECK_INTERVAL)


@app.route("/")
def home():
    return "Bot is running!"


def run_flask() -> None:
    app.run(host="0.0.0.0", port=8080)


if __name__ == "__main__":
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()

    news_thread = threading.Thread(target=fetch_and_post_news, daemon=True)
    news_thread.start()

    print("ربات و سرور در حال اجرا هستند...")
    while True:
        time.sleep(60)
