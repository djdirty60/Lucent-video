# -*- coding: utf-8 -*-
"""The streaming services row and each service's six lists, the same as the Lucent skin had them from Lucent Library.

Rows for the skin (all with &widget=1):
  action=list&name=service_row                         the services as tiles; a click opens the service
  action=list&name=service_list&provider=<id>&kind=<k>  k: newmovie newtv popmovie poptv topmovie toptv, and (1.0.27)
      newall popall topall, top10movie top10tv top10all, soonmovie soontv soonall, continuemovie continuetv continueall,
      (1.0.28) genremovie genretv with &genre=<TMDB genre id>

  action=list&name=service_catalog                     every service of your country (and the US), for the skin's editor:
                                                       properties provider_id, provider_name and logo_path

The services are the ones chosen in the skin: first addon_data/plugin.video.lucent/services.json, then Lucent Library's
old services.json; without a choice Lucent's standard list. A service your country does not have (Hulu, Peacock ... outside the US) is read for the US.
"""
import os
import time
import urllib.parse

import xbmc
import xbmcvfs

import tmdb
import util

T = util.T
FILE = "providers.json"
VERSION = 1
KEEP = 7 * 86400
OWN_CHOICE = "special://profile/addon_data/plugin.video.lucent/services.json"
LIBRARY_CHOICE = "special://profile/addon_data/script.lucent.library/tmdb/services.json"
SKIN_ART = "special://skin/media/services/"
PACKS = {"white": "resource.images.studios.white", "coloured": "resource.images.studios.coloured"}

KINDS = {  # kind -> (TMDB type, Lucent kind, extra discover parameters, Dutch, English)
    "newmovie": ("movie", "movie", {"sort_by": "primary_release_date.desc", "vote_count.gte": 10}, "Nieuwe films", "New movies"),
    "newtv": ("tv", "tvshow", {"sort_by": "first_air_date.desc", "vote_count.gte": 5}, "Nieuwe series", "New series"),
    "popmovie": ("movie", "movie", {"sort_by": "popularity.desc"}, "Populaire films", "Popular movies"),
    "poptv": ("tv", "tvshow", {"sort_by": "popularity.desc"}, "Populaire series", "Popular series"),
    "topmovie": ("movie", "movie", {"sort_by": "vote_average.desc", "vote_count.gte": 500}, "Best beoordeelde films", "Top rated movies"),
    "toptv": ("tv", "tvshow", {"sort_by": "vote_average.desc", "vote_count.gte": 200}, "Best beoordeelde series", "Top rated series"),
}

WANTED = [  # (key, names TMDB uses), in this order
    ("netflix", ["netflix"]), ("disney", ["disney plus", "disney+"]), ("hbo", ["hbo max", "max", "hbo"]),
    ("apple", ["apple tv plus", "apple tv+", "apple tv"]), ("hulu", ["hulu"]), ("starz", ["starz"]),
    ("paramount", ["paramount plus", "paramount+", "paramount plus premium", "paramount+ premium", "paramount plus essential"]),
    ("peacock", ["peacock premium", "peacock", "peacock premium plus"]), ("mgm", ["mgm plus", "mgm+"]),
    ("amc", ["amc plus", "amc+"]), ("discovery", ["discovery plus", "discovery+"]),
    ("prime", ["amazon prime video", "prime video", "amazon video"]),
]
PACK_NAMES = {
    "netflix": ["Netflix"], "disney": ["Disney+", "Disney Plus"], "hbo": ["HBO Max", "Max", "HBO"],
    "apple": ["Apple TV+", "Apple TV Plus", "Apple TV"], "hulu": ["Hulu"], "starz": ["Starz", "STARZ"],
    "paramount": ["Paramount+", "Paramount Plus"], "peacock": ["Peacock"], "mgm": ["MGM+", "MGM Plus", "Mgm"],
    "amc": ["AMC+", "AMC Plus"], "discovery": ["Discovery+", "discovery+", "Discovery Plus"],
    "prime": ["Prime Video", "Amazon Prime Video", "Amazon"],
}
WHITE_FIRST = ("apple", "hbo")


