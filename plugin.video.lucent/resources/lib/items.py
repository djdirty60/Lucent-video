# -*- coding: utf-8 -*-
"""Turns titles into Kodi list items, with the properties the Lucent skin reads."""
import os
import urllib.parse

import xbmc
import xbmcgui

import util


def _plain(text):
    return str(text or "")


# ---------------------------------------------------------------- picture and sound before you press play (Kodi 22)
_PREFETCH = []
SIZES = {"4k": (3840, 2160), "1440p": (2560, 1440), "1080p": (1920, 1080), "720p": (1280, 720)}
VIDEO_CODECS = (("hevc", "hevc"), ("av1", "av1"), ("avc", "h264"))
AUDIO_CODECS = (("truehd", "truehd"), ("dtsx", "dtshd_ma"), ("dtsma", "dtshd_ma"), ("dtshd", "dtshd_hra"), ("dts", "dts"),
                ("ddplus", "eac3"), ("dd", "ac3"), ("flac", "flac"), ("opus", "opus"), ("pcm", "pcm"), ("aac", "aac"))
CHANNELS = {"71": 8, "51": 6, "20": 2}


def _prefetched(meta):
    """The best source found beforehand for this film or episode (prefetch.py), or None. Read once per run."""
    if not _PREFETCH:
        import prefetch
        store = util.load_json(prefetch.FILE, {})
        _PREFETCH.append({k: v for k, v in store.items() if prefetch._fresh(v)})
    import prefetch
    entry = _PREFETCH[0].get(prefetch.key_of(meta["kind"], meta["tmdb"], meta.get("season"), meta.get("episode")))
    sources = (entry or {}).get("sources") or []
    return sources[0] if sources else None


def stream_details(tag, meta):
    """With a source found beforehand: its picture and sound as Kodi stream details, so the skin's badges (4K, HDR,
    Dolby Vision, Atmos, 7.1, language) are right before you press play. Kodi 22 also takes the Dolby Vision
    profile (7FEL)."""
    if meta.get("kind") not in ("movie", "episode") or not meta.get("tmdb"):
        return
    try:
        source = _prefetched(meta)
    except (OSError, ValueError, KeyError, TypeError):
        return
    if not source:
        return
    import ranking
    tags = ranking.tags_of(source)
    width, height = SIZES.get(next((t for t in ("4k", "1440p", "1080p", "720p") if t in tags), ""), (0, 0))
    codec = next((name for t, name in VIDEO_CODECS if t in tags), "")
    hdr = "dolbyvision" if "dv" in tags else "hlg" if "hlg" in tags else "hdr10" if "hdr" in tags else ""
    detail = "7FEL" if "fel" in tags else ""
    duration = int(meta.get("runtime") or 0) * 60
    try:
        video = xbmc.VideoStreamDetail(width, height, 0.0, duration, codec, "", "", hdr, detail)
    except TypeError:                                   # Kodi 21: no Dolby Vision detail yet
        video = xbmc.VideoStreamDetail(width, height, 0.0, duration, codec, "", "", hdr)
    tag.addVideoStream(video)
    sound = next((name for t, name in AUDIO_CODECS if t in tags), "")
    if "atmos" in tags and sound in ("", "eac3"):
        sound = "eac3" if "ddplus" in tags else "truehd"
    channels = next((n for t, n in CHANNELS.items() if t in tags), 0)
    language = "nl" if "nl" in tags else (meta.get("lang") or "")
    if sound or channels:
        tag.addAudioStream(xbmc.AudioStreamDetail(channels, sound, language))


def extra_fanart(item, tag, meta, art):
    """More backgrounds than one: fanart1, fanart2 ... (the usual names skins read for a slideshow), and in Kodi 22
    also the list of available fanart."""
    more = [u for u in ((meta.get("gallery") or {}).get("fanart") or []) if u and u != meta.get("fanart")][:5]
    if not more:
        return
    art.update({"fanart%d" % n: url for n, url in enumerate(more, 1)})
    if hasattr(tag, "setAvailableFanart"):
        try:
            tag.setAvailableFanart([{"image": url} for url in [meta.get("fanart")] + more if url])
        except (TypeError, RuntimeError):
            pass


