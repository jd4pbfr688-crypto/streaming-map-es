# Streaming Map (Spain, France and Greece)

Every film and series on the main streaming services of Spain (13 services), France (14) and Greece (9), who owns it,
where it is likely to move next, and a weekly record of the moves that actually happen.

## Countries

All three countries are on one page: the Spain / France / Greece switch in the title loads another country and
morphs the map. Films on both move from their place in one country to their place in the other,
films only one country has fade out or in, and services both have (Netflix, Prime Video, Disney+,
HBO Max, Apple TV+, MUBI, Pluto TV) slide to their new spot. To keep that readable the second
country is turned, and mirrored if that fits better, so shared services start close to where they
were. A picked film or service stays picked if the other country has it.

The data stays separate: each country has its own crawl, history, layout and rules.

| | Spain (default) | France (`--country fr`) | Greece (`--country gr`) |
|---|---|---|---|
| Services | `smap/config.py`, `COUNTRIES["es"]` | `COUNTRIES["fr"]` | `COUNTRIES["gr"]` |
| Owner rules | `rules/owners.json` | `rules/owners-fr.json` | `rules/owners-gr.json` |
| Data, history | `data/` | `data-fr/` | `data-gr/` |
| Page data | `site/` | `site-fr/`, published as `fr/` beside Spain's files | `site-gr/`, published as `gr/` |
| Titles and posters | Spanish | French | Greek |

France tracks Netflix, Prime Video, Disney+, Canal+ (with Ciné+ OCS), HBO Max, Paramount+,
Apple TV+, TF1+, M6+, Arte, MUBI, LaCinetek, Sooner and Pluto TV. Its rules add the French groups
(Canal+/StudioCanal, TF1, M6, Arte, France Télévisions, Gaumont, Pathé). France's release windows
(Canal+ first, then the other subscription services, then free TV) are not modelled yet.

Greece tracks Netflix, Prime Video, Disney+, HBO Max, Apple TV+, MUBI, Cinobo, Rakuten TV and Plex (free with ads). TMDB (the
source of every country's availability) lists none of Greece's own services, such as ERTFLIX, Nova,
Cosmote TV or Vodafone TV, so they are not on the map; Greece uses the international owner groups only.

The output is a single full-window interactive page (`site/`): a network ("the web") where every
film is a node wired to the services it is on, its owner group and its likely next service. Pick a
film or hub for its card (status, owner, why, recorded moves). Navigation: drag with momentum,
scroll or pinch to zoom, an overview minimap, keyboard (arrows, + −, 0 to fit, F full screen,
/ to search), and smooth flights to a film or to all films of a service or owner.
The map sits on plain white (always light, whatever the system setting);
the country shows in its colours on the title, like a match scoreboard.
Every title is drawn as the silhouette of its poster, in its status colour, and turns into the poster
itself (corners rounded the same way) as you zoom in. Rest the pointer on a poster and it grows into a
big card over the map, with its details beside it; the card stays while the pointer is on it, and a click opens the title. Search finds a title by its name in any language, whichever country is shown: Spanish, French, Greek,
English or the original (*Vengadores*, *Avengers* or *Εκδικητές*, accents and capitals optional), and says
which name matched. **Titles in** (in Filters) shows every title in one language across all countries:
English, Spanish, French, Greek, or each country's own (the default follows the browser's language; a
title missing in the chosen language shows in English), and the film card adds the country's own title.
The build writes each country's titles in the other languages to `site/titles.json`, from the three
countries' caches and the English titles in `data/titles-en.jsonl`; the page fetches it when needed.
Directors, series creators and actors in a film card's details are links: one shows every title of
theirs in the country, on the map and as a poster gallery in their card (split into directed and cast),
and search finds people too (*Bradley Cooper*). The build keeps each film's directors and its 10
top-billed actors in `data/credits.jsonl` (shared by every country, fetched once per film by
`python -m smap credits` or the weekly update) and writes `site/people.json`: everyone with two or more
titles in the country. A person's titles are drawn as a sun: the services that carry them packed together in the
middle (the others put away) and the posters in rings around them, each on the side of its services,
with its title underneath, as big as the view allows. Any other filter that leaves 400 titles or fewer
draws them bigger in place, with their titles. People in the search suggestions are coloured: actors
violet, directors blue. Related titles in a film card, and a service's most popular, are a swipeable
poster gallery; so are a film's director and cast, as round photos (initials for people without one) that open
their titles. `python -m smap faces` (run by the update) keeps photos of the 3,000 best-known people, met first
walking down every country's most voted titles, in `site/faces/` (100 to a sheet) and `site/faces.json`. A person's
card folds down to their name and photo (▴), leaving the map to their web of titles.
**Titles not on the map**: when search finds nothing on the map, it looks through the 50,000 most voted films
(40,000) and series (10,000) on TMDB and offers them in red. Picking one shows where it is: streaming in the country
on services the map doesn't follow, to rent or buy there, streaming in other countries (by service), and a button
to see it on another country's map when it is there. `python -m smap elsewhere` (weekly, about 25 minutes)
fetches each title once with its titles and its providers everywhere and writes `site/else/`: `index.json`
(searched in the page, fetched only when needed), 32 files of where to watch by id, and the services' names. Open a Garfield title and the map turns into a cat for a few seconds (a click or Esc skips it).
The **Filters** button holds the rest, so the bar stays
short on a phone: Films / Series, a minimum TMDB rating slider (titles with fewer than 50 votes count
as unrated), a release-year range (two handles from 1950, which also takes in older titles, to this year), how many titles to draw, **My services** (tick the services you pay for: everything else
fades, cards say whether you can watch a title and what adding a service would bring; remembered by
service key, so Netflix ticked in Spain is ticked in France). Clicking a service's logo shows only its titles,
untinted (**Reset all filters** clears everything).
Films are drawn with WebGL, each with its own gentle wobble (still when the system asks for reduced
motion; plain canvas drawing if WebGL is unavailable). The fewer titles the filters leave, the bigger
they are drawn (up to 3x), and they move apart to make room; under the pointer a lens magnifies the
nearest posters and eases their neighbours aside. Posters never cover one another: where a crowd is
still too tight, a less voted poster shrinks just enough to clear its more voted neighbours, so size
keeps ranking votes. Filters also redraw the ring:
each service gets room for the titles it still shows and the ring draws in to fit them, so services
glide closer with their titles (worked out for both countries at once, from the same rule as the
build, so shared services still keep one place; the page fetches the other country quietly after
loading). Services are shown with their logos, which
the build downloads once from TMDB into `site/logos/`.
How past predictions did is reported by `python -m smap score`.

