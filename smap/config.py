"""Static configuration: region and the services tracked."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SITE = ROOT / "site"
RULES = ROOT / "rules"

REGION = "ES"
TMDB_API = "https://api.themoviedb.org/3"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
USER_AGENT = "streaming-map-spain/1.0 (personal, non-commercial research)"

# key -> (display name, TMDB watch-provider ids merged into it)
PLATFORMS = {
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
}
PROVIDER_TO_PLATFORM = {pid: key for key, (_, pids) in PLATFORMS.items() for pid in pids}

# Subscription, free and ad-supported count as "on" a service; rent/buy does not.
MONETIZATION = "flatrate|free|ads"
