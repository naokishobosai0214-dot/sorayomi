"""気象庁の天気図を原本(PDF)のままためる。見る用の WebP とサムネイルも作る。

保存先(どちらか):
  --local DIR      手元のフォルダ。本番は GitHub Actions(archive.yml)がこれで作り、
                   エックスサーバー(sorayomi-tenki.com の /a/)へ rsync する(2026-12-21〜)
  R2(既定・使っていない)         環境変数 R2_ACCOUNT_ID / R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY / R2_BUCKET

置き方:
  YYYY/MM/DD/HHMMZ/図の名前.pdf   原本
  YYYY/MM/DD/HHMMZ/図の名前.webp  見る用(幅 VIEW_W)
  thumb/YYYY/MM/DD/HHMMZ/図の名前.webp  一覧用
  index/YYYY-MM-DD.json  その日の目録 {"times": {"0000Z": {"ASAS": {"lm": ..., "got": ...}}}}
  index/days.json        日ごとの図の数(カレンダー用)
時刻はすべて UTC。実況図は観測時刻、予想図(FSAS・数値予報)は初期値の時刻に置く。

使い方:
  python archive/collect.py --dry-run          取る図とキーを表示するだけ
  python archive/collect.py --local out/arc    手元に保存
  python archive/collect.py                    R2 に保存
  python archive/collect.py --asas-from 2026-12-01   ASAS を過去にさかのぼって取る(気象庁の月別フォルダに残っている分)
  python archive/collect.py --push-local out/archive  手元にためた分を R2 へ上げる(目録は合わせる)
"""
import argparse
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

WXCHART = "https://www.data.jma.go.jp/yoho/data/wxchart/quick/"
WXLIST = "https://www.jma.go.jp/bosai/weather_map/data/list.json"
NWPMAP = "https://www.jma.go.jp/bosai/numericmap/data/nwpmap/"
# 短期予報解説資料(1日2回、最新だけが同じ名前で上書きされる)
KAISETSU = "https://www.data.jma.go.jp/yoho/data/jishin/kaisetsu_tanki_latest.pdf"
UA = {"User-Agent": "Mozilla/5.0 (sorayomi archive)"}

VIEW_W = 2000   # 見る用の幅(px)
THUMB_W = 360   # 一覧用の幅(px)

# 数値予報・高層の図(気象庁 nwpmap のファイル名)。00UTC版と12UTC版が1つずつ置かれ、上書きされていく
NWP = {
    "AUPA20": "aupa20", "AUPQ35": "aupq35", "AUPQ78": "aupq78", "AXFE578": "axfe578",
    "FXFE502": "fxfe502", "FXFE504": "fxfe504", "FXFE507": "fxfe507",
    "FXFE5782": "fxfe5782", "FXFE5784": "fxfe5784", "FXFE577": "fxfe577",
    "FXJP854": "fxjp854", "FUPA302": "fupa302",
}


def get(url, method="GET"):
    req = urllib.request.Request(url, method=method, headers=UA)
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read(), r.headers.get("Last-Modified")
        except urllib.error.HTTPError:
            raise
        except Exception:
            if i == 2:
                raise
            time.sleep(5)


def lm_utc(s):
    return parsedate_to_datetime(s).astimezone(timezone.utc).replace(tzinfo=None)


def tkey(t):
    return f"{t:%Y/%m/%d}/{t:%H%M}Z"


# ---------- 保存先 ----------

class LocalStore:
    def __init__(self, root):
        self.root = root

    def get(self, key):
        p = os.path.join(self.root, key)
        if not os.path.exists(p):
            return None
        with open(p, "rb") as f:
            return f.read()

    def put(self, key, data, ctype):
        p = os.path.join(self.root, key)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)


class R2Store:
    def __init__(self):
        import boto3
        acc = os.environ["R2_ACCOUNT_ID"]
        self.bucket = os.environ["R2_BUCKET"]
        self.s3 = boto3.client(
            "s3", endpoint_url=f"https://{acc}.r2.cloudflarestorage.com",
            aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
            aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
            region_name="auto")

    def get(self, key):
        try:
            return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except self.s3.exceptions.NoSuchKey:
            return None

    def put(self, key, data, ctype):
        cache = "public, max-age=300" if key.startswith("index/") else "public, max-age=31536000, immutable"
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=ctype, CacheControl=cache)


class DryStore:
    def get(self, key):
        return None

    def put(self, key, data, ctype):
        print(f"  put {key} ({len(data) // 1024} KB)")


# ---------- 目録 ----------

