"""Caches of slow-changing data, one JSON object per line, sorted by key."""
import json

from .config import DATA, TITLES_EN, CREDITS as CREDITS_FILE

FILMS = DATA / "films.jsonl"          # TMDB metadata per film
OWNERSHIP = DATA / "ownership.jsonl"  # Wikidata company + ancestor items per film item
TITLES = TITLES_EN                    # {"id", "title"}: English title, for search in any language
CREDITS = CREDITS_FILE                # {"id", "d", "c"}: directors (films) and top-billed cast, for the people search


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
