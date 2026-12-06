"""Weekly pipeline.

  python -m smap update        crawl, record snapshot + moves, predict, build the site
  python -m smap build         rebuild the site from saved data only (no network)
  python -m smap score         print how past predictions did
  python -m smap titles        fetch missing English titles (for search) without a full update
  python -m smap netflix       bring Netflix's list up to date and correct the latest snapshot with it, then build

  Add --country fr for France or --country gr for Greece (default es, Spain).
"""
import argparse, os, sys, time
from datetime import date

if "--country" in sys.argv[:-1]:  # config is read at import, so set the country before importing the package
    os.environ["SMAP_COUNTRY"] = sys.argv[sys.argv.index("--country") + 1]

from . import history, motn, store, tmdb, wikidata
from .config import COUNTRY_NAME, PLATFORMS, is_tv
from .site import build_site

MAX_DROP = 0.30  # a service losing more than this share in one week is treated as a data glitch


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def update(day, allow_drop=False):
    log(f"Crawling availability in {COUNTRY_NAME} for {day}")
    avail = tmdb.crawl_availability(lambda m: log(m))
    by_film = {}
    for p, ids in avail.items():
        for i in ids:
            by_film.setdefault(i, set()).add(p)
    log(f"{len(by_film)} films listed on {len(avail)} services")

    prev_days = [d for d in history.snapshot_dates() if d < day]
    prev = history.read_snapshot(prev_days[-1]) if prev_days else {}
    # TMDB's listing does not tie the "subscription" filter to the service asked for: a film streaming on
    # Netflix is listed under every service that only rents it. So every film found, and every film of last
    # week (a listing can also skip a film), is confirmed against its own provider list, which is the truth.
    check = sorted(set(by_film) | set(prev))
    log(f"Confirming {len(check)} films against their own service lists")
    now = dict(zip(check, tmdb.many(tmdb.current_platforms, check)))
    listed = sum(len(ps) for ps in by_film.values())
    by_film = {fid: ps for fid, ps in now.items() if ps}
    log(f"{len(by_film)} films confirmed on a service ({listed} listings, {sum(map(len, by_film.values()))} confirmed)")
    netflix_fixed = check_netflix(by_film, day)

    if prev:
        count = lambda snap: {p: sum(1 for ps in snap.values() if p in ps) for p in PLATFORMS}
        before, after = count(prev), count(by_film)
        for p in PLATFORMS:
            if before[p] and after[p] < (1 - MAX_DROP) * before[p] and not allow_drop:
                sys.exit(f"{PLATFORMS[p][0]} fell from {before[p]} to {after[p]} films in a week: "
                         "probably a data glitch, so nothing was saved. Re-run later, or pass --allow-drop.")
        if not any(map(is_tv, prev)):
            # the first week with series: they were there before we looked, so they are not arrivals
            prev = {**prev, **{i: ps for i, ps in by_film.items() if is_tv(i)}}
        arrivals, departures = history.diff(prev, by_film)
        if netflix_fixed == "first":   # this week's Netflix differences are TMDB's mistakes corrected, not moves
            arrivals = [m for m in arrivals if m[1] != "netflix"]
            departures = [m for m in departures if m[1] != "netflix"]
        log(f"Moves since {prev_days[-1]}: {len(arrivals)} arrivals, {len(departures)} departures")
        history.append_moves(day, arrivals, departures)
    else:
        log("First snapshot: moves will be recorded from the next run")
    history.write_snapshot(day, by_film)

    films = fetch_details(by_film)
    fetch_english_titles(by_film, films)
    fetch_credits(by_film)
    from . import faces
    faces.update(log)

    own = store.load(store.OWNERSHIP, "qid")
    need = sorted({f["wikidata"] for i, f in films.items() if i in by_film and f.get("wikidata")} - set(own))
    if need:
        log(f"Looking up ownership of {len(need)} films on Wikidata")
        for q, chain in wikidata.ownership(need, lambda m: log(m)).items():
            own[q] = {"qid": q, "chain": chain}
        store.save(store.OWNERSHIP, own, "qid")

    build_site(day, log=log)


