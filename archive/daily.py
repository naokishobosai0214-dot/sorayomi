"""その日の天気(全国の概況の材料)を集めて a/day/YYYY-MM-DD.json に置く。エックスサーバーの Python 3.6 で動く(標準ライブラリだけ)。

  python3 daily.py --root DIR --extremes          今日(日本時間)の全国の極値。23:5x に動かす(気象庁の「最新」CSVは日が変わると消える)
  python3 daily.py --root DIR --cities [日付]      主な地点の天気概況・気温・降水・雪(過去の気象データ)。既定は昨日。朝に動かす

文章(概況)は別に書いて同じ JSON の "text" に入れる(daily.py は "text" を消さない)。
出典: 気象庁「最新の気象データ」「過去の気象データ」。
"""
import argparse
import csv
import html
import io
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone

UA = {"User-Agent": "Mozilla/5.0 (sorayomi daily)"}
JST = timezone(timedelta(hours=9))
MDRR = "https://www.data.jma.go.jp/stats/data/mdrr/"
EXTREMES = {  # 名前: (CSV, 並べ方, 単位)
    "tmax": ("tem_rct/alltable/mxtemsadext00_rct.csv", "high", "℃"),
    "tmin": ("tem_rct/alltable/mntemsadext00_rct.csv", "low", "℃"),
    "prec": ("pre_rct/alltable/predaily00_rct.csv", "high", "mm"),
    "snow": ("snc_rct/alltable/snc00_rct.csv", "high", "cm"),
    "wind": ("wind_rct/alltable/mxwsp00_rct.csv", "high", "m/s"),
}
# 主な地点 (名前, 府県番号, 地点番号)
CITIES = [
    ("札幌", 14, 47412), ("仙台", 34, 47590), ("新潟", 54, 47604), ("金沢", 56, 47605),
    ("長野", 48, 47610), ("松本", 48, 47618), ("東京", 44, 47662), ("名古屋", 51, 47636),
    ("大阪", 62, 47772), ("広島", 67, 47765), ("高松", 72, 47891), ("福岡", 82, 47807),
    ("鹿児島", 88, 47827), ("那覇", 91, 47936),
]


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def num(s):
    try:
        return float(s.replace(")", "").replace("]", "").strip())
    except ValueError:
        return None


def load(root, d):
    p = os.path.join(root, "day", d + ".json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {"date": d}


def save(root, d, data):
    os.makedirs(os.path.join(root, "day"), exist_ok=True)
    p = os.path.join(root, "day", d + ".json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)
    # 一覧(どの日に材料・文章があるか)
    idx = {}
    for fn in sorted(os.listdir(os.path.join(root, "day"))):
        if re.match(r"\d{4}-\d{2}-\d{2}\.json$", fn):
            with open(os.path.join(root, "day", fn), encoding="utf-8") as f:
                x = json.load(f)
            idx[fn[:10]] = {"text": bool(x.get("text")), "cities": bool(x.get("cities")), "extremes": bool(x.get("extremes"))}
    with open(os.path.join(root, "day", "days.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, indent=0)


def extremes(root):
    out, date = {}, None
    for key, (path, order, unit) in EXTREMES.items():
        rows = list(csv.reader(io.StringIO(get(MDRR + path).decode("cp932"))))[1:]
        vals = []
        for r in rows:
            v = num(r[9]) if len(r) > 10 else None
            if v is None or r[10].strip() not in ("4", "5", "8"):  # 4以上=正常に近い値のみ
                continue
            date = "%s-%02d-%02d" % (r[4], int(r[5]), int(r[6]))
            e = {"pref": r[1].strip(), "name": re.sub(r"（.*?）", "", r[2]).strip(), "v": v}
            if key == "wind" and len(r) > 11:
                e["dir"] = r[11].strip()
            vals.append(e)
        vals.sort(key=lambda e: e["v"], reverse=(order == "high"))
        out[key] = {"unit": unit, "top": vals[:10], "n": len(vals)}
    data = load(root, date)
    data["extremes"] = out
    data["extremes_at"] = datetime.now(JST).strftime("%Y-%m-%d %H:%M")
    save(root, date, data)
    print("極値", date, {k: v["top"][0] if v["top"] else None for k, v in out.items()})


def cities(root, d):
    y, m, day = (int(x) for x in d.split("-"))
    res = []
    for name, prec, block in CITIES:
        url = ("https://www.data.jma.go.jp/stats/etrn/view/daily_s1.php?prec_no=%d&block_no=%d&year=%d&month=%d&day=&view="
               % (prec, block, y, m))
        s = get(url).decode("utf-8", "ignore")
        for r in re.findall(r'<tr class="mtx"[^>]*>(.*?)</tr>', s, re.S):
            c = [html.unescape(re.sub("<[^>]+>", "", x)).strip() for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)]
            if len(c) >= 21 and c[0] == str(day):
                res.append({"name": name, "prec": num(c[3]), "tmax": num(c[7]), "tmin": num(c[8]),
                            "sun": num(c[16]), "snowfall": num(c[17]), "snowdepth": num(c[18]), "day": c[19], "night": c[20]})
                break
    data = load(root, d)
    data["cities"] = res
    data["cities_at"] = datetime.now(JST).strftime("%Y-%m-%d %H:%M")
    save(root, d, data)
    print("地点", d, len(res), "地点")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--extremes", action="store_true")
    ap.add_argument("--cities", nargs="?", const="", default=None)
    a = ap.parse_args()
    if a.extremes:
        extremes(a.root)
    if a.cities is not None:
        d = a.cities or (datetime.now(JST) - timedelta(days=1)).strftime("%Y-%m-%d")
        cities(a.root, d)


if __name__ == "__main__":
    main()
