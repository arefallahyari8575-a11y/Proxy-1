import os, re, json, time, base64, socket, random, threading, html
import urllib.request, urllib.parse, urllib.error
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------------- تنظیمات (از Variables سرویس خوانده می‌شود) ----------------
TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ.get("CHANNEL", "@ProxyDailyIR")
DATA_DIR = os.environ.get("DATA_DIR", ".")
CHANNEL_URL = "https://t.me/" + CHANNEL.lstrip("@")
API = "https://api.telegram.org/bot%s/" % TOKEN

POST_EVERY = 4 * 3600      # فاصله‌ی پست کانال
REFRESH_EVERY = 30 * 60    # هر چند دقیقه منابع دوباره جمع و تست شوند
PER_POST = 5               # تعداد پروکسی در هر پست کانال
PER_CLICK = 5              # تعداد پروکسی در هر درخواست ربات
V2_PER_CLICK = 4           # تعداد کانفیگ V2Ray در هر درخواست ربات
MAX_TEST = 400             # حداکثر موردی که در هر دور تست می‌شود
DISCOVER = os.environ.get("DISCOVER", "1") == "1"   # جست‌وجوی خودکار منبع جدید (با 0 خاموش می‌شود)
DISCOVER_EVERY = 24 * 3600                          # هر چند وقت یک‌بار منبع جدید جست‌وجو شود
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")   # اختیاری؛ سقف درخواست گیت‌هاب را بالاتر می‌برد

# منابع ثابت (همه تست شده‌اند). منابع جدید را ربات خودش پیدا می‌کند.
PROXY_SOURCES = [
    "https://raw.githubusercontent.com/SoliSpirit/mtproto/master/all_proxies.txt",
    "https://raw.githubusercontent.com/MisterOrangeGreen/proxy-list/main/all_proxies.txt",
    "https://raw.githubusercontent.com/suryadev-sm/free-mtproto-proxy-list/main/proxies.txt",
]
V2_SOURCES = [
    "https://raw.githubusercontent.com/barry-far/V2ray-config/main/All_Configs_Sub.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-config/main/Sub1.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-config/main/Sub2.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-config/main/Splitted-By-Protocol/vmess.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-config/main/Splitted-By-Protocol/vless.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-config/main/Splitted-By-Protocol/trojan.txt",
]

# عبارت‌های جست‌وجو و نام فایل‌های رایج برای پیدا کردن منبع جدید
PROXY_QUERIES = ["mtproto proxy", "telegram proxy list", "free mtproto proxies"]
V2_QUERIES = ["v2ray configs", "free v2ray subscription", "vless vmess configs"]
PROXY_FILES = ["README.md", "all_proxies.txt", "proxies.txt", "proxy.txt", "mtproto.txt",
               "mtproto_proxies.txt", "telegram_proxies.txt", "proxies/mtproto.txt"]
V2_FILES = ["README.md", "configs.txt", "all_configs.txt", "All_Configs_Sub.txt", "sub.txt",
            "subscription.txt", "v2ray.txt", "vless.txt", "vmess.txt", "trojan.txt",
            "Splitted-By-Protocol/vless.txt", "Splitted-By-Protocol/vmess.txt",
            "Splitted-By-Protocol/trojan.txt"]

