"""Ownership and prediction rules. Pure functions: easy to test and to change."""
import json, re
from collections import Counter, defaultdict

from .config import OWNERS, OVERRIDES, PLATFORMS

STATUS_BUCKET = {"home": 0, "original": 0, "licensed": 1, "exclusive": 2, "indie": 3}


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

    def name(self, key):
        return "Independent / other" if key == "indie" else self.by_key[key]["name"]

    def home(self, key):
        return None if key == "indie" else self.by_key[key]["home"]

    def owner(self, film, wd_chain):
        """-> (group key, source, credited studio, is_lead_company)."""
        o = self.overrides.get(film["id"])
        if o and "group" in o:
            return o["group"], "override", (film["companies"] or [""])[0], True
        for i, n in enumerate(film["companies"]):
            if self.regional.search(n):
                continue  # a local branch credit, not the rights owner
            for key, pat in self.patterns:
                if pat.search(n):
                    return key, "studio", n, i == 0
        for q in wd_chain or []:
            if q in self.wd:
                return self.wd[q], "wikidata", "", False
        return "indie", "none", (film["companies"] or [""])[0], True


def predict(films, rules, this_year):
    """Annotate each film dict (needs: group, lead, platforms, year) with status / next / conf.
    Returns the per-group platform distribution used for groups with no own service."""
    dist, size = defaultdict(Counter), Counter()
    for f in films:
        size[f["group"]] += 1
        for p in f["platforms"]:
            dist[f["group"]][p] += 1
    for f in films:
        g, ps, home = f["group"], f["platforms"], rules.home(f["group"])
        year = f.get("year") or ""
        recent_only = (len(ps) == 1 and ps[0] in rules.commissioning
                       and year.isdigit() and int(year) >= this_year - 1)
        if home and home in ps:
            f["status"] = "original" if g in rules.originals else "home"
            f["next"], f["conf"] = home, "high"
        elif recent_only:
            f["status"], f["next"], f["conf"] = "exclusive", ps[0], "medium"
        elif home:
            f["status"], f["next"] = "licensed", home
            f["conf"] = "medium" if f["lead"] else "low"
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