def label(kind):
    entry = KINDS.get(kind)
    if entry:
        return T(entry[3], entry[4])
    extra = EXTRA_KINDS.get(kind)
    return T(extra[0], extra[1]) if extra else kind


def _exists(path):
    try:
        return xbmcvfs.exists(path)
    except Exception:          # a missing resource add-on
        return False


def _catalog(region):
    """{lower-case name: TMDB provider} of one country, films and series together."""
    found = {}
    for api in ("movie", "tv"):
        for row in tmdb.get("watch/providers/%s" % api, ttl=7 * tmdb.DAY, watch_region=region).get("results") or []:
            name = (row.get("provider_name") or "").strip()
            if row.get("provider_id") and row.get("logo_path") and name:
                found.setdefault(name.lower(), row)
    return found


def key_of(name):
    low = (name or "").lower().replace("+", " plus")
    for key, names in WANTED:
        if any(low == n.replace("+", " plus") for n in names):
            return key
    return ""


def skin_art(key):
    """(logo, animation) the Lucent skin brings for this service, or ('', '')."""
    if not key:
        return "", ""
    logo, hover = SKIN_ART + key + ".png", SKIN_ART + key + "-hover.gif"
    return (logo if _exists(logo) else ""), (hover if _exists(hover) else "")


def _variants(name):
    out = [name]
    for old, new in ((" Plus", "+"), ("Plus", "+"), (" Amazon Channel", ""), (" Standard with Ads", ""), (" with Ads", ""),
                     (" Premium", ""), ("Amazon Prime Video", "Prime Video"), ("HBO Max", "Max"), ("HBO Max", "HBO")):
        if old in name:
            out.append(name.replace(old, new).strip())
    return list(dict.fromkeys(n for n in out if n))


def wide_logo(name, key=""):
    """A see-through logo: the skin's own, else a logo pack, else the company logo on TMDB with exactly this name."""
    key = key or key_of(name)
    own = skin_art(key)[0]
    if own:
        return own
    names = PACK_NAMES.get(key, []) + _variants(name)
    for pack in (["white", "coloured"] if key in WHITE_FIRST else ["coloured", "white"]):
        folder = "special://home/addons/%s/resources/" % PACKS[pack]
        for candidate in names:
            for variant in dict.fromkeys((candidate, candidate.lower())):
                if _exists(folder + variant + ".png"):
                    return "resource://%s/%s.png" % (PACKS[pack], variant)
    for candidate in _variants(name)[:3]:
        try:
            rows = tmdb.get("search/company", ttl=30 * tmdb.DAY, query=candidate).get("results") or []
        except util.HttpError:
            return ""
        exact = [r for r in rows if r.get("logo_path") and (r.get("name") or "").strip().lower() == candidate.lower()]
        if exact:
            return tmdb.image(exact[0]["logo_path"], "w500")
    return ""


STUDIO_ALIASES = {"20th Television": ["20th Century Fox Television"], "Sony Pictures Television Studios": ["Sony Pictures Television"],
                  "ABC Signature": ["ABC Studios"], "CBS Studios": ["CBS Productions", "CBS"],
                  "Paramount Television Studios": ["Paramount Television"], "Lionsgate Television": ["Lionsgate"],
                  "FX Productions": ["FX"], "AMC Studios": ["AMC"], "Amazon MGM Studios": ["Amazon Studios"],
                  "Apple Studios": ["Apple TV+"], "Marvel Television": ["Marvel"], "Blumhouse Television": ["Blumhouse Productions"],
                  "Legendary Television": ["Legendary"], "Skydance Television": ["Skydance Media"], "BBC Studios": ["BBC"],
                  "ITV Studios": ["ITV"], "20th Century Studios": ["20th Century Fox"], "Lucasfilm Ltd.": ["Lucasfilm"],
                  "Prime Video": ["Amazon Prime Video", "Amazon"], "Apple TV": ["Apple TV+"], "Max": ["HBO Max"]}


