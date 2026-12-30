# -*- coding: utf-8 -*-
"""All sources of streams. A new scraper = one entry here, with a fetch(meta) that returns a list of source dicts.

Required in each source: url, name, resolution, flags (may be []), size, cached, service, meta. See streams.convert.
"""
import time
from concurrent.futures import ThreadPoolExecutor, wait

import coco
import ranking
import streams
import usenet
import util

def _usenet_fetch(meta):
    from nzb import source           # loaded only when searching: the rest of Lucent never pays for it
    return source.fetch(meta)


def _usenet_link(job):
    from nzb import source
    return source.link(job)


# TorBox retired its Search API (search-api.torbox.app has no address any more, November 2026): TorBox is no longer a
# scraper of its own. Your TorBox key still plays cached torrents from AIOStreams and CocoScrapers (debrid.py).
REGISTRY = {"AIOStreams": streams.fetch, "Easynews": usenet.easynews, "Usenet": _usenet_fetch}
LINKS = {"TorBox": usenet.torbox_link, "Usenet": _usenet_link, "EasynewsNZB": usenet.nzb_link}
for _pack in coco.PACKS:                     # CocoScrapers, FenomScrapers, OpenScrapers, GearsScrapers, ViperScrapers: only when installed
    REGISTRY[_pack] = (lambda pack: lambda meta: coco.fetch(meta, pack))(_pack)
    LINKS[_pack] = coco.link


# What the 'Finding sources' screen shows while searching: per scraper busy / done (with count) / error, and the
# number per resolution so far. Scrapers that are not set up (answer None) are left out.
LIVE = {"order": [], "rows": {}, "res": {}}
FAILS = "scraper_fails.json"     # per scraper: failed searches in a row and when the last one was


def _reset_live():
    LIVE["order"], LIVE["rows"], LIVE["res"] = [], {}, {}


def _finished(name, job, limit):
    try:
        found = job.result()
    except Exception:          # noqa: BLE001 - shown as an error, reported by _run
        LIVE["rows"][name] = {"state": "error", "count": 0}
        return
    if found is None:
        LIVE["rows"].pop(name, None)
        if name in LIVE["order"]:
            LIVE["order"].remove(name)
        return
    found = found[:limit] if limit else found
    for source in found:
        LIVE["res"][source.get("resolution")] = LIVE["res"].get(source.get("resolution"), 0) + 1
    LIVE["rows"][name] = {"state": "done" if found else "none", "count": len(found)}


def names(profile):
    """Scraper names in the order of the profile; new ones at the end."""
    usable = [n for n in REGISTRY if n not in coco.PACKS or coco.installed(n)]   # packs only when installed
    order = [n for n in profile["scrapers"].get("order") or [] if n in usable]
    return order + [n for n in usable if n not in order]


FAIL_RUNS = 2              # a scraper that failed this many searches in a row (an error or too slow) ...
FAIL_PAUSE = 120           # ... is skipped for this many seconds, so an outage does not make every search wait


