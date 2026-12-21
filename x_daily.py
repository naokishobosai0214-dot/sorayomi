"""X 投稿用の画像と文を、エックスサーバーにためた天気図・「この日の天気」から作る。

  python x_daily.py gaikyo 2026-12-20 OUTDIR   「昨日の天気」カード(概況の見出し・本文＋地上天気図)
  python x_daily.py upper 2026-12-21 0000Z OUTDIR  高層実況を1面ずつ(300・500・700・850hPa の4枚)

出力: OUTDIR に画像(jpg)と投稿文(post.txt)。投稿そのものは x_bot.py。
"""
import io
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta

from PIL import Image, ImageDraw, ImageFont

A = os.environ.get("SORAYOMI_A", "https://nnaoo0214.xsrv.jp/sorayomi/a/")
HERE = os.path.dirname(os.path.abspath(__file__))
FONT_B = os.path.join(HERE, "fonts", "BIZUDGothic-Bold.ttf")
FONT_R = os.path.join(HERE, "fonts", "BIZUDGothic-Regular.ttf")
WEEK = "月火水木金土日"
SKY1, SKY2, INK, MUTED = (95, 180, 236), (169, 220, 248), (23, 50, 77), (90, 113, 137)
TAGS = "#天気図 #気象予報士試験"
# AUPQ35・AUPQ78 の上下の切り位置(ページの高さに対する割合。閲覧画面 app.js と同じ)
UPPER = [("AUPQ35", "300hPa", 0.033, 0.5122), ("AUPQ35", "500hPa", 0.5122, 1.0),
         ("AUPQ78", "700hPa", 0.033, 0.5122), ("AUPQ78", "850hPa", 0.5122, 1.0)]


def get(path):
    url = A + path + ("&" if "?" in path else "?") + "t=%d" % time.time()
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (sorayomi x)"}), timeout=60) as r:
        return r.read()


def chart(d, t, name):
    return Image.open(io.BytesIO(get(f"{d.replace('-', '/')}/{t}/{name}.webp"))).convert("RGB")


def font(path, size):
    return ImageFont.truetype(path, size)


def jday(d):
    x = datetime.strptime(d, "%Y-%m-%d")
    return f"{x.month}月{x.day}日（{WEEK[x.weekday()]}）"


def header(img, title, sub):
    dr = ImageDraw.Draw(img)
    for y in range(150):  # 空色のグラデーション
        k = y / 150
        dr.line([(0, y), (img.width, y)], fill=tuple(int(SKY1[i] * (1 - k) + SKY2[i] * k) for i in range(3)))
    dr.text((48, 30), "そら読み", font=font(FONT_B, 40), fill="white")
    dr.text((48, 84), sub, font=font(FONT_R, 30), fill="white")
    dr.text((img.width - 48, 52), title, font=font(FONT_B, 52), fill="white", anchor="ra")


def footer(img, text):
    dr = ImageDraw.Draw(img)
    dr.text((48, img.height - 50), text, font=font(FONT_R, 24), fill=MUTED)


def wrap(text, fnt, maxw):
    """画像の幅で折り返す。句読点・閉じ括弧は行頭に置かない(前の行にぶら下げる)。"""
    lines = []
    for para in text.split("\n"):
        cur = ""
        for ch in para:
            if fnt.getlength(cur + ch) > maxw and cur and ch not in "。、，．）」』！？ー":
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        lines.append(cur)
    return lines


def gaikyo(d, out):
    g = json.loads(get(f"day/{d}.json"))
    t = g.get("text")
    if not t:
        raise SystemExit(f"{d} の概況の文章がまだない")
    W = 1600
    asas = chart(d, "0000Z", "ASAS")
    asas = asas.resize((W - 80, round(asas.height * (W - 80) / asas.width)), Image.LANCZOS)
    fb = font(FONT_R, 42)
    body = wrap(t["body"], fb, W - 130)
    H = 150 + 40 + 80 + len(body) * 58 + 40 + asas.height + 110
    img = Image.new("RGB", (W, H), "white")
    header(img, jday(d) + "の天気", "毎日の天気図と概況")
    dr = ImageDraw.Draw(img)
    y = 190
    dr.text((48, y), t["title"], font=font(FONT_B, 60), fill=INK)
    y += 90
    for ln in body:
        dr.text((52, y), ln, font=fb, fill=INK)
        y += 58
    y += 30
    img.paste(asas, (40, y))
    dr.text((48, y + asas.height + 8), f"地上天気図 {jday(d)} 9時（00UTC）", font=font(FONT_R, 26), fill=MUTED)
    footer(img, "出典：気象庁「地上天気図」・観測データを加工して作成　文：そら読み")
    os.makedirs(out, exist_ok=True)
    img.save(os.path.join(out, "gaikyo.jpg"), quality=88)
    # 投稿文(280字以内。全角は2字に数える)
    text = f"【{jday(d)}の天気】{t['title']}\n\n{t['body']}\n\n出典：気象庁の天気図・観測データをもとに作成\n{TAGS}"
    while xlen(text) > 280:  # 長ければ本文を文の切れ目で縮める
        b = t["body"].rsplit("。", 2)[0] + "。"
        if b == t["body"]:
            break
        t["body"] = b
        text = f"【{jday(d)}の天気】{t['title']}\n\n{t['body']}\n\n出典：気象庁の天気図・観測データをもとに作成\n{TAGS}"
    open(os.path.join(out, "post.txt"), "w", encoding="utf-8").write(text)
    return text