class Index:
    def __init__(self, store):
        self.store = store
        self.days = {}
        self.dirty = set()
        self.saved = 0

    def day(self, d):
        if d not in self.days:
            raw = self.store.get(f"index/{d}.json")
            self.days[d] = json.loads(raw) if raw else {"date": d, "times": {}}
        return self.days[d]

    def has(self, t, name, lm):
        e = self.day(f"{t:%Y-%m-%d}")["times"].get(f"{t:%H%M}Z", {}).get(name)
        return e is not None and e.get("lm") == lm

    def add(self, t, name, lm):
        d = f"{t:%Y-%m-%d}"
        times = self.day(d)["times"]
        times.setdefault(f"{t:%H%M}Z", {})[name] = {
            "lm": lm, "got": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        self.day(d)["times"] = dict(sorted(times.items()))
        self.dirty.add(d)

    def save(self):
        if not self.dirty:
            return
        for d in sorted(self.dirty):
            self.store.put(f"index/{d}.json", json.dumps(self.days[d], ensure_ascii=False, indent=1).encode(), "application/json")
        raw = self.store.get("index/days.json")
        days = json.loads(raw) if raw else {}
        for d in self.dirty:
            days[d] = sum(len(v) for v in self.days[d]["times"].values())
        self.store.put("index/days.json", json.dumps(dict(sorted(days.items())), indent=0).encode(), "application/json")


# ---------- 画像 ----------

def render(pdf, width, allpages=False):
    """1ページ目(allpages なら全ページを縦につないだもの)を幅 width の WebP にする。"""
    try:
        import pymupdf
        from PIL import Image
    except ImportError:  # エックスサーバー(Python 3.6・pip不可)では gs と cwebp で作る
        return render_gs(pdf, width, allpages)
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    pages = list(doc) if allpages else [doc[0]]
    ims = []
    for page in pages:
        dpi = max(36, round(72 * width / page.rect.width))
        pix = page.get_pixmap(dpi=dpi)
        ims.append(Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB"))
    img = Image.new("RGB", (max(i.width for i in ims), sum(i.height for i in ims)), "white")
    y = 0
    for i in ims:
        img.paste(i, (0, y))
        y += i.height
    if img.width > width:
        img = img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "WEBP", quality=82, method=5)
    return out.getvalue()


def render_gs(pdf, width, allpages=False):
    """PyMuPDF がない所用。Ghostscript で PNG にし(全ページなら ImageMagick で縦につなぐ)、cwebp で幅 width の WebP にする。"""
    import subprocess
    import tempfile
    m = re.search(rb"/MediaBox\s*\[\s*[-\d.]+\s+[-\d.]+\s+([\d.]+)", pdf)
    pts = float(m.group(1)) if m else 842.0
    dpi = max(36, int(72 * width / pts) + 1)
    with tempfile.TemporaryDirectory() as d:
        src, png, webp = (os.path.join(d, n) for n in ("in.pdf", "p.png", "o.webp"))
        with open(src, "wb") as f:
            f.write(pdf)
        pages = [] if allpages else ["-dFirstPage=1", "-dLastPage=1"]
        out = os.path.join(d, "p%03d.png") if allpages else png
        subprocess.run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=png16m"] + pages +
                       ["-dTextAlphaBits=4", "-dGraphicsAlphaBits=4", "-r%d" % dpi, "-o", out, src],
                       check=True, stdout=subprocess.DEVNULL)
        if allpages:
            parts = sorted(os.path.join(d, n) for n in os.listdir(d) if re.match(r"p\d{3}\.png$", n))
            subprocess.run(["convert"] + parts + ["-append", png], check=True)
        subprocess.run(["cwebp", "-quiet", "-q", "82", "-m", "5", "-resize", str(width), "0", png, "-o", webp],
                       check=True, stdout=subprocess.DEVNULL)
        with open(webp, "rb") as f:
            return f.read()


def save_chart(store, index, t, name, pdf, lm, dry, allpages=False):
    k = tkey(t)
    print(f"{t:%Y-%m-%d %H%MZ}  {name}")
    if dry:
        print(f"  {k}/{name}.pdf / .webp / thumb")
        return
    store.put(f"{k}/{name}.pdf", pdf, "application/pdf")
    store.put(f"{k}/{name}.webp", render(pdf, VIEW_W, allpages), "image/webp")
    store.put(f"thumb/{k}/{name}.webp", render(pdf, THUMB_W), "image/webp")
    index.add(t, name, lm)
    index.saved += 1


# ---------- 図ごとの取り方 ----------

def valid_time(fname):
    return datetime.strptime(re.findall(r"_(\d{14})_MET", fname)[0], "%Y%m%d%H%M%S")


def collect_asas(store, index, dry, since=None):
    """ASAS(アジア・実況)。list.json にある分、または since からの6時間ごと。月別フォルダの PDF は長く残る。"""
    if since:
        t = since
        end = datetime.now(timezone.utc).replace(tzinfo=None)
        times = []
        while t <= end:
            times.append(t)
            t += timedelta(hours=6)  # ASAS(アジア)は 00/06/12/18UTC
    else:
        lst = json.loads(get(WXLIST)[0])["asia_monochrome"]["now"]
        times = sorted({valid_time(n) for n in lst})
    for t in times:
        url = f"{WXCHART}{t:%Y%m}/ASAS_MONO_{t:%Y%m%d%H%M}.pdf"
        try:
            _, lm = get(url, "HEAD")
        except urllib.error.HTTPError:
            continue
        if index.has(t, "ASAS", lm):
            continue
        pdf, lm = get(url)
        save_chart(store, index, t, "ASAS", pdf, lm, dry)


