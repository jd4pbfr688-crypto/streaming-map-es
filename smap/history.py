"""Weekly snapshots, the log of moves between snapshots, and scoring of past predictions.

Files (plain text so git stores weekly changes compactly):
  data/snapshots/YYYY-MM-DD.csv    tmdb_id,platform        one row per film on a service
  data/moves.csv                   date,tmdb_id,platform,change   change = arrived | left
  data/predictions/YYYY-MM-DD.csv  tmdb_id,status,next,conf      films with a predicted next service
"""
import csv
from collections import defaultdict

from .config import DATA

SNAP = DATA / "snapshots"
PRED = DATA / "predictions"
MOVES = DATA / "moves.csv"


def snapshot_dates():
    return sorted(p.stem for p in SNAP.glob("*.csv"))


def write_snapshot(day, by_film):
    """by_film: {tmdb_id: set(platform)}"""
    SNAP.mkdir(parents=True, exist_ok=True)
    with open(SNAP / f"{day}.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["tmdb_id", "platform"])
        for fid in sorted(by_film):
            for p in sorted(by_film[fid]):
                w.writerow([fid, p])


def read_snapshot(day):
    out = defaultdict(set)
    with open(SNAP / f"{day}.csv", newline="") as fh:
        for r in csv.DictReader(fh):
            out[int(r["tmdb_id"])].add(r["platform"])
    return dict(out)


def diff(prev, cur):
    """-> (arrivals, departures), each a sorted list of (tmdb_id, platform)."""
    arr, dep = [], []
    for fid in set(prev) | set(cur):
        a, b = prev.get(fid, set()), cur.get(fid, set())
        arr += [(fid, p) for p in b - a]
        dep += [(fid, p) for p in a - b]
    return sorted(arr), sorted(dep)


def read_moves():
    if not MOVES.exists():
        return []
    with open(MOVES, newline="") as fh:
        return [{"date": r["date"], "id": int(r["tmdb_id"]), "platform": r["platform"], "change": r["change"]}
                for r in csv.DictReader(fh)]


def append_moves(day, arrivals, departures):
    new = not MOVES.exists()
    existing = {(m["date"], m["id"], m["platform"], m["change"]) for m in read_moves()}
    with open(MOVES, "a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["date", "tmdb_id", "platform", "change"])
        for change, rows in (("arrived", arrivals), ("left", departures)):
            for fid, p in rows:
                if (day, fid, p, change) not in existing:
                    w.writerow([day, fid, p, change])


def write_predictions(day, films):
    PRED.mkdir(parents=True, exist_ok=True)
    with open(PRED / f"{day}.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["tmdb_id", "status", "next", "conf"])
        for f in sorted(films, key=lambda f: f["id"]):
            if f.get("next"):
                w.writerow([f["id"], f["status"], f["next"], f["conf"]])


def read_predictions(day):
    with open(PRED / f"{day}.csv", newline="") as fh:
        return {int(r["tmdb_id"]): r for r in csv.DictReader(fh)}


def score(moves=None):
    """For every arrival of a film on a new service, was it the service we had predicted for it
    in the last prediction made *before* the move? Only films we called 'licensed' (or in a free-TV window) are scored:
    those are the ones the prediction is about. Returns totals overall and per confidence."""
    moves = read_moves() if moves is None else moves
    pred_days = sorted(p.stem for p in PRED.glob("*.csv")) if PRED.exists() else []
    cache, out = {}, {"scored": 0, "hits": 0, "by_conf": {}, "arrivals": 0, "departures": 0, "outcomes": []}
    for m in moves:
        out["arrivals" if m["change"] == "arrived" else "departures"] += 1
        if m["change"] != "arrived":
            continue
        before = [d for d in pred_days if d < m["date"]]
        if not before:
            continue
        d = before[-1]
        if d not in cache:
            cache[d] = read_predictions(d)
        pr = cache[d].get(m["id"])
        if not pr or pr["status"] not in ("licensed", "window"):
            continue
        hit = pr["next"] == m["platform"]
        out["scored"] += 1
        out["hits"] += hit
        c = out["by_conf"].setdefault(pr["conf"], {"scored": 0, "hits": 0})
        c["scored"] += 1
        c["hits"] += hit
        out["outcomes"].append({"id": m["id"], "date": m["date"], "predicted": pr["next"],
                                "arrived": m["platform"], "conf": pr["conf"], "hit": hit})
    return out
