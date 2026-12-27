# -*- coding: utf-8 -*-
"""One front for 'the account that remembers what you watched': Trakt, Simkl, PunchPlay, MDBList, or only this device.

Everything else in the add-on talks to this file, so the rest does not care which one is used.
Floppy is separate: it only receives what you watch, next to whichever account is chosen.
"""
import time

import floppy
import mdblist
import mdbtrack
import punchplay
import simkl
import tmdb
import trakt
import users
import util


def ThreadPoolExecutor(*args, **kwargs):
    """concurrent.futures, loaded on first use: it pulls in logging, which slows every Home row's start on a small box."""
    from concurrent.futures import ThreadPoolExecutor as pool
    return pool(*args, **kwargs)


T = util.T
SEEN = "watched.json"
LISTED = "watchlist.json"
PROGRESS = "progress.json"


def choice():
    return users.tracker_choice()     # 0 Trakt, 1 Simkl, 2 only this device, 3 PunchPlay, 4 MDBList


def active():
    """The linked account module, or None when working on this device only."""
    mode = choice()
    if mode == 0 and trakt.logged_in():
        return trakt
    if mode == 1 and simkl.logged_in():
        return simkl
    if mode == 3 and punchplay.logged_in():
        return punchplay
    if mode == 4 and mdbtrack.logged_in():
        return mdbtrack
    return None


def mirrors():
    """The other accounts (Trakt, Simkl, PunchPlay, MDBList) you are also signed in to, when 'Also update your other account' is on."""
    if not util.flag("also_other"):
        return []
    main = active()
    if main is None and choice() == 2:
        return []                           # only this device: nothing goes out
    return [m for m in (trakt, simkl, punchplay, mdbtrack) if m is not main and m.logged_in()]


def _mirror(job, *args):
    """Runs job(account, *args) for the other account; its trouble never stops the main one."""
    for account in mirrors():
        try:
            job(account, *args)
        except Exception as error:      # noqa: BLE001
            util.log("%s (other account): %s" % (_label(account), type(error).__name__))


def _label(account):
    return {trakt: "Trakt", simkl: "Simkl", punchplay: "PunchPlay", mdbtrack: "MDBList"}.get(account, "")


def logged_in():
    return active() is not None


def name():
    return _label(active())


def user():
    account = active()
    return account.account().get("user", "") if account else ""


def has_lists():
    account = active()
    return bool(account and account.HAS_LISTS)


def forget_lists():
    account = active()
    if account:
        account.forget_lists()
    util.cache_drop("nextup")


# ----------------------------------------------------------------------- this device only
def _local():
    return util.load_json(SEEN, {"movies": {}, "episodes": {}})


def _aired(meta):
    if meta["kind"] == "season":
        numbers = [int(meta["season"])]
    else:
        numbers = [x["season_number"] for x in (tmdb.details("tvshow", meta["tmdb"]) or {}).get("seasons") or []]
    return [(number, e["episode_number"]) for number in numbers
            for e in tmdb.season(meta["tmdb"], number).get("episodes") or [] if tmdb.aired(e.get("air_date"))]


def mark_local(meta, watched):
    data, tmdb_id, now = _local(), str(meta["tmdb"]), time.strftime("%Y-%m-%d %H:%M:%S")
    if meta["kind"] == "movie":
        if watched:
            data["movies"][tmdb_id] = now
        else:
            data["movies"].pop(tmdb_id, None)
    else:
        pairs = [(int(meta["season"]), int(meta["episode"]))] if meta["kind"] == "episode" else _aired(meta)
        episodes = data["episodes"].setdefault(tmdb_id, {})
        for season, episode in pairs:
            key = "%d:%d" % (season, episode)
            if watched:
                episodes[key] = now
            else:
                episodes.pop(key, None)
    util.save_json(SEEN, data)


def _local_paused():
    rows = []
    for key, saved in util.load_json(PROGRESS, {}).items():
        if not saved.get("total"):
            continue
        percent, parts = saved["position"] * 100.0 / saved["total"], key.split(":")
        if parts[0] == "movie":
            rows.append({"type": "movie", "progress": percent, "at": saved.get("at", 0), "movie": {"ids": {"tmdb": int(parts[1])}}})
        else:
            rows.append({"type": "episode", "progress": percent, "at": saved.get("at", 0), "show": {"ids": {"tmdb": int(parts[1])}},
                         "episode": {"season": int(parts[2]), "number": int(parts[3])}})
    return sorted(rows, key=lambda r: r["at"], reverse=True)


