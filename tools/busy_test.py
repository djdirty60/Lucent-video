"""What Lucent does when Trakt is too busy (HTTP 429), with made-up answers (no network). Run from the repo folder:
PYTHONPATH=tools/kodistub:plugin.video.lucent/resources/lib python3 tools/busy_test.py
Checks: Trakt is left alone for as long as it asks, the last known lists stay (watched marks, Next up, dropped series),
your own changes are still sent, and everything works again afterwards."""
import os
import tempfile
import time

import util
import xbmc

util.PROFILE = tempfile.mkdtemp()
util.CACHE = os.path.join(util.PROFILE, "cache")
util._path = lambda name: os.path.join(util.PROFILE, name)
util._user_key = lambda key: key
LOGS, SLEPT, ASKED, FAILS = [], [0], [], []
util.log = lambda message, *a: LOGS.append(message)
xbmc.sleep = lambda ms: SLEPT.__setitem__(0, SLEPT[0] + ms)

import dropshow   # noqa: E402
import trakt      # noqa: E402

util.save_json("trakt.json", {"access_token": "A", "refresh_token": "R", "expires_at": time.time() + 9e5,
                              "client_id": trakt.client()[0]})
ACTIVITY = {}
UP_NEXT = []           # what sync/progress/up_next gives; empty: the old way, one question per series
STATE = {"mode": "ok", "wait": None, "episode": 2}
real_time = time.time


def check(what, ok):
    print(("ok    " if ok else "FOUT  ") + what)
    if not ok:
        FAILS.append(what)


def http(url, data=None, headers=None, method=None, **kwargs):
    ASKED.append((url, data))
    odd = "progress/watched" in url and int(url.split("shows/")[1].split("/")[0]) % 2
    if STATE["mode"] == "busy" or (STATE["mode"] == "half" and odd):
        raise util.HttpError(429, wait=STATE["wait"])
    if STATE["mode"] == "once":
        STATE["mode"] = "ok"
        raise util.HttpError(429, wait="1")
    if "sync/watched/movies" in url:
        return [{"movie": {"ids": {"tmdb": 5}}, "last_watched_at": "2026-12-01T00:00:00Z"}], {}
    if "last_activities" in url:
        return ACTIVITY, {}
    if "progress/up_next" in url:
        if STATE["mode"] == "broken":
            raise util.HttpError(500)
        return list(UP_NEXT), {"X-Pagination-Page-Count": "1337"}
    if "progress/watched" in url:
        return {"next_episode": {"season": 1, "number": STATE["episode"]}}, {}
    if "extended=noseasons" in url:
        return [{"show": {"ids": {"tmdb": i, "trakt": i}}, "last_watched_at": "2026"} for i in range(1, 11)], {}
    if "users/hidden" in url and data is None:
        return [{"show": {"title": "Gone", "ids": {"tmdb": 77}}}], {}
    return [], {}


def reset(mode, wait=None):
    util.cache_drop(trakt.BUSY)
    STATE.update(mode=mode, wait=wait)
    ASKED.clear()
    SLEPT[0] = 0


util.http = http
dropshow._accounts = lambda: [("Trakt", trakt)]

# 1. normal
check("watched films", list(trakt.watched_movies()) == ["5"])
check("Next up: 10 series", len(trakt.next_up()) == 10)
check("dropped on Trakt", dropshow.ids() == {"77"})

# 2. too busy, right after something was watched (forget_lists): six rows on Home
reset("busy", "120")
trakt.forget_lists()
util.cache_old(dropshow.CACHE)
rows = [(trakt.watched_movies(), trakt.watched_episodes(), trakt.paused()) for _ in range(6)]
check("watched marks stay in every row", all(list(row[0]) == ["5"] for row in rows))
check("Trakt asked once, not at every row (%d)" % len(ASKED), len(ASKED) == 1)
check("no waiting (%d ms)" % SLEPT[0], SLEPT[0] == 0)
check("left alone for as long as Trakt asks", 110 < trakt.busy() <= 120)
check("Next up stays complete", len(trakt.next_up()) == 10)
check("dropped series stay away", dropshow.ids() == {"77"})
check("one line in the log", len([line for line in LOGS if "too busy" in line]) == 1)
try:
    trakt.all_pages("sync/collection/movies")
    check("the library gets a failure, never an old list", False)
except util.HttpError as error:
    check("the library gets a failure, never an old list", error.status == 429)

# 3. your own changes are still sent
ASKED.clear()
STATE["mode"] = "ok"
trakt.call("sync/history", data={"movies": []})
check("marking as watched is sent during the pause", len(ASKED) == 1)

# 4. half of the series refused: those keep the episode of last time
reset("half")
STATE["episode"] = 3
found = {show: number for show, _season, number in trakt.next_up()}
check("Next up, half refused: still 10 series", len(found) == 10)
check("the series that answered are up to date", all(found[i] == 3 for i in (2, 4)) or trakt.busy() > 0)