def xlen(s):
    return sum(1 if ord(c) < 0x1100 else 2 for c in s)


def upper(d, t, out):
    os.makedirs(out, exist_ok=True)
    u = datetime.strptime(d + t[:4], "%Y-%m-%d%H%M")
    j = u + timedelta(hours=9)
    when = f"{u.month}月{u.day}日 {u.hour:02d}UTC（日本時間 {j.day}日{j.hour}時）"
    pages = {}
    files = []
    for i, (src, lv, a, b) in enumerate(UPPER, 1):
        if src not in pages:
            pages[src] = chart(d, t, src)
        p = pages[src]
        part = p.crop((0, round(p.height * a), p.width, round(p.height * b)))
        W = 1600
        part = part.resize((W - 40, round(part.height * (W - 40) / part.width)), Image.LANCZOS)
        img = Image.new("RGB", (W, 150 + part.height + 90), "white")
        header(img, f"{lv} 実況", when)
        img.paste(part, (20, 160))
        footer(img, f"出典：気象庁「高層天気図」{src} を加工して作成（{lv}を切り出し）")
        fn = os.path.join(out, f"{i}_{lv}.jpg")
        img.save(fn, quality=88)
        files.append(fn)
    text = (f"【高層天気図 実況】{when}\n300→500→700→850hPa を1面ずつ。\n\n"
            f"出典：気象庁「高層天気図」を加工して作成\n{TAGS}")
    open(os.path.join(out, "post.txt"), "w", encoding="utf-8").write(text)
    return text


if __name__ == "__main__":
    kind = sys.argv[1]
    if kind == "gaikyo":
        print(gaikyo(sys.argv[2], sys.argv[3]))
    elif kind == "upper":
        print(upper(sys.argv[2], sys.argv[3], sys.argv[4]))


# ---------- 自動投稿(GitHub Actions の x_daily.yml から) ----------

def run_posts():
    """まだ投稿していない「昨日の天気」と、いちばん新しい高層実況(20時間以内)を投稿する。投稿済みは state/daily_posted.json。"""
    import tempfile
    import x_bot
    from datetime import timezone
    JST = timezone(timedelta(hours=9))
    now = datetime.now(JST)
    done = x_bot.load("daily_posted.json", {})
    x = None if x_bot.DRY else x_bot.session()

    def send(key, text, files):
        nonlocal x
        ids = [x_bot.upload(x, open(f, "rb").read()) for f in files]
        tid = x_bot.tweet(x, {"text": text, "media": {"media_ids": ids}})
        print("投稿", key, tid)
        if not x_bot.DRY:
            done[key] = {"id": tid, "at": now.strftime("%Y-%m-%d %H:%M")}
            x_bot.save("daily_posted.json", done)

    # 1. 昨日の天気(概況の文章ができていれば)
    d = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    key = "gaikyo:" + d
    if key not in done:
        try:
            g = json.loads(get(f"day/{d}.json"))
        except Exception:
            g = {}
        if g.get("text"):
            with tempfile.TemporaryDirectory() as o:
                text = gaikyo(d, o)
                send(key, text, [os.path.join(o, "gaikyo.jpg")])
        else:
            print("昨日の概況はまだない", d)

    # 2. 高層実況(00UTC は日本時間16時ごろ以降、12UTC は4時ごろ以降に。20時間より古い回は出さない)
    u = now.astimezone(timezone.utc).replace(tzinfo=None)
    for back in (0, 12, 24):
        c = (u - timedelta(hours=back)).replace(minute=0, second=0, microsecond=0)
        c = c.replace(hour=c.hour // 12 * 12)
        if u - c > timedelta(hours=20) or u - c < timedelta(hours=7):
            continue
        dd, t = c.strftime("%Y-%m-%d"), c.strftime("%H%MZ")
        key = f"upper:{dd}/{t}"
        if key in done:
            break
        idx = json.loads(get(f"index/{dd}.json")).get("times", {}).get(t, {})
        if "AUPQ35" in idx and "AUPQ78" in idx:
            with tempfile.TemporaryDirectory() as o:
                text = upper(dd, t, o)
                send(key, text, sorted(os.path.join(o, f) for f in os.listdir(o) if f.endswith(".jpg")))
            break
        print("高層の図がまだない", key)


if __name__ == "__main__" and sys.argv[1] == "run":
    run_posts()
