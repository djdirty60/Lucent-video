# -*- coding: utf-8 -*-
"""Your Trakt account: login, lists, progress and scrobbling. Tokens are never logged."""
import os
import threading
import time
import urllib.parse

import xbmc
import xbmcgui

import apikeys
import keys
import util

API = "https://api.trakt.tv/"
OAUTH = "https://auth.trakt.tv/"     # Trakt wants every oauth request on this host
FILE = "trakt.json"
HAS_LISTS = True
COLLECTIONS = {"watchlist_movie": ("sync/watchlist/movies", "movie"), "watchlist_tv": ("sync/watchlist/shows", "tvshow"),
               "collection_movie": ("sync/collection/movies", "movie"), "collection_tv": ("sync/collection/shows", "tvshow")}


def client():
    """(Client ID, secret). Lucent's own Trakt app signs in without a secret."""
    return apikeys.trakt_id(), ""


def account():
    return util.load_json(FILE, {})


def logged_in():
    """Linked with the Trakt app in use. A login made with another (older) Trakt app does not count: Trakt only
    accepts a login with the app that made it, so you link once more."""
    saved = account()
    return bool(saved.get("access_token")) and _made_with(saved) == client()[0]


def _made_with(saved):
    """The Client ID a login was made with. Logins from before 1.0.0 beta 3 do not say: they were made with the Client ID
    you filled in yourself, never with Lucent's own Trakt app."""
    cid = client()[0]
    return saved.get("client_id") or ("" if cid == keys.TRAKT_CLIENT_ID else cid)


def needs_relink():
    saved = account()
    return bool(saved.get("access_token")) and _made_with(saved) != client()[0]


def relink_notice():
    """Once per start of Kodi: the Trakt login belongs to another Trakt app, or Trakt no longer accepts it."""
    if needs_relink():
        util.notify(util.T("Koppel Trakt opnieuw: Lucent heeft een nieuwe Trakt-app", "Link Trakt again: Lucent has a new Trakt app"))
    elif account().get("expired"):
        util.notify(util.T("Trakt accepteert je oude koppeling niet meer: koppel Trakt opnieuw",
                           "Trakt no longer accepts your old link: link Trakt again"))


def _oauth_head():
    """The headers Trakt asks every app to send, also on auth.trakt.tv."""
    return {"trakt-api-version": "2", "trakt-api-key": client()[0]}


def _why(error):
    """What Trakt said, for the log: the status and its OAuth error words. Never a token or a code."""
    detail = error.detail if isinstance(error.detail, dict) else {}
    words = " ".join(str(detail.get(key, ""))[:80] for key in ("error", "error_description") if detail.get(key))
    return ("HTTP %s %s" % (error.status, words)).strip()


LOCK = "trakt_refresh.lock"


def _lock():
    """One renewal at a time for all of Kodi: a renewal code works only once at Trakt, so two rows renewing at the
    same moment would end the login. Returns (path, own mark), or None when another renewal did not finish in 15 s.
    A lock older than 90 s (more than the longest renewal) or dated in the future (the clock was set after a restart)
    was left behind and is taken over."""
    path = os.path.join(util.PROFILE, LOCK)
    os.makedirs(util.PROFILE, exist_ok=True)
    mark = "%s.%s" % (os.getpid(), threading.get_ident()) + "." + str(time.time())
    waited = 0.0
    while True:
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(handle, mark.encode("ascii"))
            os.close(handle)
            return path, mark
        except FileExistsError:
            try:
                if abs(time.time() - os.path.getmtime(path)) > 90:
                    os.replace(path, path + ".old")             # only one waiter wins this; the others wait on
                    continue
            except OSError:
                continue
        except OSError:
            return None
        if waited >= 15:
            return None
        xbmc.sleep(250)
        waited += 0.25


def _store(token):
    token["expires_at"] = time.time() + int(token.get("expires_in") or 86400)
    previous = account()
    token["user"] = previous.get("user", "")
    token["client_id"] = client()[0]                      # which Trakt app this login belongs to (the skin reads it too)
    util.save_json(FILE, token)
    return token


PAUSE = 600      # after a renewal that failed for another reason (no network, Trakt busy): wait this long


def _unlock(held):
    """Removes the lock only when it is still ours."""
    path, mark = held
    try:
        with open(path, encoding="ascii") as handle:
            if handle.read() != mark:
                return
        os.remove(path)
    except OSError:
        pass