QUOTES = [
    "هر شبِ تاریک، پشتِ سرش یک صبحِ روشن پنهان کرده است.",
    "راه را کسی پیدا می‌کند که از قدم‌های کوچک نترسد.",
    "دل که روشن باشد، دیوار هم دروازه می‌شود.",
    "پل‌ها را برای عبور ساخته‌اند، نه برای ماندن.",
    "سکوتِ شب هم صدایی دارد، برای کسی که گوش بدهد.",
    "هیچ ابری آن‌قدر ماندگار نیست که آفتاب را از یاد ببرد.",
    "آزادی از یک پنجره‌ی باز شروع می‌شود.",
    "هر پیامی که می‌رسد، دریچه‌ای است به دلی که منتظر بود.",
    "فاصله‌ها را کلمه‌ها کوتاه می‌کنند.",
    "رود به دریا می‌رسد، چون ایستادن را بلد نیست.",
    "چراغی که در دل داری، از هر ستاره‌ای دلگرم‌کننده‌تر است.",
    "امید کوچک‌ترین پرنده‌ی جهان است، اما از همه بلندتر پرواز می‌کند.",
    "دوری فقط نامِ دیگرِ دیدارِ به‌تعویق‌افتاده است.",
    "باران که ببارد، خاکِ تشنه هم ترانه‌ای می‌خواند.",
    "هر گره‌ای را دستی هست که بازش کند؛ صبور باش.",
    "کلمه کوچک‌ترین خانه‌ای است که می‌شود در آن با هم بود.",
    "بهار پاسخِ زمستان است به همه‌ی نگرانی‌های ما.",
    "مسیر هر قدر پیچ‌درپیچ باشد، مقصد همان است که دل می‌خواهد.",
    "نور را از شکاف دیوار هم می‌شود دید، اگر چشمت به روشنایی باشد.",
    "قصه‌ی هر روز را خودت می‌نویسی؛ امروز را قشنگ شروع کن.",
    "دوستی پروکسیِ دل‌هاست؛ هر جا باشی، وصل می‌شوی.",
    "سیم‌ها قطع می‌شوند، اما دل‌ها راه خودشان را پیدا می‌کنند.",
    "شبِ بلند فقط انتظارِ صبح را طولانی‌تر می‌کند.",
    "هر کوه از دور دیوار است و از نزدیک پله.",
    "آرام برو، اما نایست.",
    "کوچک‌ترین چراغ در تاریکی بزرگ‌ترین خبر است.",
    "آسمان همه‌جا یکی است، فقط پنجره‌ها فرق دارند.",
    "گاهی یک اتصال ساده دنیایی را به هم نزدیک می‌کند.",
    "صبر ترجمه‌ی زیبای امید است.",
    "هر روز فرصتی تازه است برای وصل شدن دوباره.",
]

# ---------------- سرور سلامت برای Web Service در Render ----------------
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        pass


def start_health_server():
    port = int(os.environ.get("PORT", 10000))
    server = ThreadingHTTPServer(("0.0.0.0", port), HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("health server listening on 0.0.0.0:%d" % port)


# ---------------- ذخیره‌ی وضعیت (پست‌های ارسال‌شده و ...) ----------------
STATE_FILE = os.path.join(DATA_DIR, "state.json")
slock = threading.Lock()
plock = threading.Lock()
pool = {"proxy": [], "v2": []}


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"posted": [], "quotes_used": [], "last_post": 0}


state = load_state()


def save_state():
    with slock:
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            tmp = STATE_FILE + ".tmp"
            with open(tmp, "w") as f:
                json.dump(state, f)
            os.replace(tmp, STATE_FILE)
        except Exception as e:
            print("save error:", e)


# ---------------- ارتباط با تلگرام ----------------
def tg(method, **params):
    data = {k: (json.dumps(v) if isinstance(v, (dict, list, bool)) else v)
            for k, v in params.items() if v is not None}
    req = urllib.request.Request(API + method, urllib.parse.urlencode(data).encode())
    try:
        with urllib.request.urlopen(req, timeout=75) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        print("tg http error", method, e.code, e.read()[:300])
    except Exception as e:
        print("tg error", method, e)
    return {}


def say(chat, text, buttons=None):
    return tg("sendMessage", chat_id=chat, text=text, parse_mode="HTML",
              disable_web_page_preview=True,
              reply_markup={"inline_keyboard": buttons} if buttons else None)


# ---------------- جمع‌آوری و تست ----------------
def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read(12_000_000).decode("utf-8", "ignore")


def link(p):
    return "https://t.me/proxy?server=%s&port=%d&secret=%s" % (
        p[0], p[1], urllib.parse.quote(p[2], safe=""))