def check_netflix(by_film, day):
    """Netflix as Streaming Availability lists it, in place of TMDB's (see smap/motn.py).
    -> None (not used), "first" (used for the first time) or True."""
    if "netflix" not in PLATFORMS:
        return None
    motn.sync(log=log)
    if not motn.apply(by_film, log=log):
        return None
    return "first" if motn.first_applied(day) else True


def fetch_details(ids):
    """TMDB details for films not cached yet, or cached before the film sheet fields were added."""
    films = store.load(store.FILMS, "id")
    missing = sorted(i for i in ids if i not in films or "poster" not in films[i])
    log(f"Fetching details for {len(missing)} films")
    for i in range(0, len(missing), 2000):
        for d in tmdb.many(tmdb.details, missing[i:i + 2000]):
            if d:
                films[d["id"]] = d
        store.save(store.FILMS, films, "id")
        log(f"  {min(i + 2000, len(missing))}/{len(missing)}")
    return films


def fetch_english_titles(ids, films):
    """English titles of this week's non-English films, so the page's search finds a film by its English
    name in any country. Films made in English already carry it as their original title. Shared by every
    country (data/titles-en.jsonl) and fetched once per film."""
    have = store.load(store.TITLES, "id")
    missing = sorted(i for i in ids if i not in have and films.get(i, {}).get("lang") not in (None, "en"))
    if not missing:
        return have
    log(f"Fetching English titles of {len(missing)} films")
    for i in range(0, len(missing), 4000):
        for d in tmdb.many(tmdb.english_title, missing[i:i + 4000]):
            if d:
                have[d["id"]] = d
        store.save(store.TITLES, have, "id")
        log(f"  {min(i + 4000, len(missing))}/{len(missing)}")
    return have


def fetch_credits(ids):
    """Directors and top-billed cast of films not cached yet (data/credits.jsonl, shared by every country)."""
    have = store.load(store.CREDITS, "id")
    missing = sorted(i for i in ids if i not in have)
    if not missing:
        return have
    log(f"Fetching cast and directors of {len(missing)} films")
    for i in range(0, len(missing), 4000):
        for d in tmdb.many(tmdb.credits, missing[i:i + 4000]):
            if d:
                have[d["id"]] = d
        store.save(store.CREDITS, have, "id")
        log(f"  {min(i + 4000, len(missing))}/{len(missing)}")
    return have


def main():
    ap = argparse.ArgumentParser(prog="smap")
    ap.add_argument("cmd", choices=["update", "build", "score", "details", "titles", "credits", "netflix", "elsewhere", "elsewhere-site", "faces"])
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--allow-drop", action="store_true")
    ap.add_argument("--country", default=os.environ.get("SMAP_COUNTRY", "es"), help="es (default), fr or gr")
    a = ap.parse_args()
    if a.cmd == "update":
        update(a.date, a.allow_drop)
    elif a.cmd == "details":
        fetch_details(history.read_snapshot(history.snapshot_dates()[-1]))
    elif a.cmd == "titles":
        fetch_english_titles(history.read_snapshot(history.snapshot_dates()[-1]), store.load(store.FILMS, "id"))
    elif a.cmd == "elsewhere":
        from . import elsewhere
        elsewhere.update(log)
    elif a.cmd == "faces":
        from . import faces
        faces.update(log)
    elif a.cmd == "elsewhere-site":
        from . import elsewhere
        elsewhere.write_site(log)
    elif a.cmd == "credits":
        fetch_credits(history.read_snapshot(history.snapshot_dates()[-1]))
    elif a.cmd == "netflix":
        day = history.snapshot_dates()[-1]
        snap = history.read_snapshot(day)
        if check_netflix(snap, day):
            history.write_snapshot(day, snap)
            fetch_details(snap)
            fetch_english_titles(snap, store.load(store.FILMS, "id"))
            fetch_credits(snap)
            build_site(day, log=log)
    elif a.cmd == "build":
        build_site(history.snapshot_dates()[-1], log=log)
    else:
        s = history.score()
        print({k: v for k, v in s.items() if k != "outcomes"})


if __name__ == "__main__":
    main()