# TMDb's own language codes that Kodi 22 does not know (it logs an error for each): cn = Cantonese, xx = no language
LANG_FIX = {"cn": "yue", "xx": "", "sh": "hbs", "mo": "ro"}
_CREDITS = []


def _credits_known(show):
    """Lucent knows where the credits of this series begin (creditsend.py): its menu can forget that."""
    if not _CREDITS:
        import creditsend
        _CREDITS.append(util.load_json(creditsend.STORE, {}))
    return str(show) in _CREDITS[0]


TRAILERS = "plugin.video.lucent.trailers"
_HAS_TRAILERS = []


def has_trailers():
    """Lucent Trailers is installed (asked once per run: this is called for every list item)."""
    if not _HAS_TRAILERS:
        _HAS_TRAILERS.append(xbmc.getCondVisibility("System.HasAddon(%s)" % TRAILERS))
    return _HAS_TRAILERS[0]


def trailer_path(meta):
    """The trailer to play. With Lucent Trailers installed: its address (the YouTube trailer TMDb names first, then the
    next one, IMDb or a search when that one does not play); without it: the YouTube add-on, as before."""
    youtube = meta.get("trailer") or ""
    if not has_trailers() or not meta.get("tmdb") or meta.get("kind") not in ("movie", "tvshow", "season", "episode"):
        return youtube
    if not youtube and not meta.get("imdb"):
        return ""                                       # nothing on TMDb and no IMDb number: no trailer button
    params = {"tmdb": meta["tmdb"], "type": "movie" if meta["kind"] == "movie" else "tv"}
    if meta["kind"] in ("season", "episode") and meta.get("season"):
        params["season"] = meta["season"]
    video = urllib.parse.parse_qs(urllib.parse.urlparse(youtube).query).get("video_id")
    if video:
        params["video_id"] = video[0]
    if meta["kind"] == "movie" and meta.get("imdb"):
        params["imdb"] = meta["imdb"]
    return "plugin://%s/play/?%s" % (TRAILERS, urllib.parse.urlencode(params))


def art_of(meta):
    import posters
    poster = posters.poster(meta, meta.get("poster", ""))       # a poster maker's picture, when one is set up
    art = {"poster": poster, "fanart": meta.get("fanart", ""), "landscape": meta.get("fanart", ""),
           "clearlogo": meta.get("logo", ""), "thumb": meta.get("thumb") or poster}
    if meta["kind"] in ("season", "episode"):
        show_fanart = meta.get("tvshow_fanart") or meta.get("fanart", "")
        art.update({"tvshow.poster": poster, "tvshow.fanart": show_fanart, "tvshow.landscape": show_fanart,
                    "tvshow.clearlogo": meta.get("logo", "")})
    return {k: v for k, v in art.items() if v}


