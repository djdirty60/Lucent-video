"""Opens Lucent Video's own windows with made-up data and takes a picture of each (test only)."""
import json
import os
import sys
import time
import traceback

import xbmc
import xbmcvfs

OUT = os.environ.get("SHOTS_OUT", "/tmp/shots")
ONLY = [n for n in os.environ.get("SHOTS_ONLY", "").split(",") if n]
mon = xbmc.Monitor()
LIB = xbmcvfs.translatePath("special://home/addons/plugin.video.lucent/resources/lib")
sys.path.insert(0, LIB)
ART = "/tmp/shots-art"


def log(text):
    xbmc.log("[lucentshots] %s" % text, xbmc.LOGINFO)


def shot(name):
    os.makedirs(OUT, exist_ok=True)
    xbmc.executebuiltin("TakeScreenshot(%s/%s-%s.png,sync)" % (OUT, xbmc.getSkinDir(), name))
    mon.waitForAbort(1.5)


def meta_movie():
    return {"kind": "movie", "title": "De Glazen Stad", "year": 2024, "tmdb": "1", "imdb": "tt0000001", "rating": 7.8,
            "runtime": 128, "genres": ["Drama", "Thriller"], "plot": "Een verzonnen verhaal om te laten zien hoe Lucent Video oogt. "
            "Een architect ontdekt dat haar stad elke nacht een beetje verandert.", "fanart": ART + "/fanart.jpg",
            "poster": ART + "/poster.jpg", "tagline": "Niets blijft zoals het was", "mpaa": "12"}


def meta_episode():
    return dict(meta_movie(), kind="episode", show="Kustlicht", title="De vuurtorenwachter", season=2, episode=5, tvshow_tmdb="2")


def sample_sources():
    import streams
    import ranking
    G = 1024 ** 3
    pf = {"resolution": "2160p", "quality": "BluRay REMUX", "visualTags": ["DV", "HDR10"], "audioTags": ["TrueHD", "Atmos"],
          "encode": "HEVC"}
    raw = [
        {"url": "http://x/1", "streamData": {"type": "debrid", "library": True, "service": {"id": "torbox", "cached": True},
         "addon": "AIO", "filename": "De.Glazen.Stad.2024.2160p.UHD.BluRay.REMUX.DV.HDR.TrueHD.Atmos.7.1-FraMeSToR.mkv",
         "size": 58 * G, "parsedFile": dict(pf, releaseGroup="FraMeSToR"), "dvProfile": 7}},
        {"url": "http://x/2", "streamData": {"type": "debrid", "service": {"id": "realdebrid", "cached": True}, "addon": "Comet",
         "filename": "De.Glazen.Stad.2024.2160p.WEB-DL.DV.HDR.DDP5.1.Atmos-FLUX.mkv", "size": 16 * G, "age": 30,
         "parsedFile": {"resolution": "2160p", "quality": "WEB-DL", "visualTags": ["DV", "HDR10"], "audioTags": ["DD+", "Atmos"],
                        "encode": "HEVC", "releaseGroup": "FLUX"}}},
        {"url": "http://x/3", "streamData": {"type": "usenet", "service": {"id": "nntp", "cached": True}, "addon": "Easynews",
         "filename": "De.Glazen.Stad.2024.1080p.BluRay.x264.DTS-HD.MA.5.1-SPARKS.mkv", "size": 14 * G,
         "parsedFile": {"resolution": "1080p", "quality": "BluRay", "audioTags": ["DTS-HD MA"], "encode": "AVC"}}},
        {"url": "http://x/4", "streamData": {"type": "debrid", "service": {"id": "realdebrid", "cached": False},
         "filename": "De.Glazen.Stad.2024.1080p.WEB.h264-ETHEL.mkv", "size": 4 * G, "torrent": {"seeders": 2},
         "parsedFile": {"resolution": "1080p", "quality": "WEB", "encode": "AVC"}}},
        {"name": "Torrentio", "streamData": {"type": "error", "addon": "Torrentio", "error": {"title": "Timeout", "description": "too slow"}}},
    ]
    found = streams.convert(raw)
    streams._log_errors(raw)
    streams.with_bitrate(found, {"runtime": 128})
    return ranking.apply(found, ranking.presets()["fel"], "movie", [])


