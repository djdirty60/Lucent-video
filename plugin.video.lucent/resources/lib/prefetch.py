# -*- coding: utf-8 -*-
"""Start at once: the sources for what you will most likely watch are looked up beforehand, in the background.
That is the top of 'Continue watching', your next episodes, and what you put ready for tonight. Pressing play then
skips the search screen. Also 'Ready for tonight': a film or episode you put on the list in the afternoon is
searched (with the subtitle check) before the evening, and you get a message when it is ready.

For the skin: the row plugin://plugin.video.lucent/?action=list&name=tonight&widget=1 and the Home property
lucent.video.tonight (number of titles ready for tonight)."""
import datetime
import time

import tracker
import util

player, ranking, scrapers = (util.lazy(n) for n in ("player", "ranking", "scrapers"))

T = util.T
FILE = "prefetch.json"
TONIGHT = "tonight.json"
KEEP = 90 * 60          # links stay fresh this long
EVERY = 15 * 60
PER_ROUND = 8
AT_ONCE = 2          # titles looked up side by side (more would weigh on a small box)
AFTER_WATCHING = 90  # seconds after you stop: Continue watching and your next episodes have just changed
MISSES = "prefetch_miss.json"     # titles a background search found nothing for: not asked again for a while
MISS_WAIT = 3 * 3600              # (an indexer at its background limit, or nothing out yet; you pressing play still searches)
_last = {"at": 0.0, "busy": False}


def key_of(kind, tmdb_id, season=None, episode=None):
    return "%s:%s:%s:%s" % (kind, tmdb_id, season or "", episode or "")


def due():
    return util.flag("prefetch") and time.time() - _last["at"] > EVERY


def busy():
    return _last["busy"]


def soon():
    """After watching: the next round comes in AFTER_WATCHING seconds instead of up to a quarter of an hour."""
    _last["at"] = min(_last["at"], time.time() - EVERY + AFTER_WATCHING)


def _candidates():
    out = []
    try:
        paused, following = tracker.paused(without_dropped=True)[:4], tracker.next_up()[:4]
    except util.HttpError as error:
        util.log("prefetch: account not reachable (%s)" % error)
        paused, following = [], []
    for row in paused:
        try:
            if row.get("type") == "movie":
                out.append(("movie", str(row["movie"]["ids"]["tmdb"]), None, None))
            else:
                out.append(("episode", str(row["show"]["ids"]["tmdb"]), int(row["episode"]["season"]), int(row["episode"]["number"])))
        except (KeyError, TypeError, ValueError):
            continue
    for show, season, episode in following:
        out.append(("episode", str(show), int(season), int(episode)))
    return out


def _fetch(entry, subtitles=False):
    kind, tmdb_id, season, episode = entry
    meta = player.title_meta(kind, tmdb_id, season, episode)
    if not meta:
        return None
    # background=True: scrapers with a daily budget (your Usenet indexers) keep most of it for when you press play
    sources, _problem = scrapers.search(dict(meta, background=True) if subtitles else dict(meta, no_subcheck=True, background=True))
    if not sources:
        return None
    return {"at": time.time(), "meta": meta, "sources": sources[:20]}


def _check_usenet(found):
    """For a title ready for tonight: when the source that will play is a Usenet release, fetch its NZB now and check
    every article (no data downloaded), so in the evening it starts at once and is known to be complete."""
    try:
        first = player.would_play(found["meta"], found["sources"])
        job = (first or {}).get("resolve") or {}
        if job.get("scraper") != "Usenet" or (first or {}).get("url"):
            return
        from nzb import source as nzb_source
        if nzb_source.ensure_nzb(job, "ready for tonight"):
            result = nzb_source.health(job)
            if result:
                found["health"] = list(result)
    except Exception as error:              # noqa: BLE001 - only extra certainty; the title stays ready either way
        util.log("prefetch: Usenet check (%s)" % type(error).__name__)


def run():
    if _last["busy"]:
        return
    _last["at"], _last["busy"] = time.time(), True
    try:
        _round()
    finally:
        _last["busy"] = False