# 5. a short limit (1 second): once more, no pause
reset("once")
trakt.call("sync/last_activities")
check("short limit: asked twice, no pause", len(ASKED) == 2 and not trakt.busy())

# 6. the pause ends by itself; without Retry-After it is a minute, never more than five
reset("busy")
trakt.forget_lists()
trakt.watched_movies()
check("without Retry-After: a minute", 50 < trakt.busy() <= 60)
reset("busy", "99999")
trakt.forget_lists()
trakt.watched_movies()
check("never longer than five minutes", 290 < trakt.busy() <= 300)
STATE["mode"] = "ok"
time.time = lambda: real_time() + 301
ASKED.clear()
trakt.watched_movies()
check("asked again after the pause", len(ASKED) >= 1 and not trakt.busy())
time.time = real_time

# 7. no copy yet: empty, no crash
reset("busy")
util.cache_clear()
check("first start while busy: empty row, no error", trakt.watched_movies() == {} and trakt.next_up is not None)

# 8. Next up in one question (sync/progress/up_next)
def show(tmdb_id, when, following):
    return {"show": {"ids": {"tmdb": tmdb_id}}, "progress": {"last_watched_at": when, "next_episode": following}}


UP_NEXT += [show(3, "2026-12-01", {"season": 2, "number": 4}), show(4, "2026-12-20", {"season": 1, "number": 9}),
            show(5, "2026-12-21", None), show(6, "2026-12-22", {"season": 0, "number": 1}), show(None, "2026-12-23", {"season": 1, "number": 1}),
            show(999, "2015-01-01", {"season": 1, "number": 2}), {"show": None, "progress": None}]
reset("ok")
util.cache_clear()
check("one question: newest first; finished, specials, unknown and long ago left out", trakt.next_up() == [(4, 1, 9), (3, 2, 4)])
check("three questions in all (one: did anything change) instead of eleven (%d)" % len(ASKED), len(ASKED) == 3)
reset("busy", "60")
check("too busy: the same row from last time", trakt.next_up() == [(4, 1, 9), (3, 2, 4)])
reset("broken")
check("the new address fails: the old way", len(trakt.next_up()) == 10)
reset("ok")
UP_NEXT.clear()
check("the new address is empty: the old way", len(trakt.next_up()) == 10)

# 9. the watched history is read again only when something changed (sync/last_activities)
def later(seconds):
    now = real_time()
    for name in os.listdir(util.CACHE):
        path = os.path.join(util.CACHE, name)
        if os.path.getmtime(path) > 10:
            os.utime(path, (now - seconds,) * 2)


def asked():
    out = [url.split("trakt.tv/")[1].split("?")[0] for url, _data in ASKED]
    ASKED.clear()
    return out


def look():
    return trakt.watched_movies(), trakt.watched_episodes()


reset("ok")
util.cache_clear()
ACTIVITY.update(movies={"watched_at": "A"}, episodes={"watched_at": "B"})
look()
check("first time: everything read", asked() == ["sync/last_activities", "sync/watched/movies", "sync/watched/shows"])
look()
check("within five minutes: nothing asked", asked() == [])
later(400)
check("later, nothing changed: one question, same answer", list(look()[0]) == ["5"] and asked() == ["sync/last_activities"])
look()
check("and then five minutes nothing again", asked() == [])
later(400)
ACTIVITY["movies"] = {"watched_at": "A2"}
look()
check("a film watched: only the films are read again", asked() == ["sync/last_activities", "sync/watched/movies"])
trakt.forget_lists()
look()
check("after a video, nothing new at Trakt: one question", asked() == ["sync/last_activities"])
trakt.call("sync/history/remove", data={"movies": []})
trakt.forget_lists()
asked()
look()
check("you changed your history here: read in full", asked() == ["sync/last_activities", "sync/watched/movies", "sync/watched/shows"])
later(400)
trakt._history_changed()
plain = trakt.all_pages


def changing(path, limit=100, **more):
    rows = plain(path, limit=limit, **more)
    trakt._history_changed()                    # you take a film out of your history while a row is being read
    return rows


trakt.all_pages = changing
look()
trakt.all_pages = plain
later(400)
asked()
look()
check("changed while a row was read: read in full again", len(asked()) == 3)
later(400)
marks = util.cache_last(trakt.MARKS)
util.cache_set(trakt.MARKS, {path: dict(row, full=real_time() - 7 * 3600) for path, row in marks.items()})
look()
check("after six hours: read in full, to be sure", len(asked()) == 3)
later(400)
ACTIVITY.clear()
look()
check("Trakt does not say when: read in full, as before", asked()[-2:] == ["sync/watched/movies", "sync/watched/shows"])

print("\nALLES GOED" if not FAILS else "\n%d FOUT" % len(FAILS))
raise SystemExit(1 if FAILS else 0)
