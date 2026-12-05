"""Caches of slow-changing data, one JSON object per line, sorted by key."""
import json

from .config import DATA

FILMS = DATA / "films.jsonl"          # TMDB metadata per film
OWNERSHIP = DATA / "ownership.jsonl"  # Wikidata company + ancestor items per film item


def load(path, key):
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as fh:
        return {r[key]: r for r in map(json.loads, fh) if r}


def save(path, rows, key):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        for r in sorted(rows.values(), key=lambda r: r[key]):
            fh.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    tmp.replace(path)