STUDIO_ART = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "media", "studios")


def coloured_logo(name):
    """A studio's or network's coloured logo, shipped with Lucent (from Kodi's resource.images.studios.coloured,
    CC BY-SA 3.0); "" when there is none. Kodi's own pack is compiled, so its files cannot be looked up."""
    files = _studio_files()
    for candidate in dict.fromkeys([name] + STUDIO_ALIASES.get(name, []) + _variants(name)):
        real = files.get(candidate.lower() + ".png")
        if real:
            return os.path.join(STUDIO_ART, real)
    return ""


_STUDIO_FILES = {}


def _studio_files():
    """{lower-case file name: file name} (their names differ in case: Dreamworks, Fox ...)."""
    if not _STUDIO_FILES:
        try:
            _STUDIO_FILES.update((f.lower(), f) for f in os.listdir(STUDIO_ART) if f.endswith(".png"))
        except OSError:
            pass
    return _STUDIO_FILES


def _chosen_in_skin():
    """{"items": [{id, name, logo, region, key, off, image?}]} written by the skin's editor; an empty file is no choice."""
    import json
    for path in (OWN_CHOICE, LIBRARY_CHOICE):
        try:
            with open(xbmcvfs.translatePath(path), encoding="utf-8") as handle:
                own = json.load(handle).get("items") or []
        except (OSError, ValueError, AttributeError):
            continue
        if own:
            return [p for p in own if not p.get("off") and p.get("id")]
    return []


def chosen():
    """[{id, name, logo, region, key, wide}] of the services in the row."""
    own = _chosen_in_skin()
    if own:
        return own
    saved = util.load_json(FILE, {})
    region = tmdb.region()
    if saved.get("items") and saved.get("region") == region and saved.get("v") == VERSION and time.time() - saved.get("time", 0) < KEEP:
        return saved["items"]
    try:
        lists = {region: _catalog(region)}
        if region != "US":
            lists["US"] = _catalog("US")
    except util.HttpError:
        return saved.get("items") or []
    found = []
    for key, names in WANTED:
        for country in ([region, "US"] if region != "US" else ["US"]):
            hit = next((lists[country][n] for n in names if n in lists.get(country, {})), None)
            if hit:
                found.append({"id": hit["provider_id"], "name": hit["provider_name"], "logo": hit["logo_path"], "region": country, "key": key})
                break
    for entry in found:
        entry["wide"] = wide_logo(entry["name"], entry["key"])
    if found:
        util.save_json(FILE, {"time": time.time(), "region": region, "v": VERSION, "items": found})
    return found or saved.get("items") or []


def region_of(provider):
    for entry in chosen():
        if str(entry.get("id")) == str(provider):
            return entry.get("region") or tmdb.region()
    return tmdb.region()


MIXED = {"newall": ("newmovie", "newtv"), "popall": ("popmovie", "poptv"), "topall": ("topmovie", "toptv")}
EXTRA_KINDS = {  # 1.0.27, for the skin's service page: kind -> (Dutch, English)
    "newall": ("Nieuw", "New"), "popall": ("Populair", "Popular"), "topall": ("Best beoordeeld", "Top rated"),
    "top10movie": ("Top 10 films vandaag", "Top 10 movies today"), "top10tv": ("Top 10 series vandaag", "Top 10 series today"),
    "top10all": ("Top 10 vandaag", "Top 10 today"),
    "soonmovie": ("Binnenkort: films", "Coming soon: movies"), "soontv": ("Binnenkort: series", "Coming soon: series"),
    "soonall": ("Binnenkort", "Coming soon"),
    "continuemovie": ("Verder kijken: films", "Continue watching: movies"),
    "continuetv": ("Verder kijken: series", "Continue watching: series"), "continueall": ("Verder kijken", "Continue watching"),
    "genremovie": ("Films per genre", "Movies by genre"), "genretv": ("Series per genre", "Series by genre"),
}
# TMDB network ids of the services' own series (for Coming soon: TMDB only gives a title a watch provider once it is on)
NETWORKS = {"netflix": "213", "prime": "1024", "disney": "2739", "apple": "2552", "hulu": "453", "hbo": "3186|49",
            "paramount": "4330", "peacock": "3353", "starz": "318"}