def fill_tag(item, meta, playcount=None, resume=None, last_played="", default_id="tmdb"):
    tag = item.getVideoInfoTag()
    kind = meta["kind"]
    tag.setMediaType({"movie": "movie", "tvshow": "tvshow", "season": "season", "episode": "episode"}[kind])
    tag.setTitle(_plain(meta.get("title")))
    if meta.get("original_title") and meta["original_title"] != meta.get("title"):
        tag.setOriginalTitle(meta["original_title"])
    language = LANG_FIX.get(meta.get("lang") or "", meta.get("lang"))
    if language and hasattr(tag, "setOriginalLanguage"):              # Kodi 22
        tag.setOriginalLanguage(language)
    tag.setPlot(_plain(meta.get("plot")))
    tag.setTagLine(_plain(meta.get("reason") or meta.get("tagline")))
    tag.setMpaa(_plain(meta.get("mpaa")))
    tag.setTrailer(_plain(trailer_path(meta)))
    if meta.get("year"):
        tag.setYear(int(meta["year"]))
    if meta.get("premiered"):
        tag.setPremiered(meta["premiered"])
    if meta.get("dateadded"):
        tag.setDateAdded(meta["dateadded"])            # when it was added to the list: 'Date added' sorting
    ratings = {}
    if meta.get("rating"):
        ratings["tmdb"] = (float(meta["rating"]), int(meta.get("votes") or 0))
    if meta.get("trakt_rating"):
        ratings["trakt"] = (float(meta["trakt_rating"]), int(meta.get("trakt_votes") or 0))
    ratings.update(meta.get("scores") or {})
    if ratings:
        tag.setRatings(ratings, "tmdb" if "tmdb" in ratings else "trakt")
    tag.setGenres(list(meta.get("genres") or []))
    tag.setStudios(list(meta.get("studios") or []))
    tag.setDirectors(list(meta.get("directors") or []))
    tag.setWriters(list(meta.get("writers") or []))
    if meta.get("cast"):
        tag.setCast([xbmc.Actor(p["name"], p.get("role") or "", order, p.get("thumb") or "") for order, p in enumerate(meta["cast"])])
    if meta.get("runtime"):
        tag.setDuration(int(meta["runtime"]) * 60)
    ids = {"tmdb": str(meta["tmdb"])}
    if meta.get("imdb"):
        ids["imdb"] = meta["imdb"]
    if meta.get("tvdb"):
        ids["tvdb"] = meta["tvdb"]
    if meta.get("tmdb_episode"):
        ids["tmdb_episode"] = meta["tmdb_episode"]
    tag.setUniqueIDs(ids, default_id if default_id in ids else "tmdb")
    if kind != "movie" and meta.get("status"):
        tag.setTvShowStatus(meta["status"])         # Ended, Continuing, Cancelled or In production
    if kind in ("season", "episode"):
        tag.setTvShowTitle(_plain(meta.get("show")))
        tag.setSeason(int(meta["season"]))
    if kind == "episode":
        tag.setEpisode(int(meta["episode"]))
    if playcount is not None:
        tag.setPlaycount(playcount)
    if resume:
        tag.setResumePoint(float(resume[0]), float(resume[1]))
    if last_played:
        tag.setLastPlayed(last_played)


def play_url(meta, **extra):
    if meta["kind"] == "movie":
        return util.url_for(action="play", type="movie", tmdb=meta["tmdb"], **extra)
    return util.url_for(action="play", type="episode", tmdb=meta["tmdb"], season=meta["season"],
                        episode=meta["episode"], **extra)


_usenet = {}


def _usenet_on():
    """Usenet set up (read once per run: a list asks it for every season)."""
    if "on" not in _usenet:
        from nzb import source as nzb_source
        _usenet["on"] = nzb_source.configured()
    return _usenet["on"]


