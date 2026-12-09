# -*- coding: utf-8 -*-
"""MediUX (1.0.30): its fan-made poster and background sets for 'Choose art' in your Kodi library.

The new MediUX API (api.mediux.io, the same one MediUX's own app AURA uses) gives the sets of a film, series or
collection without any key: GET /movies|shows|collections/<TMDB id>/sets, then each set. The pictures are public at
img.mediux.io. Signing in is only for your own account: with the code on the TV (approve at mediux.io/link) Lucent
reads which creators you follow (their sets first) and which you hid (left out).

MediUX's wishes are kept: the app's name in the User-Agent, every title asked once a week (kept in Lucent's cache),
and when MediUX says 'slow down' (429) Lucent leaves MediUX alone for a while."""
import os
import threading
import time

import xbmc

import util

CLIENT_ID = "YyfTsSNhktPnlIjVMdGDDLgEQQDsfDej"   # MediUX app 'Lucent Video': a client id is not secret (MediUX)
API = "https://api.mediux.io"
IMG = "https://img.mediux.io"
SCOPES = "relationships:read offline_access"
FILE = "mediux.json"
KEEP = 7 * 86400                 # a title's sets: once a week
CREATORS_KEEP = 86400            # who you follow / hid: once a day
SETS_PER_TITLE = 8               # the most interesting sets of a title (followed first, then most downloaded)
PAUSE = 300                      # after 'slow down' without a time: 5 minutes without MediUX
_pause = {"until": 0.0}
_lock = threading.Lock()


def agent():
    return "lucent-video/%s" % util.ADDON.getAddonInfo("version")


def on():
    """MediUX pictures wanted (Settings > Lists > Posters). The old personal key is not needed any more: who had one,
    gets MediUX switched on once and the old key is forgotten."""
    if util.setting("mediux_key") and not util.flag("mediux_moved"):
        util.ADDON.setSetting("mediux_on", "true")
        util.ADDON.setSetting("mediux_key", "")
        util.ADDON.setSetting("mediux_moved", "true")
    return util.flag("mediux_on")


def image(asset_id):
    """A picture's public address (JPG: every Kodi shows it)."""
    return "%s/assets/jpg/%s.jpg" % (IMG, asset_id)


# ----------------------------------------------------------------------------------------------------- requests
def _paused():
    return time.time() < _pause["until"]


def _slow_down(error):
    wait = PAUSE
    try:
        wait = max(5, int((error.detail or {}).get("retryAfter") or (error.detail or {}).get("retry_after") or PAUSE))
    except (TypeError, ValueError):
        pass
    _pause["until"] = time.time() + wait
    util.log("mediux: asked to slow down, MediUX left alone for %d s" % wait)


def get(path, token=None):
    """The 'data' of an API answer. util.HttpError when MediUX does not answer (429: MediUX is paused)."""
    if _paused():
        raise util.HttpError(429)
    head = {"User-Agent": agent(), "Accept": "application/json"}
    if token:
        head["Authorization"] = "Bearer " + token
    try:
        body, _ = util.http(API + path, headers=head, timeout=15)
    except util.HttpError as error:
        if error.status in (429, 503):
            _slow_down(error)
        raise
    return (body or {}).get("data"), (body or {}).get("meta") or {}


def _auth(path, form):
    """A sign-in call (form post). Its error answer ('authorization_pending' …) is returned, not raised."""
    try:
        body, _ = util.http(API + path, form=form, headers={"User-Agent": agent()}, timeout=20)
        return body or {}
    except util.HttpError as error:
        if isinstance(error.detail, dict) and error.detail.get("error"):
            return error.detail
        raise


# ----------------------------------------------------------------------------------------------------- account
def account():
    return util.load_json(FILE, {})


def linked():
    return bool(account().get("refresh_token") or account().get("access_token"))


def _store(token, user=None):
    saved = account()
    saved.update({"access_token": token.get("access_token", ""),
                  "refresh_token": token.get("refresh_token") or saved.get("refresh_token", ""),
                  "expires_at": time.time() + int(token.get("expires_in") or 3600)})
    if user is not None:
        saved["user"] = user
    util.save_json(FILE, saved)
    return saved


def _token():
    """A working access token, refreshed when it runs out ('' when not signed in). MediUX gives a new refresh token
    with each refresh and signs out when an old one is used again, so one refresh at a time."""
    with _lock:
        saved = account()
        if not saved.get("refresh_token"):
            return saved.get("access_token", "")
        if saved.get("access_token") and time.time() < float(saved.get("expires_at") or 0) - 120:
            return saved["access_token"]
        token = _auth("/api/auth/oauth2/token", {"grant_type": "refresh_token", "refresh_token": saved["refresh_token"],
                                                 "client_id": CLIENT_ID, "resource": API})
        if token.get("error") in ("invalid_grant", "invalid_client"):
            util.log("mediux: the sign-in ran out, sign in again")
            util.save_json(FILE, {})
            _show_user("")
            return ""
        if not token.get("access_token"):
            return ""
        return _store(token)["access_token"]


def _show_user(name):
    if util.setting("mediux_user") != name:
        util.ADDON.setSetting("mediux_user", name)