def parse_proxies(text):
    out = {}
    for m in re.findall(r'(?:tg://proxy|https://t\.me/proxy)\?[^\s"<>]+', text):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(html.unescape(m)).query)
        try:
            s, p, sec = q["server"][0], int(q["port"][0]), q["secret"][0]
        except (KeyError, ValueError):
            continue
        if 0 < p < 65536:
            out[(s, p, sec)] = 1
    return list(out)


def b64(s):
    s = s.strip()
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def v2_hostport(c):
    try:
        if c.startswith("vmess://"):
            j = json.loads(b64(c[8:]).decode("utf-8", "ignore"))
            return str(j["add"]), int(j["port"])
        u = urllib.parse.urlparse(c)
        if c.startswith("ss://") and "@" not in u.netloc:
            d = b64(c[5:].split("#")[0]).decode("utf-8", "ignore")
            h, p = d.rsplit("@", 1)[1].rsplit(":", 1)
            return h, int(p)
        if u.hostname and u.port:
            return u.hostname, u.port
    except Exception:
        pass
    return None


def parse_v2(text):
    pat = r'(?:vmess|vless|trojan|ss)://[^\s"<>]+'
    found = re.findall(pat, text)
    if not found:  # شاید کل فایل base64 باشد
        try:
            found = re.findall(pat, b64(text).decode("utf-8", "ignore"))
        except Exception:
            found = []
    out = []
    for c in dict.fromkeys(found):
        hp = v2_hostport(c)
        if hp and 0 < hp[1] < 65536:
            out.append((c, hp[0], hp[1]))
    return out


def alive(hp):
    try:
        socket.create_connection(hp, timeout=4).close()
        return True
    except Exception:
        return False


def keep_alive(items, hp_of):
    if not items:
        return []
    with ThreadPoolExecutor(40) as ex:
        res = list(ex.map(lambda it: alive(hp_of(it)), items))
    return [it for it, g in zip(items, res) if g]


def all_sources(kind):
    static = PROXY_SOURCES if kind == "proxy" else V2_SOURCES
    return list(dict.fromkeys(static + state.get("found_" + kind, [])))


def gather(kind, parser):
    def one(u):
        try:
            return parser(fetch(u))
        except Exception as e:
            print("source failed:", u, e)
            return []
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(one, all_sources(kind)))
    merged = []
    for r in results:
        merged += r
    return merged


def refresh():
    cands = list(dict.fromkeys(gather("proxy", parse_proxies)))
    random.shuffle(cands)
    ok_p = keep_alive(cands[:MAX_TEST], lambda p: (p[0], p[1]))

    v2 = list(dict.fromkeys(gather("v2", parse_v2)))
    random.shuffle(v2)
    ok_v = keep_alive(v2[:MAX_TEST], lambda it: (it[1], it[2]))

    with plock:
        if ok_p:
            pool["proxy"] = ok_p
        if ok_v:
            pool["v2"] = ok_v
    print("refresh done: proxies=%d/%d v2=%d/%d" % (len(ok_p), len(cands), len(ok_v), len(v2)))


# ---------------- جست‌وجوی خودکار منبع جدید در گیت‌هاب ----------------
def gh_search(query):
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 30 * 86400))
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
        {"q": "%s in:name,description pushed:>%s" % (query, since),
         "sort": "updated", "per_page": 15})
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/vnd.github+json"}
    if GITHUB_TOKEN:
        headers["Authorization"] = "Bearer " + GITHUB_TOKEN
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=25) as r:
        items = json.loads(r.read()).get("items", [])
    return [(i["full_name"], i["default_branch"]) for i in items if not i.get("fork")]


def discover_kind(queries, files, parser):
    repos = []
    for q in queries:
        try:
            repos += gh_search(q)
        except Exception as e:
            print("github search failed:", q, e)
        time.sleep(7)  # سقف جست‌وجوی گیت‌هاب: ۱۰ بار در دقیقه
    repos = list(dict.fromkeys(repos))
    urls = ["https://raw.githubusercontent.com/%s/%s/%s" % (name, br, urllib.parse.quote(f))
            for name, br in repos for f in files]

    def check(u):
        try:
            return u if parser(fetch(u)) else None
        except Exception:
            return None
    with ThreadPoolExecutor(10) as ex:
        good = [u for u in ex.map(check, urls) if u]
    return repos, good[:40]


