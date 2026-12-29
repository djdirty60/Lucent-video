# -*- coding: utf-8 -*-
"""Drop a series (issue #15): it leaves 'Continue watching' and 'Next up', here and at every account you are signed
in to, so other apps leave it out too.

- This device: dropped_shows.json, always (also without any account, and it works at once).
- Trakt: hidden from your watched progress (users/hidden/progress_watched) and put in Trakt's own 'dropped' list
  (users/hidden/dropped). Series you hid or dropped on trakt.tv or in another app are left out as well.
- Simkl: moved to its list 'dropped' (sync/add-to-list); bringing it back moves it to 'watching'.
- MDBList: marked as dropped (sync/dropped, undo: sync/dropped/remove).
'Hidden series' (settings > Account, or the menu) lists them all and brings one back everywhere.
"""
import time

import util

T = util.T
LOCAL = "dropped_shows.json"        # {tmdb id: {"title": ..., "at": seconds}}
KEEP = 6 * 3600                     # how long what the accounts say is kept; dropping or bringing back clears it
CACHE = "droppedremote"
RETRY = 600                         # an account that did not answer is asked again after this long, not at every row


def _local():
    saved = util.load_json(LOCAL, {})
    return saved if isinstance(saved, dict) else {}


def _accounts():
    """[(name, module)] of the accounts that hear of it, as for everything you watch: none with 'Only this device',
    only your main account when 'Also update your other account' is off."""
    import mdbtrack
    import simkl
    import trakt
    import tracker
    known = [(name, module) for name, module in (("Trakt", trakt), ("Simkl", simkl), ("MDBList", mdbtrack))
             if module.logged_in()]
    if tracker.choice() == 2:
        return []
    if not util.flag("also_other"):
        main = tracker.active()
        return [(name, module) for name, module in known if module is main]
    return known


def _show(tmdb_id):
    return {"ids": {"tmdb": int(tmdb_id)}}


# ----------------------------------------------------------------------------- what the accounts say
def _trakt_ids():
    import trakt
    out = {}
    for path in ("users/hidden/progress_watched?type=show", "users/hidden/dropped"):
        for row in trakt.all_pages(path, limit=100):
            show = row.get("show") or {}
            tmdb_id = (show.get("ids") or {}).get("tmdb")
            if tmdb_id:
                out[str(tmdb_id)] = show.get("title") or ""
    return out


def _simkl_ids():
    import simkl
    out = {}
    for row, entry in simkl._rows(simkl._safe(), "shows"):
        if row.get("status") == "dropped" and simkl._id(entry):
            out[simkl._id(entry)] = entry.get("title") or ""
    return out


def _mdblist_ids():
    """Read here, not with mdbtrack.dropped_shows(): that one keeps quiet about a failure."""
    import mdbtrack
    out, offset = {}, 0
    for _ in range(20):
        data = mdbtrack.call("sync/dropped", offset=offset, limit=1000) or {}
        for entry in data.get("shows") or []:
            show = entry.get("show") or entry
            tmdb_id = (show.get("ids") or {}).get("tmdb")
            if tmdb_id:
                out[str(tmdb_id)] = show.get("title") or ""
        paging = data.get("pagination") or {}
        if not paging.get("has_more"):
            break
        offset += int(paging.get("limit") or 1000)
    return out


READERS = {"Trakt": _trakt_ids, "Simkl": _simkl_ids, "MDBList": _mdblist_ids}


def remote():
    """{tmdb id: title} the accounts call dropped or hidden. Kept a few hours; an account that does not answer adds
    nothing (and is asked again next time)."""
    saved = util.cache_get(CACHE, KEEP)
    if isinstance(saved, dict) and isinstance(saved.get("shows"), dict):
        if saved.get("complete") or time.time() - saved.get("at", 0) < RETRY:
            return saved["shows"]
    before = util.cache_last(CACHE)
    before = before.get("shows") if isinstance(before, dict) else None
    out, complete = {}, True
    for name, _module in _accounts():
        try:
            for tmdb_id, title in READERS[name]().items():
                out.setdefault(tmdb_id, title)
        except util.HttpError as error:
            complete = False
            util.log("dropped series, %s: %s" % (name, error))
    if not complete and isinstance(before, dict):      # what was dropped last time stays away until it answers again
        for tmdb_id, title in before.items():
            out.setdefault(tmdb_id, title)
    util.cache_set(CACHE, {"shows": out, "complete": complete, "at": time.time()})
    return out


def ids():
    """Every dropped series: {tmdb id as text}."""
    found = set(_local())
    try:
        found |= set(remote())
    except Exception as error:                  # noqa: BLE001 - leaving nothing out is better than an empty row
        util.log("dropped series: %s" % type(error).__name__)
    return found


def keep_shows(entries, show_of):
    """entries without the ones of a dropped series. show_of(entry) gives the show's tmdb id (or None for a film)."""
    gone = ids()
    if not gone:
        return list(entries)
    return [entry for entry in entries if str(show_of(entry) or "") not in gone]


