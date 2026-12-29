"""'Drop this series' (issue #15) with made-up answers (no network). Run from the repo folder:
PYTHONPATH=tools/kodistub:plugin.video.lucent/resources/lib python3 tools/drop_test.py
Checks: what is sent to Trakt, Simkl and MDBList when dropping and bringing back, that series hidden or dropped at an
account are left out of Continue watching and Next up, and that an account that fails does not stop the rest."""
import mdbtrack
import simkl
import trakt
import util
import xbmcgui

STORE, CACHE = {}, {}
util.load_json = lambda name, default=None: STORE.get(name, default if default is not None else {})
util.save_json = lambda name, value: STORE.__setitem__(name, value)
util.cache_get = lambda key, ttl: CACHE.get(key)
util.cache_last = lambda key: CACHE.get(key)
util.cache_set = lambda key, value: CACHE.__setitem__(key, value)
util.cache_drop = lambda key: CACHE.pop(key, None)
LOGS, NOTES = [], []
util.log = lambda message, *a: LOGS.append(message)
util.notify = lambda message, *a: NOTES.append(message)
FAILS = []

import dropshow   # noqa: E402
import tracker    # noqa: E402

tracker.choice = lambda: 0
tracker.active = lambda: trakt


def check(what, ok):
    print(("ok    " if ok else "FOUT  ") + what)
    if not ok:
        FAILS.append(what)


SENT = []
DOWN = set()
TRAKT_HIDDEN = {"users/hidden/progress_watched?type=show": [{"show": {"title": "Hidden on Trakt", "ids": {"tmdb": 500}}}],
                "users/hidden/dropped": [{"show": {"title": "Dropped on Trakt", "ids": {"tmdb": 600}}}]}


def fake_call(service):
    def call(path, data=None, **kwargs):
        if service in DOWN:
            raise util.HttpError(503, {})
        SENT.append((service, path, data))
        return {}
    return call


trakt.call = fake_call("Trakt")
trakt.all_pages = lambda path, limit=250: list(TRAKT_HIDDEN.get(path, []))
simkl.call = fake_call("Simkl")
simkl.forget_lists = lambda: None
simkl._safe = lambda: SIMKL_LIB
MDB_DROPPED = {"shows": [{"show": {"title": "Dropped on MDBList", "ids": {"tmdb": 800}}}], "pagination": {"has_more": False}}


def mdb_call(path, data=None, **kwargs):
    if "MDBList" in DOWN:
        raise util.HttpError(503, {})
    if data is None:
        return MDB_DROPPED
    SENT.append(("MDBList", path, data))
    return {}


mdbtrack.call = mdb_call
SIMKL_LIB = {"shows": [{"status": "dropped", "show": {"title": "Dropped on Simkl", "ids": {"tmdb": 700}}},
                       {"status": "watching", "show": {"title": "Watching", "ids": {"tmdb": 1}}}]}
simkl._library = lambda force=False: SIMKL_LIB
FLAGS = {"also_other": True}
util.flag = lambda name: FLAGS.get(name, False)
for module in (trakt, simkl, mdbtrack):
    module.logged_in = lambda: True
xbmcgui.Dialog = type("D", (), {"yesno": lambda self, *a: True, "select": lambda self, *a: 0, "ok": lambda self, *a: True})

# 1. dropping: every account gets it, this device too
dropshow.drop(42, "My Show")
check("dropped on this device", "42" in STORE.get(dropshow.LOCAL, {}))
check("Trakt: hidden from watched progress", ("Trakt", "users/hidden/progress_watched", {"shows": [{"ids": {"tmdb": 42}}]}) in SENT)
check("Trakt: in Trakt's dropped list", ("Trakt", "users/hidden/dropped", {"shows": [{"ids": {"tmdb": 42}}]}) in SENT)
check("Simkl: moved to dropped", ("Simkl", "sync/add-to-list", {"shows": [{"to": "dropped", "ids": {"tmdb": "42"}}]}) in SENT)
check("MDBList: marked as dropped", ("MDBList", "sync/dropped", {"shows": [{"ids": {"tmdb": 42}}]}) in SENT)
check("message without failures", NOTES[-1] == util.T("Serie laten vallen", "Series dropped"))

# 2. what is left out: this device and every account
gone = dropshow.ids()
check("left out: dropped here, hidden and dropped on Trakt, Simkl, MDBList",
      {"42", "500", "600", "700", "800"} <= gone and "1" not in gone)