def _resting(selection):
    """The scrapers that failed FAIL_RUNS times in a row lately: skipped for now (one try again after FAIL_PAUSE)."""
    state, now, out = util.load_json(FAILS, {}), time.time(), []
    for name in selection:
        row = state.get(name) or {}
        if row.get("runs", 0) >= FAIL_RUNS and now - row.get("at", 0) < FAIL_PAUSE:
            out.append(name)
            util.log("%s: skipped for %d more min (failed %d searches in a row)"
                     % (name, max(1, (FAIL_PAUSE - (now - row["at"])) // 60), row["runs"]))
    return out


def _remember(selection, jobs):
    """Counts failed searches per scraper; an answer (also 0 results) resets it."""
    state, changed = util.load_json(FAILS, {}), False
    for name in selection:
        job = jobs.get(name)
        failed = job is None or not job.done() or job.exception() is not None
        if failed:
            row = state.get(name) or {}
            state[name] = {"runs": row.get("runs", 0) + 1, "at": time.time()}
            changed = True
        elif name in state:
            state.pop(name)
            changed = True
    if changed:
        util.save_json(FAILS, state)


def _run(selection, profile, meta):
    """Returns (sources in scraper order, did anything answer?, was an address missing everywhere?)."""
    per = profile["scrapers"].get("per") or {}
    resting = _resting(selection)
    if resting and len(resting) < len(selection):
        selection = [n for n in selection if n not in resting]      # never all of them: then they all get a try
        for name in resting:                    # still shown on the search screen: with a cross, 'paused'
            LIVE["order"].append(name)
            LIVE["rows"][name] = {"state": "error", "count": 0, "rest": True}
    pool = ThreadPoolExecutor(max_workers=max(1, len(selection)))
    jobs = {}
    for name in selection:
        LIVE["order"].append(name)
        LIVE["rows"][name] = {"state": "busy", "count": 0}
        jobs[name] = pool.submit(REGISTRY[name], meta)
        jobs[name].add_done_callback(lambda job, name=name: _finished(name, job, int(per.get(name, {}).get("max") or 0)))
    wait(list(jobs.values()), timeout=max(5, int(profile["scrapers"].get("wait") or 30)))
    pool.shutdown(wait=False)
    _outcome(selection, jobs)
    _remember(selection, jobs)
    collected, answered, unset = [], False, 0
    for name in selection:
        job = jobs[name]
        if not job.done():
            util.log("%s: took too long" % name)
            continue
        try:
            found = job.result()
        except Exception as error:      # noqa: BLE001 - one scraper's error must not hide the others (or look like 'not set up')
            util.log("%s: %s: %s" % (name, type(error).__name__, error))
            continue
        if found is None:
            unset += 1
            continue
        answered = True
        limit = int(per.get(name, {}).get("max") or 0)
        for source in found[:limit] if limit else found:
            collected.append(dict(source, scraper=name))
    return collected, answered, unset == len(selection)


def ready(source):
    """Some scrapers only make their link when you press play. True when the source has a link."""
    job = source.get("resolve")
    if source.get("url") or not job:
        return bool(source.get("url"))
    source["url"] = LINKS[job["scraper"]](job) or ""
    return bool(source["url"])


def finder_missing():
    """The debrid services that are filled in while nothing is there to find sources (no AIOStreams, Easynews, TorBox,
    Usenet or scraper pack): then the 'set up a scraper' message has to say exactly that. [] otherwise."""
    import debrid
    if configured():
        return []
    names = dict((s, n) for s, n, _k in debrid.SERVICES)
    return [names[s] for s in debrid.active()]


def configured():
    """Scraper names that are filled in in the settings, read again here (not in the search threads)."""
    import debrid
    out = []
    if util.setting("manifest_url"):
        out.append("AIOStreams")
    if util.setting("easynews_user") and util.setting("easynews_pass"):
        out.append("Easynews")
    if util.flag("nzb_on") and util.setting("nzb_host") and (any(util.setting("nzb_ix%d_url" % n) for n in range(1, 11)) or util.flag("nzb_free_nzbindex")):
        out.append("Usenet")
    if debrid.active():
        out += [n for n in coco.PACKS if coco.installed(n)]
    return out


def _outcome(selection, jobs):
    """One log line: what each scraper did, for an error report."""
    parts = []
    for name in selection:
        job = jobs.get(name)
        if job is None or not job.done():
            parts.append("%s=too slow" % name)
            continue
        try:
            found = job.result()
        except Exception as error:      # noqa: BLE001
            parts.append("%s=%s" % (name, type(error).__name__))
            continue
        parts.append("%s=%s" % (name, "not set up" if found is None else len(found)))
    util.log("scrapers: " + ", ".join(parts))


def search(meta):
    """Returns (ranked sources, None) or (None, 'address', 'failed', 'off' or 'above')."""
    if meta.get("background") or meta.get("no_subcheck"):       # nobody waits for this one
        return _search(meta)
    import speedtest
    speedtest.searching(True)               # the weekly speed measurement makes way for a search
    try:
        return _search(meta)
    finally:
        speedtest.searching(False)


def _search(meta, again=True):
    import subcheck
    subtitles = subcheck.start(meta) if not meta.get("no_subcheck") else None
    if meta.get("kind") == "episode":
        import tmdbextra                        # the order of episodes you chose for this series (DVD, absolute ...)
        meta = tmdbextra.for_search(meta)
    profile = ranking.active()
    per = profile["scrapers"].get("per") or {}
    order = [n for n in names(profile) if not per.get(n, {}).get("off")]
    _reset_live()
    main = [n for n in order if not per.get(n, {}).get("fallback")]
    spare = [n for n in order if per.get(n, {}).get("fallback")]
    found, answered, unset = _run(main, profile, meta) if main else ([], False, True)
    if not found and spare:
        extra, answered_spare, unset_spare = _run(spare, profile, meta)
        found, answered, unset = extra, answered or answered_spare, unset and unset_spare
    elif spare:
        unset = False                      # the reserve scrapers did not run, so they may well be set up
    if not answered and not found:
        # 'address' (= 'set up a scraper first') only when not one scraper, main or reserve, is set up
        util.log("search: no answer (%s)" % ("nothing set up" if unset else "scrapers did not answer"))
        if unset:
            filled = configured()
            for _ in range(3):                  # Kodi can give an empty setting for a moment while settings are saved
                if filled:
                    break
                import xbmc
                if xbmc.Monitor().waitForAbort(1):
                    break
                filled = configured()
            if filled:
                switched_off = [n for n in filled if per.get(n, {}).get("off")]
                if switched_off and len(switched_off) == len(filled):
                    util.log("search: %s switched off in profile '%s'" % (", ".join(switched_off), profile.get("name")))
                    return None, "off"
                # filled in, yet the search saw nothing: read too early or a hiccup; once more, then 'failed'
                util.log("search: scrapers are filled in (%s), but said 'not set up'" % ", ".join(filled))
                if again:
                    return _search(meta, again=False)
                return None, "failed"
        return None, "address" if unset else "failed"
    import twins
    found = twins.drop(found, meta)                    # another series with the same name and year (The Stranger 2020)
    import learn
    fitting = subcheck.mark(subtitles, found)          # before ranking, so the order of sources can use NL-SUBS
    ranked = ranking.heavy_last(learn.adjust(ranking.apply(found, profile, meta["kind"], order, meta.get("lang") or "")))
    if not ranked and ranking.only_above_max(found, profile, meta["kind"]):
        util.log("search: %d sources, all above the maximum quality or hidden by the filters" % len(found))
        return None, "above"
    # ranking.apply hands back copies: the sources that fit a subtitle are known by their mark, not by the old objects
    return subcheck.first(ranked, {id(s) for s in ranked if s.get("subs_online")} if fitting else set()), None


def rerank(sources, meta):
    """The same order as a search gives, again for these sources (their labels changed after the file check). The same
    objects come back (the list window keeps working with them), in the new order; their 'why' is brought up to date."""
    import learn
    import subcheck
    profile = ranking.active()
    per = profile["scrapers"].get("per") or {}
    order = [n for n in names(profile) if not per.get(n, {}).get("off")]
    marked = [dict(s, _place=n) for n, s in enumerate(sources)]
    ranked = ranking.heavy_last(learn.adjust(ranking.apply(marked, profile, meta.get("kind") or "movie", order, meta.get("lang") or "")))
    ranked = subcheck.first(ranked, {id(s) for s in ranked if s.get("subs_online")})
    out, seen = [], set()
    for copy in ranked:
        place = copy.get("_place")
        if place is None or place in seen:
            continue
        seen.add(place)
        original = sources[place]
        for key in ("why", "dub", "trash_low"):
            if key in copy:
                original[key] = copy[key]
        out.append(original)
    out += [s for n, s in enumerate(sources) if n not in seen]     # anything the ranking left out keeps its place at the end
    never = lambda s: s.get("locked") or s.get("gone")      # noqa: E731 - locked, or taken down: never playable
    return [s for s in out if not never(s)] + [s for s in out if never(s)]      # last of all