def _local_next_up():
    def step(item):
        show, seen = item
        if not seen:
            return None
        season, episode = max(tuple(int(x) for x in key.split(":")) for key in seen)
        try:
            following = tmdb.next_episode(show, season, episode)
        except util.HttpError:
            return None
        return (show, following["season"], following["episode"]) if following else None
    recent = sorted(_local()["episodes"].items(), key=lambda s: max(s[1].values()) if s[1] else "", reverse=True)[:40]
    with ThreadPoolExecutor(max_workers=6) as pool:
        return [r for r in pool.map(step, recent) if r]


# ----------------------------------------------------------------------- the same questions for every account
def refresh():
    """Fetch fresh watched data. False when that failed: then nothing may be reset."""
    account = active()
    return account.refresh() if account else True


def watched_movies():
    account = active()
    return account.watched_movies() if account else _local()["movies"]


def watched_episodes():
    account = active()
    if account:
        return account.watched_episodes()
    return {show: {tuple(int(x) for x in key.split(":")): when for key, when in eps.items()} for show, eps in _local()["episodes"].items()}


def _title_key(row):
    try:
        if row.get("type") == "movie":
            return ("movie", str(row["movie"]["ids"].get("tmdb")))
        return ("episode", str(row["show"]["ids"].get("tmdb")), int(row["episode"]["season"]), int(row["episode"]["number"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _newest_first(row):
    if row.get("paused_at"):
        return str(row["paused_at"])
    try:
        return "%019.6f" % float(row.get("at") or 0)
    except (TypeError, ValueError):
        return ""


def unique(rows):
    """One row per film or episode, the newest. Trakt keeps a row per playback session, so a film started twice (or
    on two devices) came back twice: in Continue watching it stood there twice, side by side."""
    out, seen = [], set()
    for row in sorted(rows or [], key=_newest_first, reverse=True):
        key = _title_key(row)
        if key is None or key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def paused(without_dropped=False):
    """Where you stopped, one row per film or episode (the newest), newest first. without_dropped: for the rows
    Continue watching and Next up, episodes of series you dropped are left out (resume points themselves stay)."""
    account = active()
    rows = unique(account.paused() if account else _local_paused())
    if not without_dropped:
        return rows
    import dropshow
    return dropshow.keep_shows(rows, _paused_show)


def _paused_show(row):
    """The series of a paused episode (None for a film): for leaving out series you dropped."""
    if row.get("type") == "movie":
        return None
    try:
        return row["show"]["ids"].get("tmdb")
    except (KeyError, TypeError, AttributeError):
        return None


def forget_resume(meta):
    """Kodi's 'Reset resume position' on a title in the library: forget where you stopped, here and on Trakt, so the
    next library update does not put it back."""
    key = "movie:%s" % meta["tmdb"] if meta["kind"] == "movie" else "ep:%s:%s:%s" % (meta["tmdb"], meta["season"], meta["episode"])
    saved = util.load_json(PROGRESS, {})
    if saved.pop(key, None) is not None:
        util.save_json(PROGRESS, saved)
    _mirror(lambda other: other.forget_playback(meta) if hasattr(other, "forget_playback") else None)
    account = active()
    if account and hasattr(account, "forget_playback"):
        return account.forget_playback(meta)
    return False


def resume_percent(kind, tmdb_id, season=None, episode=None):
    for item in paused():
        if kind == "movie" and item.get("type") == "movie" and str(item["movie"]["ids"].get("tmdb")) == str(tmdb_id):
            return item.get("progress") or 0
        if kind == "episode" and item.get("type") == "episode" and str(item["show"]["ids"].get("tmdb")) == str(tmdb_id) \
                and item["episode"]["season"] == int(season) and item["episode"]["number"] == int(episode):
            return item.get("progress") or 0
    return 0


def next_up():
    """[(show tmdb id, season, episode)], most recent first."""
    account = active()
    import dropshow
    return dropshow.keep_shows(account.next_up() if account else _local_next_up(), lambda entry: entry[0])


def pairs(name_of_list):
    """[(kind, tmdb id)] for watchlist_movie, watchlist_tv, collection_movie or collection_tv."""
    account = active()
    if account:
        return account.pairs(name_of_list)
    if name_of_list.startswith("watchlist_"):
        wanted = "movie" if name_of_list.endswith("movie") else "tvshow"
        return [(k, i) for k, i in util.load_json(LISTED, []) if k == wanted]
    return []


def dates(name_of_list):
    """{(kind, tmdb id): when it was added} for watchlist_* or collection_*, for 'Date added' sorting. {} when unknown."""
    account = active()
    try:
        return account.dates(name_of_list) if account and hasattr(account, "dates") else {}
    except Exception as error:                  # noqa: BLE001 - only for sorting
        util.log("list dates: %s" % type(error).__name__)
        return {}


def list_dates(owner, list_id, page, size):
    account = active()
    try:
        return account.list_dates(owner, list_id, page, size) if account and hasattr(account, "list_dates") else {}
    except Exception:                           # noqa: BLE001
        return {}


def custom_lists(kind, query=None):
    account = active()
    return account.custom_lists(kind, query) if account and account.HAS_LISTS else []


def list_pairs(owner, list_id, page, size):
    account = active()
    return account.list_pairs(owner, list_id, page, size) if account and account.HAS_LISTS else []


def set_watched(meta, watched):
    account = active()
    if account:
        account.set_watched(meta, watched)
    else:
        mark_local(meta, watched)
    _mirror(lambda other: other.set_watched(meta, watched))
    import wetrakr
    wetrakr.watched(meta, watched)
    util.cache_drop("nextup")


def set_watchlist(meta, add):
    account = active()
    if account:
        account.set_watchlist(meta, add)
        return
    entry = [meta["kind"], str(meta["tmdb"])]
    listed = [e for e in util.load_json(LISTED, []) if e != entry]
    util.save_json(LISTED, ([entry] + listed) if add else listed)


def library_list(meta, add):
    """Puts one title in (or takes it out of) what the Kodi library follows: the Trakt collection (or the watchlist or
    a chosen list), the Simkl list, or this device's watchlist."""
    account = active()
    if account:
        account.library_list(meta, add)
    else:
        set_watchlist(meta, add)
    util.cache_drop("nextup")


def library_rows(kind):
    """kind: movies or shows. What belongs in the Kodi library, with title and year."""
    account = active()
    if account:
        return account.library_rows(kind)
    wanted, key = ("movie", "movie") if kind == "movies" else ("tvshow", "show")
    metas = tmdb.many([(k, i) for k, i in util.load_json(LISTED, []) if k == wanted])
    return [{key: {"title": m["title"], "year": m["year"], "ids": {"tmdb": int(m["tmdb"])}}} for m in metas]


def scrobble(state, meta, percent, position=0, total=0):
    """Your own 'counts as watched from' rules for the stop: Trakt and Simkl mark a stop from 80% as watched by
    themselves, so a stop before your point goes as a pause (only a resume point), and a stop after your point but
    below 80% goes as watched."""
    account = active()
    if account:
        sent_state, sent_percent = state, percent
        if state == "stop":
            if percent < util.watched_at():
                sent_state = "pause"
            elif percent < 80.0:
                sent_percent = 100.0
        _send(account, sent_state, meta, sent_percent, total)
        _mirror(lambda other: _send(other, sent_state, meta, sent_percent, total))
    floppy.scrobble("pause" if state == "stop" and percent < util.watched_at() else state, meta, position, total)
    import wetrakr
    wetrakr.scrobble(state, meta, percent, total)


def _send(account, state, meta, percent, total):
    """PunchPlay also wants the running time (to keep the position in seconds); Trakt and Simkl only the percent."""
    if getattr(account, "WANTS_TOTAL", False):
        account.scrobble(state, meta, percent, total=total)
    else:
        account.scrobble(state, meta, percent)


def tidy_watchlist(meta):
    """After a film or episode was watched (setting 'Tidy up the watchlist by itself'): a film leaves the watchlist,
    a series when it has ended and you saw every episode."""
    if util.setting("watchlist_tidy").lower() == "false":
        return
    import tmdb
    if meta["kind"] == "movie":
        if ("movie", str(meta["tmdb"])) in {(k, str(i)) for k, i in pairs("watchlist_movie")}:
            set_watchlist({"kind": "movie", "tmdb": str(meta["tmdb"])}, False)
            util.log("watchlist: watched film %s taken off" % meta["tmdb"])
        return
    show = str(meta["tmdb"])
    if ("tvshow", show) not in {(k, str(i)) for k, i in pairs("watchlist_tv")}:
        return
    raw = tmdb.get("tv/%s" % show, ttl=86400)
    if raw.get("status") not in ("Ended", "Canceled"):
        return
    total = sum(s.get("episode_count") or 0 for s in raw.get("seasons") or [] if s.get("season_number", 0) > 0)
    seen = watched_episodes().get(show, {})
    if total and len([k for k in seen if k[0] > 0]) >= total:
        set_watchlist({"kind": "tvshow", "tmdb": show}, False)
        util.log("watchlist: finished series %s taken off" % show)


def enrich(titles):
    """Adds Trakt and MDBList scores where those are available. A title that has had its turn is marked 'scored', so
    a Home row served from its saved copy does not look its scores up again (the copy is renewed every few hours)."""
    titles = [t for t in titles if not t.get("scored")]
    if not titles:
        return
    mdblist.enrich(titles)                  # one request for 50 titles, the Trakt score included
    if active() is trakt:
        trakt.enrich([t for t in titles if "trakt" not in (t.get("scores") or {})])
    for meta in titles:
        if meta.get("kind") in ("movie", "tvshow"):
            meta["scored"] = 1