## How it works

```
python -m smap update        # weekly: crawl, snapshot, record moves, predict, build the site
python -m smap build         # rebuild site/ from saved data only (no network)
python -m smap score         # how past predictions did
python -m smap titles        # fetch missing English titles for search (update does this too)
python -m smap netflix       # bring Netflix's list up to date and correct the latest snapshot (update does this too)
python -m smap elsewhere     # the 50,000 most voted titles anywhere and where to watch them (site/else/, every country)
python -m smap faces         # photos of the best-known directors and actors (update does this too)
python -m smap update --country fr   # the same for France (also: SMAP_COUNTRY=fr)
python -m smap update --country gr   # and for Greece
python -m unittest discover -s tests -t .
```

Needs Python 3.11+ and Node 18+ (`npm install` once, for the layout).

1. **Availability** (`smap/tmdb.py`): every film and series TMDB lists for each service in the country
   (subscription, free or ad-supported; rent and buy don't count). Listings are split by release
   date to get past TMDB's 10,000-result cap. Data comes from JustWatch via TMDB.
   TMDB's listing does not tie the subscription filter to the service asked for (a film streaming
   on Netflix shows up under every store that rents it), so every film found, and every film of the
   previous week, is then confirmed against its own provider list; only confirmed services count.
   **Netflix** is taken from a second source, the Streaming Availability API (Movie of the Night,
   `smap/motn.py`), because TMDB keeps some Netflix titles long after they leave (about 1 in 10 Netflix
   listings in a December 2026 sample). Each country's Netflix catalogue is listed once (about 500 requests,
   resumed across runs when the free plan's 1,000 requests a month run out), then each week only the changes
   are fetched (new, removed, leaving soon). Once a country's list is complete it replaces TMDB's Netflix
   listings there, and cards show Netflix's own leaving dates. The key is a saved network secret for
   api.movieofthenight.com (a second account can be saved for RapidAPI's copy of the API); the code reads
   the quota left from every response and stops 25 requests short of the limit.
2. **Snapshot and moves** (`smap/history.py`): each run is saved as `data/snapshots/DATE.csv` and
   compared with the previous one. A film missing from a listing is double-checked against its own
   provider list before it counts as having left. Moves go to `data/moves.csv`. If a service loses
   more than 30% of its films in a week, the run stops without saving: that's almost always a data
   glitch (`--allow-drop` overrides).
3. **Ownership** (`smap/model.py`, `rules/owners.json`): production companies matched to current
   parent groups. Wikidata's ownership chain is the fallback. Fix wrong matches in `rules/overrides.json`.
4. **Prediction** (`smap/model.py`): rules, not contracts (which are confidential):
   - on its owner's own service → stays;
   - licensed from a group with its own service in Spain → returns there ("Likely"; "Possible" when two
     studio groups co-produced it, such as Sony and Disney, or the owner only comes from Wikidata). TMDB's order of
     production companies is not used: a director's or financier's own company (Syncopy, Legendary) is often listed
     before the studio;
   - France: TF1+, M6+ and Arte are free-TV catch-up services, so a title there is in a broadcast **window**
     (the chronologie des médias sets pay TV, then subscription streaming, then free TV), not at home and not on a
     licence; it leaves when the window ends, possibly for its owner's service. They are also left out when
     working out where a group's titles usually go (`"windows"` in `rules/owners-fr.json`);
   - for a series, the channels that made it (HBO, AMC, Antena 3, TF1 …) count as studios, so the
     group behind the channel is its owner;
   - group with no service in Spain → most common service for its other films ("Possible");
   - recent film only on Netflix / Prime Video / Apple TV+ → platform original or acquisition, stays;
   - independent or local → no prediction.
   Predictions are saved weekly in `data/predictions/` and scored against later moves. About a third of the
   titles get a prediction (most of the rest are independent or local); the page says how many of the titles shown
   have one, and once moves have been recorded, how often past predictions were right.
5. **Layout** (`smap/ring.py`, `layout/layout.mjs`): services sit on a ring, ordered so services
   that share many films are neighbours. Each service gets room round the ring for the size of its
   blob, so small services sit close together, and the ring is only as big as the blobs need.
   Services found in both countries (Netflix, Prime Video, Disney+…) sit at the same angle in each,
   so they stay put when you switch country: each build records its order and room per service in
   `data/ring-plan.json`, France and Greece keep the shared services in Spain's round order, and between two
   shared services the gap is as wide as the country needing most room there. Each film is pulled toward the services it is on, so films on
   exactly the same services form one blob (between those services when there are several). More
   popular films (TMDB votes) get bigger dots and more room: size runs from 0.25x for a title nobody
   voted on to 2x at 30,000 votes, one steep curve for every title, so more votes always means bigger
   and the long tail of obscure titles leaves room for the known ones. d3-force runs at build time, seeded
   with last week's positions so films stay put; a new ring order means a fresh layout. A last pass
   (`layout/relax.mjs`) moves films apart until their posters are clear of one another. Films repel
   one another as circles as tall as their posters, and the full map packs them a little looser, so
   few are left touching and size rarely has to give.
6. **Film sheets** (`smap/site.py`): poster, rating, runtime, country, director, cast and genre for
   each film's card, in 16 small files the page fetches on demand. Posters of the 6,000 most-voted
   films are packed 200 to a JPEG (20 across, 10 down) in `site/posters/` (the page can only show images it ships), and again
   at twice the size in `site/posters-hd/` (from TMDB's w185 images), which the page loads only for big
   posters: zoomed in close, the grown card under the pointer, and the film panel.

## Publishing

The page is published as a Claude artifact, which holds at most 256 MiB and serves only text, image and media
files. So the page's JSON (each country's `data.json`, `titles.json`, `people.json`, `sheet/NN.json`, and
`site/else/`) is published compressed: the build writes `NAME.z.txt` (the gzipped JSON as base64 text, about half the
size) beside each file, and the page unpacks it in the browser. Only the `.z.txt` files are published.

## Credentials

TMDB needs an **API Read Access Token**. In the Claude cloud environment it is a saved network
secret, so nothing is stored here. Elsewhere, set `TMDB_TOKEN`. Never commit it.

## Data

`data/films.jsonl` (TMDB metadata cache; a series is stored as its TMDB id + 100,000,000, so films and series share one id space), `data/ownership.jsonl` (Wikidata cache),
`data/snapshots/`, `data/moves.csv`, `data/predictions/`, `data/layout.json`.

Streaming data by JustWatch. This product uses the TMDB API but is not endorsed or certified by TMDB.
Ownership data from Wikidata (CC0). Personal, non-commercial project.
