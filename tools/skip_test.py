"""Where the intro and credits come from (tidb.py), with made-up answers (no network). Run from the repo folder:
PYTHONPATH=tools/kodistub:plugin.video.lucent/resources/lib python3 tools/skip_test.py
Checks: TheIntroDB first, by TMDB number; by TVDB/IMDb number only when it cannot place that; IntroDB only when it has
nothing; what is kept; and that a broken answer never gives an error."""
import urllib.parse

import tidb
import util

CACHE, ASKED, LOGS, FAILS = {}, [], [], []
util.cache_get = lambda key, ttl: CACHE.get(key)
util.cache_set = lambda key, value: CACHE.__setitem__(key, value)
util.setting = lambda name: "SECRETKEY" if name == "tidb_key" else ""
util.log = lambda message, *a: LOGS.append(message)
ANSWERS = {}


def fake(url, key=""):
    parts = urllib.parse.urlsplit(url)
    query = dict(urllib.parse.parse_qsl(parts.query))
    who = "second" if "introdb.app" in parts.netloc else next(k for k in ("tmdb_id", "tvdb_id", "imdb_id") if k in query)
    ASKED.append((who, query, key))
    return ANSWERS.get(who, ({}, 404, "no_submissions"))


tidb._get = fake
EPISODE = {"kind": "episode", "tmdb": "615", "tvdb": "73871", "imdb": "tt0149460", "season": 12, "episode": 1}
FILM = {"kind": "movie", "tmdb": "530915", "imdb": "tt8579674", "tvdb": ""}
INTRO = {"intro": [{"start_ms": 10000, "end_ms": 40000}]}


def ask(meta, total=1500, **answers):
    CACHE.clear()
    ASKED.clear()
    LOGS.clear()
    ANSWERS.clear()
    ANSWERS.update(answers)
    return tidb.segments(meta, total)


def check(what, ok):
    print(("ok    " if ok else "FOUT  ") + what)
    if not ok:
        FAILS.append(what)


def who():
    return [entry[0] for entry in ASKED]


found = ask(EPISODE, tmdb_id=(INTRO, 200, ""))
check("TheIntroDB knows it: one question, nothing else asked", found == {"intro": [(10.0, 40.0)]} and who() == ["tmdb_id"])
tidb.segments(EPISODE, 1500)
check("kept: not asked again", len(ASKED) == 1)

found = ask(EPISODE, tmdb_id=({}, 404, "episode_not_found"), tvdb_id=(INTRO, 200, ""))
check("other numbering: found by TVDB number", found == {"intro": [(10.0, 40.0)]} and who() == ["tmdb_id", "tvdb_id"])
check("TVDB question holds season and episode", ASKED[1][1] == {"tvdb_id": "73871", "season": "12", "episode": "1", "duration_ms": "1500000"})

SECOND = {"imdb_id": "tt0149460", "intro": {"start_ms": 0, "end_ms": 30500}, "recap": None,
          "outro": {"start_ms": 1400000, "end_ms": 1500000}, "post_credits": None, "no_intro": False}
found = ask(EPISODE, tmdb_id=({}, 404, "no_submissions"), second=(SECOND, 200, ""))
check("nothing sent in yet: no TVDB question, IntroDB asked", who() == ["tmdb_id", "second"])
check("IntroDB: intro from 0 and the credits", found == {"intro": [(0.0, 30.5)], "credits": [(1400.0, 1500.0)], "source": "IntroDB"})
check("IntroDB never gets the TheIntroDB key", ASKED[1][2] == "" and ASKED[0][2] == "SECRETKEY")

found = ask(FILM, 7000, tmdb_id=({}, 404, "media_not_found"),
            second=({"intro": None, "outro": {"start_ms": 6500000, "end_ms": None}, "post_credits": {"start_ms": 6900000, "end_ms": 6950000}}, 200, ""))
check("film: by IMDb number, then IntroDB", who() == ["tmdb_id", "imdb_id", "second"] and ASKED[2][1] == {"imdb_id": "tt8579674", "is_movie": "true"})
check("film: credits and the scene after them", found["credits"] == [(6500.0, None)] and found["post_credits"] == [(6900.0, 6950.0)])

check("nobody knows it: empty", ask(FILM, 7000) == {} and len(CACHE) == 1)
check("no connection: empty, and not kept", ask(EPISODE, tmdb_id=({}, 0, "URLError"), second=({}, 0, "URLError")) == {} and not CACHE)
found = ask(EPISODE, tmdb_id=({}, 429, "usage_limit_exceeded"), second=(SECOND, 200, ""))
check("TheIntroDB busy: IntroDB helps, not kept for a week", found.get("source") == "IntroDB" and not CACHE)
check("no IMDb number: IntroDB not asked", ask(dict(EPISODE, imdb="")) == {} and who() == ["tmdb_id"])
check("specials: IntroDB not asked", ask(dict(EPISODE, season=0)) == {} and "second" not in who())
check("a part past the end of this video is left out", ask(EPISODE, 1200, second=(SECOND, 200, "")).get("credits") is None)
check("a strange answer gives nothing", ask(EPISODE, second=({"intro": "x", "outro": {}}, 200, "")) == {})
check("the log holds no key or address", not any("SECRETKEY" in line or "http" in line.lower().replace("http 4", "") for line in LOGS))

print("\nALLES GOED" if not FAILS else "\n%d FOUT" % len(FAILS))
raise SystemExit(1 if FAILS else 0)
