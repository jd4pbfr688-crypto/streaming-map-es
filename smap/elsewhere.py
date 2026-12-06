"""Titles that are not on the map: where else they can be watched.

The page's search looks here only when nothing on the map matches. One list serves every country: the most
voted films (TOP_MOVIES) and series (TOP_TV) on TMDB, each with one request that brings its titles in the
languages the page searches in and its watch providers in every country (JustWatch data via TMDB): where it
streams, and where it can be rented or bought. Each country's page leaves out what is already on its map.

Files (site/else/, shared by every country):
  index.json      [[id, year, kind (0 film, 1 series), "title|other titles"], ...], most voted first
  providers.json  {provider id: name}
  NN.json         SHARDS files by id: {id: {"s": {provider: "countries streaming it" ("ARBRMX")},
                                            "r": {country: [providers renting it]}, "b": {country: [buying]}}}
                  ("r" and "b" only for the map's countries)
"""
import json, time

from . import store, tmdb
from .config import ROOT, TV_OFFSET, COUNTRIES, is_tv

TOP_MOVIES, TOP_TV = 40000, 10000
MIN_VOTES = {"movie": 25, "tv": 8}         # below this a title is too obscure to make the list anyway
CACHE = ROOT / "data" / "elsewhere.jsonl"  # git-ignored: rebuilt by each weekly run (about 25 minutes)
PROVIDERS = ROOT / "data" / "providers.json"
OUT = ROOT / "site" / "else"
SHARDS = 32
HERE = [c.upper() for c in COUNTRIES]      # ES, FR, GR: rental and purchase are kept for these
LANGS = {"es": "ES", "fr": "FR", "el": "GR"}
STREAM = ("flatrate", "free", "ads")


def top(log=print):
    """Ids of the TOP_MOVIES most voted films and TOP_TV most voted series, most voted first."""
    out = []
    for kind, n, date in (("movie", TOP_MOVIES, "primary_release_year"), ("tv", TOP_TV, "first_air_date_year")):
        got = {}
        for year in range(1900, time.gmtime().tm_year + 2):
            p = {"sort_by": "vote_count.desc", "vote_count.gte": MIN_VOTES[kind], date: year, "include_adult": "false"}
            first = tmdb.get(f"/discover/{kind}", **p, page=1) or {}
            pages = min(first.get("total_pages", 0), 500)
            rows = list(first.get("results", []))
            for d in tmdb.many(lambda pg: tmdb.get(f"/discover/{kind}", **p, page=pg), range(2, pages + 1)):
                rows += (d or {}).get("results", [])
            for r in rows:
                got[r["id"] + (TV_OFFSET if kind == "tv" else 0)] = r.get("vote_count", 0)
        ids = sorted(got, key=lambda i: -got[i])[:n]
        log(f"Top {kind}s: {len(ids)} of {len(got)} with at least {MIN_VOTES[kind]} votes")
        out += ids
    return out


def fetch(mid):
    """One title: its titles, year, votes and providers everywhere. None if TMDB has no such title."""
    d = tmdb.get(tmdb.path(mid), language="en-US", append_to_response="watch/providers,translations")
    if not d:
        return None
    tv = is_tv(mid)
    t = {"en": d.get("name" if tv else "title") or "", "orig": d.get("original_name" if tv else "original_title") or ""}
    for tr in (d.get("translations") or {}).get("translations", []):
        lang, title = tr.get("iso_639_1"), (tr.get("data") or {}).get("name" if tv else "title")
        if lang in LANGS and title and (lang not in t or tr.get("iso_3166_1") == LANGS[lang]):
            t[lang] = title
    names, s, rb = {}, {}, {}
    for cc, w in ((d.get("watch/providers") or {}).get("results") or {}).items():
        streams = sorted({p["provider_id"] for k in STREAM for p in w.get(k, [])})
        for k in STREAM + ("rent", "buy"):
            for p in w.get(k, []):
                names[p["provider_id"]] = p["provider_name"]
        if streams:
            s[cc] = streams
        if cc in HERE:
            rb[cc] = [sorted({p["provider_id"] for p in w.get("rent", [])}), sorted({p["provider_id"] for p in w.get("buy", [])})]
    date = d.get("first_air_date" if tv else "release_date") or ""
    return {"id": mid, "y": date[:4], "v": d.get("vote_count", 0), "t": t, "s": s, "rb": rb, "n": names}


def update(log=print):
    ids = top(log)
    rows = {}
    log(f"Fetching {len(ids)} titles with their providers everywhere")
    for i in range(0, len(ids), 5000):
        for d in tmdb.many(fetch, ids[i:i + 5000]):
            if d:
                rows[d["id"]] = d
        log(f"  {min(i + 5000, len(ids))}/{len(ids)}")
    names = {}
    for r in rows.values():
        names.update(r.pop("n"))
    store.save(CACHE, rows, "id")
    PROVIDERS.write_text(json.dumps({str(k): v for k, v in sorted(names.items())}, ensure_ascii=False, indent=0))
    write_site(log)


def write_site(log=print):
    rows = sorted(store.load(CACHE, "id").values(), key=lambda r: (-r["v"], r["id"]))
    names = json.loads(PROVIDERS.read_text()) if PROVIDERS.exists() else {}
    OUT.mkdir(parents=True, exist_ok=True)
    index = []
    for r in rows:
        t = r["t"]
        first = t.get("en") or t.get("orig")
        others = [x for x in dict.fromkeys([t.get("orig"), t.get("es"), t.get("fr"), t.get("el")]) if x and x != first]
        index.append([r["id"], r["y"], 1 if is_tv(r["id"]) else 0, "|".join([first] + others)])
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")))
    shards = [{} for _ in range(SHARDS)]
    for r in rows:
        by = {}
        for cc, ps in sorted(r["s"].items()):
            for p in ps:
                by[str(p)] = by.get(str(p), "") + cc   # countries as one string of two-letter codes
        rec = {"s": by} if by else {}
        rent = {cc: v[0] for cc, v in r["rb"].items() if v[0]}
        buy = {cc: v[1] for cc, v in r["rb"].items() if v[1]}
        if rent:
            rec["r"] = rent
        if buy:
            rec["b"] = buy
        if rec:   # a title found nowhere has no entry
            shards[r["id"] % SHARDS][r["id"]] = rec
    for i, sh in enumerate(shards):
        (OUT / f"{i:02d}.json").write_text(json.dumps(sh, separators=(",", ":")))
    used = {p for r in rows for ps in r["s"].values() for p in ps} | {p for r in rows for v in r["rb"].values() for x in v for p in x}
    (OUT / "providers.json").write_text(json.dumps({k: v for k, v in names.items() if int(k) in used}, ensure_ascii=False, separators=(",", ":")))
    for f in OUT.glob("*.json"):
        store.gz(f)
    size = sum(f.stat().st_size for f in OUT.glob("*.z.txt")) // 1024
    log(f"Wrote site/else/ ({len(index)} titles, {size} KB compressed in {SHARDS + 2} files)")
