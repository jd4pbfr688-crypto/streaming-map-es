"""Weekly pipeline.

  python -m smap update        crawl, record snapshot + moves, predict, build the site
  python -m smap build         rebuild the site from saved data only (no network)
  python -m smap score         print how past predictions did

  Add --country fr for France (default es, Spain).
"""
import argparse, os, sys, time
from datetime import date

if "--country" in sys.argv[:-1]:  # config is read at import, so set the country before importing the package
    os.environ["SMAP_COUNTRY"] = sys.argv[sys.argv.index("--country") + 1]

from . import history, store, tmdb, wikidata
from .config import COUNTRY_NAME, PLATFORMS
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
    log(f"{len(by_film)} films on {len(avail)} services")

    prev_days = [d for d in history.snapshot_dates() if d < day]
    if prev_days:
        prev = history.read_snapshot(prev_days[-1])
        prev_count = {p: 0 for p in PLATFORMS}
        for ps in prev.values():
            for p in ps:
                prev_count[p] += 1
        for p, ids in avail.items():
            if prev_count[p] and len(ids) < (1 - MAX_DROP) * prev_count[p] and not allow_drop:
                sys.exit(f"{PLATFORMS[p][0]} fell from {prev_count[p]} to {len(ids)} films in a week: "
                         "probably a data glitch, so nothing was saved. Re-run later, or pass --allow-drop.")
        arrivals, departures = history.diff(prev, by_film)
        # A film missing from this week's listing may just have been skipped by paging:
        # confirm each departure against the film's own provider list.
        log(f"Checking {len(departures)} possible departures")
        check = sorted({fid for fid, _ in departures})
        now = dict(zip(check, tmdb.many(tmdb.current_platforms, check)))
        for fid, p in departures:
            if p in now.get(fid, set()):
                by_film.setdefault(fid, set()).add(p)  # still there: keep it in the snapshot
        arrivals, departures = history.diff(prev, by_film)
        log(f"Moves since {prev_days[-1]}: {len(arrivals)} arrivals, {len(departures)} departures")
        history.append_moves(day, arrivals, departures)
    else:
        log("First snapshot: moves will be recorded from the next run")
    history.write_snapshot(day, by_film)

    films = fetch_details(by_film)

    own = store.load(store.OWNERSHIP, "qid")
    need = sorted({f["wikidata"] for i, f in films.items() if i in by_film and f.get("wikidata")} - set(own))
    if need:
        log(f"Looking up ownership of {len(need)} films on Wikidata")
        for q, chain in wikidata.ownership(need, lambda m: log(m)).items():
            own[q] = {"qid": q, "chain": chain}
        store.save(store.OWNERSHIP, own, "qid")

    build_site(day, log=log)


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


def main():
    ap = argparse.ArgumentParser(prog="smap")
    ap.add_argument("cmd", choices=["update", "build", "score", "details"])
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--allow-drop", action="store_true")
    ap.add_argument("--country", default=os.environ.get("SMAP_COUNTRY", "es"), help="es (default) or fr")
    a = ap.parse_args()
    if a.cmd == "update":
        update(a.date, a.allow_drop)
    elif a.cmd == "details":
        fetch_details(history.read_snapshot(history.snapshot_dates()[-1]))
    elif a.cmd == "build":
        build_site(history.snapshot_dates()[-1], log=log)
    else:
        s = history.score()
        print({k: v for k, v in s.items() if k != "outcomes"})


if __name__ == "__main__":
    main()
