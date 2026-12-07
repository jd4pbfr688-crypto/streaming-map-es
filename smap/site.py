"""Build site/data.json (compact) and the precomputed network layout."""
import json, re, subprocess, time, unicodedata, urllib.request
from collections import defaultdict

from . import history, motn, ring, store, tmdb
from .config import COUNTRY, COUNTRY_NAME, DATA, DATA_OF, PLATFORMS, ROOT, SITE, REGION
from .model import Rules, predict

STATUSES = ["home", "original", "licensed", "exclusive", "indie", "window"]
CONFS = ["none", "low", "medium", "high"]
LAYOUT_CACHE = DATA / "layout.json"
RING_PLAN = ROOT / "data" / "ring-plan.json"  # shared by the countries: their ring orders and room per service


def build_site(day, log=print):
    rules = Rules()
    snap = history.read_snapshot(day)
    meta = store.load(store.FILMS, "id")
    own = store.load(store.OWNERSHIP, "qid")

    films = []
    for fid, ps in snap.items():
        m = meta.get(fid)
        if not m:
            continue
        chain = own.get(m.get("wikidata") or "", {}).get("chain", [])
        g, src, studio, lead = rules.owner(m, chain)
        films.append({**m, "platforms": sorted(ps), "group": g, "src": src, "studio": studio, "lead": lead})
    films.sort(key=lambda f: -(f.get("popularity") or 0))
    predict(films, rules, int(day[:4]))
    # Netflix's own leaving date beats a guess that the title stays there
    leaving = motn.load().get("leaving", {}) if "netflix" in PLATFORMS else {}
    for f in films:
        if str(f["id"]) in leaving and "netflix" in f["platforms"] and (
                f["next"] == "netflix" or (f["next"] is None and f["status"] in ("home", "original", "exclusive"))):
            f["status"], f["next"], f["conf"] = "licensed", None, "none"
    history.write_predictions(day, films)
    log(f"Predicted next service for {sum(1 for f in films if f['next'])} of {len(films)} films")

    pkeys = list(PLATFORMS)
    gkeys = [g["key"] for g in rules.groups] + ["indie"]
    pi, gi = {k: i for i, k in enumerate(pkeys)}, {k: i for i, k in enumerate(gkeys)}

    pos = layout(films, pkeys, log)
    logos = ensure_logos(log)

    slots = write_sheets(films, meta, log)
    write_names(films, meta, log)
    write_people(films, meta, log)
    studios, si = [], {}
    rows = []
    for f in films:
        s = f["studio"] or ""
        if s not in si:
            si[s] = len(studios)
            studios.append(s)
        x, y = pos["all"]["films"][str(f["id"])]
        rows.append([f["id"], f["title"], f["year"], si[s], gi[f["group"]],
                     sum(1 << pi[p] for p in f["platforms"]), STATUSES.index(f["status"]),
                     pi[f["next"]] if f["next"] else -1, CONFS.index(f["conf"]),
                     1 if f["lead"] is True else 0 if f["lead"] is False else 2 + gi[f["lead"]],   # 2+: the other group
                     x, y, f.get("votes", 0), ["studio", "wikidata", "none", "override"].index(f["src"]),
                     slots.get(f["id"], -1), round((f.get("rating") or 0) * 10)])

    moves = history.read_moves()
    hist = defaultdict(list)
    for m in moves:
        hist[m["id"]].append([m["date"], pi[m["platform"]], 1 if m["change"] == "arrived" else -1])
    sc = history.score(moves)
    dates = history.snapshot_dates()

    out = {
        "region": REGION, "country": COUNTRY_NAME, "date": day, "first": dates[0], "snapshots": len(dates),
        "platforms": [[k, PLATFORMS[k][0], logos.get(k)] for k in pkeys],
        "groups": [[k, rules.name(k), rules.home(k)] for k in gkeys],
        "hubs": pos["all"]["hubs"], "ring": NORM, "spacing": pos["all"]["spacing"],
        "tiers": [{"n": n, "spacing": pos[name]["spacing"],
                   "xy": [v for f in ranked(films)[:n] for v in pos[name]["films"][str(f["id"])]]}
                  for name, n in TIERS if n],
        "statuses": STATUSES, "confs": CONFS, "studios": studios,
        "cols": ["id", "title", "year", "studio", "group", "platforms", "status", "next", "conf", "lead",   # lead: 1 sole group, 0 owner from Wikidata, 2+g co-produced with group g
                 "x", "y", "votes", "src", "poster", "rating"],   # rating: TMDB score x 10
        "films": rows,
        "history": {str(k): v for k, v in hist.items()},
        # Netflix's own leaving dates (Streaming Availability), for titles on Netflix here
        "leaving": {k: time.strftime("%Y-%m-%d", time.gmtime(v)) for k, v in motn.load().get("leaving", {}).items()
                    if "netflix" in snap.get(int(k), ())},
        "score": {k: v for k, v in sc.items() if k != "outcomes"},
        "outcomes": sc["outcomes"][-300:],
    }
    SITE.mkdir(exist_ok=True)
    (SITE / "data.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    store.gz(SITE / "data.json")
    log(f"Wrote {SITE.name}/data.json ({(SITE / 'data.json').stat().st_size // 1024} KB, {len(rows)} films)")


def fold(s):
    """A title as the page's search compares it: lower case, no accents, Greek final sigma as sigma,
    punctuation as spaces (the page folds titles and what is typed the same way)."""
    s = unicodedata.normalize("NFD", s.lower()).replace("ς", "σ")
    return " ".join(re.sub(r"[^\w]+|_", " ", "".join(c for c in s if not unicodedata.combining(c))).split())


def directors(m, cr):
    """A film's directors, or a series' creators (TMDB's credits list no directors for a series)."""
    return (cr or {}).get("d") or m.get("directors") or []


def write_people(films, meta, log):
    """site/people.json: {name: [titles]} for every director, series creator and top-billed actor (CAST_N a
    film, from data/credits.jsonl) with at least two titles in this country. A title is its rank by votes (most
    voted first, then by id: the page ranks data.json's films the same way), which is shorter than its id;
    -(rank + 1) for a title the person directed or created. The page fetches it when a name is clicked or the search box is used; a person with one
    title here needs no entry (their one title is the film the name was clicked on)."""
    credits = store.load(store.CREDITS, "id")
    people = defaultdict(list)
    for rank, f in enumerate(sorted(films, key=lambda f: (-(f.get("votes") or 0), f["id"]))):
        m, cr = meta.get(f["id"]) or {}, credits.get(f["id"]) or {}
        made = directors(m, cr)
        for n in made:
            people[n].append(-rank - 1)
        for n in cr.get("c") or m.get("cast") or []:
            if n not in made:
                people[n].append(rank)
    out = {n: ids for n, ids in sorted(people.items()) if len(ids) > 1}
    (SITE / "people.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    store.gz(SITE / "people.json")
    log(f"Wrote {SITE.name}/people.json ({(SITE / 'people.json').stat().st_size // 1024} KB, {len(out)} people)")


LANG_OF = {"es": "es", "fr": "fr", "gr": "el"}   # the language each country's TMDB titles are in


def write_names(films, meta, log):
    """site/titles.json: each film's title in the other languages, for the page's "Titles in" choice and its search.

    {"en": {id: title}, "es": {...}, "fr": {...}, "el": {...}, "orig": {...}}. Every country names a film by its
    TMDB id, so Spanish, French and Greek titles come from the three countries' caches (a film another country
    does not have is missing there, and the page falls back to English), English from data/titles-en.jsonl or,
    for a film made in English, its original title. A title the same as this country's own is left out.
    The page fetches the file when titles are shown in another language, or on the first search."""
    caches = {LANG_OF[c]: (meta if c == COUNTRY else store.load(d / "films.jsonl", "id")) for c, d in DATA_OF.items()}
    english = store.load(store.TITLES, "id")
    out = {"en": {}, **{l: {} for l in caches if l != LANG_OF[COUNTRY]}, "orig": {}}
    for f in films:
        i, own = f["id"], f["title"]
        m = meta.get(i) or {}
        en = (english.get(i) or {}).get("title") or (m.get("original_title") if m.get("lang") == "en" else "")
        got = {"en": en, "orig": m.get("original_title") or ""}
        for l, cache in caches.items():
            if l in out:
                got[l] = (cache.get(i) or {}).get("title") or ""
        if got["orig"] == en:
            got["orig"] = ""   # the page looks in English first; no need to ship it twice
        for l, t in got.items():
            if t and t != own:
                out[l][i] = t
    (SITE / "titles.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    store.gz(SITE / "titles.json")
    (SITE / "aka.json").unlink(missing_ok=True)
    log(f"Wrote {SITE.name}/titles.json ({(SITE / 'titles.json').stat().st_size // 1024} KB, "
        + ", ".join(f"{l} {len(v)}" for l, v in out.items()) + ")")


SHEETS, SHARDS = SITE / "sheet", 16
POSTERS, POSTER_INDEX, POSTER_MAX = SITE / "posters", DATA / "posters.json", 6000
PW, PH, PER_ROW, PER_SHEET = 80, 120, 20, 200   # a sheet is 20 x 10 posters (the artifact holds at most 512 files)
# sharp copies of the same sheets, slot for slot at twice the size, fetched by the page only for big posters
POSTERS_HD, POSTER_HD_INDEX, HD = SITE / "posters-hd", DATA / "posters-hd.json", 2


def write_sheets(films, meta, log):
    """Film sheets for the card, in 16 shards fetched on demand (id % 16), plus poster sprite sheets.

    Posters: the page can only show images it ships itself, so the most-voted films' posters are packed
    200 to a JPEG (80x120 each, 20 across). Slots are append-only, so a week's new posters only touch the last sheet."""
    index = {int(k): v for k, v in json.loads(POSTER_INDEX.read_text()).items()} if POSTER_INDEX.exists() else {}
    want = sorted((f for f in films if meta.get(f["id"], {}).get("poster")), key=lambda f: -(f.get("votes") or 0))[:POSTER_MAX]
    new = [f["id"] for f in want if f["id"] not in index]
    if new:
        add_posters(index, new, meta, log)
    add_hd_posters(index, meta, log)
    shards = [{} for _ in range(SHARDS)]
    credits = store.load(store.CREDITS, "id")
    for f in films:
        m = meta.get(f["id"], {})
        shards[f["id"] % SHARDS][f["id"]] = [
            m.get("original_title") if m.get("original_title") != m.get("title") else "",
            m.get("runtime") or 0, m.get("countries") or [], directors(m, credits.get(f["id"])),
            (credits.get(f["id"]) or {}).get("c") or m.get("cast") or [],
            m.get("genres") or [], m.get("rating") or 0, m.get("votes") or 0,
            [index[f["id"]] // PER_SHEET, index[f["id"]] % PER_SHEET] if f["id"] in index else None]
        if m.get("seasons"):
            shards[f["id"] % SHARDS][f["id"]].append(m["seasons"])
    SHEETS.mkdir(parents=True, exist_ok=True)
    for old in [*SHEETS.glob("*.json"), *SHEETS.glob("*.z.txt")]:   # shards left over from an earlier, larger split
        n = old.name.split(".")[0]
        if not n.isdigit() or int(n) >= SHARDS:
            old.unlink()
    for i, sh in enumerate(shards):
        (SHEETS / f"{i:02d}.json").write_text(json.dumps(sh, ensure_ascii=False, separators=(",", ":")))
        store.gz(SHEETS / f"{i:02d}.json")
    log(f"Wrote film sheets ({len(films)} films, {len(index)} posters)")
    return index


def add_posters(index, ids, meta, log):
    from concurrent.futures import ThreadPoolExecutor
    from io import BytesIO
    from PIL import Image

    def fetch(fid):
        try:
            with urllib.request.urlopen("https://image.tmdb.org/t/p/w92" + meta[fid]["poster"], timeout=30) as r:
                return fid, Image.open(BytesIO(r.read())).convert("RGB").resize((PW, PH), Image.LANCZOS)
        except Exception:
            return fid, None

    POSTERS.mkdir(parents=True, exist_ok=True)
    nxt = max(index.values(), default=-1) + 1
    with ThreadPoolExecutor(16) as ex:
        got = [(fid, im) for fid, im in ex.map(fetch, ids) if im is not None]
    sheets = {}
    for fid, im in got:
        slot, nxt = nxt, nxt + 1
        n = slot // PER_SHEET
        if n not in sheets:
            path = POSTERS / f"{n:02d}.jpg"
            sheets[n] = Image.open(path).convert("RGB") if path.exists() else \
                Image.new("RGB", (PW * PER_ROW, PH * (PER_SHEET // PER_ROW)), (200, 200, 200))
        c = slot % PER_SHEET
        sheets[n].paste(im, ((c % PER_ROW) * PW, (c // PER_ROW) * PH))
        index[fid] = slot
    for n, im in sheets.items():
        im.save(POSTERS / f"{n:02d}.jpg", quality=78, optimize=True, progressive=True)
    POSTER_INDEX.write_text(json.dumps({str(k): v for k, v in sorted(index.items())}, separators=(",", ":")))
    log(f"Added {len(got)} posters ({len(ids) - len(got)} could not be fetched)")


def add_hd_posters(index, meta, log):
    """Fill the sharp sheets (posters-hd/NN.jpg, 160x240 a poster from TMDB's w185) for every slot not yet in them."""
    from concurrent.futures import ThreadPoolExecutor
    from io import BytesIO
    from PIL import Image

    done = set(json.loads(POSTER_HD_INDEX.read_text())) if POSTER_HD_INDEX.exists() else set()
    todo = [fid for fid in index if fid not in done and meta.get(fid, {}).get("poster")]
    if not todo:
        return
    w, h = PW * HD, PH * HD

    def fetch(fid):
        try:
            with urllib.request.urlopen("https://image.tmdb.org/t/p/w185" + meta[fid]["poster"], timeout=30) as r:
                return fid, Image.open(BytesIO(r.read())).convert("RGB").resize((w, h), Image.LANCZOS)
        except Exception:
            return fid, None

    POSTERS_HD.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(16) as ex:
        got = [(fid, im) for fid, im in ex.map(fetch, todo) if im is not None]
    sheets = {}
    for fid, im in got:
        slot = index[fid]
        n, c = slot // PER_SHEET, slot % PER_SHEET
        if n not in sheets:
            path = POSTERS_HD / f"{n:02d}.jpg"
            if path.exists():
                sheets[n] = Image.open(path).convert("RGB")
            else:   # start from the small sheet, scaled up, so a poster that cannot be fetched still shows
                small = POSTERS / f"{n:02d}.jpg"
                sheets[n] = Image.open(small).convert("RGB").resize((w * PER_ROW, h * (PER_SHEET // PER_ROW)), Image.BICUBIC) \
                    if small.exists() else Image.new("RGB", (w * PER_ROW, h * (PER_SHEET // PER_ROW)), (200, 200, 200))
        sheets[n].paste(im, ((c % PER_ROW) * w, (c // PER_ROW) * h))
        done.add(fid)
    for n, im in sheets.items():
        im.save(POSTERS_HD / f"{n:02d}.jpg", quality=72, optimize=True, progressive=True)
    POSTER_HD_INDEX.write_text(json.dumps(sorted(done), separators=(",", ":")))
    log(f"Added {len(got)} sharp posters ({len(todo) - len(got)} could not be fetched)")


LOGOS = SITE / "logos"
IMG = "https://image.tmdb.org/t/p/w154"


def ensure_logos(log):
    """Service logos from TMDB, downloaded once into site/logos/. Returns {platform key: relative path}."""
    LOGOS.mkdir(parents=True, exist_ok=True)
    have = {p.stem: p for p in LOGOS.glob("*.png")}
    missing = [k for k in PLATFORMS if k not in have]
    if missing:
        try:
            paths = tmdb.provider_logos()
            for k in missing:
                if k in paths:
                    with urllib.request.urlopen(IMG + paths[k], timeout=30) as r:
                        (LOGOS / f"{k}.png").write_bytes(r.read())
                    log(f"Logo saved for {k}")
        except Exception as e:  # logos are decoration: never fail the build for them
            log(f"Logos not updated: {e}")
    return {p.stem: f"logos/{p.name}" for p in sorted(LOGOS.glob("*.png"))}


def dot_size(votes):
    """Dot size from popularity (TMDB vote count): 0.25x for a film nobody has voted on, rising steeply to 2x at
    30,000 votes, so size always ranks votes and the long tail of obscure titles leaves room for the known ones.
    The page uses the same formula; the layout gives bigger dots more room."""
    import math
    return round(SIZE_LO + (2 - SIZE_LO) * min(1.0, math.log10(1 + votes) / math.log10(1 + SIZE_TOP)) ** SIZE_K, 3)


SIZE_LO, SIZE_TOP, SIZE_K = 0.25, 30000, 1.5  # the page's SZ_LO, SZ_TOP, SZ_K
# how tightly posters pack round their services: the full map is so crowded that at 75% a poster
# would have to shrink below its less voted neighbours to clear them
PACK = {"all": 0.6}


TIERS = [("all", None), ("5000", 5000), ("1000", 1000)]  # each tier gets its own layout on the same ring
LAYOUT_V = 6  # bump when the ring geometry changes: last week's positions then no longer fit, so lay out afresh
NORM = 10000  # positions are sent with the ring at radius 10,000, so every tier shares one coordinate space


def ranked(films):
    """Most voted first; the page ranks the same way (votes, then id) to know which films each tier holds."""
    return sorted(films, key=lambda f: (-(f.get("votes") or 0), f["id"]))


def ring_shares(rk, order):
    """Each service's room on the ring: the radius of its blob (the area of its films' dots, by popularity size;
    a film on several services counts half, split between them) as a share of all blobs, taken in the tier where
    it is largest, so one set of angles suits every tier. layout.mjs uses the same blob rule for the ring size."""
    import math
    best = {k: 0.0 for k in order}
    for _, n in TIERS:
        b = {k: 0.0 for k in order}
        for f in rk if n is None else rk[:n]:
            a, ps = dot_size(f.get("votes") or 0) ** 2, [p for p in f["platforms"] if p in b]
            for p in ps:
                b[p] += a if len(ps) == 1 else a / len(ps) / 2
        r = {k: math.sqrt(v) for k, v in b.items()}
        tot = sum(r.values()) or 1
        for k in order:
            best[k] = max(best[k], r[k] / tot)
    return {k: round(v, 4) for k, v in best.items()}


def reference_places(films):
    """Where Spain's map puts each title that is on exactly the same services here, per tier, at ring radius NORM:
    the layout holds them there so switching country leaves them in place (the services are already shared)."""
    ref = ROOT / "site" / "data.json"
    if not ref.exists():
        return {}
    d = json.loads(ref.read_text())
    keys = [p[0] for p in d["platforms"]]
    here = {f["id"]: sorted(f["platforms"]) for f in films}
    rows = d["films"]
    same = {r[0] for r in rows if r[0] in here and here[r[0]] == sorted(k for i, k in enumerate(keys) if r[5] >> i & 1)}
    out = {"all": {str(r[0]): [r[10], r[11]] for r in rows if r[0] in same}}
    rk = sorted(rows, key=lambda r: (-r[12], r[0]))
    for t in d.get("tiers", []):
        name = str(t["n"])
        out[name] = {str(r[0]): [t["xy"][2 * i], t["xy"][2 * i + 1]] for i, r in enumerate(rk[:t["n"]]) if r[0] in same}
    return out


def layout(films, pkeys, log):
    """Run d3-force in Node (layout/layout.mjs) once per tier. Services go round a ring in the order that keeps
    services sharing films close (smap/ring.py). Last week's positions seed each run so films stay put,
    unless the ring order changed, which needs fresh layouts."""
    import math
    prev = json.loads(LAYOUT_CACHE.read_text()) if LAYOUT_CACHE.exists() else {}
    if "films" in prev:  # older single-layout cache
        prev = {"order": prev.get("order"), "tiers": {"all": {"films": prev["films"]}}}
    active = [k for k in pkeys if any(k in f["platforms"] for f in films)]
    plan = json.loads(RING_PLAN.read_text()) if RING_PLAN.exists() else {}
    ref = plan.get("es", {}).get("order") if COUNTRY != "es" else None
    rk = ranked(films)
    share = ring_shares(rk, active)
    order = ring.choose_with(active, films, prev.get("order"), ref,
                             lambda o: ring.empty({**plan, COUNTRY: {"order": o, "w": share}}, COUNTRY)) if ref \
        else ring.choose(active, films, prev.get("order"))
    top = math.log10(1 + max((f.get("votes") or 0) for f in films))
    plan[COUNTRY] = {"order": order, "w": share}
    RING_PLAN.write_text(json.dumps(plan, indent=1))
    ang = {k: round(a, 5) for k, a in ring.angles(plan, COUNTRY).items()}
    # last week's positions seed the layout only while the services stay where they were
    old = prev.get("angles") or {}
    same = prev.get("order") == order and prev.get("v") == LAYOUT_V and all(abs(old.get(k, 9) - a) < 0.05 for k, a in ang.items())
    anchors = reference_places(films) if COUNTRY != "es" else {}
    out, cache = {}, {"order": order, "v": LAYOUT_V, "angles": ang, "tiers": {}}
    for name, n in TIERS:
        sub = rk if n is None else rk[:n]
        seed = (prev.get("tiers", {}).get(name) or {}).get("films", {}) if same else {}
        inp = {
            "platforms": [{"id": k, "n": sum(1 for f in films if k in f["platforms"]), "w": share[k]} for k in order],
            "films": [{"id": f["id"], "p": f["platforms"], "s": dot_size(f.get("votes") or 0),
                       "q": round(math.log10(1 + (f.get("votes") or 0)) / top, 3)} for f in sub],
            "prev": seed, "angles": ang, "anchor": anchors.get(name, {}), "norm": NORM, "pack": PACK.get(name, 0.75),
        }
        tmp_in, tmp_out = DATA / "layout-in.json", DATA / "layout-out.json"
        tmp_in.write_text(json.dumps(inp))
        log(f"Laying out {len(sub)} films ({name}) around {' > '.join(order)} ({'seeded' if seed else 'fresh layout'})")
        subprocess.run(["node", str(ROOT / "layout" / "layout.mjs"), str(tmp_in), str(tmp_out)], check=True)
        pos = json.loads(tmp_out.read_text())
        tmp_in.unlink()
        tmp_out.unlink()
        cache["tiers"][name] = {"films": pos["films"]}
        k = NORM / pos["ring"]
        out[name] = {"films": {i: [round(x * k), round(y * k)] for i, (x, y) in pos["films"].items()},
                     "hubs": [{**h, "x": round(h["x"] * k), "y": round(h["y"] * k)} for h in pos["hubs"]],
                     "spacing": round(pos["spacing"] * k, 2)}
    LAYOUT_CACHE.write_text(json.dumps(cache, separators=(",", ":")))
    return out