SOON_DAYS = 60


def _params(provider, kind):
    api, _lucent_kind, extra, _nl, _en = KINDS[kind]
    params = {"with_watch_providers": provider, "watch_region": region_of(provider), "with_watch_monetization_types": "flatrate",
              "include_adult": "false"}
    params.update(extra)
    today = time.strftime("%Y-%m-%d")
    if kind == "newmovie":
        params["primary_release_date.lte"] = today
    elif kind == "newtv":
        params["first_air_date.lte"] = today
    return api, params


def _with_props(titles, props):
    """Copies of the titles with extra ListItem properties (the TMDB cache keeps its own dicts untouched)."""
    out = []
    for meta in titles:
        meta = dict(meta)
        meta["props"] = dict(meta.get("props") or {}, **props)
        out.append(meta)
    return out


def titles(provider, kind, page=1, genre=None):
    """One list of a service: (titles, more pages?)."""
    if kind in ("genremovie", "genretv"):
        return _genre(provider, kind, page, genre)
    if kind in MIXED:
        return _mixed(provider, kind, page)
    if kind.startswith("top10"):
        return _top10(provider, kind[5:]), False
    if kind.startswith("soon"):
        return _soon(provider, kind[4:]), False
    if kind.startswith("continue"):
        return _continue(provider, kind[8:]), False
    api, params = _params(provider, kind)
    data = tmdb.get("discover/" + api, ttl=6 * 3600, page=page, **params)
    found = tmdb.many([(KINDS[kind][1], r["id"]) for r in data.get("results") or []])
    if kind in ("popmovie", "poptv"):           # how many films / series the service has, for the skin's page header
        found = _with_props(found, {"lucent.total": str(data.get("total_results") or 0)})
    return found, page < min(data.get("total_pages") or 1, 500)


def _genre(provider, kind, page, genre):
    """1.0.28: one genre on this service (TMDB genre id), most popular first: the skin's genre rows."""
    if not str(genre or "").isdigit() or genre == "0":
        return [], False
    api, params = _params(provider, "popmovie" if kind == "genremovie" else "poptv")
    params["with_genres"] = genre
    found, more = tmdb.listing("discover/" + api, "movie" if api == "movie" else "tvshow", page, **params)
    return found, more


def _mixed(provider, kind, page):
    """Films and series together for the button 'All', mixed on the same order as each list."""
    order = {"newall": lambda r: r.get("release_date") or r.get("first_air_date") or "",
             "popall": lambda r: r.get("popularity") or 0, "topall": lambda r: r.get("vote_average") or 0}[kind]
    rows, more = [], False
    for part in MIXED[kind]:
        api, params = _params(provider, part)
        try:
            data = tmdb.get("discover/" + api, ttl=6 * 3600, page=page, **params)
        except util.HttpError:
            continue
        rows += [(order(r), KINDS[part][1], r["id"]) for r in data.get("results") or []]
        more = more or page < min(data.get("total_pages") or 1, 500)
    rows.sort(key=lambda r: r[0], reverse=True)
    return tmdb.many([(k, i) for _value, k, i in rows]), more


def _on_service(provider, kind, tmdb_id):
    """Is this title in the service's subscription (flatrate) in the service's country?"""
    try:
        raw = tmdb.get("%s/%s/watch/providers" % ("movie" if kind == "movie" else "tv", tmdb_id), ttl=tmdb.DAY)
    except util.HttpError:
        return False
    country = (raw.get("results") or {}).get(region_of(provider)) or {}
    return any(str(row.get("provider_id")) == str(provider) for row in country.get("flatrate") or [])


