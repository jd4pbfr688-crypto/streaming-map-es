"""Static configuration: the country mapped and the services tracked there.

The country comes from SMAP_COUNTRY (es, fr or gr; `python -m smap --country fr ...` sets it).
Spain keeps the original folders (data/, site/, rules/owners.json); other countries get their own
(data-fr/, site-fr/, rules/owners-fr.json), so the two never share caches, layouts or history."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMDB_API = "https://api.themoviedb.org/3"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
USER_AGENT = "streaming-map/1.0 (personal, non-commercial research)"

# key -> (display name, TMDB watch-provider ids merged into it)
COUNTRIES = {
    "es": {
        "region": "ES", "language": "es-ES", "name": "Spain",
        "platforms": {
            "netflix":     ("Netflix",        [8]),
            "prime":       ("Prime Video",    [119]),
            "disney":      ("Disney+",        [337]),
            "hbomax":      ("HBO Max",        [1899]),
            "movistar":    ("Movistar Plus+", [2241, 149]),
            "skyshowtime": ("SkyShowtime",    [1773]),
            "filmin":      ("Filmin",         [63, 64]),
            "appletv":     ("Apple TV+",      [350]),
            "atresplayer": ("Atresplayer",    [62]),
            "rtve":        ("RTVE Play",      [541]),
            "flixole":     ("FlixOlé",        [393]),
            "mubi":        ("MUBI",           [11]),
            "pluto":       ("Pluto TV",       [300]),
        },
    },
    "fr": {
        "region": "FR", "language": "fr-FR", "name": "France",
        "platforms": {
            "netflix":   ("Netflix",     [8, 1796]),      # with the ad tier
            "prime":     ("Prime Video", [119]),
            "disney":    ("Disney+",     [337]),
            "canal":     ("Canal+",      [381, 685]),     # Ciné+ OCS is part of the Canal+ group
            "hbomax":    ("HBO Max",     [1899]),
            "paramount": ("Paramount+",  [531, 2303]),
            "appletv":   ("Apple TV+",   [350]),
            "tf1":       ("TF1+",        [1754]),
            "m6":        ("M6+",         [147]),
            "arte":      ("Arte",        [234]),
            "mubi":      ("MUBI",        [11]),
            "lacinetek": ("LaCinetek",   [310]),
            "sooner":    ("Sooner",      [389]),
            "pluto":     ("Pluto TV",    [300]),
        },
    },
    # TMDB tracks none of Greece's own services (ERTFLIX, Nova, Cosmote TV, Vodafone TV): the map shows those it has
    "gr": {
        "region": "GR", "language": "el-GR", "name": "Greece",
        "platforms": {
            "netflix": ("Netflix",     [8]),
            "prime":   ("Prime Video", [119]),
            "disney":  ("Disney+",     [337]),
            "hbomax":  ("HBO Max",     [1899]),
            "appletv": ("Apple TV+",   [350, 2243]),   # with the Amazon channel
            "mubi":    ("MUBI",        [11, 201]),     # with the Amazon channel
            "cinobo":  ("Cinobo",      [2557]),
            "rakuten": ("Rakuten TV",  [35]),
            "plex":    ("Plex",        [538]),         # free with ads
        },
    },
}

COUNTRY = os.environ.get("SMAP_COUNTRY", "es").lower()
if COUNTRY not in COUNTRIES:
    raise SystemExit(f"Unknown country {COUNTRY!r}: choose one of {', '.join(COUNTRIES)}")
_C = COUNTRIES[COUNTRY]
REGION, LANGUAGE, COUNTRY_NAME, PLATFORMS = _C["region"], _C["language"], _C["name"], _C["platforms"]

_suffix = "" if COUNTRY == "es" else f"-{COUNTRY}"
DATA = ROOT / f"data{_suffix}"
SITE = ROOT / f"site{_suffix}"
RULES = ROOT / "rules"
# each country's data folder, so a build can read the titles the other countries' caches hold (for search)
DATA_OF = {c: ROOT / ("data" if c == "es" else f"data-{c}") for c in COUNTRIES}
TITLES_EN = ROOT / "data" / "titles-en.jsonl"   # English titles of non-English films, shared by every country
CREDITS = ROOT / "data" / "credits.jsonl"       # directors and top-billed cast per film, shared by every country
CAST_N = 10
OWNERS = RULES / f"owners{_suffix}.json"
OVERRIDES = RULES / f"overrides{_suffix}.json"

PROVIDER_TO_PLATFORM = {pid: key for key, (_, pids) in PLATFORMS.items() for pid in pids}

# Films and series share one id space: a series is stored as TV_OFFSET + its TMDB id (TMDB numbers them separately).
TV_OFFSET = 100_000_000


def is_tv(i):
    return i >= TV_OFFSET


# Subscription, free and ad-supported count as "on" a service; rent/buy does not.
MONETIZATION = "flatrate|free|ads"