# ----------------------------------------------------------------------------- drop and bring back
def _tell(module, name, tmdb_id, drop):
    """One account. Raises util.HttpError."""
    body = {"shows": [_show(tmdb_id)]}
    if name == "Trakt":
        for section in ("progress_watched", "dropped"):
            module.call("users/hidden/%s%s" % (section, "" if drop else "/remove"), data=body)
    elif name == "Simkl":
        if not drop and _simkl_status(module, tmdb_id) != "dropped":
            return                                  # not dropped at Simkl: leave its list as it is
        module.call("sync/add-to-list", data={"shows": [{"to": "dropped" if drop else "watching", "ids": {"tmdb": str(tmdb_id)}}]})
        module.forget_lists()
    elif name == "MDBList":
        module.call("sync/dropped" if drop else "sync/dropped/remove", data=body)
        util.cache_drop("mdbtrackdropped")
        util.cache_drop("mdbtracknextup")


def _simkl_status(module, tmdb_id):
    for row, entry in module._rows(module._library(), "shows"):
        if module._id(entry) == str(tmdb_id):
            return row.get("status")
    return None


def _changed():
    util.cache_drop(CACHE)
    util.cache_drop("nextup")
    try:
        import widgets
        widgets.mark_old(account_only=True)
    except Exception as error:                  # noqa: BLE001
        util.log("dropped series, rows: %s" % type(error).__name__)


def _everywhere(tmdb_id, drop):
    """Tells every account. Returns the names that failed."""
    failed = []
    for name, module in _accounts():
        try:
            _tell(module, name, tmdb_id, drop)
        except util.HttpError as error:
            util.log("dropped series, %s %s: %s" % ("drop" if drop else "back", name, error))
            failed.append(name)
    return failed


def _title(tmdb_id, title=""):
    if title:
        return title
    try:
        import tmdb
        return (tmdb.details("tvshow", tmdb_id) or {}).get("title") or ""
    except Exception:                           # noqa: BLE001 - only for the question and the list
        return ""


def drop(tmdb_id, title="", ask=True):
    """'Drop this series'. Asks first (ask=True). Returns True when dropped."""
    import xbmc
    import xbmcgui
    tmdb_id = str(tmdb_id)
    if not tmdb_id.isdigit():
        return False
    title = _title(tmdb_id, title)
    if ask and not xbmcgui.Dialog().yesno(
            T("Serie laten vallen", "Drop this series"),
            T("%s verdwijnt uit Verder kijken en Volgende aflevering, ook bij je accounts. Je kunt hem terughalen via "
              "Verborgen series.", "%s leaves Continue watching and Next up, also at your accounts. You can bring it "
              "back under Hidden series.") % (title or T("Deze serie", "This series"))):
        return False
    saved = _local()
    saved[tmdb_id] = {"title": title, "at": int(time.time())}
    util.save_json(LOCAL, saved)
    failed = _everywhere(tmdb_id, True)
    _changed()
    util.log("series %s dropped%s" % (tmdb_id, ", not reached: %s" % ", ".join(failed) if failed else ""))
    if failed:
        util.notify(T("Serie laten vallen. Niet bereikt: %s", "Series dropped. Not reached: %s") % ", ".join(failed))
    else:
        util.notify(T("Serie laten vallen", "Series dropped"))
    xbmc.executebuiltin("Container.Refresh")
    return True


def bring_back(tmdb_id):
    """Undoes a drop here and at every account. Returns the names of the accounts that failed."""
    tmdb_id = str(tmdb_id)
    saved = _local()
    if saved.pop(tmdb_id, None) is not None:
        util.save_json(LOCAL, saved)
    failed = _everywhere(tmdb_id, False)
    _changed()
    util.log("series %s back%s" % (tmdb_id, ", not reached: %s" % ", ".join(failed) if failed else ""))
    return failed


def manage():
    """'Hidden series': every dropped series (here and at your accounts); pick one to bring it back."""
    import xbmc
    import xbmcgui
    util.cache_drop(CACHE)
    local = _local()
    try:
        found = remote()
    except Exception as error:                  # noqa: BLE001
        util.log("dropped series list: %s" % type(error).__name__)
        found = {}
    shows = {tmdb_id: (entry.get("title") or "") for tmdb_id, entry in local.items()}
    for tmdb_id, title in found.items():
        if not shows.get(tmdb_id):
            shows[tmdb_id] = title
    if not shows:
        return xbmcgui.Dialog().ok(T("Verborgen series", "Hidden series"), T("Je hebt geen series laten vallen.",
                                                                             "You have not dropped any series."))
    rows = sorted(((title or _title(tmdb_id) or tmdb_id, tmdb_id) for tmdb_id, title in shows.items()),
                  key=lambda row: row[0].lower())
    picked = xbmcgui.Dialog().select(T("Verborgen series: kies er een om terug te halen", "Hidden series: pick one to bring back"),
                                     [title for title, _tmdb_id in rows])
    if picked < 0:
        return None
    title, tmdb_id = rows[picked]
    if not xbmcgui.Dialog().yesno(T("Terughalen", "Bring back"),
                                  T("%s weer laten zien in Verder kijken en Volgende aflevering?",
                                    "Show %s again in Continue watching and Next up?") % title):
        return None
    failed = bring_back(tmdb_id)
    if failed:
        util.notify(T("Teruggehaald. Niet bereikt: %s", "Brought back. Not reached: %s") % ", ".join(failed))
    else:
        util.notify(T("%s is terug", "%s is back") % title)
    xbmc.executebuiltin("Container.Refresh")
    return True