def discover():
    rp, good_p = discover_kind(PROXY_QUERIES, PROXY_FILES, parse_proxies)
    rv, good_v = discover_kind(V2_QUERIES, V2_FILES, parse_v2)
    if rp or rv:
        state["found_proxy"] = good_p
        state["found_v2"] = good_v
        state["last_discover"] = time.time()
        save_state()
    print("discover done: repos=%d/%d new sources: proxy=%d v2=%d"
          % (len(rp), len(rv), len(good_p), len(good_v)))


def refresher():
    while True:
        try:
            refresh()
            if DISCOVER and time.time() - state.get("last_discover", 0) > DISCOVER_EVERY:
                discover()
                refresh()
        except Exception as e:
            print("refresh error:", e)
        time.sleep(REFRESH_EVERY)


# ---------------- پست کانال ----------------
def pick_unique_quote():
    used = set(state.get("quotes_used", []))
    left = [i for i in range(len(QUOTES)) if i not in used]
    if not left:
        used, left = set(), list(range(len(QUOTES)))
    i = random.choice(left)
    used.add(i)
    state["quotes_used"] = sorted(used)
    return QUOTES[i]


def bot_button():
    return [{"text": "🤖 پروکسی و V2Ray بیشتر در ربات", "url": "https://t.me/" + BOT_USER}]


def post_to_channel():
    posted = set(state["posted"])
    with plock:
        fresh = [p for p in pool["proxy"] if link(p) not in posted]
    if not fresh:
        return False
    random.shuffle(fresh)
    chosen = fresh[:PER_POST]
    text = ("🔥 <b>پروکسی‌های جدید</b>\n\n<i>«%s»</i>\n\n"
            "✅ اتصال به سرور تست شد\n👇 برای اتصال، روی دکمه بزنید و Connect را انتخاب کنید"
            % html.escape(pick_unique_quote()))
    buttons = [[{"text": "🔗 اتصال به پروکسی %d" % (i + 1), "url": link(p)}]
               for i, p in enumerate(chosen)]
    buttons.append(bot_button())
    r = say(CHANNEL, text, buttons)
    if not r.get("ok"):
        print("post failed:", r)
        return False
    state["posted"] = (state["posted"] + [link(p) for p in chosen])[-5000:]
    save_state()
    return True


def scheduler():
    while True:
        wait = state.get("last_post", 0) + POST_EVERY - time.time()
        if wait > 0:
            time.sleep(min(wait, 60))
            continue
        ok = False
        try:
            ok = post_to_channel()
        except Exception as e:
            print("post error:", e)
        # موفق: ۴ ساعت بعد. ناموفق: ۱۰ دقیقه‌ی دیگر دوباره
        state["last_post"] = time.time() if ok else time.time() - POST_EVERY + 600
        save_state()


# ---------------- ربات (چت خصوصی) ----------------
def is_member(uid):
    r = tg("getChatMember", chat_id=CHANNEL, user_id=uid)
    status = r.get("result", {}).get("status")
    if not r.get("ok"):
        print("getChatMember failed (ربات باید ادمین کانال باشد):", r)
    return status in ("creator", "administrator", "member")


def send_gate(chat):
    say(chat, "👋 سلام!\nبرای استفاده از ربات ابتدا در کانال عضو شوید، "
              "بعد دکمه‌ی «✅ عضو شدم» را بزنید.",
        [[{"text": "📢 عضویت در کانال", "url": CHANNEL_URL}],
         [{"text": "✅ عضو شدم", "callback_data": "check"}]])


def menu_buttons():
    return [[{"text": "🔐 پروکسی تلگرام", "callback_data": "proxy"}],
            [{"text": "🌐 کانفیگ V2Ray", "callback_data": "v2"}],
            [{"text": "📢 کانال ما", "url": CHANNEL_URL}]]