def _filter(provider, pairs):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as pool:
        keep = list(pool.map(lambda p: _on_service(provider, p[0], p[1]), pairs))
    return [p for p, ok in zip(pairs, keep) if ok]


def _top10(provider, which):
    """What is trending today (TMDB) and on this service, in TMDB's order: at most 10. TMDB has no official top 10
    of a service, so this is 'the most popular on <service> today'."""
    path = {"movie": "trending/movie/day", "tv": "trending/tv/day", "all": "trending/all/day"}[which]
    pairs = []
    for page in (1, 2, 3, 4, 5):
        try:
            rows = tmdb.get(path, ttl=3 * 3600, page=page).get("results") or []
        except util.HttpError:
            break
        candidates = [("movie" if (r.get("media_type") or which) == "movie" else "tvshow", r["id"]) for r in rows
                      if (r.get("media_type") or which) in ("movie", "tv")]
        pairs += _filter(provider, candidates)
        if len(pairs) >= 10 or not rows:
            break
    found = tmdb.many(pairs[:10])
    return [dict(m, props=dict(m.get("props") or {}, **{"lucent.top10": str(n)})) for n, m in enumerate(found, 1)]


def _key_for(provider):
    for entry in chosen():
        if str(entry.get("id")) == str(provider):
            return entry.get("key") or key_of(entry.get("name"))
    return ""


def _soon(provider, which):
    """Series coming to the service: new series and new seasons of its own series (TMDB networks) whose first episode
    airs within 60 days, with the date as lucent.soon.date. Films: TMDB gives a film a watch provider only once it is on
    the service, so there is no reliable 'coming soon' for films: an empty list."""
    if which == "movie":
        return []
    network = NETWORKS.get(_key_for(provider))
    if not network:
        return []
    today = time.strftime("%Y-%m-%d")
    until = time.strftime("%Y-%m-%d", time.localtime(time.time() + SOON_DAYS * 86400))
    try:
        rows = tmdb.get("discover/tv", ttl=6 * 3600, with_networks=network, include_adult="false", sort_by="popularity.desc",
                        **{"air_date.gte": today, "air_date.lte": until}).get("results") or []
    except util.HttpError:
        return []

    def coming(row):
        try:
            raw = tmdb.get("tv/%s" % row["id"], ttl=6 * 3600)
        except util.HttpError:
            return None
        nxt = raw.get("next_episode_to_air") or {}
        when = nxt.get("air_date") or ""
        if nxt.get("episode_number") != 1 or not (today <= when <= until):
            return None                         # only a new series or a new season, not next week's episode
        season = nxt.get("season_number") or 1
        label = util.T("nieuwe serie", "new series") if season <= 1 else util.T("seizoen %d", "season %d") % season
        return row["id"], when, label
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as pool:
        hits = [h for h in pool.map(coming, rows) if h]
    hits.sort(key=lambda h: h[1])
    metas = {m["tmdb"]: m for m in tmdb.many([("tvshow", h[0]) for h in hits])}
    out = []
    for tmdb_id, when, label in hits:
        meta = metas.get(tmdb_id) or metas.get(str(tmdb_id))
        if meta:
            out.append(dict(meta, props=dict(meta.get("props") or {}, **{"lucent.soon.date": when, "lucent.soon.label": label}),
                            not_playable=True))
    return out


def _continue(provider, which):
    """Your Continue watching (and for series your Next up) with only the titles on this service."""
    import router
    found = []
    if which in ("movie", "all"):
        found += router.continue_titles("movie")
    if which in ("tv", "all"):
        found += router.continue_titles("episode") + router.next_up_titles()
    seen, pairs, keep = set(), [], []
    for meta in found:
        kind = "movie" if meta["kind"] == "movie" else "tvshow"
        key = (kind, str(meta["tmdb"]))
        if key not in seen:
            seen.add(key)
            pairs.append(key)
    allowed = set(_filter(provider, pairs))
    shown = set()
    for meta in found:
        key = ("movie" if meta["kind"] == "movie" else "tvshow", str(meta["tmdb"]))
        if key in allowed and key not in shown:     # one card per film or series
            shown.add(key)
            keep.append(meta)
    return keep


