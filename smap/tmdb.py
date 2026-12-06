"""TMDB client. Data comes from JustWatch via TMDB.

Authentication is added by the network proxy of the Claude cloud environment
(a saved network secret for api.themoviedb.org). To run elsewhere, set
TMDB_TOKEN to a TMDB "API Read Access Token" and it is sent as a Bearer header.
"""
import json, os, threading, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from .config import TMDB_API, REGION, LANGUAGE, PLATFORMS, PROVIDER_TO_PLATFORM, MONETIZATION, TV_OFFSET, CAST_N, is_tv

_TOKEN = os.environ.get("TMDB_TOKEN")
_lock = threading.Lock()
_last = [0.0]
MIN_INTERVAL = 1 / 35  # stay under TMDB's ~40 requests/second


def get(path, **params):
    url = f"{TMDB_API}{path}?{urllib.parse.urlencode(params)}"
    headers = {"Accept": "application/json"}
    if _TOKEN:
        headers["Authorization"] = f"Bearer {_TOKEN}"
    for attempt in range(6):
        with _lock:  # global pacing across threads
            wait = _last[0] + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=40) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (401, 403):
                raise RuntimeError("TMDB refused the request (check the API Read Access Token)") from e
            time.sleep(2 * (attempt + 1))
        except Exception:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"TMDB request kept failing: {path}")


DATE = {"movie": "primary_release_date", "tv": "first_air_date"}
RESULT_DATE = {"movie": "release_date", "tv": "first_air_date"}


def _discover(kind, pids, gte=None, lte=None, page=1):
    d = DATE[kind]
    p = {"watch_region": REGION, "with_watch_providers": "|".join(map(str, pids)),
         "with_watch_monetization_types": MONETIZATION, "sort_by": f"{d}.asc",
         "include_adult": "false", "page": page}
    if gte:
        p[f"{d}.gte"] = gte
    if lte:
        p[f"{d}.lte"] = lte
    return get(f"/discover/{kind}", **p)


def _crawl_range(kind, pids, gte, lte, pool):
    """All ids in a date range; splits the range while it exceeds TMDB's 500-page cap."""
    first = _discover(kind, pids, gte, lte)
    total = first["total_pages"]
    a, b = date.fromisoformat(gte), date.fromisoformat(lte)
    if total > 500 and (b - a).days > 1:
        mid = a + (b - a) / 2
        return (_crawl_range(kind, pids, gte, mid.isoformat(), pool) |
                _crawl_range(kind, pids, (mid + timedelta(days=1)).isoformat(), lte, pool))
    ids = {m["id"] for m in first["results"]}
    pages = list(range(2, min(total, 500) + 1))
    for d in pool.map(lambda pg: _discover(kind, pids, gte, lte, pg), pages):
        if d:
            ids |= {m["id"] for m in d["results"]}
    return ids


def crawl_availability(log=print):
    """-> {platform_key: set(id)} for every tracked service in the region, films and series
    (series ids are offset by TV_OFFSET). These listings are candidates only: see current_platforms."""
    out = {}
    this_year = time.localtime().tm_year
    with ThreadPoolExecutor(8) as pool:
        for key, (name, pids) in PLATFORMS.items():
            out[key] = set()
            for kind, off in (("movie", 0), ("tv", TV_OFFSET)):
                ids = _crawl_range(kind, pids, "1870-01-01", f"{this_year + 2}-12-31", pool)
                # Titles with no date are not returned by date-bounded queries.
                ids |= _crawl_undated(kind, pids, pool)
                out[key] |= {off + i for i in ids}
            log(f"  {name}: {len(out[key])} films and series")
    return out


def _crawl_undated(kind, pids, pool):
    p = {"watch_region": REGION, "with_watch_providers": "|".join(map(str, pids)),
         "with_watch_monetization_types": MONETIZATION, "sort_by": "popularity.desc", "include_adult": "false"}
    first = get(f"/discover/{kind}", **p, page=1)
    rd = RESULT_DATE[kind]
    ids = {m["id"] for m in first["results"] if not m.get(rd)}
    pages = list(range(2, min(first["total_pages"], 500) + 1))
    for d in pool.map(lambda pg: get(f"/discover/{kind}", **p, page=pg), pages):
        if d:
            ids |= {m["id"] for m in d["results"] if not m.get(rd)}
    return ids


def path(i):
    """TMDB path of a stored id: /movie/ID or /tv/ID."""
    return f"/tv/{i - TV_OFFSET}" if is_tv(i) else f"/movie/{i}"