def _round():
    store = {k: v for k, v in util.load_json(FILE, {}).items() if _fresh(v)}
    misses = {k: at for k, at in util.load_json(MISSES, {}).items() if time.time() - at < MISS_WAIT}
    wanted = [(e, False) for e in _candidates()] + [((t["type"], t["tmdb"], t.get("season"), t.get("episode")), True) for t in tonight()]
    skipped, todo = 0, []
    for entry, subtitles in wanted:
        key = key_of(*entry)
        if len(todo) >= PER_ROUND or any(key == k for k, _e, _s in todo) or (key in store and (store[key].get("keep") or time.time() - store[key].get("at", 0) < KEEP - 2 * EVERY)):
            continue                         # fresh enough; an older one is looked up again before it runs out
        if key in misses and not subtitles:
            skipped += 1                     # found nothing a short while ago: not again yet (tonight's titles are always tried)
            continue
        todo.append((key, entry, subtitles))

    def one(job):
        key, entry, subtitles = job
        try:
            found = _fetch(entry, subtitles)
            if found and subtitles:
                _check_usenet(found)          # ready for tonight: NZB fetched and every article checked, in advance
        except Exception as error:          # noqa: BLE001 - a failing scraper must never stop the service
            util.log("prefetch: %s" % type(error).__name__)
            found = None
        return key, found

    from concurrent.futures import ThreadPoolExecutor
    started = time.time()
    with ThreadPoolExecutor(max_workers=AT_ONCE) as pool:
        results = list(pool.map(one, todo))
    for key, found in results:
        if found:
            store[key] = found
            misses.pop(key, None)
        else:
            misses[key] = time.time()
    if todo:
        util.log("prefetch: %d title(s) looked up in %ds, %d found" % (len(todo), time.time() - started, sum(1 for _k, f in results if f)))
    util.save_json(FILE, store)
    util.save_json(MISSES, misses)
    if skipped:
        util.log("prefetch: %d title(s) skipped this round (nothing found for them in the last %d hours)" % (skipped, MISS_WAIT // 3600))
    tonight_ready(store)


def _fresh(entry):
    return time.time() - entry.get("at", 0) < entry.get("keep", KEEP)


def keep(meta, sources, keep=None):
    """Keep sources found elsewhere (the next episode while the current one plays; a season put ready) for take().
    keep: seconds they stay (a season pack: days; normal sources go stale in KEEP)."""
    store = {k: v for k, v in util.load_json(FILE, {}).items() if _fresh(v)}
    entry = {"at": time.time(), "meta": meta, "sources": sources[:20]}
    if keep:
        entry["keep"] = keep
    store[key_of(meta["kind"], meta["tmdb"], meta.get("season"), meta.get("episode"))] = entry
    util.save_json(FILE, store)


def take(params):
    """(meta, sources) found beforehand for this title, or (None, None)."""
    if not util.flag("prefetch"):
        return None, None
    key = key_of(params.get("type"), params.get("tmdb"), params.get("season"), params.get("episode"))
    entry = util.load_json(FILE, {}).get(key)
    if not entry or not _fresh(entry):
        return None, None
    import ranking
    sources = ranking.within_max(entry["sources"])      # you may have set a maximum quality since
    if not sources:
        return None, None
    util.log("starting at once: sources were found beforehand")
    return entry["meta"], sources


# ------------------------------------------------------------------ ready for tonight
def _until(added):
    """Until when a title stays ready: the next morning at 6. Put on the list after the evening started (late at
    night for tomorrow), it stays one evening longer: 'watch tomorrow'."""
    day = datetime.datetime.fromtimestamp(added)
    end = (day + datetime.timedelta(days=1)).replace(hour=6, minute=0, second=0, microsecond=0)
    if day.hour < 6:
        end -= datetime.timedelta(days=1)
    if day.hour >= util.number("tonight_hour", 19) + 2 or day.hour < 6:
        end += datetime.timedelta(days=1)
    return end.timestamp()


def tonight():
    data = util.load_json(TONIGHT, {})
    old_over = data.get("day") != datetime.date.today().isoformat() and datetime.datetime.now().hour >= 6
    # titles put there before this update have no 'until': they last until the next morning, as before
    return [e for e in data.get("items") or [] if (e["until"] > time.time() if "until" in e else not old_over)]


def add_tonight(params):
    meta = player.title_meta(params["type"], params["tmdb"], params.get("season") and int(params["season"]), params.get("episode") and int(params["episode"]))
    if not meta:
        return
    entries = [e for e in tonight() if key_of(e["type"], e["tmdb"], e.get("season"), e.get("episode")) != key_of(params["type"], params["tmdb"], params.get("season"), params.get("episode"))]
    title = meta["title"] if meta["kind"] == "movie" else "%s S%02dE%02d" % (meta.get("show") or "", int(meta["season"]), int(meta["episode"]))
    entries.append({"type": params["type"], "tmdb": str(params["tmdb"]), "season": params.get("season"), "episode": params.get("episode"),
                    "title": title, "told": False, "until": _until(time.time())})
    util.save_json(TONIGHT, {"day": datetime.date.today().isoformat(), "items": entries})
    _last["at"] = 0                         # look it up at the next round
    if entries[-1]["until"] - time.time() > 30 * 3600:
        util.notify(T("Klaargezet voor morgenavond: %s", "Ready for tomorrow evening: %s") % title)
    else:
        util.notify(T("Klaargezet voor vanavond: %s", "Ready for tonight: %s") % title)
    publish()


def tonight_ready(store):
    data = util.load_json(TONIGHT, {})
    hour = util.number("tonight_hour", 19)
    changed = False
    for entry in data.get("items") or []:
        found = store.get(key_of(entry["type"], entry["tmdb"], entry.get("season"), entry.get("episode")))
        tomorrow = entry.get("until", 0) - time.time() > 30 * 3600          # meant for tomorrow evening: not yet
        if found and not entry.get("told") and not tomorrow and datetime.datetime.now().hour >= hour - 1:
            best = found["sources"][0]
            tags = ranking.tags_of(best)
            bits = [best.get("resolution") or ""] + (["Dolby Vision"] if "dv" in tags else []) + ([T("NL-ondertitels", "Dutch subtitles")] if "nlsubs" in tags else [])
            if found.get("health"):
                present, total = found["health"]
                bits.append(T("✓ compleet", "✓ complete") if present >= total else
                            T("%d%% compleet", "%d%% complete") % int(100 * present // max(1, total)))
            util.notify(T("Vanavond staat klaar: %s · %s", "Ready for tonight: %s · %s") % (entry["title"], " · ".join(b for b in bits if b)))
            entry["told"] = True
            changed = True
    if changed:
        util.save_json(TONIGHT, data)
    publish()


def publish():
    util.HOME.setProperty("lucent.video.tonight", str(len(tonight())) if tonight() else "")


def tonight_titles():
    out = []
    for entry in tonight():
        meta = player.title_meta(entry["type"], entry["tmdb"], entry.get("season") and int(entry["season"]), entry.get("episode") and int(entry["episode"]))
        if meta:
            out.append(meta)
    return out