def login():
    import dialogs
    try:
        code = _auth("/api/auth/device/code", {"client_id": CLIENT_ID, "scope": SCOPES, "resource": API})
    except util.HttpError:
        util.notify(util.T("MediUX is niet bereikbaar", "MediUX cannot be reached"))
        return False
    if not code.get("device_code") or not code.get("user_code"):
        util.log("mediux: no sign-in code (%s)" % (code.get("error") or "empty answer"))
        util.notify(util.T("MediUX gaf geen code", "MediUX gave no code"))
        return False
    dialog, picture = dialogs.link_dialog("MediUX", code.get("verification_uri") or "https://mediux.io/link",
                                          code["user_code"], code.get("verification_uri_complete"))
    state = {"open": True, "token": None, "why": ""}

    def poll():
        interval, started = max(5, int(code.get("interval") or 5)), time.time()
        monitor = xbmc.Monitor()
        while state["open"] and time.time() - started < int(code.get("expires_in") or 900):
            if monitor.waitForAbort(interval):
                break
            try:
                token = _auth("/api/auth/oauth2/token", {"grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                                                         "device_code": code["device_code"], "client_id": CLIENT_ID,
                                                         "resource": API})
            except util.HttpError:
                continue                    # did not reach MediUX: try again
            reason = token.get("error")
            if reason == "authorization_pending":
                continue
            if reason == "slow_down":
                interval += 5
                continue
            if reason or not token.get("access_token"):
                state["why"] = reason or "no token"
                break
            state["token"] = token
            break
        if state["open"]:
            state["open"] = False
            dialog.close()

    worker = threading.Thread(target=poll, daemon=True)
    worker.start()
    dialog.doModal()
    state["open"] = False
    worker.join(timeout=20)
    try:
        os.remove(picture)
    except OSError:
        pass
    if not state["token"]:
        if state["why"]:
            util.log("mediux: sign-in not finished (%s)" % state["why"])
        return False
    name = ""
    try:
        me, _ = get("/account", state["token"]["access_token"])
        name = (me or {}).get("username") or ""
    except util.HttpError:
        pass
    _store(state["token"], name)
    _show_user(name or "MediUX")
    util.cache_set("mediux:creators", None)     # who you follow: read again
    util.notify(util.T("MediUX is gekoppeld", "MediUX is linked"))
    return True


def logout():
    saved = account()
    if saved.get("refresh_token"):
        try:
            _auth("/api/auth/oauth2/revoke", {"token": saved["refresh_token"], "token_type_hint": "refresh_token",
                                              "client_id": CLIENT_ID})
        except util.HttpError:
            pass
    util.save_json(FILE, {})
    _show_user("")
    util.cache_set("mediux:creators", None)     # who you follow: read again
    util.notify(util.T("MediUX is ontkoppeld", "MediUX is unlinked"))
    return True


def creators():
    """({followed usernames}, {hidden usernames}), lower case; empty without a sign-in. Once a day."""
    if not linked():
        return set(), set()
    hit = util.cache_get("mediux:creators", CREATORS_KEEP)
    if hit is None:
        follow, hide, after = [], [], ""
        try:
            token = _token()
            for _page in range(20):
                if not token:
                    break
                rows, meta = get("/relationships?limit=100" + ("&after=" + after if after else ""), token)
                for row in rows or []:
                    name = str(((row or {}).get("target") or {}).get("username") or "").lower()
                    if name:
                        (follow if row.get("kind") == "follow" else hide if row.get("kind") == "hide" else []).append(name)
                after = meta.get("nextCursor") or ""
                if not after or not rows:
                    break
        except util.HttpError as error:
            util.log("mediux: followed creators not read (%s)" % error.status)
            return set(), set()
        hit = {"follow": follow, "hide": hide}
        util.cache_set("mediux:creators", hit)
    return set(hit.get("follow") or []), set(hit.get("hide") or [])


# ----------------------------------------------------------------------------------------------------- sets
FAMILY = {"movie": ("movies", "movie-set", "movie"), "tv": ("shows", "show-set", "show"),
          "set": ("collections", "collection-set", "collection")}


def sets(kind, tmdb_id):
    """{'poster': [...], 'fanart': [...], 'season': {'1': [...]}} for a film ('movie'), series ('tv') or collection
    ('set') by TMDB id: sets of creators you follow first, then the most downloaded; hidden creators left out."""
    family, set_family, field = FAMILY[kind]
    summaries, _ = get("/%s/%s/sets" % (family, tmdb_id))
    follow, hide = creators()

    def who(row):
        return str(((row or {}).get("creator") or {}).get("username") or "").lower()
    rows = [r for r in summaries or [] if isinstance(r, dict) and r.get("id") and who(r) not in hide]
    rows.sort(key=lambda r: (who(r) not in follow, -int(r.get("downloadCount") or 0)))
    out, seasons = {"poster": [], "fanart": []}, {}
    for row in rows[:SETS_PER_TITLE]:
        try:
            body, _ = get("/%s/%s" % (set_family, row["id"]))
        except util.HttpError as error:
            if error.status in (404, 410):
                continue
            raise
        entity = (body or {}).get(field) or {}
        for art, key in (("poster", "poster"), ("fanart", "backdrop")):
            asset = (entity.get(key) or {}).get("id")
            if asset:
                out[art].append(image(asset))
        for season in entity.get("seasons") or []:
            asset = (season.get("poster") or {}).get("id")
            if asset and season.get("seasonNumber") is not None:
                seasons.setdefault(str(int(season["seasonNumber"])), []).append(image(asset))
    found = {art: list(dict.fromkeys(urls)) for art, urls in out.items() if urls}
    if seasons:
        found["season"] = seasons
    return found