def collect_fsas(store, index, dry):
    """FSAS24・48。最新の1つだけが同じ名前で上書きされる。初期値は list.json から。"""
    lst = json.loads(get(WXLIST)[0])["asia_monochrome"]
    for ft in (24, 48):
        init = valid_time(lst[f"ft{ft}"][-1])
        url = f"{WXCHART}FSAS{ft}_MONO_ASIA.pdf"
        _, lm = get(url, "HEAD")
        # PDF が list.json の回より古いまま(差し替え前)なら取らない
        if lm_utc(lm) < init:
            continue
        name = f"FSAS{ft}"
        if index.has(init, name, lm):
            continue
        pdf, lm = get(url)
        save_chart(store, index, init, name, pdf, lm, dry)


def collect_kaisetsu(store, index, dry):
    """短期予報解説資料。00UTC・12UTC 初期値をもとに 6時間ほどあとに出るので、更新時刻の6時間前を含む 00/12UTC の行に置く。"""
    _, lm = get(KAISETSU, "HEAD")
    b = lm_utc(lm) - timedelta(hours=6)
    t = b.replace(hour=b.hour // 12 * 12, minute=0, second=0, microsecond=0)
    if index.has(t, "KAISETSU", lm):
        return
    pdf, lm = get(KAISETSU)
    save_chart(store, index, t, "KAISETSU", pdf, lm, dry, allpages=True)


def collect_nwp(store, index, dry):
    """数値予報・高層。00UTC版と12UTC版。時刻は更新時刻から(charts.py の nwp_pdf と同じ考え方)。"""
    for name, fn in NWP.items():
        for hh in ("00", "12"):
            url = f"{NWPMAP}{fn}_{hh}.pdf"
            try:
                _, lm = get(url, "HEAD")
            except urllib.error.HTTPError as e:
                print(f"  {name}_{hh}: {e.code}", file=sys.stderr)
                continue
            mod = lm_utc(lm)
            t = mod.replace(hour=int(hh), minute=0, second=0, microsecond=0)
            if t > mod:
                t -= timedelta(days=1)
            if index.has(t, name, lm):
                continue
            pdf, lm = get(url)
            save_chart(store, index, t, name, pdf, lm, dry)


def push_local(root):
    """手元にためた分を R2 へ。図は上書き、目録は時刻ごとに合わせる。"""
    store = R2Store()
    index = Index(store)
    ctype = {".pdf": "application/pdf", ".webp": "image/webp"}
    n = 0
    for dp, _, files in os.walk(root):
        for fn in files:
            key = os.path.relpath(os.path.join(dp, fn), root).replace(os.sep, "/")
            if key.startswith("index/") or os.path.splitext(fn)[1] not in ctype:
                continue
            with open(os.path.join(dp, fn), "rb") as f:
                store.put(key, f.read(), ctype[os.path.splitext(fn)[1]])
            n += 1
    for fn in os.listdir(os.path.join(root, "index")):
        if fn == "days.json":
            continue
        with open(os.path.join(root, "index", fn), encoding="utf-8") as f:
            local = json.load(f)
        d = local["date"]
        times = index.day(d)["times"]
        for t, charts in local["times"].items():
            times.setdefault(t, {}).update(charts)
        index.day(d)["times"] = dict(sorted(times.items()))
        index.dirty.add(d)
    index.save()
    print(f"上げたファイル: {n} / 目録: {sorted(index.dirty)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--asas-from", help="YYYY-MM-DD から ASAS をさかのぼって取る")
    ap.add_argument("--only", choices=["asas", "fsas", "nwp", "kaisetsu"])
    ap.add_argument("--push-local", metavar="DIR")
    a = ap.parse_args()
    if a.push_local:
        push_local(a.push_local)
        return

    store = DryStore() if a.dry_run else LocalStore(a.local) if a.local else R2Store()
    index = Index(store)
    since = datetime.strptime(a.asas_from, "%Y-%m-%d") if a.asas_from else None
    errors = 0
    for kind, fn in (("asas", lambda: collect_asas(store, index, a.dry_run, since)),
                     ("fsas", lambda: collect_fsas(store, index, a.dry_run)),
                     ("nwp", lambda: collect_nwp(store, index, a.dry_run)),
                     ("kaisetsu", lambda: collect_kaisetsu(store, index, a.dry_run))):
        if a.only and a.only != kind:
            continue
        try:
            fn()
        except Exception as e:  # 1種類が失敗しても他はためる
            errors += 1
            print(f"[{kind}] 失敗: {e!r}", file=sys.stderr)
    if not a.dry_run:
        index.save()
    print(f"新しく保存: {index.saved} 枚 / 目録を更新した日: {sorted(index.dirty)}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
