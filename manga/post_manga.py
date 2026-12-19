"""漫画「天気図の彼女」を X に1回だけ投稿する(manga_post.yml から動かす)。
python manga/post_manga.py ep01   manga/ep01_p1〜4.jpg と ep01_text.txt を投稿する。
投稿済みは state/manga_posted.json に残し、2回目は何もしない。X_DRY_RUN=1 なら投稿しない。"""
import json, os, sys, time, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import x_bot

ep = sys.argv[1]
here = pathlib.Path(__file__).resolve().parent
done = x_bot.load("manga_posted.json", {})
if ep in done:
    print(ep, "は投稿済み", done[ep]); sys.exit(0)
text = (here / f"{ep}_text.txt").read_text(encoding="utf-8")
x = None if x_bot.DRY else x_bot.session()
media = []
for i in range(1, 5):
    jpg = (here / f"{ep}_p{i}.jpg").read_bytes()
    media.append(x_bot.upload(x, jpg))
tid = x_bot.tweet(x, {"text": text, "media": {"media_ids": media}})
print("投稿しました", f"https://x.com/sorayomi_tenki/status/{tid}")
if not x_bot.DRY:
    done[ep] = {"id": tid, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    x_bot.save("manga_posted.json", done)
