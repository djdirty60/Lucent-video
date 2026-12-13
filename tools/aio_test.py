"""AIOStreams test with made-up answers (no network). Run from the repo folder:
PYTHONPATH=tools/kodistub:plugin.video.lucent/resources/lib python3 tools/aio_test.py
Checks: library first, season packs, release group, age, seeders, bitrate and 'too heavy', the problem line."""
import time

import ranking
import streams
import util

G = 1024 ** 3
SPEEDS = {"easynews_speed.json": {"rate": 5 * 1048576, "at": time.time()},
          "debrid_speed.json": {"rate": 20 * 1048576, "at": time.time()}}
util.load_json = lambda name, default=None: SPEEDS.get(name, default if default is not None else {})
util.save_json = lambda name, value: None
LOGS = []
util.log = lambda message, *a: LOGS.append(message)
FAILS = []


def check(what, ok):
    print(("ok    " if ok else "FOUT  ") + what)
    if not ok:
        FAILS.append(what)


PF = {"resolution": "2160p", "quality": "WEB-DL", "visualTags": ["DV", "HDR10"], "audioTags": ["Atmos"]}


def debrid(url, name, size=6 * G, **data):
    stream = {"type": "debrid", "service": {"id": "realdebrid", "cached": data.pop("cached", True)}, "filename": name,
              "size": size, "parsedFile": dict(PF, **data.pop("parsed", {}))}
    stream.update(data)
    return {"url": url, "streamData": stream}


RAW = [
    debrid("http://x/single", "Show.S01E02.2160p.WEB-DL.DV.Atmos-AAA.mkv", age=200),
    debrid("http://x/pack", "Show.S01E02.2160p.WEB-DL.DV.Atmos-BBB.mkv", folderName="Show.S01.2160p", folderSize=60 * G, age=300),
    debrid("http://x/lib", "Show.S01E02.2160p.WEB-DL.DV.Atmos-CCC.mkv", library=True, age="10d"),
    debrid("http://x/packfield", "Show.S01E02.2160p.WEB-DL.DV.Atmos-DDD.mkv", parsed={"seasonPack": True, "releaseGroup": "FLUX"}),
    debrid("http://x/remux", "Show.S01E02.2160p.REMUX.DV-EEE.mkv", size=40 * G, duration=3000000),
    debrid("http://x/fewseed", "Show.S01E02.2160p.WEB-DL.DV-FFF.mkv", cached=False, torrent={"seeders": 1}),
    debrid("http://x/manyseed", "Show.S01E02.2160p.WEB-DL.DV-GGG.mkv", cached=False, torrent={"seeders": 80}),
    {"url": "http://x/usenet", "streamData": {"type": "usenet", "filename": "Show.S01E02.2160p.WEB-DL.DV-HHH.mkv", "size": 40 * G,
                                              "duration": 3000000, "parsedFile": PF}},
    {"name": "Torrentio", "description": "Request timed out",
     "streamData": {"type": "error", "addon": "Torrentio", "error": {"title": "Timeout", "description": "took longer than 10s"}}},
    {"name": "Comet", "streamData": {"type": "error", "addon": "Comet", "error": {"title": "Error", "description": "HTTP 500"}}},
    {"url": "http://x/stat", "streamData": {"type": "statistic", "addon": "x"}},
]

found = streams.convert(RAW)
streams._log_errors(RAW)            # noqa: SLF001 - test
streams.with_bitrate(found, {"runtime": 50})
by = {s["url"].rsplit("/", 1)[-1]: s for s in found}

check("errors and statistics are not sources (8 left)", len(found) == 8)
check("library flag read", by["lib"]["library"] and not by["single"]["library"])
check("pack from folder size", by["pack"]["pack"] and not by["single"]["pack"])
check("pack from AIOStreams' seasonPack field", by["packfield"]["pack"])
check("release group from AIOStreams", ranking.release_group(by["packfield"]) == "FLUX")
check("release group from the name otherwise", ranking.release_group(by["single"]) == "AAA")
check("age in hours -> posted", abs((time.time() - by["single"]["posted"]) / 3600 - 200) < 0.1)
check("age as text '10d' -> 240 hours", abs((time.time() - by["lib"]["posted"]) / 3600 - 240) < 0.1)
check("age_hours of odd text is None", streams.age_hours("soon") is None and streams.age_hours(None) is None)
check("age_hours '3 weeks'", streams.age_hours("3 weeks") == 504)
check("bitrate from duration in ms", abs(streams.mbps(by["remux"]) - 40 * G * 8 / 3000 / 1e6) < 0.5)
check("bitrate from the title's runtime", abs(streams.mbps(by["single"]) - 6 * G * 8 / 3000 / 1e6) < 0.5)
check("debrid remux (115 Mbps) not heavy against debrid 20 MB/s", not by["remux"].get("heavy"))
check("Usenet remux heavy against Easynews 5 MB/s", by["usenet"].get("heavy") is True)
check("seeders shown on a torrent that is not ready", "1 seeders" in by["fewseed"]["meta"])
check("problem line names both add-ons", "Torrentio" in streams.notice() and "Comet" in streams.notice())
check("problems in the log", any("AIOStreams reported 2 problem(s)" in line for line in LOGS))

for base in ("fel", "best"):
    check_profile = ranking.presets()[base]
    same = []
    for n, key in enumerate(("single", "pack", "lib")):
        same.append(dict(by[key], name="Show.S01E02.2160p.WEB-DL.DV.Atmos-GRP.mkv", size=6 * G + n, group=""))
    got = [("lib" if s["library"] else "pack" if s["pack"] else "single") for s in ranking.apply(same, check_profile, "episode", [])]
    check("%s: library > pack > single among equal sources (%s)" % (base, got), got == ["lib", "pack", "single"])
profile = ranking.presets()["fel"]
same = []
for n, key in enumerate(("single", "pack", "lib")):
    source = dict(by[key], name="Show.S01E02.2160p.WEB-DL.DV.Atmos-GRP.mkv", size=6 * G + n, group="")
    same.append(source)

newer = [dict(by["single"], name="A.2160p.WEB-DL.DV-GRP.mkv", posted=1000, url="old", group=""),
         dict(by["single"], name="B.2160p.WEB-DL.DV-GRP.mkv", posted=2000, url="new", group="")]
first = ranking.apply(newer, profile, "episode", [])[0]["url"]
check("newer first among equal sources (%s)" % first, first == "new")

seeds = ranking.heavy_last(ranking.apply([by["fewseed"], by["manyseed"]], ranking.presets()["aio"], "episode", []))
check("few seeders below many seeders", [s["url"].rsplit("/", 1)[-1] for s in seeds] == ["manyseed", "fewseed"])

film = streams.convert(RAW[:2])
streams.not_packs(film)
check("a film never shows 'season pack'", not any(s["pack"] or "season pack" in s["meta"] or "seizoenspakket" in s["meta"] for s in film))

streams.PROBLEMS[:] = []
check("no problem line when nothing failed", streams.notice() == "")

print("ALLES GOED" if not FAILS else "%d FOUT" % len(FAILS))
raise SystemExit(1 if FAILS else 0)