def tiles():
    """The row of services: (url, ListItem, folder) with the same art and properties the skin used before."""
    import xbmcgui
    rows = []
    for entry in chosen():
        logo = entry.get("image") or tmdb.image(entry.get("logo"), "w500")
        wide = entry.get("wide") or logo
        tile, props = logo, {"lucent_open": "1"}
        own_logo, hover = skin_art(entry.get("key") or key_of(entry.get("name")))
        fanart = ""
        if not entry.get("image") and own_logo:
            props.update(svclogo=own_logo, svchover=hover)
            wide = own_logo
        elif entry.get("wide") and not entry.get("image"):
            props["svclogo"] = entry["wide"]
            try:
                first = (titles(entry["id"], "poptv")[0] or [{}])[0]
                fanart = first.get("fanart") or ""
            except (util.HttpError, IndexError):
                fanart = ""
            tile = fanart or "special://skin/media/default_landscape.png"
        item = xbmcgui.ListItem(entry["name"], offscreen=True)
        item.setArt({"poster": logo, "thumb": logo, "icon": logo, "landscape": tile, "clearlogo": wide, "fanart": fanart})
        item.getVideoInfoTag().setPlot(T("Nieuw, populair en best beoordeeld op %s", "New, popular and top rated on %s") % entry["name"])
        for key, value in props.items():
            item.setProperty(key, value)
        item.setProperty("IsPlayable", "false")
        url = util.url_for(action="service_open", provider=entry["id"], name=entry["name"], logo=wide if wide != logo else "")
        rows.append((url, item, False))
    return rows


def open_service(params):
    """A click on a service: the skin's pop-up when the skin has one, otherwise Lucent Video's own folder."""
    if xbmc.getSkinDir() == "skin.lucent" and _exists("special://skin/scripts/service.py"):
        quote = lambda v: urllib.parse.quote(v or "", safe="")      # noqa: E731
        xbmc.executebuiltin("RunScript(special://skin/scripts/service.py,%s,%s,%s,lucentvideo)"
                            % (quote(params.get("provider")), quote(params.get("name")), quote(params.get("logo"))))
        return
    xbmc.executebuiltin("ActivateWindow(Videos,%s,return)" % util.url_for(action="service", provider=params.get("provider"), name=params.get("name")))


def catalog():
    """[{id, name, logo, region}] of every service in your country, then the US ones your country does not have."""
    region = tmdb.region()
    out, names = [], set()
    for country in ([region, "US"] if region != "US" else ["US"]):
        try:
            rows = sorted(_catalog(country).values(), key=lambda r: (r.get("display_priorities") or {}).get(country, r.get("display_priority", 999)))
        except util.HttpError:
            continue
        for row in rows:
            name = row["provider_name"].strip()
            if name.lower() in names:
                continue
            names.add(name.lower())
            out.append({"id": row["provider_id"], "name": name, "logo": row["logo_path"], "region": country})
    return out


def catalog_tiles():
    import xbmcgui
    rows = []
    for entry in catalog():
        logo = tmdb.image(entry["logo"], "w500")
        item = xbmcgui.ListItem(entry["name"], offscreen=True)
        item.setLabel2(entry["region"])
        item.setArt({"icon": logo, "thumb": logo, "poster": logo})
        for key, value in (("provider_id", str(entry["id"])), ("provider_name", entry["name"]), ("logo_path", entry["logo"]),
                           ("provider_region", entry["region"]), ("provider_key", key_of(entry["name"]))):
            item.setProperty(key, value)
        item.setProperty("IsPlayable", "false")
        rows.append((util.url_for(action="service_open", provider=entry["id"], name=entry["name"]), item, False))
    return rows