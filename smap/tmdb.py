"""TMDB client. Data comes from JustWatch via TMDB.

Authentication is added by the network proxy of the Claude cloud environment
(a saved network secret for api.themoviedb.org). To run elsewhere, set
TMDB_TOKEN to a TMDB "API Read Access Token" and it is sent as a Bearer header.
"""
import json, os, threading, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from .config import TMDB_API, REGION, LANGUAGE, PLATFORMS, PROVIDER_TO_PLATFORM, MONETIZATION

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


def _discover(pids, gte=None, lte=None, page=1):
    p = {"watch_region": REGION, "with_watch_providers": "|".join(map(str, pids)),
         "with_watch_monetization_types": MONETIZATION, "sort_by": "primary_release_date.asc",
         "include_adult": "false", "page": page}
    if gte:
        p["primary_release_date.gte"] = gte
    if lte:
        p["primary_release_date.lte"] = lte
    return get("/discover/movie", **p)


def _crawl_range(pids, gte, lte, pool):
    """All film ids in a release-date range; splits the range while it exceeds TMDB's 500-page cap."""
    first = _discover(pids, gte, lte)
    total = first["total_pages"]
    a, b = date.fromisoformat(gte), date.fromisoformat(lte)
    if total > 500 and (b - a).days > 1:
        mid = a + (b - a) / 2
        return (_crawl_range(pids, gte, mid.isoformat(), pool) |
                _crawl_range(pids, (mid + timedelta(days=1)).isoformat(), lte, pool))
    ids = {m["id"] for m in first["results"]}
    pages = list(range(2, min(total, 500) + 1))
    for d in pool.map(lambda pg: _discover(pids, gte, lte, pg), pages):
        if d:
            ids |= {m["id"] for m in d["results"]}
    return ids


def crawl_availability(log=print):
    """-> {platform_key: set(tmdb_id)} for every tracked service in the region."""
    out = {}
    this_year = time.localtime().tm_year
    with ThreadPoolExecutor(8) as pool:
        for key, (name, pids) in PLATFORMS.items():
            ids = _crawl_range(pids, "1870-01-01", f"{this_year + 2}-12-31", pool)
            # Films with no release date are not returned by date-bounded queries.
            ids |= _crawl_undated(pids, pool)
            out[key] = ids
            log(f"  {name}: {len(ids)} films")
    return out


def _crawl_undated(pids, pool):
    p = {"watch_region": REGION, "with_watch_providers": "|".join(map(str, pids)),
         "with_watch_monetization_types": MONETIZATION, "sort_by": "popularity.desc", "include_adult": "false"}
    first = get("/discover/movie", **p, page=1)
    ids = {m["id"] for m in first["results"] if not m.get("release_date")}
    pages = list(range(2, min(first["total_pages"], 500) + 1))
    for d in pool.map(lambda pg: get("/discover/movie", **p, page=pg), pages):
        if d:
            ids |= {m["id"] for m in d["results"] if not m.get("release_date")}
    return ids


def details(mid):
    d = get(f"/movie/{mid}", language=LANGUAGE, append_to_response="external_ids,credits")
    if not d:
        return None
    ext = d.get("external_ids") or {}
    return {
        "id": mid,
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


def current_platforms(mid):
    """Tracked platforms a film is on right now, from its own provider list (used to confirm departures)."""
    d = get(f"/movie/{mid}/watch/providers")
    es = ((d or {}).get("results") or {}).get(REGION, {})
    kinds = MONETIZATION.split("|")
    return {PROVIDER_TO_PLATFORM[p["provider_id"]] for k in kinds for p in es.get(k, [])
            if p["provider_id"] in PROVIDER_TO_PLATFORM}


def many(fn, items, workers=12):
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(fn, items))


def provider_logos():
    """{platform key: TMDB logo path} for the tracked services (first provider id of each)."""
    res = (get("/watch/providers/movie", watch_region=REGION) or {}).get("results", [])
    by_id = {r["provider_id"]: r.get("logo_path") for r in res}
    return {key: by_id.get(pids[0]) for key, (_, pids) in PLATFORMS.items() if by_id.get(pids[0])}