def _refresh(used=None):
    """Renews the login once for all of Kodi. `used`: the access token the caller just saw refused; when the saved
    one is already different, another row renewed it and that one is used."""
    cid = client()[0]
    if not account().get("refresh_token"):
        return None
    held = _lock()
    if not held:
        return None
    try:
        saved = account()
        if not saved.get("refresh_token"):
            return None
        if used and saved.get("access_token") and saved["access_token"] != used:
            return saved                                         # already renewed by another row
        if not used and saved.get("expires_at", 0) - time.time() >= 3600:
            return saved
        if time.time() < saved.get("pause_until", 0):
            return None
        try:
            token, _ = util.http(OAUTH + "oauth/token", headers=_oauth_head(), data={
                "refresh_token": saved["refresh_token"], "client_id": cid,
                "redirect_uri": "urn:ietf:wg:oauth:2.0:oob", "grant_type": "refresh_token"})
        except util.HttpError as error:
            detail = error.detail if isinstance(error.detail, dict) else {}
            if error.status in (400, 401) and detail.get("error") in ("invalid_grant", "invalid_client", "unauthorized_client"):
                util.log("Trakt renewal refused (%s): link Trakt again" % _why(error))
                util.save_json(FILE, {"user": saved.get("user", ""), "client_id": saved.get("client_id", ""), "expired": True})
                util.cache_clear()
                relink_notice()
            else:
                util.log("Trakt renewal failed (%s): again in %d minutes" % (_why(error), PAUSE // 60))
                saved["pause_until"] = time.time() + PAUSE
                util.save_json(FILE, saved)
            return None
        if not isinstance(token, dict) or not token.get("access_token") or not token.get("refresh_token"):
            util.log("Trakt renewal: empty answer, again in %d minutes" % (PAUSE // 60))
            saved["pause_until"] = time.time() + PAUSE
            util.save_json(FILE, saved)
            return None
        return _store(token)
    finally:
        _unlock(held)


def _access():
    saved = account()
    if saved.get("access_token") and saved.get("expires_at", 0) - time.time() < 3600:
        return (_refresh() or saved).get("access_token")
    return saved.get("access_token")


def refresh_quietly():
    """action=trakt_refresh (the skin reads trakt.json): renews the login when less than an hour is left. No list, no
    window, nothing in the log but a failure."""
    _access()


BUSY = "trakt_busy"              # {"until": seconds}: Trakt said 'too many requests' (429); reading waits until then
BUSY_WAIT = 60                  # when Trakt does not say how long
BUSY_MAX = 300


def busy():
    """Seconds Trakt is still left alone after a 429 (0: ask away)."""
    saved = util.cache_last(BUSY)
    left = (saved.get("until") or 0) - time.time() if isinstance(saved, dict) else 0
    return left if 0 < left <= BUSY_MAX else 0         # more than the maximum: the clock was changed


def _set_busy(error):
    if busy():
        return
    wait = min(BUSY_MAX, max(5, error.wait or BUSY_WAIT))
    util.cache_set(BUSY, {"until": time.time() + wait})
    util.log("Trakt is too busy (429): left alone for %d s, the last known lists are used" % wait)


def call(path, data=None, method=None, auth=True, retry=True):
    """Returns (json, headers). Raises util.HttpError. After a 429 reading fails at once until Trakt may be asked again
    (every row asking again kept it busy); what you change yourself (watched, lists) is always tried."""
    reading = data is None and method is None
    if reading and busy():
        raise util.HttpError(429)
    cid, _ = client()
    head = {"trakt-api-version": "2", "trakt-api-key": cid}
    if auth:
        token = _access()
        if token:
            head["Authorization"] = "Bearer " + token
    try:
        return util.http(API + path, data=data, headers=head, method=method)
    except util.HttpError as error:
        if error.status == 401 and auth and retry and head.get("Authorization") and _refresh(token):
            return call(path, data, method, auth, False)
        if error.status == 429:
            wait = error.wait or 1.5
            if retry and (wait <= 2 or not reading):    # a short limit (one change per second): once more
                xbmc.sleep(int(min(wait, 5) * 1000))
                return call(path, data, method, auth, False)
            if reading:
                _set_busy(error)
        raise
    finally:
        if not reading and path.startswith("sync/history"):     # also when the answer got lost: Trakt may have done it
            _history_changed()


# Since July 2026 Trakt pages its watched lists (250 per page at most) and only gives the seasons and episodes of
# watched shows with extended=progress (100 per page at most). Without these every series looked unwatched.
WATCHED_SHOWS = "sync/watched/shows?extended=progress"
SHOWS_ONLY = "sync/watched/shows?extended=noseasons"
# Since April 2026 the watchlist, collection and list items also give only 100 without paging (Trakt discussion #681).
PAGED = {"sync/watched/movies": 250, WATCHED_SHOWS: 100, SHOWS_ONLY: 250, "sync/playback": 250,
         "sync/watchlist/movies": 250, "sync/watchlist/shows": 250, "sync/collection/movies": 250, "sync/collection/shows": 250}


# 1.0.47: your watched history is many pages (9 requests with 1700 films and 130 series). Trakt says in one request when
# something was last watched: the same as at the last copy = the copy is still right.
MARK_OF = {"sync/watched/movies": "movies", WATCHED_SHOWS: "episodes", SHOWS_ONLY: "episodes"}
MARKS = "traktmarks"
ACTIVITIES = "traktactivities"
CHANGED = "traktchanged"        # when you last changed your history from here
SURE_FOR = 6 * 3600             # at least this often everything is read again (something taken out of your history elsewhere)


def _mark(path):
    """When Trakt last saw something watched of this kind, or None. One request for all rows that load together."""
    data = util.cache_get(ACTIVITIES, 30)
    if data is None:
        try:
            data = call("sync/last_activities")[0]
        except util.HttpError as error:
            if error.status != 429:
                util.log("Trakt last activities: %s" % error)
            data = {}                           # not asked again for every row
        util.cache_set(ACTIVITIES, data)
    part = data.get(MARK_OF[path]) if isinstance(data, dict) else None
    return part.get("watched_at") if isinstance(part, dict) else None


def _marks():
    saved = util.cache_last(MARKS)
    return saved if isinstance(saved, dict) else {}


def _unchanged(path, mark):
    """The last copy when nothing was watched since, else None."""
    row = _marks().get(path) or {}
    if not mark or row.get("mark") != mark or not 0 <= time.time() - row.get("full", 0) < SURE_FOR:
        return None
    last = util.cache_last("trakt" + path)
    if last is not None:
        util.cache_renew("trakt" + path)
    return last


def _history_changed():
    """You changed your history from here: read it again in full, whatever last_activities says."""
    util.cache_set(CHANGED, time.time())
    util.cache_drop(MARKS)
    util.cache_drop(ACTIVITIES)


def cached(path, ttl=300):
    """A Trakt answer kept for a few minutes. Watched lists and playback are read page by page: Trakt gives at
    most 100 items per request, so with only the first page most of your history was missing."""
    value = util.cache_get("trakt" + path, ttl)
    if value is None:
        mark = _mark(path) if ttl and path in MARK_OF else None     # asked before the pages: never newer than the copy
        changed = util.cache_last(CHANGED) if mark else None
        value = _unchanged(path, mark)
        if value is not None:
            return value
        try:
            value = all_pages(path, limit=PAGED[path]) if path in PAGED else call(path)[0]
        except util.HttpError as error:
            last = util.cache_last("trakt" + path) if error.status == 429 and ttl else None
            if last is None:
                raise
            return last                          # Trakt is too busy: what it said last time, so nothing disappears
        util.cache_set("trakt" + path, value)
        if mark and util.cache_last(CHANGED) == changed:        # changed while reading: this copy may miss it
            util.cache_set(MARKS, dict(_marks(), **{path: {"mark": mark, "full": time.time()}}))
    return value


def refresh():
    forget_lists()
    try:
        cached("sync/watched/movies", 0)
        cached(WATCHED_SHOWS, 0)
        cached("sync/playback", 0)
        return True
    except util.HttpError as error:
        util.log("Trakt refresh: %s" % error)
        return False


def pairs_from(data):
    out = []
    for row in data or []:
        kind = row.get("type") or ("movie" if "movie" in row else "show")
        tmdb_id = (row.get(kind) or {}).get("ids", {}).get("tmdb")
        if tmdb_id and kind in ("movie", "show"):
            out.append(("movie" if kind == "movie" else "tvshow", tmdb_id))
    return out


def pairs(name):
    return pairs_from(cached(COLLECTIONS[name][0]))


def dates_from(data):
    """{(kind, tmdb id): when it was added} from Trakt rows (listed_at, collected_at or last_collected_at)."""
    out = {}
    for row in data or []:
        kind = row.get("type") or ("movie" if "movie" in row else "show")
        tmdb_id = (row.get(kind) or {}).get("ids", {}).get("tmdb")
        when = row.get("listed_at") or row.get("collected_at") or row.get("last_collected_at")
        if tmdb_id and when and kind in ("movie", "show"):
            out[("movie" if kind == "movie" else "tvshow", tmdb_id)] = when
    return out


def dates(name):
    return dates_from(cached(COLLECTIONS[name][0]))


def list_dates(owner, list_id, page, size):
    return dates_from(cached("users/%s/lists/%s/items/movie,show?limit=%d&page=%d" % (owner, list_id, size, page), 900))


def custom_lists(kind, query=None):
    """[(owner, id, name)]. kind: mine, liked, trending, popular or search."""
    if kind == "mine":
        return [("me", i["ids"]["trakt"], i["name"]) for i in cached("users/me/lists", 900)]
    if kind == "liked":
        path = "users/likes/lists?limit=100"
    elif kind == "search":
        path = "search/list?" + urllib.parse.urlencode({"query": query or "", "limit": 50})
    else:
        path = "lists/%s?limit=50" % ("popular" if kind == "popular" else "trending")
    rows = []
    for row in cached(path, 900) or []:
        entry = row.get("list") or {}
        owner = ((entry.get("user") or {}).get("ids") or {}).get("slug")
        if owner and (entry.get("ids") or {}).get("trakt") and entry.get("privacy", "public") == "public" or kind == "liked" and owner:
            rows.append((owner, entry["ids"]["trakt"], entry["name"]))
    return rows


LIST_ORDERS = "trakt_list_order.json"       # {"owner/list id": order}: the order you chose per list


def list_rows(owner, list_id):
    """Every item of a list (all pages), kept 15 minutes: needed to put the whole list in another order."""
    key = "traktlistall%s/%s" % (owner, list_id)
    rows = util.cache_get(key, 900)
    if rows is None:
        rows = all_pages("users/%s/lists/%s/items/movie,show" % (owner, list_id), limit=250)
        util.cache_set(key, rows)
    return rows


def _row_entry(row):
    kind = row.get("type") or ("movie" if "movie" in row else "show")
    return row.get(kind) or {}


def _title_key(title):
    text = str(title or "").lower().strip()
    for article in ("the ", "a ", "an "):
        if text.startswith(article):
            return text[len(article):]
    return text


SORTS = {
    "added_new": lambda rows: sorted(rows, key=lambda r: str(r.get("listed_at") or ""), reverse=True),
    "added_old": lambda rows: sorted(rows, key=lambda r: str(r.get("listed_at") or "")),
    "title": lambda rows: sorted(rows, key=lambda r: _title_key(_row_entry(r).get("title"))),
    "year_new": lambda rows: sorted(rows, key=lambda r: int(_row_entry(r).get("year") or 0), reverse=True),
    "year_old": lambda rows: sorted(rows, key=lambda r: int(_row_entry(r).get("year") or 9999)),
}


def list_order(owner, list_id):
    return util.load_json(LIST_ORDERS, {}).get("%s/%s" % (owner, list_id), "own")


def set_list_order(owner, list_id, order):
    saved = util.load_json(LIST_ORDERS, {})
    if order == "own":
        saved.pop("%s/%s" % (owner, list_id), None)
    else:
        saved["%s/%s" % (owner, list_id)] = order
    util.save_json(LIST_ORDERS, saved)


def sorted_list(owner, list_id, page, size):
    """(pairs, dates, more) of one page of a list in the order you chose for it (Trakt's own order: None)."""
    order = list_order(owner, list_id)
    if order not in SORTS and size <= 100:
        return None                             # Trakt's own order in pages Trakt itself can give
    rows = list_rows(owner, list_id) or []
    if order in SORTS:
        rows = SORTS[order](rows)
    part = rows[(page - 1) * size:page * size]
    return pairs_from(part), dates_from(part), len(rows) > page * size


def list_pairs(owner, list_id, page, size):
    return pairs_from(cached("users/%s/lists/%s/items/movie,show?limit=%d&page=%d" % (owner, list_id, size, page), 900))


NEXT = "traktnextlast"
def _recent_shows():
    return sorted(cached(SHOWS_ONLY), key=lambda s: s.get("last_watched_at") or "", reverse=True)[:40]


UP_NEXT = "sync/progress/up_next?page=1&limit=100"


def next_up():
    """[(show tmdb id, season, episode)], the series you watched last first. One request (sync/progress/up_next) (and one for
    the series you watched) instead of one per series: Trakt allows 500 per 5 minutes, for all your devices together. When that one gives nothing
    usable, the old way."""
    try:
        rows = call(UP_NEXT)[0]
    except util.HttpError as error:
        if error.status == 429:                 # too busy: the next episodes Trakt gave last time
            last = util.cache_last(NEXT)
            if isinstance(last, dict) and last:
                return [(int(show), found[0], found[1]) for show, found in last.items() if found]
            raise
        util.log("Trakt up next: %s, asked per series" % error)
        rows = None
    found = []
    for row in rows if isinstance(rows, list) else []:
        try:
            show, progress = row["show"]["ids"].get("tmdb"), row["progress"]
            following = progress.get("next_episode")
            if show and following and int(following["season"]) > 0:
                found.append((progress.get("last_watched_at") or "", show, int(following["season"]), int(following["number"])))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    if not found:
        return _next_up_per_show()
    try:                                        # as before: only the 40 series you watched last, not those of years ago
        recent = {str(show["show"]["ids"].get("tmdb")) for show in _recent_shows()}
        found = [entry for entry in found if str(entry[1]) in recent]
    except (util.HttpError, KeyError, TypeError):
        pass
    found.sort(key=lambda entry: entry[0], reverse=True)
    out = [entry[1:] for entry in found[:40]]
    util.cache_set(NEXT, {str(show): [season, episode] for show, season, episode in out})
    return out


def _next_up_per_show():
    from concurrent.futures import ThreadPoolExecutor
    shows = _recent_shows()

    last = util.cache_last(NEXT)
    last = last if isinstance(last, dict) else {}
    known = {}                                  # {tmdb id: [season, episode], or None when there is no next one}

    def load(row):
        ids = row["show"]["ids"]
        if not ids.get("tmdb"):
            return None
        key = str(ids["tmdb"])
        try:
            following = (call("shows/%s/progress/watched?hidden=false&specials=false" % ids["trakt"])[0] or {}).get("next_episode")
            known[key] = [following["season"], following["number"]] if following else None
        except util.HttpError as error:
            if error.status == 429 and key in last:     # too busy: the next episode Trakt gave last time
                known[key] = last[key]
        return (ids["tmdb"], known[key][0], known[key][1]) if known.get(key) else None
    with ThreadPoolExecutor(max_workers=6) as pool:
        out = [r for r in pool.map(load, shows) if r]
    if known:
        util.cache_set(NEXT, known)
    return out


def all_pages(path, limit=250):
    """Every page of a paged Trakt answer, so there is no limit of 100. A failure reaches the caller."""
    join = "&" if "?" in path else "?"
    out, page = [], 1
    while True:
        data, head = call("%s%spage=%d&limit=%d" % (path, join, page, limit))
        out += data or []
        head = {k.lower(): v for k, v in (head or {}).items()}
        try:
            pages = int(head.get("x-pagination-page-count") or 1)
        except ValueError:
            pages = 1
        if page >= pages or not data or page >= 400:
            return out
        page += 1


LIBRARY = "library_sources.json"


def library_sources():
    """What the Kodi library follows: the collection, the watchlist and/or chosen lists."""
    saved = util.load_json(LIBRARY, {})
    return {"collection": saved.get("collection", True), "watchlist": bool(saved.get("watchlist")),
            "lists": [entry for entry in saved.get("lists") or [] if len(entry) == 3]}


def library_rows(kind):
    """Everything the library follows, without any limit. A failure reaches the caller: then nothing gets removed."""
    key = "movie" if kind == "movies" else "show"
    chosen = library_sources()
    paths = []
    if chosen["collection"]:
        paths.append("sync/collection/%s" % kind)
    if chosen["watchlist"]:
        paths.append("sync/watchlist/%s" % kind)
    paths += ["users/%s/lists/%s/items/%s" % (owner, list_id, key) for owner, list_id, _name in chosen["lists"]]
    out, seen = [], set()
    for path in paths:
        for row in all_pages(path):
            item = row.get(key) or {}
            tmdb_id = (item.get("ids") or {}).get("tmdb")
            if not tmdb_id or tmdb_id in seen:
                continue
            seen.add(tmdb_id)
            row.setdefault("collected_at", row.get("listed_at"))
            out.append(row)
    return out


def library_list(meta, add):
    key = "movies" if meta["kind"] == "movie" else "shows"
    body = {key: [{"ids": {"tmdb": int(meta["tmdb"])}}]}
    chosen = library_sources()
    end = "" if add else "/remove"
    done = False
    if chosen["collection"]:
        call("sync/collection" + end, data=body)
        done = True
    if chosen["watchlist"] and not (add and done):
        call("sync/watchlist" + end, data=body)
        done = True
    for owner, list_id, _name in chosen["lists"]:
        if add and done:
            break
        if str(owner) in ("me", account().get("user", "")):
            call("users/me/lists/%s/items%s" % (list_id, end), data=body)
            done = True
    if add and not done:                 # the library follows nothing you can add to: use the collection
        call("sync/collection", data=body)
    forget_lists()


def choose_library():
    """A simple tick list: which Trakt parts the Kodi library follows."""
    chosen = library_sources()
    try:
        lists = [(o, i, n) for o, i, n in custom_lists("mine")] + [(o, i, n) for o, i, n in custom_lists("liked")]
    except util.HttpError:
        lists = []
    names = [util.T("Collectie", "Collection"), "Watchlist"] + [n if o == "me" else "%s (%s)" % (n, o) for o, i, n in lists]
    picked = [i for i, on in enumerate((chosen["collection"], chosen["watchlist"])) if on]
    keep = {(str(o), str(i)) for o, i, _n in chosen["lists"]}
    picked += [2 + number for number, (o, i, _n) in enumerate(lists) if (str(o), str(i)) in keep]
    answer = xbmcgui.Dialog().multiselect(util.T("Wat komt in de bibliotheek?", "What goes in the library?"), names, preselect=picked)
    if answer is None:
        return False
    util.save_json(LIBRARY, {"collection": 0 in answer, "watchlist": 1 in answer,
                             "lists": [list(lists[n - 2]) for n in answer if n >= 2]})
    return True


def login():
    import dialogs
    import threading
    cid = client()[0]
    if not cid:
        xbmcgui.Dialog().ok("Lucent", util.T("Vul eerst de Trakt Client ID in bij de instellingen.",
                                             "Enter the Trakt Client ID in the settings first."))
        return False
    try:
        code, _ = util.http(OAUTH + "oauth/device/code", headers=_oauth_head(), data={"client_id": cid})
    except util.HttpError as error:
        util.log("Trakt link: no code (%s)" % _why(error))
        util.notify(util.T("Trakt is niet bereikbaar", "Trakt cannot be reached"))
        return False
    util.log("Trakt link: code received, asking every %ss" % code.get("interval"))
    dialog, picture = dialogs.link_dialog("Trakt", code["verification_url"], code["user_code"])
    state = {"open": True, "linked": False, "error": None}

    def poll():
        interval, started = int(code["interval"]), time.time()
        monitor = xbmc.Monitor()
        while state["open"] and time.time() - started < int(code["expires_in"]):
            if monitor.waitForAbort(interval):
                break
            try:
                token, _ = util.http(OAUTH + "oauth/device/token", headers=_oauth_head(),
                                     data={"code": code["device_code"], "client_id": cid})
            except util.HttpError as error:
                kind = error.detail.get("error") if isinstance(error.detail, dict) else None
                if error.status == 429 or kind == "slow_down":           # asking too fast
                    interval += 1
                    continue
                if error.status == 400 and kind in (None, "", "authorization_pending"):     # not entered yet
                    continue
                if not isinstance(error.status, int) or error.status >= 500:    # network hiccup or Trakt busy
                    util.log("Trakt link: asking again (%s)" % _why(error))
                    continue
                if kind == "expired_token":
                    error.status = 410
                elif kind == "access_denied":
                    error.status = 418
                util.log("Trakt link: stopped (%s)" % _why(error))
                state["error"] = error.status
                break
            if not isinstance(token, dict) or not token.get("access_token"):
                util.log("Trakt link: empty answer")
                state["error"] = "-"
                break
            _store(token)
            state["linked"] = True
            util.log("Trakt link: linked")
            break
        else:
            if state["open"]:
                util.log("Trakt link: the code expired")
                state["error"] = 410
        if state["open"]:
            state["open"] = False
            dialog.close()

    worker = threading.Thread(target=poll, daemon=True)
    worker.start()
    dialog.doModal()
    state["open"] = False
    worker.join(timeout=20)
    # no 'del dialog' here: the waiting thread may still close it a moment later; it is freed when both are done
    try:
        os.remove(picture)
    except OSError:
        pass
    if state["linked"]:
        try:
            saved = account()
            saved["user"] = (call("users/me")[0] or {}).get("username", "")
            util.save_json(FILE, saved)
        except util.HttpError:
            pass
        util.cache_clear()
        util.notify(util.T("Trakt is gekoppeld", "Trakt is linked"))
    elif state["error"]:
        reasons = {
            404: util.T("Trakt kent deze code niet. Probeer het opnieuw.", "Trakt does not know this code. Try again."),
            409: util.T("Deze code is al gebruikt. Probeer het opnieuw.", "This code was already used. Try again."),
            410: util.T("De code is verlopen. Probeer het opnieuw.", "The code expired. Try again."),
            418: util.T("Trakt weigerde de koppeling. Keurde je goed met een ander Trakt-account, of drukte je op weigeren?",
                        "Trakt refused the link. Did you approve with another Trakt account, or press deny?")}
        text = reasons.get(state["error"], util.T("Trakt gaf fout %s. Probeer het later opnieuw.",
                                                  "Trakt gave error %s. Try again later.") % state["error"])
        xbmcgui.Dialog().ok(util.T("Trakt koppelen", "Link Trakt"), text)
    return state["linked"]


def logout():
    util.save_json(FILE, {})
    util.cache_clear()
    util.notify(util.T("Trakt is losgekoppeld", "Trakt is unlinked"))


def ids_body(meta):
    """The body naming a film or episode for Trakt."""
    if meta.get("kind") == "movie" or meta.get("type") == "movie":
        return {"movie": {"ids": {"tmdb": int(meta["tmdb"])}}}
    return {"show": {"ids": {"tmdb": int(meta["tmdb"])}},
            "episode": {"season": int(meta["season"]), "number": int(meta["episode"])}}


def scrobble(state, meta, percent):
    if not logged_in():
        return
    body = ids_body(meta)
    body["progress"] = round(float(percent), 2)
    try:
        call("scrobble/" + state, data=body)
    except util.HttpError as error:
        util.log("scrobble %s: %s" % (state, error))


def forget_lists():
    for path in ("sync/watched/movies", WATCHED_SHOWS, SHOWS_ONLY, "sync/playback", "sync/watchlist/movies",
                 "sync/watchlist/shows", "sync/collection/movies", "sync/collection/shows"):
        util.cache_old("trakt" + path)          # asked again; the last copy stays for when Trakt is too busy
    util.cache_drop(ACTIVITIES)
    util.cache_drop("nextup")


def _stamp(text):
    return str(text or "").replace("T", " ")[:19]


def watched_movies():
    """{tmdb id: when watched}"""
    if not logged_in():
        return {}
    try:
        return {str(i["movie"]["ids"].get("tmdb")): _stamp(i.get("last_watched_at")) for i in cached("sync/watched/movies")}
    except util.HttpError:
        return {}


def watched_episodes():
    """{show tmdb id: {(season, episode): when watched}}"""
    if not logged_in():
        return {}
    try:
        data = cached(WATCHED_SHOWS)
    except util.HttpError:
        return {}
    return {str(i["show"]["ids"].get("tmdb")): {(s["number"], e["number"]): _stamp(e.get("last_watched_at"))
                                                 for s in i.get("seasons") or [] for e in s.get("episodes") or []
                                                 if e.get("completed", True) or e.get("plays")} for i in data}


def paused():
    if not logged_in():
        return []
    try:
        return cached("sync/playback", ttl=60) or []
    except util.HttpError:
        return []


def resume_percent(kind, tmdb, season=None, episode=None):
    for item in paused():
        if kind == "movie" and item.get("type") == "movie" and str(item["movie"]["ids"].get("tmdb")) == str(tmdb):
            return item.get("progress") or 0
        if kind == "episode" and item.get("type") == "episode" and str(item["show"]["ids"].get("tmdb")) == str(tmdb) \
                and item["episode"]["season"] == int(season) and item["episode"]["number"] == int(episode):
            return item.get("progress") or 0
    return 0


def forget_playback(meta):
    """Removes the 'stopped here' point of this film or episode from your account (Kodi's 'Reset resume position')."""
    removed = False
    for item in cached("sync/playback", 0) or []:
        if meta["kind"] == "movie" and item.get("type") == "movie" and str(item["movie"]["ids"].get("tmdb")) == str(meta["tmdb"]) \
                or meta["kind"] == "episode" and item.get("type") == "episode" and str(item["show"]["ids"].get("tmdb")) == str(meta["tmdb"]) \
                and item["episode"]["season"] == int(meta["season"]) and item["episode"]["number"] == int(meta["episode"]):
            call("sync/playback/%s" % item["id"], method="DELETE")
            removed = True
    util.cache_drop("trakt" + "sync/playback")
    return removed


def set_watched(meta, watched):
    show = {"ids": {"tmdb": int(meta["tmdb"])}}
    if meta["kind"] == "movie":
        body = {"movies": [{"ids": {"tmdb": int(meta["tmdb"])}}]}
    elif meta["kind"] == "tvshow":
        body = {"shows": [show]}
    elif meta["kind"] == "season":
        body = {"shows": [dict(show, seasons=[{"number": int(meta["season"])}])]}
    else:
        body = {"shows": [dict(show, seasons=[{"number": int(meta["season"]), "episodes": [{"number": int(meta["episode"])}]}])]}
    call("sync/history" + ("" if watched else "/remove"), data=body)
    forget_lists()
    return None


def set_watchlist(meta, add):
    key = "movies" if meta["kind"] == "movie" else "shows"
    call("sync/watchlist" + ("" if add else "/remove"), data={key: [{"ids": {"tmdb": int(meta["tmdb"])}}]})
    forget_lists()


def _enrich_one(meta):
    kind = "movie" if meta["kind"] == "movie" else "show"
    path = "search/tmdb/%s?type=%s&extended=full" % (meta["tmdb"], kind)
    try:
        rows = cached(path, 7 * 86400) if client()[0] else []
    except util.HttpError:
        return
    if rows:
        entry = rows[0].get(kind) or {}
        meta["trakt_rating"], meta["trakt_votes"] = entry.get("rating") or 0, entry.get("votes") or 0
        meta["trakt_id"] = str((entry.get("ids") or {}).get("trakt") or "")


def season_texts(tmdb_id, season):
    """{episode number: (title, description)} of one season on Trakt (works without signing in), for episodes TMDB
    only knows as 'Episode 7'. Empty when Trakt does not answer."""
    if not client()[0]:
        return {}
    try:
        found = cached("search/tmdb/%s?type=show" % tmdb_id, 7 * 86400) or []
        trakt_id = ((found[0].get("show") or {}).get("ids") or {}).get("trakt") if found else None
        if not trakt_id:
            return {}
        language = "nl" if util.NL else ""          # like Seren: Trakt's translation in your language, else English
        rows = cached("shows/%s/seasons/%s?extended=full%s" % (trakt_id, int(season), "&translations=" + language if language else ""),
                      12 * 3600) or []
    except (util.HttpError, ValueError, TypeError, AttributeError) as error:
        util.log("Trakt episode titles: %s" % type(error).__name__)
        return {}
    out = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        mine = next((t for t in row.get("translations") or [] if isinstance(t, dict) and t.get("language") == language), {})
        out[row.get("number")] = (mine.get("title") or row.get("title") or "", mine.get("overview") or row.get("overview") or "")
    return out


def enrich(titles):
    """Adds the Trakt score and id to films and series."""
    from concurrent.futures import ThreadPoolExecutor
    targets = [t for t in titles if t["kind"] in ("movie", "tvshow")]
    if targets:
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(_enrich_one, targets))
