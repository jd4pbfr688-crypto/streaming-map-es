"""Netflix's real catalogue per country, from the Streaming Availability API (Movie of the Night).

TMDB's provider lists come from JustWatch, which keeps some Netflix titles long after they leave (about 1 in 10
listings in a December 2026 sample). This module keeps each country's own Netflix list from a second source and
the update uses it in place of TMDB's for Netflix.

How it stays inside a free plan (1,000 requests a month):
  * once per country, the whole catalogue is listed (20 titles a request, about 500 requests a country).
    The listing resumes where it stopped, so it can be spread over several runs and months;
  * after that, each run only asks what changed since the last run (new, removed, leaving soon: 25 a request).
    Changes are kept for about a month, so a country left longer than that is listed again from scratch.
  * every response says how much quota is left; a key stops being used RESERVE requests before its limit.

Keys: the network proxy adds each saved key to requests for its host. ENDPOINTS lists the hosts in order of use:
Movie of the Night's own, then RapidAPI's copy of the same API (a second account). A host whose key is missing
or used up is skipped. Nothing here holds a key.
"""
import json, time, urllib.error, urllib.parse, urllib.request

from .config import DATA, REGION, TV_OFFSET

ENDPOINTS = ["https://api.movieofthenight.com/v4", "https://streaming-availability.p.rapidapi.com"]
RESERVE = 25            # requests left untouched on every key
CHANGES_DAYS = 29       # changes are kept about a month: older than this, list the catalogue again
STATE = DATA / "netflix.json"
COUNTRY = REGION.lower()


class OutOfQuota(Exception):
    pass


class Client:
    def __init__(self, log=print):
        self.log, self.dead, self.used = log, set(), 0

    def get(self, path, **params):
        for base in ENDPOINTS:
            if base in self.dead:
                continue
            url = f"{base}{path}?{urllib.parse.urlencode(params)}"
            for attempt in range(4):
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/json"}),
                                                timeout=60) as r:
                        self.used += 1
                        left = _remaining(r.headers)
                        if left is not None and left <= RESERVE:
                            self.log(f"  {base.split('/')[2]}: {left} requests left, keeping them in reserve")
                            self.dead.add(base)
                        return json.load(r)
                except urllib.error.HTTPError as e:
                    if e.code in (401, 403, 429):   # no key saved for this host, or its quota is used up
                        self.dead.add(base)
                        break
                    if e.code == 404:
                        return None
                    time.sleep(3 * (attempt + 1))
                except urllib.error.URLError:   # host not reachable from here (no key saved, so not allowed)
                    self.dead.add(base)
                    break
                except Exception:
                    time.sleep(3 * (attempt + 1))
            else:
                raise RuntimeError(f"Streaming Availability request kept failing: {path}")
        raise OutOfQuota()


def _remaining(h):
    granted, used = h.get("X-Quota-Granted"), h.get("X-Quota-Used")
    if granted and used:
        return int(granted) - int(used)
    left = h.get("X-RateLimit-Requests-Remaining")
    return int(left) if left else None


def _id(show):
    """Our id (TMDB id, series + TV_OFFSET) of a Streaming Availability show, or None."""
    t = show.get("tmdbId") or ""
    kind, _, num = t.partition("/")
    if not num.isdigit():
        return None
    return int(num) + (TV_OFFSET if kind == "tv" else 0)


def _leaving(show):
    for o in (show.get("streamingOptions") or {}).get(COUNTRY, []):
        if o["service"]["id"] == "netflix" and o.get("expiresOn"):
            return o["expiresOn"]
    return None


def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save(st):
    STATE.write_text(json.dumps(st, separators=(",", ":"), sort_keys=True))


def sync(log=print, max_requests=None):
    """Bring this country's Netflix list up to date, as far as the quota allows. Returns the state."""
    st, cl, now = load(), Client(log), int(time.time())
    if st.get("since") and now - st["since"] > CHANGES_DAYS * 86400:
        log("Netflix list too old to update from changes: listing the catalogue again")
        st = {}
    if not st.get("ids") and "listing" not in st:
        st["listing"] = {"started": now, "cursor": None, "ids": [], "leaving": {}}
    try:
        if "listing" in st:
            _list(st, cl, log, max_requests)
        if st.get("ids") is not None and "listing" not in st:
            _changes(st, cl, log, now)
    except OutOfQuota:
        log("Netflix check: no Streaming Availability quota left for now; it continues on the next run")
    save(st)
    log(f"Netflix check used {cl.used} Streaming Availability requests")
    return st


