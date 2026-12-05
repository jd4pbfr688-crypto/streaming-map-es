"""Build site/data.json (compact) and the precomputed network layout."""
import json, subprocess, urllib.request
from collections import defaultdict

from . import history, store, tmdb
from .config import DATA, PLATFORMS, ROOT, SITE, REGION
from .model import Rules, predict

STATUSES = ["home", "original", "licensed", "exclusive", "indie"]
CONFS = ["none", "low", "medium", "high"]
LAYOUT_CACHE = DATA / "layout.json"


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
    history.write_predictions(day, films)
    log(f"Predicted next service for {sum(1 for f in films if f['next'])} of {len(films)} films")

    pkeys = list(PLATFORMS)
    gkeys = [g["key"] for g in rules.groups] + ["indie"]
    pi, gi = {k: i for i, k in enumerate(pkeys)}, {k: i for i, k in enumerate(gkeys)}

    pos = layout(films, pkeys, gkeys, rules, log)
    logos = ensure_logos(log)

    studios, si = [], {}
    rows = []
    for f in films:
        s = f["studio"] or ""
        if s not in si:
            si[s] = len(studios)
            studios.append(s)
        x, y = pos["films"][str(f["id"])]
        rows.append([f["id"], f["title"], f["year"], si[s], gi[f["group"]],
                     sum(1 << pi[p] for p in f["platforms"]), STATUSES.index(f["status"]),
                     pi[f["next"]] if f["next"] else -1, CONFS.index(f["conf"]), int(f["lead"]),
                     x, y, f.get("votes", 0), ["studio", "wikidata", "none", "override"].index(f["src"])])

    moves = history.read_moves()
    hist = defaultdict(list)
    for m in moves:
        hist[m["id"]].append([m["date"], pi[m["platform"]], 1 if m["change"] == "arrived" else -1])
    sc = history.score(moves)
    dates = history.snapshot_dates()

    out = {
        "region": REGION, "date": day, "first": dates[0], "snapshots": len(dates),
        "platforms": [[k, PLATFORMS[k][0], logos.get(k)] for k in pkeys],
        "groups": [[k, rules.name(k), rules.home(k)] for k in gkeys],
        "hubs": pos["hubs"], "ring": pos["ring"], "spacing": pos["spacing"],
        "statuses": STATUSES, "confs": CONFS, "studios": studios,
        "cols": ["id", "title", "year", "studio", "group", "platforms", "status", "next", "conf", "lead",
                 "x", "y", "votes", "src"],
        "films": rows,
        "history": {str(k): v for k, v in hist.items()},
        "score": {k: v for k, v in sc.items() if k != "outcomes"},
        "outcomes": sc["outcomes"][-300:],
    }
    SITE.mkdir(exist_ok=True)
    (SITE / "data.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    log(f"Wrote site/data.json ({(SITE / 'data.json').stat().st_size // 1024} KB, {len(rows)} films)")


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


def layout(films, pkeys, gkeys, rules, log):
    """Run d3-force in Node (layout/layout.mjs). Previous positions seed the run so films stay put week to week."""
    prev = json.loads(LAYOUT_CACHE.read_text()) if LAYOUT_CACHE.exists() else {"films": {}}
    used = {g for g in (f["group"] for f in films)}
    inp = {
        "platforms": [{"id": k, "n": sum(1 for f in films if k in f["platforms"])} for k in pkeys],
        "groups": [{"id": k, "n": sum(1 for f in films if f["group"] == k), "home": rules.home(k)}
                   for k in gkeys if k in used],
        "films": [{"id": f["id"], "p": f["platforms"], "g": f["group"]} for f in films],
        "prev": prev["films"],
    }
    tmp_in, tmp_out = DATA / "layout-in.json", DATA / "layout-out.json"
    tmp_in.write_text(json.dumps(inp))
    log(f"Laying out {len(films)} films (seeded with {len(prev['films'])} previous positions)")
    subprocess.run(["node", str(ROOT / "layout" / "layout.mjs"), str(tmp_in), str(tmp_out)], check=True)
    pos = json.loads(tmp_out.read_text())
    tmp_in.unlink()
    tmp_out.unlink()
    LAYOUT_CACHE.write_text(json.dumps({"films": pos["films"]}, separators=(",", ":")))
    return pos