def send_menu(chat):
    say(chat, "✨ خوش آمدید!\nیکی از گزینه‌ها را انتخاب کنید:", menu_buttons())


def send_proxies(chat):
    with plock:
        items = list(pool["proxy"])
    if not items:
        say(chat, "⏳ هنوز در حال جمع‌آوری و تست پروکسی‌ها هستم. چند دقیقه‌ی دیگر دوباره امتحان کنید.",
            menu_buttons())
        return
    chosen = random.sample(items, min(PER_CLICK, len(items)))
    text = ("🔐 <b>پروکسی‌های تست‌شده</b>\n\n<i>«%s»</i>\n\n👇 برای اتصال روی دکمه بزنید"
            % html.escape(random.choice(QUOTES)))
    buttons = [[{"text": "🔗 اتصال به پروکسی %d" % (i + 1), "url": link(p)}]
               for i, p in enumerate(chosen)]
    buttons.append([{"text": "🔄 پروکسی‌های دیگر", "callback_data": "proxy"},
                    {"text": "🏠 منو", "callback_data": "menu"}])
    say(chat, text, buttons)


def send_v2(chat):
    with plock:
        items = list(pool["v2"])
    if not items:
        say(chat, "⏳ هنوز در حال جمع‌آوری و تست کانفیگ‌ها هستم. چند دقیقه‌ی دیگر دوباره امتحان کنید.",
            menu_buttons())
        return
    chosen = random.sample(items, min(V2_PER_CLICK, len(items)))
    text = "🌐 <b>کانفیگ‌های V2Ray تست‌شده</b>\n\n<i>«%s»</i>\n\n" % html.escape(random.choice(QUOTES))
    for c, _, _ in chosen:
        part = "▫️ <code>%s</code>\n\n" % html.escape(c)
        if len(text) + len(part) > 3500:
            break
        text += part
    text += ("👆 روی هر کانفیگ بزنید تا کپی شود، بعد در v2rayNG، Hiddify یا Streisand وارد کنید.\n"
             "⚠️ کانفیگ‌های عمومی را برای کارهای حساس (بانک، حساب‌های مهم) استفاده نکنید.")
    say(chat, text, [[{"text": "🔄 کانفیگ‌های دیگر", "callback_data": "v2"},
                      {"text": "🏠 منو", "callback_data": "menu"}]])


def handle(u):
    if "message" in u:
        m = u["message"]
        if m["chat"]["type"] != "private" or "from" not in m:
            return
        if is_member(m["from"]["id"]):
            send_menu(m["chat"]["id"])
        else:
            send_gate(m["chat"]["id"])
    elif "callback_query" in u:
        cq = u["callback_query"]
        chat = cq["message"]["chat"]["id"]
        if not is_member(cq["from"]["id"]):
            tg("answerCallbackQuery", callback_query_id=cq["id"],
               text="⛔️ ابتدا در کانال عضو شوید", show_alert=True)
            send_gate(chat)
            return
        tg("answerCallbackQuery", callback_query_id=cq["id"])
        data = cq.get("data")
        if data == "proxy":
            send_proxies(chat)
        elif data == "v2":
            send_v2(chat)
        else:
            send_menu(chat)


BOT_USER = ""


def main():
    global BOT_USER
    start_health_server()
    me = tg("getMe")
    if not me.get("ok"):
        raise SystemExit("توکن اشتباه است یا اتصال به تلگرام برقرار نیست: %s" % me)
    BOT_USER = me["result"]["username"]
    print("bot started: @%s  channel: %s" % (BOT_USER, CHANNEL))
    threading.Thread(target=refresher, daemon=True).start()
    threading.Thread(target=scheduler, daemon=True).start()
    offset = None
    while True:
        r = tg("getUpdates", offset=offset, timeout=50,
               allowed_updates=["message", "callback_query"])
        for u in r.get("result", []):
            offset = u["update_id"] + 1
            try:
                handle(u)
            except Exception as e:
                print("handle error:", e)
        if not r:
            time.sleep(5)


if __name__ == "__main__":
    main()
