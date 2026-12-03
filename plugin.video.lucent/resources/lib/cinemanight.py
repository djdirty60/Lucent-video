# -*- coding: utf-8 -*-
"""'Cinema evening': an evening that fits the time you have. You choose how long; Lucent puts a film of your watchlist
together with a short episode before it (the next one of a series you are watching), and plays them one after the other.
Your Homey gets the signal 'bioscoop' at the start (the tag of the Homey cinema mode), so a flow can dim the lights.

The film waits in Home property THEN while the episode plays; monitor.py starts it when the episode has ended, and
forgets it when you stop the episode yourself."""
from concurrent.futures import ThreadPoolExecutor

import xbmc
import xbmcgui

import tmdb
import tracker
import util

T = util.T
THEN = "lucent.video.cinema.then"           # the film's play address, while the episode before it plays
TIMES = ((90, T("1,5 uur", "1.5 hours")), (120, T("2 uur", "2 hours")), (150, T("2,5 uur", "2.5 hours")),
         (180, T("3 uur", "3 hours")), (210, T("3,5 uur", "3.5 hours")), (0, T("Geen grens", "No limit")))
SHORT = (8, 35)                             # an episode before the film: between 8 and 35 minutes
CHOICES = 6


def _clock(minutes):
    return "%du%02d" % (minutes // 60, minutes % 60) if minutes >= 60 else "%d min" % minutes


def _films(budget):
    """Unwatched films of your watchlist with a known running time that fits, best rated first."""
    try:
        listed = [p for p in tracker.pairs("watchlist_movie") if p[0] == "movie"][:150]
        seen = set(str(i) for i in (tracker.watched_movies() or {}))
    except util.HttpError:
        return []
    films = [m for m in tmdb.many(listed) if str(m.get("tmdb")) not in seen and m.get("runtime")]
    if budget:
        films = [m for m in films if m["runtime"] <= budget]
    return sorted(films, key=lambda m: (m.get("rating") or 0), reverse=True)


def _episodes():
    """The next episode of series you are watching, when it is short."""
    import router
    try:
        titles = router.next_up_titles()
    except Exception:  # noqa: BLE001 - no account or no answer: the evening is just the film
        return []
    return sorted((m for m in titles if SHORT[0] <= (m.get("runtime") or 0) <= SHORT[1]), key=lambda m: m.get("runtime") or 0)


def plans(budget):
    """[(film, episode or None, total minutes)]: for the best films, the episode that still fits before it."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        films_job, episodes_job = pool.submit(_films, budget), pool.submit(_episodes)
        films, episodes = films_job.result(), episodes_job.result()
    out, used = [], set()
    for film in films:
        room = (budget - film["runtime"]) if budget else SHORT[1]
        fits = [e for e in episodes if e["runtime"] <= room and (e.get("tmdb"), e.get("season"), e.get("episode")) not in used]
        episode = fits[-1] if fits else None                 # the longest that fits: the evening is filled best
        if episode:
            used.add((episode.get("tmdb"), episode.get("season"), episode.get("episode")))
        out.append((film, episode, film["runtime"] + (episode["runtime"] if episode else 0)))
        if len(out) >= CHOICES:
            break
    return out


def _line(plan):
    film, episode, total = plan
    text = "%s (%s)" % (film.get("title"), _clock(film["runtime"]))
    if episode:
        text = T("%s S%dE%d (%d min), daarna %s", "%s S%dE%d (%d min), then %s") % (
            episode.get("show") or "", episode.get("season") or 0, episode.get("episode") or 0, episode["runtime"], text)
    return "%s  -  %s" % (_clock(total), text)


def start():
    """action=cinema_night: choose the time, choose the evening, and it starts."""
    pick = xbmcgui.Dialog().select(T("Hoeveel tijd heb je vanavond?", "How much time do you have tonight?"), [t[1] for t in TIMES])
    if pick < 0:
        return
    budget = TIMES[pick][0]
    busy = xbmcgui.DialogProgress()
    busy.create(T("Bioscoopavond", "Cinema evening"), T("Een avond samenstellen ...", "Putting an evening together ..."))
    try:
        found = plans(budget)
    finally:
        busy.close()
    if not found:
        return util.notify(T("Geen film van je kijklijst past in die tijd", "No film of your watchlist fits in that time"))
    chosen = xbmcgui.Dialog().select(T("Kies je avond", "Choose your evening"), [_line(p) for p in found])
    if chosen < 0:
        return None
    film, episode, total = found[chosen]
    util.log("cinema evening: %s%s, %d min" % ("episode first, then " if episode else "", film.get("title"), total))
    import homey
    homey.signal("bioscoop")
    film_url = util.url_for(action="play", type="movie", tmdb=film["tmdb"])
    if episode:
        util.HOME.setProperty(THEN, film_url)
        xbmc.executebuiltin("RunPlugin(%s)" % util.url_for(action="play", type="episode", tmdb=episode["tmdb"],
                                                             season=episode["season"], episode=episode["episode"]))
    else:
        util.HOME.clearProperty(THEN)
        xbmc.executebuiltin("RunPlugin(%s)" % film_url)
    return None


def after_episode(ended):
    """Called by monitor.py when a video stops. ended=True: the episode ran out, so the film starts now."""
    url = util.HOME.getProperty(THEN)
    if not url:
        return False
    util.HOME.clearProperty(THEN)
    if not ended:
        util.log("cinema evening: the episode was stopped, the film waits")
        return False
    util.log("cinema evening: the episode ended, now the film")
    xbmc.executebuiltin("RunPlugin(%s)" % url)
    return True