def details(mid):
    if is_tv(mid):
        return _tv_details(mid)
    d = get(path(mid), language=LANGUAGE, append_to_response="external_ids,credits")
    if not d:
        return None
    ext = d.get("external_ids") or {}
    return {
        "id": mid, "kind": "movie",
        "title": d.get("title") or d.get("original_title"),
        "original_title": d.get("original_title"),
        "year": (d.get("release_date") or "")[:4],
        "lang": d.get("original_language"),
        "countries": [c["iso_3166_1"] for c in d.get("production_countries", [])],
        "companies": [c["name"] for c in d.get("production_companies", [])],
        "wikidata": ext.get("wikidata_id"),
        "imdb": ext.get("imdb_id"),
        "votes": d.get("vote_count", 0),
        "popularity": round(d.get("popularity") or 0, 2),
        "rating": round(d.get("vote_average") or 0, 1),
        "runtime": d.get("runtime") or 0,
        "genres": [g["name"] for g in d.get("genres", [])],
        "directors": [c["name"] for c in (d.get("credits") or {}).get("crew", []) if c.get("job") == "Director"][:3],
        "cast": [c["name"] for c in (d.get("credits") or {}).get("cast", [])[:4]],
        "poster": d.get("poster_path"),
    }


def _tv_details(mid):
    """A series in the same shape as a film. Its channels come before its producers in "companies": for a
    series the channel that commissioned it (Netflix, HBO, TF1...) usually holds the rights."""
    d = get(path(mid), language=LANGUAGE, append_to_response="external_ids,credits")
    if not d:
        return None
    ext = d.get("external_ids") or {}
    runs = d.get("episode_run_time") or []
    return {
        "id": mid, "kind": "tv",
        "title": d.get("name") or d.get("original_name"),
        "original_title": d.get("original_name"),
        "year": (d.get("first_air_date") or "")[:4],
        "lang": d.get("original_language"),
        "countries": d.get("origin_country") or [c["iso_3166_1"] for c in d.get("production_countries", [])],
        "companies": [n["name"] for n in d.get("networks", [])] + [c["name"] for c in d.get("production_companies", [])],
        "wikidata": ext.get("wikidata_id"),
        "imdb": ext.get("imdb_id"),
        "votes": d.get("vote_count", 0),
        "popularity": round(d.get("popularity") or 0, 2),
        "rating": round(d.get("vote_average") or 0, 1),
        "runtime": runs[0] if runs else 0,
        "seasons": d.get("number_of_seasons") or 0,
        "genres": [g["name"] for g in d.get("genres", [])],
        "directors": [c["name"] for c in d.get("created_by", [])][:3],
        "cast": [c["name"] for c in (d.get("credits") or {}).get("cast", [])[:4]],
        "poster": d.get("poster_path"),
    }


def current_platforms(mid):
    """Tracked platforms a film or series is on right now, from its own provider list: the truth the crawl is checked against."""
    d = get(f"{path(mid)}/watch/providers")
    es = ((d or {}).get("results") or {}).get(REGION, {})
    kinds = MONETIZATION.split("|")
    return {PROVIDER_TO_PLATFORM[p["provider_id"]] for k in kinds for p in es.get(k, [])
            if p["provider_id"] in PROVIDER_TO_PLATFORM}


def english_title(mid):
    """{"id", "title"} with the film's English title ("" if TMDB has none), or None if TMDB has no such film."""
    d = get(path(mid), language="en-US")
    if not d:
        return None
    return {"id": mid, "title": d.get("name" if is_tv(mid) else "title") or ""}


def credits(mid):
    """{"id", "d": directors, "c": top-billed cast} by name, or None if TMDB has no such film. A series' cast is
    taken over all its seasons; its creators come from its details, so "d" is empty for a series."""
    if is_tv(mid):
        d = get(f"{path(mid)}/aggregate_credits")
        if not d:
            return None
        cast = sorted(d.get("cast", []), key=lambda c: c.get("order", 999))
        return {"id": mid, "d": [], "c": [c["name"] for c in cast[:CAST_N]]}
    d = get(f"{path(mid)}/credits")
    if not d:
        return None
    return {"id": mid, "d": [c["name"] for c in d.get("crew", []) if c.get("job") == "Director"][:3],
            "c": [c["name"] for c in d.get("cast", [])[:CAST_N]]}


def many(fn, items, workers=12):
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(fn, items))


def provider_logos():
    """{platform key: TMDB logo path} for the tracked services (first provider id of each)."""
    res = (get("/watch/providers/movie", watch_region=REGION) or {}).get("results", [])
    by_id = {r["provider_id"]: r.get("logo_path") for r in res}
    return {key: by_id.get(pids[0]) for key, (_, pids) in PLATFORMS.items() if by_id.get(pids[0])}