tracker.active = lambda: trakt
trakt.next_up = lambda: [(42, 1, 3), (1, 2, 5), (600, 1, 1)]
trakt.paused = lambda: [{"type": "episode", "show": {"ids": {"tmdb": 500}}, "episode": {"season": 1, "number": 1}, "paused_at": "2026-12-01"},
                        {"type": "episode", "show": {"ids": {"tmdb": 1}}, "episode": {"season": 2, "number": 4}, "paused_at": "2026-12-02"},
                        {"type": "movie", "movie": {"ids": {"tmdb": 42}}, "paused_at": "2026-12-03"}]
check("Next up keeps only the series not dropped", tracker.next_up() == [(1, 2, 5)])
kept = tracker.paused(without_dropped=True)
check("Continue watching: dropped series out, the film with the same number stays",
      [r["type"] for r in kept] == ["movie", "episode"] and kept[1]["show"]["ids"]["tmdb"] == 1)
check("resume points themselves stay (resuming, library, 'Clear resume point')", len(tracker.paused()) == 3)

# 3. bringing back: undone everywhere (Simkl only when it has it as dropped)
SENT.clear()
SIMKL_LIB["shows"].append({"status": "dropped", "show": {"title": "My Show", "ids": {"tmdb": 42}}})
failed = dropshow.bring_back(42)
check("brought back without failures", failed == [])
check("this device forgets it", "42" not in STORE.get(dropshow.LOCAL, {}))
check("Trakt: both undone", {p for s, p, _ in SENT if s == "Trakt"} == {"users/hidden/progress_watched/remove", "users/hidden/dropped/remove"})
check("Simkl: back to watching", ("Simkl", "sync/add-to-list", {"shows": [{"to": "watching", "ids": {"tmdb": "42"}}]}) in SENT)
check("MDBList: undropped", ("MDBList", "sync/dropped/remove", {"shows": [{"ids": {"tmdb": 42}}]}) in SENT)

SENT.clear()
dropshow.bring_back(1)
check("Simkl: a series it has as 'watching' is left as it is", not any(s == "Simkl" for s, _p, _d in SENT))

# 4. one account down: the others and this device still get it, the message names it
SENT.clear()
DOWN.add("Simkl")
dropshow.drop(43, "Other Show")
check("dropped here although Simkl is down", "43" in STORE.get(dropshow.LOCAL, {}))
check("Trakt and MDBList still told", {s for s, _p, _d in SENT} == {"Trakt", "MDBList"})
check("message names Simkl", "Simkl" in NOTES[-1])
DOWN.clear()

# 5. an account that cannot be read: what the others say still counts, and it is asked again later, not at every row
CACHE.clear()
trakt.all_pages = lambda path, limit=250: (_ for _ in ()).throw(util.HttpError(503, {}))
gone = dropshow.ids()
check("Trakt down: Simkl, MDBList and this device still count", {"43", "700", "800"} <= gone and "600" not in gone)
check("not complete, kept for a short while", CACHE[dropshow.CACHE]["complete"] is False)

# 6. MDBList down is a failure too (asked again in 10 minutes, not after 6 hours)
CACHE.clear()
trakt.all_pages = lambda path, limit=250: list(TRAKT_HIDDEN.get(path, []))
DOWN.add("MDBList")
dropshow.ids()
check("MDBList down: not complete", CACHE[dropshow.CACHE]["complete"] is False)
DOWN.clear()

# 7. your settings: 'Only this device' tells no account; 'Also update your other account' off: only the main one
CACHE.clear()
SENT.clear()
tracker.choice = lambda: 2
dropshow.drop(44, "Third")
check("only this device: no account told, saved here", not SENT and "44" in STORE.get(dropshow.LOCAL, {}))
tracker.choice = lambda: 0
FLAGS["also_other"] = False
SENT.clear()
dropshow.drop(45, "Fourth")
check("other accounts off: only Trakt (the main account)", {s for s, _p, _d in SENT} == {"Trakt"})
FLAGS["also_other"] = True
check("a tmdb id that is no number is refused", dropshow.drop("abc", "x") is False)

# 8. no tokens, keys or codes in the log
check("log holds no tokens", not any("Bearer" in line or "apikey" in line for line in LOGS))

print("\nALLES GOED" if not FAILS else "\n%d FOUT" % len(FAILS))
raise SystemExit(1 if FAILS else 0)