def context(meta, watched, resumable=False):
    entries = []

    def run(label, **params):
        entries.append((label, "RunPlugin(%s)" % util.url_for(**params)))
    target = {"type": meta["kind"], "tmdb": meta["tmdb"], "season": meta.get("season"), "episode": meta.get("episode")}
    if meta["kind"] in ("movie", "episode"):
        entries.append((util.T("Bron kiezen", "Choose source"), "PlayMedia(%s)" % play_url(meta, select=1)))
        run(util.T("Klaarzetten voor vanavond", "Get ready for tonight"), action="tonight_add", **target)
        if resumable:                         # Kodi's own 'Reset resume position' cannot reach your account
            run(util.T("Hervatpunt wissen", "Clear resume point"), action="resume_forget", **target)
    run(util.T("Markeer als niet bekeken", "Mark as unwatched") if watched else
        util.T("Markeer als bekeken", "Mark as watched"), action="watched", value=0 if watched else 1, **target)
    if meta["kind"] == "season" and meta.get("season") and _usenet_on():
        run(util.T("Seizoen klaarzetten", "Get season ready"), action="season_ready", tmdb=meta["tmdb"], season=meta["season"])
    if meta["kind"] in ("tvshow", "episode", "season"):
        run(util.T("Intro vanzelf overslaan: aan/uit", "Skip intro by itself: on/off"), action="introskip", tmdb=meta["tmdb"])
        if _credits_known(meta["tmdb"]):
            run(util.T("Aftiteling vergeten", "Forget the credits"), action="credits_forget", tmdb=meta["tmdb"])
        run(util.T("Afleveringsvolgorde voor zoeken", "Order of episodes for searching"), action="episode_order", tmdb=meta["tmdb"])
        run(util.T("Serie laten vallen", "Drop this series"), action="drop_show", tmdb=meta["tmdb"])
    if meta["kind"] in ("movie", "tvshow"):
        # one window with ticks for the watchlist, the collection, your own Trakt lists and the library (issue #10)
        run(util.T("Bibliotheek en lijsten", "Library and lists"), action="lists", type=meta["kind"], tmdb=meta["tmdb"])
        run(util.T("Op kijklijst", "Add to watchlist"), action="watchlist", value=1, **target)
        run(util.T("Van kijklijst af", "Remove from watchlist"), action="watchlist", value=0, **target)
        if trailer_path(meta):
            entries.append((util.T("Trailer bekijken", "Watch trailer"), "PlayMedia(%s)" % trailer_path(meta)))
        entries.append((util.T("Acteurs", "Cast"), "RunPlugin(%s)" % util.url_for(action="cast_popup", type=meta["kind"], tmdb=meta["tmdb"])))
        entries.append((util.T("Vergelijkbare titels", "Similar titles"), "Container.Update(%s)" % util.url_for(
            action="list", name="similar", type=meta["kind"], tmdb=meta["tmdb"])))
        entries.append((util.T("Meer over hetzelfde onderwerp", "More on the same subject"), "Container.Update(%s)" % util.url_for(
            action="list", name="keyword", type=meta["kind"], tmdb=meta["tmdb"])))
        run(util.T("Recensies", "Reviews"), action="reviews", type=meta["kind"], tmdb=meta["tmdb"])
        import tmdbacct
        if tmdbacct.linked():
            run(util.T("TMDB: kijklijst, favoriet, beoordelen", "TMDB: watchlist, favourite, rating"), action="tmdb_actions", type=meta["kind"], tmdb=meta["tmdb"])
        if meta["kind"] == "tvshow":
            run(util.T("Marathonplanner", "Marathon planner"), action="marathon", tmdb=meta["tmdb"])
        import library
        if library.has(meta["kind"], meta["tmdb"]):
            run(util.T("Uit je bibliotheek halen", "Remove from your library"), action="library_remove", type=meta["kind"], tmdb=meta["tmdb"])
        else:
            run(util.T("Toevoegen aan je bibliotheek", "Add to your library"), action="library_add", type=meta["kind"], tmdb=meta["tmdb"])
        run(util.T("Beoordelen", "Rate"), action="kompas_rate", type=meta["kind"], tmdb=meta["tmdb"])
    return entries


def season_props(item, meta):
    """For the skin's posters: TMDB's finale mark (episode_type, lucent.season.finale), how many episodes this season
    has and how many aired ones come after this one (nothing when the number of episodes is not known)."""
    item.setProperty("tvshow.tmdb_id", str(meta["tmdb"]))
    kind = meta.get("episode_type") or ""
    if kind:
        item.setProperty("episode_type", kind)                     # as TMDb Helper gives it
    if kind in ("season_finale", "series_finale"):                 # only TMDB's own mark: a running season has none
        item.setProperty("lucent.season.finale", "1")
    count = int(meta.get("season_count") or 0)
    number = int(meta.get("episode") or 0)
    if not count or not number or not int(meta.get("season") or 0) or number > count:
        return
    item.setProperty("lucent.season.count", str(count))
    aired = meta.get("season_aired")
    left = (aired if aired is not None else count) - number          # only episodes that were on TV already
    if number < count and left > 0:
        item.setProperty("lucent.season.left", util.T("nog %d", "%d left") % left)       # after this one (the skin counts with it)
        item.setProperty("lucent.season.towatch", util.T("nog %d", "%d to watch") % (left + 1))   # this one included: the poster label