def test_sources():
    import dialogs
    window = dialogs._open(dialogs.Sources, "lucent_sources.xml", meta=meta_movie(), sources=sample_sources(), show_uncached=False)
    window.show()
    mon.waitForAbort(4)
    shot("sources")
    xbmc.executebuiltin("Action(Down)")
    mon.waitForAbort(1.5)
    shot("sources-down")
    window.close()
    del window


def test_sources_episode():
    import dialogs
    meta = dict(meta_episode(), show="De Buitengewoon Lange Naam Van Een Serie", title="Een aflevering met ook een lange titel")
    window = dialogs._open(dialogs.Sources, "lucent_sources.xml", meta=meta, sources=sample_sources(), show_uncached=False)
    window.show()
    mon.waitForAbort(4)
    shot("sources-episode")
    window.close()
    del window


def test_subtitles():
    import threading
    import xbmcgui
    import dialogs
    import subs_live
    window = subs_live.SubsWindow("lucent_subtitles.xml", dialogs.path(), "Default", "1080i")
    window.setup([("service.subtitles.fake", "Fake")], ["eng", "dut"], "nl")
    window.guard = lambda: None             # no film plays in the test: the guard would close the window at once
    window.watch = lambda gen: None
    runner = threading.Thread(target=window.doModal)
    runner.start()
    mon.waitForAbort(3)
    rows = [{"lang": "Nederlands", "release": "De.Glazen.Stad.2024.2160p.WEB-DL", "code": "nl", "source": "OpenSubtitles", "sync": True,
             "hi": False, "rating": 4, "path": "x1"},
            {"lang": "English", "release": "De.Glazen.Stad.2024.1080p.BluRay", "code": "en", "source": "Subdl", "sync": False,
             "hi": True, "rating": 0, "path": "x2"},
            {"lang": "Nederlands", "release": "De.Glazen.Stad.2024.WEB", "code": "nl", "source": "Podnapisi", "sync": False,
             "hi": False, "rating": 2, "path": "x3"}]
    with window.lock:
        window.results = rows
    try:
        window.redraw()
    except Exception:  # noqa: BLE001
        log("subtitles redraw: %s" % traceback.format_exc()[-300:])
    window.setFocusId(500)
    mon.waitForAbort(2)
    shot("subtitles")
    xbmc.executebuiltin("Action(Down)")
    mon.waitForAbort(1.5)
    shot("subtitles-down")
    window.closing = True
    xbmcgui.WindowXMLDialog.close(window)
    runner.join(10)


def test_why():
    import dialogs
    source = sample_sources()[0]
    window = dialogs._open(dialogs.Why, "lucent_why.xml", source=source)
    window.show(); mon.waitForAbort(3); shot("why"); window.close()


def test_busy():
    import dialogs
    window = dialogs.busy_dialog(meta_episode())
    mon.waitForAbort(3); shot("busy"); window.close()


def test_next():
    import dialogs
    window = dialogs.next_dialog({"season": 2, "episode": 6, "title": "Het licht gaat uit", "rating": 8.1, "runtime": 52,
                                  "thumb": ART + "/fanart.jpg", "plot": "De storm komt eerder dan verwacht."})
    mon.waitForAbort(3); shot("next"); window.close()


def test_still():
    import dialogs
    window = dialogs.still_dialog("Kustlicht", 4)
    mon.waitForAbort(3); shot("still"); window.close()


def _card(module, cls, xml, name, wait=3, **kwargs):
    import dialogs
    mod = __import__(module)
    import threading
    import xbmcgui
    window = getattr(mod, cls)(xml, dialogs.path(), "Default", "1080i", **kwargs)
    # doModal in a thread: some screens have their own method called show(), so Kodi's show() is not used
    runner = threading.Thread(target=window.doModal)
    runner.start()
    mon.waitForAbort(wait)
    shot(name)
    xbmcgui.WindowXMLDialog.close(window)
    runner.join(10)
    del window


def test_resume():
    _card("dialogs", "Resume", "lucent_resume.xml", "resume", meta=meta_episode(), clock="31:12", percent=58)


