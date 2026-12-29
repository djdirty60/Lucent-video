# -*- coding: utf-8 -*-
"""Background service: resume point, Trakt scrobbling and the next episode."""
import json
import threading
import time

import xbmc

import creditsend
import library
import libwatch
import newseason
import remote
import tmdb
import tracker
import util
import watchlog

T = util.T

# only loaded the first time they are needed: the service stays small while nothing plays
alerts, dialogs, learn, player, prefetch, scrapers = (util.lazy(n) for n in ("alerts", "dialogs", "learn", "player", "prefetch", "scrapers"))

BROKEN_BEFORE_END = 180     # seconds
PREFETCH_BEFORE_END = 300   # seconds


class Watcher(xbmc.Player):
    def __init__(self):
        xbmc.Player.__init__(self)
        self.current = None
        self.log = watchlog.Log()               # real watching time, picture kind and sessions for 'Your year of watching'
        self.position = 0.0
        self.total = 0.0
        self.asked_next = False
        self.dialog = None
        self.following = None     # the next episode, while it should still start
        self.auto_next = False    # start it when this video ends
        self.prefetched = False
        import known
        self.pauses = known.Pauses(self)
        self.video_number = 0     # which video: a credits watcher stops when it changes
        self.started_at = 0.0
        self.paused_at = 0.0
        self.recapping = False    # the 'back after a long pause' screen is open: its own pause and play are not events
        import skipper
        self.marker = skipper.Marker()  # adding a missing intro to TheIntroDB at a pause
        self.skip_parts = None
        self.credit_lead, self.credit_checked = 0, 0.0

    def percent(self):
        return min(100.0, self.position * 100.0 / self.total) if self.total else 0.0

    def _scrobble(self, state, meta=None, percent=None):
        meta = meta or self.current
        value = self.percent() if percent is None else percent
        if meta:
            threading.Thread(target=tracker.scrobble, args=(state, meta, value, self.position, self.total), daemon=True).start()

    def onPlayBackStarted(self):  # noqa: N802 - Kodi callback name
        self._armed = True                      # a new video: its first onAVStarted counts

    def _first_av(self):
        """Kodi can call onAVStarted again during one video (seen when switching sound tracks with passthrough on):
        only the first call of a video counts, so a sound switch never starts the start-of-video work again."""
        try:
            playing = self.getPlayingFile()
        except RuntimeError:
            playing = ""
        first = getattr(self, "_armed", False) or playing != getattr(self, "_av_file", None)
        self._armed, self._av_file = False, playing
        if not first:
            xbmc.log("[lucent.video] player: onAVStarted again for the same video (sound or picture change): ignored", xbmc.LOGINFO)
        return first

    def onAVStarted(self):
        if not self._first_av():
            return
        util.HOME.clearProperty("lucent.video.memory")
        self.cinema = False
        self.video_number += 1
        self.started_at, self.paused_at, self.recapping = time.time(), 0.0, False
        self.log.end()
        self.marker.reset()
        self.skip_parts = None
        threading.Thread(target=self._cinema_start, daemon=True).start()
        raw = util.HOME.getProperty(player.HANDOFF)
        if not raw:
            self.current = None
            return
        now = json.loads(raw)
        if time.time() - now.get("started", 0) > 300:   # left over: this video is not ours
            self.current = None
            return
        util.HOME.clearProperty(player.HANDOFF)
        util.log("start: picture %.1f s after the choice (%s)" % (time.time() - now.get("started", time.time()), now.get("service") or "?"))
        self.current, self.asked_next, self.following, self.auto_next, self.prefetched = now, False, None, False, False
        self.credit_lead, self.credit_checked = 0, 0.0     # where the end credits begin (creditsend.py)
        try:
            self.position = self.getTime()           # Kodi may already have started at the resume point itself
        except RuntimeError:
            self.position = 0.0
        self.learned = False
        self.buffering, self.stalls, self.asked_lighter = 0, [], False
        self.total = self.getTotalTime() or 0.0
        import credits
        threading.Thread(target=credits.Watch(self, dict(now), self.video_number).run, daemon=True).start()
        import skipper
        threading.Thread(target=skipper.Watch(self, dict(now), self.video_number).run, daemon=True).start()
        if now.get("resume"):
            self.position = float(now["resume"])
            threading.Thread(target=self._check_resume, args=(now, self.video_number), daemon=True).start()
        self._scrobble("start")
        threading.Thread(target=self._log_server, args=(now,), daemon=True).start()
        self.streams = None
        threading.Thread(target=self._series_streams, args=(now,), daemon=True).start()

    def _log_server(self, now):
        if now.get("url"):
            first = player.describe({"url": now["url"]}).replace("server ", "")
            util.log("picture comes from server %s (link given to %s)" % (player.final_server({"url": now["url"]}), first))

    def _check_resume(self, now, number):
        """Kodi starts at the resume point itself. Only when it did not: jump there, once the picture runs steadily."""
        wanted = float(now["resume"])
        monitor = xbmc.Monitor()
        for _ in range(16):                                   # up to 8 seconds: the TV may switch its refresh rate first
            if monitor.waitForAbort(0.5) or self.video_number != number or self.current is not now:
                return
            try:
                at = self.getTime()
            except RuntimeError:
                return
            if abs(at - wanted) < 30:
                util.log("started at the resume point: %ds" % int(at))
                return
            if at > 2 and not xbmc.getCondVisibility("Player.Caching"):
                break
        try:
            util.log("Kodi did not start at the resume point (%ds): jumping to %ds" % (int(self.getTime()), int(wanted)))
            self.seekTime(wanted)
        except RuntimeError:
            pass

    def _series_streams(self, meta):
        import streammem
        chained = time.time() - getattr(self, "next_at", 0.0) < 180
        self.next_at = 0.0
        if streammem.has_memory(meta):
            util.HOME.setProperty("lucent.video.memory", "1")      # the general language rules (subwatch.py) step aside
        if xbmc.Monitor().waitForAbort(7) or self.current is not meta:
            return
        try:
            streammem.apply(meta)
        except Exception as error:      # noqa: BLE001 - never break playback
            util.log("series sound/subtitle: %s" % type(error).__name__)
        if chained and not xbmc.Monitor().waitForAbort(1) and self.current is meta:
            try:
                streammem.restart_subtitle()
            except Exception as error:      # noqa: BLE001
                util.log("subtitle restart: %s" % type(error).__name__)

    def watch_buffering(self, meta):
        """Keeps loading? Offer once to continue with a much smaller version of the same title, at the same place."""
        if xbmc.getCondVisibility("Player.Caching"):
            self.buffering += 1
            return
        if self.buffering >= 2:
            util.log("buffering for %ds at %ds" % (self.buffering, int(self.position)))
        if getattr(self, "asked_lighter", True) or not meta.get("lighter") or not util.flag("lighter"):
            self.buffering = 0
            return
        if self.buffering >= 2 and self.position > 30:
            self.stalls = [t for t in self.stalls if time.time() - t < 180] + [time.time()]
        long_stall = self.buffering >= 12 and self.position > 30
        self.buffering = 0
        if long_stall or len(self.stalls) >= 3:
            util.log("keeps buffering at %ds (%s): lighter version offered" % (int(self.position), "long stall" if long_stall else "3 stalls in 3 minutes"))
            self.asked_lighter = True
            threading.Thread(target=self._offer_lighter, args=(meta,), daemon=True).start()

    def _offer_lighter(self, meta):
        import xbmcgui
        if not xbmcgui.Dialog().yesno("Lucent", util.T("De video blijft haperen. Verder kijken met een lichtere versie, op dezelfde plek?",
                                                      "The video keeps buffering. Continue with a lighter version, at the same place?")):
            return
        if self.current is not meta:
            return
        position, self.current = self.position, None
        self.close_dialog()
        if not player.resume_elsewhere(meta, position, lighter=True):
            util.notify(util.T("Geen lichtere versie gevonden", "No lighter version found"))

    def onPlayBackSeek(self, time_ms, offset_ms):
        if self.current:
            util.log("jumped to %ds (%+ds)" % (int(time_ms / 1000), int(offset_ms / 1000)))

    def onPlayBackPaused(self):
        if self.recapping:
            return
        self.paused_at = time.time()
        if self.position >= 60:
            self._scrobble("pause")
        if getattr(self, "cinema", False):
            import homey
            homey.signal("pauze")
        self.pauses.paused(self.current)

    def onPlayBackResumed(self):
        if self.recapping:
            return
        paused_for, self.paused_at = (time.time() - self.paused_at if self.paused_at else 0.0), 0.0
        import pauserecap
        if paused_for >= pauserecap.AFTER and pauserecap.wanted():
            try:
                long_video = (self.getTotalTime() or 0) >= 600
            except RuntimeError:
                long_video = False
            if long_video:
                self.recapping = True
                self.pauses.resumed()
                self.pause()                                   # hold it while the last lines are shown
                threading.Thread(target=self._recap, args=(paused_for,), daemon=True).start()
                return
        self._resumed()

    def _recap(self, paused_for):
        import pauserecap
        try:
            pauserecap.show(self, self.current, paused_for, self.started_at)
        except Exception as error:      # noqa: BLE001 - the video must always go on
            util.log("pause recap: %s: %s" % (type(error).__name__, error))
            if xbmc.getCondVisibility("Player.Paused"):
                self.pause()
        xbmc.Monitor().waitForAbort(1)                       # Kodi's own 'resumed' for it comes first
        self.recapping = False
        self._resumed()

    def _resumed(self):
        self._scrobble("start")
        self.pauses.resumed()
        if getattr(self, "cinema", False):
            import homey
            homey.signal("verder")

    def _cinema_start(self):
        """Homey 'start' for a film or episode (10 minutes or longer, not a trailer). A stream often does not know its
        length at the very first moment: wait a few seconds for it."""
        import homey
        if not homey.address():
            return
        monitor = xbmc.Monitor()
        for _ in range(20):
            try:
                if not self.isPlayingVideo():
                    return
                total = self.getTotalTime() or 0
            except RuntimeError:
                total = 0
            if total:
                break
            if monitor.waitForAbort(0.5):
                return
        if total >= 600:
            self.cinema = True
            tag = "start-serie" if self._is_episode() else "start-film"
            homey.signal(tag)
            util.log("Homey: %s sent" % tag)
        else:
            util.log("Homey: no start (shorter than 10 minutes or length unknown)")

    def _is_episode(self):
        """Film or episode: Lucent's own details, else what Kodi knows of the video that plays."""
        meta = self.current or {}
        if meta.get("kind"):
            return meta["kind"] == "episode"
        try:
            if self.getVideoInfoTag().getMediaType() == "episode":
                return True
        except RuntimeError:
            pass
        return bool(xbmc.getInfoLabel("VideoPlayer.TVShowTitle"))

    def _cinema_end(self):
        self.pauses.resumed()
        if getattr(self, "cinema", False):
            self.cinema = False
            import homey
            homey.signal("einde")

    def close_dialog(self):
        if self.dialog:
            self.dialog.finish()
            self.dialog = None

    def finish(self):
        """Save where the video stopped. Safe to call twice."""
        self.log.end()
        self.close_dialog()
        meta, self.current = self.current, None
        if not meta:
            return
        prefetch.soon()                         # Continue watching / next episodes changed: look them up shortly
        percent = self.percent()
        WATCHED_AT = util.watched_at()
        progress = util.load_json(player.LOCAL, {})
        key = player.progress_key(meta)
        if self.position >= 60 and percent < WATCHED_AT:
            progress[key] = {"position": self.position, "total": self.total, "at": time.time()}
        else:
            progress.pop(key, None)
        util.save_json(player.LOCAL, progress)
        if percent >= WATCHED_AT and not tracker.logged_in():
            tracker.mark_local(meta, True)
        if percent >= WATCHED_AT and meta.get("together"):
            import together
            threading.Thread(target=together.mark, args=(dict(meta), meta["together"]), daemon=True).start()
        if self.position >= 60 or percent >= WATCHED_AT:
            self._scrobble("stop", meta, percent)
        else:                                   # a start of a few seconds: no resume point of 1% on the account
            util.log("stopped within the first minute: no resume point sent")
        import streammem
        streammem.remember(meta, getattr(self, "streams", None))
        libwatch.played(meta)
        libwatch.sync_soon()
        tracker.forget_lists()
        import widgets
        for delay in (15, 75):                  # the account knows it a few seconds later, sometimes a minute
            threading.Timer(delay, widgets.after_watching).start()
        if percent >= WATCHED_AT and meta.get("kind") in ("movie", "episode"):
            threading.Timer(20, _tidy_watchlist, args=(dict(meta),)).start()       # after the account has the scrobble
        if percent >= WATCHED_AT and meta.get("kind") == "movie":
            import kompas
            kompas.after_film(meta)
        threading.Thread(target=_refresh_list_later, daemon=True).start()

    def play_next(self, meta):
        following, self.following = self.following, None
        self.auto_next = False
        self.next_at = time.time()
        if self.isPlayingVideo():
            # Started while the previous episode still played, Kodi kept that video's subtitle place (the subtitle stood
            # at the top until you stopped and started again). So the previous one is stopped first and the next one
            # starts fresh, like after a stop. finish() first: progress saved, and the stop is no 'link dropped'.
            self.finish()
            self.stop()
            monitor, waited = xbmc.Monitor(), 0.0
            while self.isPlayingVideo() and waited < 5:
                if monitor.waitForAbort(0.1):
                    return
                waited += 0.1
            util.log("next episode: the previous one stopped first (%.1fs), the next starts fresh" % waited)
        xbmc.executebuiltin("RunPlugin(%s)" % util.url_for(action="play", type="episode", tmdb=meta["tmdb"], season=following["season"],
                                                           episode=following["episode"], autoplay=1, **{"with": ",".join(meta.get("together") or [])}))

    def onPlayBackStopped(self):
        self._cinema_end()
        meta = self.current
        if meta:
            util.log("stopped at %ds of %ds" % (int(self.position), int(self.total)))
        if meta and meta.get("alternates") and self.total - self.position > BROKEN_BEFORE_END and player.link_is_dead(meta, self.position, self.total):
            position, self.current = self.position, None
            self.close_dialog()
            self._try_elsewhere(meta, position)
            return
        self.following, self.auto_next = None, False
        if meta and meta.get("kind") == "episode":
            import cinemanight
            cinemanight.after_episode(False)    # the episode before the film was stopped: no film after it
        self._learn_credits(meta)
        self.finish()
        if util.flag("memory_tidy"):
            import memory
            memory.after_watching()             # RAM let go a few seconds after you stop

    def _try_elsewhere(self, now, position):
        threading.Thread(target=player.resume_elsewhere, args=(now, position), daemon=True).start()

    def onPlayBackError(self):
        util.log("playback error at %ds" % int(self.position))
        now, position = self.current, self.position
        learn.record((now or json.loads(util.HOME.getProperty(player.HANDOFF) or "{}")).get("learn"), False)
        if not now:                  # it did not even start
            raw = util.HOME.getProperty(player.HANDOFF)
            if not raw:
                return
            now, position = json.loads(raw), json.loads(raw).get("resume") or 0
            util.HOME.clearProperty(player.HANDOFF)
        self.close_dialog()
        self.current = None
        self._try_elsewhere(now, position)

    def onPlayBackEnded(self):
        meta = self.current
        if meta:
            util.log("ended at %ds of %ds" % (int(self.position), int(self.total)))
        if meta and self.total and self.total - self.position > BROKEN_BEFORE_END and meta.get("alternates"):
            position, self.current = self.position, None     # ended far too early: the link broke
            self.close_dialog()
            self._try_elsewhere(meta, position)
            return
        import cinemanight
        if util.HOME.getProperty(cinemanight.THEN) and meta and meta.get("kind") == "episode":
            self.finish()                       # cinema evening: the episode before the film is over, the film starts
            cinemanight.after_episode(True)
            return
        go = bool(meta and self.following and self.auto_next) and not (meta or {}).get("bedtime_last")
        if go:
            self.pauses.resumed()           # the next episode follows: the lights stay as they are
        else:
            self._cinema_end()
        self.finish()
        if not go and util.flag("memory_tidy"):
            import memory
            memory.after_watching()
        if meta and meta.get("bedtime_last"):
            import bedtime
            threading.Thread(target=bedtime.after_last, daemon=True).start()
        if go:
            util.HOME.setProperty(player.RUN, str(run_count() + 1))
            self.play_next(meta)

    def prefetch(self, meta):
        """Finds the sources of the next episode in advance and keeps them, so 'Next' skips the search. When the source
        that will be played is a Usenet release, its NZB is fetched and the release opened as well: it starts at once."""
        try:
            step = tmdb.next_episode(meta["tmdb"], int(meta["season"]), int(meta["episode"]))
            following = step and player.title_meta("episode", meta["tmdb"], step["season"], step["episode"])
            if not following:
                return
            started = time.time()
            found, _problem = scrapers.search(following)
            if not found:
                return
            prefetch.keep(following, found)
            util.log("next episode: %d sources found in advance in %.1f s" % (len(found), time.time() - started))
            first = player.would_play(following, found)
            job = (first or {}).get("resolve") or {}
            if job.get("scraper") == "Usenet" and not first.get("url"):
                from nzb import source as nzb_source
                nzb_source.warm(job)
        except util.HttpError:
            pass
        except Exception as error:          # noqa: BLE001 - only a quicker start; never disturb what plays now
            util.log("next episode: not ready in advance (%s)" % type(error).__name__)

    def open_next(self, meta):
        if meta.get("bedtime_last"):          # the last one for today: no next episode
            return
        try:
            step = tmdb.next_episode(meta["tmdb"], int(meta["season"]), int(meta["episode"]))
            self.following = step and player.title_meta("episode", meta["tmdb"], step["season"], step["episode"])
        except util.HttpError:
            self.following = None
        if not self.following:
            return
        limit = util.number("still_after", 3)
        if limit and run_count() >= limit:
            self.dialog, self.auto_next = dialogs.still_dialog(self.following.get("show") or "", run_count() + 1), False
        else:
            self.dialog, self.auto_next = dialogs.next_dialog(self.following), True

    def follow_dialog(self, meta):
        """Handles a button that was pressed on the screen next to the video."""
        dialog = self.dialog
        if dialog.result is None:
            if not dialog.closed:
                dialog.countdown(self.total - self.position)
            return
        answer, self.dialog = dialog.result, None
        if answer == "now":
            util.HOME.clearProperty(player.RUN)
            self.finish()
            self.play_next(meta)
        elif answer == "stop" and isinstance(dialog, dialogs.Still):
            self.following = None
            self.stop()
        elif answer == "stop":
            self.following, self.auto_next = None, False
        elif answer == "continue":
            util.HOME.clearProperty(player.RUN)
            self.auto_next = True

    def tick(self):
        if not self.current or not self.isPlayingVideo():
            return
        if util.HOME.getProperty("lucent.video.intromark"):          # the button 'Mark intro' (action=intro_mark)
            util.HOME.clearProperty("lucent.video.intromark")
            threading.Thread(target=self.marker.press, args=(self, self.current, self.skip_parts or {}), daemon=True).start()
        try:
            self.position = self.getTime()
            self.total = self.getTotalTime() or self.total
        except RuntimeError:
            return
        meta = self.current
        self.log.tick(meta, self.position)
        self.watch_buffering(meta)
        if meta.get("kind") == "episode" and int(self.position) % 20 == 0 and self.position > 15:
            import streammem
            self.streams = streammem.snapshot() or getattr(self, "streams", None)
        if not getattr(self, "learned", True) and self.position - float(meta.get("resume") or 0) >= learn.GOOD_AFTER:
            self.learned = True
            learn.record(meta.get("learn"), True)
        if util.HOME.getProperty("lucent.video.creditsmark"):        # the button 'Credits start here' (action=credits_mark)
            util.HOME.clearProperty("lucent.video.creditsmark")
            self.mark_credits(meta)
            return
        if meta["kind"] == "episode" and not self.prefetched and util.flag("next_episode") and self.total \
                and self.total - self.position <= max(PREFETCH_BEFORE_END, self.credit_lead + 60):
            self.prefetched = True
            threading.Thread(target=self.prefetch, args=(meta,), daemon=True).start()
        if self.dialog:
            self.follow_dialog(meta)
            return
        if meta["kind"] != "episode" or self.asked_next or not util.flag("next_episode") or not self.total:
            return
        if util.HOME.getProperty("lucent.video.cinema.then"):     # cinema evening: the film follows, not the next episode
            return
        left = self.total - self.position
        if self.position > 60 and time.time() - self.credit_checked > 30 and left < 900:
            self.credit_checked = time.time()            # chapters and TheIntroDB are known by now; looked at twice a minute
            lead, why = creditsend.lead(meta, self.total, self.skip_parts)
            if lead and lead != self.credit_lead:
                util.log("next episode: card %ds before the end (%s)" % (lead, why))
            self.credit_lead = lead
        named = left <= creditsend.LONGEST and creditsend.in_credits_chapter()
        if named or left <= max(util.number("next_seconds", 45), self.credit_lead):
            if named:
                util.log("next episode: the credits chapter began (%ds before the end)" % left)
            self.asked_next = True
            self.open_next(meta)

    def _learn_credits(self, meta):
        """You stopped (watched) in the last minutes of an episode: the credits begin about there."""
        if not meta or meta.get("kind") != "episode" or self.total < 600:
            return
        left = self.total - self.position
        if self.percent() >= util.watched_at() and left <= creditsend.LEARN_LONGEST:
            creditsend.remember(meta, left)

    def mark_credits(self, meta):
        """'Credits start here': counts for the whole series from now on, opens 'Next episode' and offers TheIntroDB."""
        if not meta or meta.get("kind") != "episode" or not self.total:
            return util.notify(T("Alleen bij afleveringen van Lucent", "Only with episodes of Lucent"))
        left = self.total - self.position
        if not creditsend.remember(meta, left, marked=True):
            return util.notify(T("Dat is te ver van het einde voor de aftiteling", "That is too far from the end for the credits"))
        util.notify(T("Onthouden voor deze serie: aftiteling %d:%02d voor het einde", "Kept for this series: credits %d:%02d before the end")
                    % (int(left) // 60, int(left) % 60))
        self.credit_lead = int(left)
        threading.Thread(target=creditsend.submit, args=(dict(meta), self.position, self.total), daemon=True).start()
        if not self.asked_next and not self.dialog and util.flag("next_episode"):
            self.asked_next = True
            self.open_next(meta)


def _refresh_list_later():
    """After stopping: refresh the Lucent list you came back to, so 'Continue watching' shows where you stopped.
    Not at once: Kodi first closes the player and, with 'refresh rate On Start/Stop', switches the screen back (on
    Android the window is even destroyed and made again). Refreshing in that moment made the list fail and show
    'This folder is empty' (skin issue #39). Only a Lucent list is refreshed, never another add-on's folder."""
    monitor = xbmc.Monitor()
    for _ in range(40):                                  # up to 10 s for the player and the screen to settle
        if monitor.waitForAbort(0.25):
            return
        if xbmc.getCondVisibility("Player.HasMedia"):
            return                                       # something plays again (the next episode): nothing to refresh
        if not xbmc.getCondVisibility("Window.IsActive(fullscreenvideo) | Window.IsActive(videoosd) | System.HasActiveModalDialog"):
            break
    else:
        return
    if monitor.waitForAbort(1.5):
        return
    if xbmc.getCondVisibility("Window.IsActive(videos)") and \
            xbmc.getInfoLabel("Container.FolderPath").startswith("plugin://plugin.video.lucent/") and \
            not xbmc.getCondVisibility("Container.IsUpdating | Player.HasMedia"):
        xbmc.executebuiltin("Container.Refresh")


def run_count():
    try:
        return int(util.HOME.getProperty(player.RUN) or 0)
    except ValueError:
        return 0


class Events(xbmc.Monitor):
    def onSettingsChanged(self):
        try:
            import libctx
            libctx.publish()                    # Usenet set up? ('Get season ready' in the library's context menu)
        except Exception:                       # noqa: BLE001
            pass
        try:
            import posters
            posters.check_soon()                # a new poster pattern: is it reachable?
        except Exception:                       # noqa: BLE001
            pass
        try:
            import replay
            replay.apply_key()
        except Exception as error:      # noqa: BLE001 - a key is never a reason for the service to stop
            util.log("replay key: %s" % type(error).__name__)

    def onNotification(self, sender, method, data):
        if method == "VideoLibrary.OnUpdate":
            try:
                libwatch.on_notification(method, data)
            except Exception as error:      # noqa: BLE001
                util.log("library event: %s" % type(error).__name__)


class SubtitleJobs:
    """Subtitles, spoken language and skip intro for every video (taken over from the Lucent skin)."""

    def __init__(self):
        import subconf
        import subwatch
        self.swap_at = 0.0
        import subs_builtin
        import trakt
        for job in (subconf.migrate, subs_builtin.take_over_once, self.switch_once, subconf.publish, trakt.relink_notice):
            try:
                job()
            except Exception as error:      # noqa: BLE001 - the service must start anyway
                util.log("subtitles start: %s" % type(error).__name__)
        self.watcher = subwatch.Watcher()      # a player listener: looks when any video starts

    @staticmethod
    def switch_once():
        import subwatch
        if util.setting("subs_switched") != "true" and xbmc.getCondVisibility("System.HasAddon(service.subtitles.lucent)"):
            subwatch.switch_once()

    def swap(self):
        """Kodi's own subtitle search opened (for example by another add-on's auto-search): Lucent's list instead."""
        import subconf
        now = time.time()
        if now - self.swap_at < 8 or not xbmc.getCondVisibility("Window.IsActive(subtitlesearch)"):
            return
        if subconf.on("lucent.subs.native.off") or not xbmc.getCondVisibility("Player.HasVideo"):
            return
        self.swap_at = now
        xbmc.executebuiltin("Dialog.Close(subtitlesearch,true)")
        try:
            started = float(util.HOME.getProperty("lucent.play.start") or 0)
        except ValueError:
            started = 0
        if subconf.text("lucent.subs.mode") == "background" and now - started < 90:
            xbmc.executebuiltin("RunPlugin(plugin://plugin.video.lucent/?action=subs_background)")
            util.log("Kodi's subtitle search -> Lucent background pick")
        else:
            xbmc.executebuiltin("RunPlugin(plugin://plugin.video.lucent/?action=subs_auto)")
            util.log("Kodi's subtitle search -> Lucent live list")

    def tick(self, seconds, playing):
        try:
            self.swap()
            if seconds % 3600 == 1800 and not playing:
                import subs_extra
                threading.Thread(target=subs_extra.check_wanted, daemon=True).start()
        except Exception as error:      # noqa: BLE001
            util.log("subtitle jobs: %s" % type(error).__name__)




def _tidy_watchlist(meta):
    try:
        tracker.forget_lists()
        tracker.tidy_watchlist(meta)
    except Exception as error:      # noqa: BLE001 - only tidying
        util.log("watchlist tidy: %s" % type(error).__name__)




_USENET = {"on": False}


def _usenet_tick(playing):
    """Usenet with your own provider: the local player server runs while the setting is on (loaded only then)."""
    if not (_USENET["on"] or util.flag("nzb_on")):
        return
    from nzb import server
    server.tick(playing)
    _USENET["on"] = bool(server._state["http"])           # noqa: SLF001 - same add-on


LIBRESUME = "lucent.video.libresume"      # tells the skin: library items may be started with 'noresume', we ask ourselves


def run():
    import report
    report.mark_start()                     # did Kodi stop cleanly last time? (a crash leaves the mark standing)
    util.HOME.setProperty(LIBRESUME, "1")
    monitor = Events()
    monitor.onSettingsChanged()
    watcher = Watcher()
    seconds = 0
    library.publish_status()
    threading.Thread(target=library.publish_counts, daemon=True).start()
    import kompas
    kompas.publish()
    subtitle_jobs = SubtitleJobs()
    import jumper
    jumper.start(monitor)
    while not monitor.waitForAbort(1):
        seconds += 1
        try:
            watcher.tick()
            if remote.wanted():
                remote.start()
            remote.tidy()
            if seconds % 5 == 0:
                _usenet_tick(watcher.isPlayingVideo())
            if seconds % 30 == 10:
                from nzb import vfs as nzb_vfs
                nzb_vfs.check_restart(watcher.isPlaying())      # vfs.lucent updated: Kodi needs a restart to use it
            if (seconds == 20 or seconds % 3600 == 30) and not watcher.isPlaying():    # is the poster maker (if any) reachable?
                import posters
                posters.check_soon()
            subtitle_jobs.tick(seconds, watcher.isPlayingVideo())
            # first check two minutes after starting, then every minute; never during a video
            if seconds >= 120 and seconds % 60 == 0 and not watcher.isPlaying() and library.due():
                threading.Thread(target=library.run, daemon=True).start()
            if seconds >= 180 and seconds % 60 == 0 and not watcher.isPlaying() and libwatch.sync_due() and not library.due():
                threading.Thread(target=libwatch.periodic, daemon=True).start()
            if util.HOME.getProperty(library.SYNC_WANTED):          # the library was just updated: marks follow
                util.HOME.clearProperty(library.SYNC_WANTED)
                threading.Thread(target=libwatch.periodic, daemon=True).start()
            if seconds >= 600 and seconds % 600 == 0 and not watcher.isPlaying() and newseason.due():
                threading.Thread(target=newseason.run, daemon=True).start()
            if seconds >= 60 and seconds % 30 == 0 and not watcher.isPlaying() and prefetch.due() and not prefetch.busy():
                threading.Thread(target=prefetch.run, daemon=True).start()
            if seconds >= 90 and seconds % 30 == 20 and not watcher.isPlaying():
                import speedtest
                if speedtest.due():                             # the weekly speed measurement, never while you wait
                    threading.Thread(target=speedtest.run, daemon=True).start()
            if seconds >= 150 and seconds % 600 == 150 and not watcher.isPlaying() and kompas.due():
                threading.Thread(target=kompas.run, daemon=True).start()
            if seconds >= 240 and seconds % 600 == 240 and not watcher.isPlaying():
                import fel
                if fel.due():                                   # a film of your lists came out on FEL Blu-ray
                    threading.Thread(target=fel.run, daemon=True).start()
            if seconds >= 240 and seconds % 120 == 0 and not watcher.isPlaying():
                import artsrc
                if artsrc.fill_due():                           # MediUX pictures, quietly in the background (1.0.33)
                    threading.Thread(target=artsrc.fill, daemon=True).start()
            if seconds >= 300 and seconds % 300 == 0 and not watcher.isPlaying() and alerts.due():
                threading.Thread(target=alerts.run, daemon=True).start()
            if seconds >= 90 and seconds % 300 == 90 and not watcher.isPlaying():
                import tracker
                import mdbtrack
                if tracker.active() is mdbtrack:                # MDBList 'Next up' ready before you open it
                    threading.Thread(target=mdbtrack.warm_next_up, daemon=True).start()
            if seconds % 86400 == 900 and not watcher.isPlaying():          # once a day: old saved answers away
                threading.Thread(target=util.cache_prune, daemon=True).start()
            if seconds >= 45 and seconds % 120 == 45 and not watcher.isPlaying():
                import skipper
                threading.Thread(target=skipper.migrate_once, daemon=True).start()
        except Exception as error:  # noqa: BLE001  a failing tick must never stop the service
            util.log("tick: %s" % type(error).__name__, xbmc.LOGERROR)
    _stop_servers()
    report.mark_stop()


def _stop_servers():
    """Kodi waits for every thread of the service when it stops it (an update, switching the add-on off, quitting) and
    kills it after 5 seconds: the two small web servers that run all the time stop here first."""
    for name, stop in (("usenet", _stop_usenet), ("phone keyboard", remote.stop)):
        try:
            stop()
        except Exception as error:          # noqa: BLE001 - stopping must go on
            util.log("stopping %s: %s" % (name, type(error).__name__))


def _stop_usenet():
    import sys
    server = sys.modules.get("nzb.server")              # only when it was ever loaded
    if server is not None and server._state["http"]:    # noqa: SLF001 - same add-on
        server.stop()
