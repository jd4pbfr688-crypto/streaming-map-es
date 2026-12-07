"""Ownership and prediction rules. Pure functions: easy to test and to change."""
import json, re
from collections import Counter, defaultdict

from .config import OWNERS, OVERRIDES, PLATFORMS

STATUS_BUCKET = {"home": 0, "original": 0, "licensed": 1, "exclusive": 2, "indie": 3, "window": 1}


class Rules:
    def __init__(self, owners=None, overrides=None):
        owners = owners or json.loads(OWNERS.read_text())
        overrides = overrides or (json.loads(OVERRIDES.read_text()) if OVERRIDES.exists() else {})
        self.groups = owners["groups"]
        self.by_key = {g["key"]: g for g in self.groups}
        self.regional = re.compile(owners["regional_branch"], re.I)
        self.patterns = [(g["key"], re.compile(g["studios"], re.I)) for g in self.groups]
        self.wd = {q: g["key"] for g in self.groups for q in g["wikidata"]}
        self.originals = set(owners["originals"])
        self.commissioning = set(owners["commissioning_platforms"])
        self.overrides = {int(k): v for k, v in overrides.get("films", {}).items()}
        # free-TV catch-up services (France: TF1+, M6+, Arte): a title there is in a broadcast window set by law
        # (chronologie des médias), not at home and not on a licence about to move
        self.windows = set(owners.get("windows", []))

    def name(self, key):
        return "Independent / other" if key == "indie" else self.by_key[key]["name"]

    def home(self, key):
        return None if key == "indie" else self.by_key[key]["home"]

    def owner(self, film, wd_chain):
        """-> (group key, source, credited studio, lead).
        lead: True when the group is the only studio group credited; False when the owner comes from Wikidata's
        ownership chain rather than a credit; else the key of another group credited too (a co-production between
        groups, where the rights may sit with either). TMDB's order of production companies means nothing (a
        director's own company often comes first: Syncopy before Universal), so it is not used."""
        o = self.overrides.get(film["id"])
        if o and "group" in o:
            return o["group"], "override", (film["companies"] or [""])[0], True
        found = []
        for n in film["companies"]:
            if self.regional.search(n):
                continue  # a local branch credit, not the rights owner
            for key, pat in self.patterns:
                if pat.search(n):
                    if key not in (k for k, _ in found):
                        found.append((key, n))
                    break
        if found:
            key, studio = found[0]
            return key, "studio", studio, found[1][0] if len(found) > 1 else True
        for q in wd_chain or []:
            if q in self.wd:
                return self.wd[q], "wikidata", "", False
        return "indie", "none", (film["companies"] or [""])[0], True


def predict(films, rules, this_year):
    """Annotate each film dict (needs: group, lead, platforms, year) with status / next / conf.
    Returns the per-group platform distribution used for groups with no own service."""
    win, dist, size = rules.windows, defaultdict(Counter), Counter()
    for f in films:
        size[f["group"]] += 1
        for p in f["platforms"]:
            if p not in win:
                dist[f["group"]][p] += 1
    for f in films:
        g, home = f["group"], rules.home(f["group"])
        ps = [p for p in f["platforms"] if p not in win or p == home]   # a broadcaster's own titles are at home
        year = f.get("year") or ""
        recent_only = (len(ps) == 1 and ps[0] in rules.commissioning
                       and year.isdigit() and int(year) >= this_year - 1)
        if not ps:
            # only in a free-TV window: it leaves when the window ends; its owner's service is where it may go
            f["status"] = "window"
            f["next"], f["conf"] = (home, "low") if home and home not in win else (None, "none")
        elif home and home in ps:
            f["status"] = "original" if g in rules.originals else "home"
            f["next"], f["conf"] = home, "high"
        elif recent_only:
            f["status"], f["next"], f["conf"] = "exclusive", ps[0], "medium"
        elif home:
            f["status"], f["next"] = "licensed", home
            f["conf"] = "medium" if f["lead"] is True else "low"
        elif g != "indie":
            f["status"] = "licensed"
            alt = [(p, n) for p, n in dist[g].most_common() if p not in ps]
            if alt and alt[0][1] / size[g] >= 0.25:
                f["next"], f["conf"] = alt[0][0], "low"
            else:
                f["next"], f["conf"] = None, "none"
        else:
            f["status"], f["next"], f["conf"] = "indie", None, "none"
    return {g: {p: round(n / size[g], 3) for p, n in c.items()} for g, c in dist.items()}