def _list(st, cl, log, max_requests):
    L = st["listing"]
    log(f"Listing Netflix {COUNTRY.upper()} from Streaming Availability ({len(L['ids'])} titles so far)")
    while True:
        if max_requests is not None and cl.used >= max_requests:
            save(st)
            return
        p = {"country": COUNTRY, "catalogs": "netflix", "order_by": "original_title"}
        if L["cursor"]:
            p["cursor"] = L["cursor"]
        d = cl.get("/shows/search/filters", **p)
        for s in (d or {}).get("shows", []):
            i = _id(s)
            if i is not None:
                L["ids"].append(i)
                if _leaving(s):
                    L["leaving"][str(i)] = _leaving(s)
        L["cursor"] = (d or {}).get("nextCursor")
        if cl.used % 50 == 0:
            save(st)
            log(f"  {len(L['ids'])} titles")
        if not (d or {}).get("hasMore"):
            break
    # the listing took a while: what changed meanwhile is caught by asking for changes since it started
    st.update(ids=sorted(set(L["ids"])), leaving=L["leaving"], since=L["started"])
    del st["listing"]
    log(f"Netflix {COUNTRY.upper()}: {len(st['ids'])} titles listed")


def _changes(st, cl, log, now):
    ids, leaving, n = set(st["ids"]), st.get("leaving", {}), {"new": 0, "removed": 0, "expiring": 0}
    for kind in ("new", "removed", "expiring"):
        cursor = None
        while True:
            p = {"country": COUNTRY, "catalogs": "netflix", "change_type": kind, "item_type": "show",
                 "from": st["since"], "to": now}
            if cursor:
                p["cursor"] = cursor
            d = cl.get("/changes", **p) or {}
            shows = d.get("shows", {})
            for c in d.get("changes", []):
                i = _id(shows.get(c.get("showId"), {}))
                if i is None:
                    continue
                n[kind] += 1
                if kind == "new":
                    ids.add(i)
                elif kind == "removed":
                    ids.discard(i)
                    leaving.pop(str(i), None)
                else:
                    when = _leaving(shows.get(c.get("showId"), {}))
                    if when:
                        leaving[str(i)] = when
            cursor = d.get("nextCursor")
            if not d.get("hasMore"):
                break
    leaving = {k: v for k, v in leaving.items() if v > now and int(k) in ids}
    st.update(ids=sorted(ids), leaving=leaving, since=now)
    log(f"Netflix {COUNTRY.upper()} changes: {n['new']} new, {n['removed']} removed, {n['expiring']} leaving soon")


def apply(by_film, log=print):
    """Use this country's Netflix list from Streaming Availability in place of TMDB's, once it is fully listed.
    by_film: {id: set(platforms)} as confirmed by TMDB, changed in place. Returns True if applied."""
    ids = ready()
    if ids is None:
        return False
    gone = added = 0
    for fid, ps in list(by_film.items()):
        if "netflix" in ps and fid not in ids:
            ps.discard("netflix")
            gone += 1
            if not ps:
                del by_film[fid]
    for fid in ids:
        ps = by_film.setdefault(fid, set())
        if "netflix" not in ps:
            ps.add("netflix")
            added += 1
    log(f"Netflix from Streaming Availability: {len(ids)} titles; {gone} TMDB listings dropped, {added} added")
    return True


def first_applied(day):
    """True the first time the list is used (that week's Netflix differences are corrections, not moves)."""
    st = load()
    if st.get("applied"):
        return st["applied"] == day
    st["applied"] = day
    save(st)
    return True


def ready():
    """This country's Netflix list, as a set of ids, once fully listed; else None."""
    st = load()
    return set(st["ids"]) if st.get("ids") is not None and "listing" not in st else None
