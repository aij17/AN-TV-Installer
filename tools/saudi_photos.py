#!/usr/bin/env python3
"""Weekly Saudi photo feed for AN TV (runs in GitHub Actions, see .github/workflows/saudi-photos.yml).

Searches Unsplash for Saudi landscapes, drops every photo that shows a person (words in its description, then a
YOLO person detector on the picture itself), and adds the new ones to docs/photos/saudi.json, which AN TV's home
screen and screensaver read from GitHub Pages. Photos are not copied: the app loads them from Unsplash's own image
address with the photographer's name on screen, as the Unsplash API guidelines ask, and each newly added photo is
counted as a download through the API's download endpoint.
"""
import io
import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

KEY = os.environ["UNSPLASH_ACCESS_KEY"]
API = "https://api.unsplash.com/"
HEADERS = {"Accept-Version": "v1", "Authorization": "Client-ID " + KEY, "User-Agent": "AN TV Saudi photos"}
ROOT = Path(__file__).resolve().parents[1] / "docs/photos"
QUERIES = ["AlUla", "Saudi Arabia landscape", "Saudi Arabia desert", "Hisma desert", "Saudi Arabia mountains",
           "Red Sea Saudi Arabia", "Tabuk Saudi", "Abha", "Asir mountains", "NEOM", "Empty Quarter",
           "Edge of the World Riyadh", "Saudi Arabia night sky", "Hegra", "Saudi Arabia wildlife"]
PER_WEEK = 12        # new photos added per run at most
KEEP = 120           # the feed keeps the newest this many
# never a church or a cross (nor other worship buildings and statues), in the description or the photo's tags
CHURCH = re.compile(r"\b(church|churches|chapel|cathedral|basilica|monastery|abbey|convent|cross|crosses|crucifix|"
                    r"christian|christianity|catholic|orthodox|saint|jesus|christ|madonna|cemetery|grave|tomb|"
                    r"temple|buddha|buddhist|pagoda|stupa|hindu|idol|statue|sculpture|coin|money|currency)\b", re.I)
PEOPLE = re.compile(r"\b(person|people|man|men|woman|women|boy|girl|child|children|kid|crowd|portrait|selfie|"
                    r"tourist|hiker|climber|diver|swimmer|couple|family|rider|wearing|standing|sitting|walking)\b", re.I)


def get(url, raw=False):
    time.sleep(1.2)
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
        return r.read() if raw else json.load(r)


def main():
    feed = json.loads((ROOT / "saudi.json").read_text(encoding="utf-8"))
    rejected = set(json.loads((ROOT / "rejected.json").read_text(encoding="utf-8")))
    seen = {p["id"] for p in feed["photos"]} | rejected
    seen |= set((ROOT / "bundled-ids.txt").read_text().split())   # already inside the app

    candidates = []
    for q in QUERIES:
        for page in (1, 2):
            try:
                d = get(API + "search/photos?" + urllib.parse.urlencode(
                    {"query": q, "per_page": 30, "page": page, "orientation": "landscape", "content_filter": "high"}))
            except Exception as e:
                print("search failed:", q, e)
                break
            for p in d.get("results", []):
                if p["id"] in seen or p["width"] < 3000 or p["width"] < p["height"] * 1.3:
                    continue
                seen.add(p["id"])
                candidates.append(p)
    candidates.sort(key=lambda p: -p.get("likes", 0))
    print(len(candidates), "new candidates")

    from PIL import Image
    from ultralytics import YOLO
    model = YOLO("yolov8m.pt")
    added = []
    for p in candidates:
        if len(added) >= PER_WEEK:
            break
        text = " ".join(filter(None, [p.get("alt_description"), p.get("description")]))
        tags = " ".join(t.get("title", "") for t in (p.get("tags") or []) if isinstance(t, dict))
        if CHURCH.search(text + " " + tags):
            rejected.add(p["id"]); print("church/cross:", p["id"], text[:80]); continue
        if PEOPLE.search(text):
            rejected.add(p["id"]); print("people in description:", p["id"], text[:80]); continue
        try:
            img = Image.open(io.BytesIO(get(p["urls"]["raw"] + "&w=1280&fm=jpg&q=80", raw=True))).convert("RGB")
        except Exception as e:
            print("image failed:", p["id"], e); continue
        people = [b for b in model(img, imgsz=1280, conf=0.15, classes=[0], verbose=False)[0].boxes]
        if people:
            rejected.add(p["id"]); print("person seen:", p["id"], len(people)); continue
        small = img.resize((64, 36)).convert("L")
        light = sum(small.getdata()) / (64 * 36 * 255)
        if light < 0.15:   # night shots that show as a black screen on a TV
            rejected.add(p["id"]); print("too dark:", p["id"], round(light, 2)); continue
        try:
            get(p["links"]["download_location"])   # Unsplash counts the use of the photo
        except Exception as e:
            print("download count failed:", p["id"], e)
        by = p["user"]["name"]
        added.append({"id": p["id"], "url": p["urls"]["raw"] + "&w=1920&h=1080&fit=crop&crop=entropy&fm=jpg&q=80",
                      "c": by, "full": by + " · Unsplash",
                      "source": p["links"]["html"] + "?utm_source=an_tv&utm_medium=referral",
                      "d": round(min(1.0, max(0.7, 1.15 - light)), 2), "added": datetime.now(timezone.utc).date().isoformat()})
        print("added:", p["id"], by)

    feed["photos"] = (added + feed["photos"])[:KEEP]
    feed["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (ROOT / "saudi.json").write_text(json.dumps(feed, ensure_ascii=False, indent=1), encoding="utf-8")
    (ROOT / "rejected.json").write_text(json.dumps(sorted(rejected), indent=0), encoding="utf-8")
    print(len(added), "added;", len(feed["photos"]), "in the feed")


if __name__ == "__main__":
    main()