def title_item(meta, watched=False, resume=None, last_played="", counts=None):
    """Returns (url, ListItem, is_folder). The label is the plain title: the skin does the rest."""
    kind = meta["kind"]
    item = xbmcgui.ListItem(meta["title"], offscreen=True)
    art = art_of(meta)
    if kind == "episode":
        import posters
        picture = posters.episode_url(meta, watched)       # the poster maker's episode picture, when one is set up
        if picture:
            art["thumb"] = picture
    extra_fanart(item, item.getVideoInfoTag(), meta, art)
    item.setArt(art)
    fill_tag(item, meta, 1 if watched else 0, resume, last_played)
    stream_details(item.getVideoInfoTag(), meta)
    item.setProperty("tmdb_id", str(meta["tmdb"]))
    item.setProperty("lucent_video", "1")
    if kind in ("movie", "tvshow"):
        import library
        if library.has(kind, meta["tmdb"]):
            item.setProperty("lucent_inlibrary", "1")
    if meta.get("reason"):
        item.setProperty("kompas_reason", meta["reason"])
    if meta.get("trakt_id"):
        item.setProperty("trakt_id", meta["trakt_id"])
    if meta.get("tmdb_episode"):
        item.setProperty("tmdb_episode_id", meta["tmdb_episode"])
    if kind == "episode":
        season_props(item, meta)
        import seasonready
        if seasonready.is_ready(meta["tmdb"], meta.get("season"), meta.get("episode")):
            item.setProperty("lucent.ready", "1")          # in a season put ready: starts at once (for the skin)
    if meta.get("mdb_average"):
        item.setProperty("mdblist_score", str(int(meta["mdb_average"])))
    if counts:
        item.setProperty("TotalEpisodes", str(counts[0]))
        item.setProperty("WatchedEpisodes", str(counts[1]))
        item.setProperty("UnWatchedEpisodes", str(max(0, counts[0] - counts[1])))
    for name, value in (meta.get("props") or {}).items():     # extra properties a list adds (service page: total, date)
        item.setProperty(name, str(value))
    item.addContextMenuItems(context(meta, watched, bool(resume and resume[0])))
    if kind in ("movie", "episode"):
        item.setProperty("IsPlayable", "false" if meta.get("not_playable") else "true")
        return play_url(meta), item, False
    if kind == "tvshow":
        item.setProperty("TotalSeasons", str(len(meta.get("seasons") or [])))
        if meta.get("not_playable"):
            item.setProperty("IsPlayable", "false")             # Coming soon on a service: nothing to play yet
        return util.url_for(action="seasons", tmdb=meta["tmdb"]), item, True
    return util.url_for(action="episodes", tmdb=meta["tmdb"], season=meta["season"]), item, True


def folder(label, url, icon="DefaultFolder.png"):
    item = xbmcgui.ListItem(label, offscreen=True)
    item.setArt({"icon": icon, "thumb": icon})
    menu_look(item, url)
    return url, item, True


_MEDIA = {}


TINT = None                                     # set by router.py: the colour of the folder being listed


def _menu_media():
    if "path" not in _MEDIA:
        import xbmcvfs
        _MEDIA["path"] = os.path.join(xbmcvfs.translatePath(util.ADDON.getAddonInfo("path")), "resources", "media", "menu")
    return _MEDIA["path"]


def menu_key(url):
    """'list:continue', 'menu:movie', 'tools' ... from a plugin address (see menudata.py)."""
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    action = query.get("action", "")
    if action == "search" and query.get("query"):
        return "search"
    if action == "list" and query.get("page"):
        return "page"
    extra = query.get({"list": "name", "menu": "type", "search": "type", "traktlists": "kind", "mdblists": "kind"}.get(action, ""), "")
    return "%s:%s" % (action, extra) if extra else action


def menu_look(item, url):
    """A card in the style of Lucent's menus (icon, colour, accent line) and a short explanation for the skin."""
    import menudata
    key = menu_key(url)
    entry = menudata.MENU.get(key)
    if entry:
        icon, tint, nl, en = entry
    elif key.split(":")[0] in menudata.FALLBACK:
        (icon, tint), nl, en = menudata.FALLBACK[key.split(":")[0]], "", ""
    else:
        return
    folder_path = _menu_media()
    if TINT and TINT != tint:                   # inside a folder: the folder's colour, when that card exists
        if os.path.exists(os.path.join(folder_path, menudata.card_name(icon, TINT) + "_sq.jpg")):
            tint = TINT
        else:
            util.log("menu card missing: %s" % menudata.card_name(icon, TINT))
    name = menudata.card_name(icon, tint)
    wide, square, poster = (os.path.join(folder_path, name + end) for end in (".jpg", "_sq.jpg", "_poster.jpg"))
    item.setArt({"thumb": square, "icon": square, "poster": poster, "landscape": wide,
                 "fanart": os.path.join(folder_path, "fanart.jpg")})
    text = util.T(nl, en) if nl else ""
    if text:
        item.getVideoInfoTag().setPlot(text)
        item.setProperty("lucent.menu.info", text)


def clock(seconds):
    seconds = int(seconds)
    return "%d:%02d:%02d" % (seconds // 3600, seconds % 3600 // 60, seconds % 60)