def test_skip():
    _card("skipper", "Card", "lucent_skip.xml", "skip", props={"kicker": "Intro · 1:24", "sub": "Slaat over in 5 sec",
          "skip": "Intro overslaan", "watch": "Kijken", "report": ""})


def test_lasttime():
    _card("lasttime", "LastTime", "lucent_lasttime.xml", "lasttime", props={"head": "Kustlicht", "next": "Volgende: S2E6 · Het licht gaat uit",
          "kicker": "Vorige keer", "summary": "Mara vond de brief van haar vader in de vuurtoren. Joris besloot te blijven tot de storm voorbij is.",
          "fanart": ART + "/fanart.jpg", "start": "Nu starten"})


def test_pauserecap():
    import pauserecap
    _card("pauserecap", "Recap", "lucent_pauserecap.xml", "pauserecap",
          props=pauserecap.props(meta_episode(), 1872, 900, ["Waar was je gisteravond?", "Bij de vuurtoren, zoals altijd.",
                                                             "Dan heb je het licht gezien."]))


def test_credits():
    import credits
    _card("credits", "Card", "lucent_credits.xml", "credits", texts=credits._texts(True, True, False))


def test_known():
    _card("known", "Known", "lucent_known.xml", "known", people=[
        {"name": "Anna de Vries", "role": "Mara", "thumb": "", "titles": [("De Glazen Stad", 2024, ART + "/poster.jpg"), ("Het Eiland", 2021, ""),
                                                                           ("Nachtdienst", 2019, ART + "/poster.jpg")]},
        {"name": "Tom Bakker", "role": "Joris", "thumb": "", "titles": [("Kustlicht", 2023, ART + "/poster.jpg")]}])


def _screen(module, cls, xml, name, wait=5, **kwargs):
    _card(module, cls, xml, name, wait=wait, **kwargs)


def test_rank():
    _screen("ranking_ui", "Main", "lucent_rank.xml", "rank")


def test_profiles():
    _screen("ranking_ui", "Profiles", "lucent_profiles.xml", "profiles")


def test_filters():
    import ranking
    _screen("ranking_ui", "Filters", "lucent_filters.xml", "filters", profile_id=ranking.active_id())


def test_scrapers():
    import ranking
    _screen("ranking_ui", "Scrapers", "lucent_scrapers.xml", "scrapers", profile_id=ranking.active_id())


def test_setup():
    _screen("setup_ui", "Setup", "lucent_setup.xml", "setup")


def test_who():
    _screen("setup_ui", "Who", "lucent_who.xml", "who")


def test_stats():
    _screen("stats_ui", "Screen", "lucent_stats.xml", "stats")


def test_pick():
    _screen("pick", "Pick", "lucent_pick.xml", "pick", wait=8)


def test_year():
    _screen("year", "Year", "lucent_year.xml", "year", wait=8)


def test_remote():
    import threading
    import remote
    runner = threading.Thread(target=remote.open_screen)
    runner.start()
    mon.waitForAbort(6)
    shot("remote")
    xbmc.executebuiltin("Dialog.Close(all,true)")
    runner.join(10)


def test_kompas():
    _screen("kompasui", "Page", "lucent_kompas.xml", "kompas", wait=8)


def test_taste():
    _screen("kompasui", "Taste", "lucent_taste.xml", "taste", wait=6)


TESTS = [(name[5:], fn) for name, fn in sorted(globals().items()) if name.startswith("test_") and callable(fn)]


def main():
    # first-start screens of Kodi or the skin (the skin's own setup assistant) can come up late: close them a few times
    for _ in range(6):
        mon.waitForAbort(4)
        xbmc.executebuiltin("Dialog.Close(all,true)")
    results = {}
    for name, fn in TESTS:
        if ONLY and name not in ONLY:
            continue
        try:
            fn()
            results[name] = "ok"
        except Exception:  # noqa: BLE001
            results[name] = traceback.format_exc()[-600:]
        xbmc.executebuiltin("Dialog.Close(all,true)")
        mon.waitForAbort(1)
    os.makedirs(OUT, exist_ok=True)
    json.dump(results, open("%s/%s-results.json" % (OUT, xbmc.getSkinDir()), "w"), indent=1)
    log("done %s" % json.dumps(results)[:2000])
    xbmc.executebuiltin("Quit")


main()
