"""Photos of the best-known people, for the round tiles of a film card's director and cast.

The page can only show images it ships, so photos are kept for the FACES_N people met first when walking the
titles of all three countries from the most voted down (directors, then the top-billed cast). Everyone else keeps
coloured initials. One set serves every country:
  site/faces/NN.jpg   PER_SHEET square photos a sheet (FS px, PER_ROW a row)
  site/faces.json     {name: slot}
data/faces.json keeps each person's TMDB photo path ("" when TMDB has none), data/faces-img/ the cropped photos,
so a weekly run only fetches the people new to the list.
"""
import json, urllib.request
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

from . import store, tmdb
from .config import ROOT, CREDITS, is_tv

FACES_N, FS, PER_ROW, PER_SHEET = 3000, 88, 10, 100
PATHS = ROOT / "data" / "faces.json"
IMGS = ROOT / "data" / "faces-img"
OUT = ROOT / "site" / "faces"
INDEX = ROOT / "site" / "faces.json"


def pick():
    """{name: id of the title they were first met in}, FACES_N people, best known first."""
    votes = {}
    for d in ("data", "data-fr", "data-gr"):
        for r in store.load(ROOT / d / "films.jsonl", "id").values():
            votes[r["id"]] = max(votes.get(r["id"], 0), r.get("votes") or 0)
    credits = store.load(CREDITS, "id")
    people = {}
    for i in sorted(credits, key=lambda i: (-votes.get(i, 0), i)):
        for n in credits[i].get("d", []) + credits[i].get("c", []):
            if n not in people and len(people) < FACES_N:
                people[n] = i
        if len(people) >= FACES_N:
            break
    return people


def _photos(mid):
    d = tmdb.get(f"{tmdb.path(mid)}/{'aggregate_credits' if is_tv(mid) else 'credits'}")
    return {c["name"]: c.get("profile_path") or "" for c in (d or {}).get("crew", []) + (d or {}).get("cast", [])}


def _crop(path):
    """The square top of a portrait (where the face is), FS px, cached on disk. None if it can't be fetched."""
    f = IMGS / path.strip("/")
    if f.exists():
        return f
    from PIL import Image
    try:
        with urllib.request.urlopen("https://image.tmdb.org/t/p/w185" + path, timeout=30) as r:
            im = Image.open(BytesIO(r.read())).convert("RGB")
    except Exception:
        return None
    w, h = im.size
    top = min(int(h * 0.05), max(0, h - w))
    im.crop((0, top, w, top + min(w, h))).resize((FS, FS), Image.LANCZOS).save(f, quality=85)
    return f


def update(log=print):
    from PIL import Image
    people = pick()
    paths = json.loads(PATHS.read_text()) if PATHS.exists() else {}
    todo = sorted({i for n, i in people.items() if n not in paths})
    if todo:
        log(f"Fetching photos of {sum(n not in paths for n in people)} people from the credits of {len(todo)} titles")
        for got in tmdb.many(_photos, todo):
            for n, p in got.items():
                if n in people and n not in paths:
                    paths[n] = p
        for n in people:
            paths.setdefault(n, "")
        PATHS.write_text(json.dumps(paths, ensure_ascii=False, sort_keys=True, indent=0))
    IMGS.mkdir(parents=True, exist_ok=True)
    want = [n for n in people if paths.get(n)]
    with ThreadPoolExecutor(16) as ex:
        files = dict(zip(want, ex.map(lambda n: _crop(paths[n]), want)))
    have = [n for n in want if files[n]]
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.jpg"):
        old.unlink()
    index = {}
    for k in range(0, len(have), PER_SHEET):
        sheet = Image.new("RGB", (FS * PER_ROW, FS * (PER_SHEET // PER_ROW)), (200, 200, 200))
        for c, n in enumerate(have[k:k + PER_SHEET]):
            sheet.paste(Image.open(files[n]), ((c % PER_ROW) * FS, (c // PER_ROW) * FS))
            index[n] = k + c
        sheet.save(OUT / f"{k // PER_SHEET:02d}.jpg", quality=72, optimize=True, progressive=True)
    INDEX.write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")))
    size = sum(f.stat().st_size for f in OUT.glob("*.jpg")) // 1024
    log(f"Wrote photos of {len(index)} people ({len(people) - len(index)} without one) in {size} KB")
