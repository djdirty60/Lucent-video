# -*- coding: utf-8 -*-
"""Where the end credits of an episode begin, so 'Next episode' shows there and not only in the last seconds.

In this order:
1. TheIntroDB's credits (skipper.py offers those itself; used here only when 'Skip credits' is off).
2. The file's chapters: a chapter named like the credits (Credits, End Credits, Outro, ED, Aftiteling ...) shows the
   card as soon as it starts; otherwise the last chapter, when it starts in the last few minutes.
3. Learned per series: where you stopped (watched) in the last minutes of earlier episodes (the middle value of the
   last five, from two on), or where you pressed 'Credits start here' (action=credits_mark), which counts at once.
4. Settings > Play > seconds before the end (next_seconds): when nothing above knows it.
"""
import re
import statistics

import xbmc

import util

T = util.T
STORE = "credits_end.json"         # {show tmdb: {"learned": [seconds before the end ...], "marked": seconds}}
NAMES = re.compile(r"credit|outro|\bed\b|ending|end\s*titles|aftiteling|g[eé]n[eé]rique|abspann", re.I)
SHORTEST, LONGEST = 20, 600        # a lead (seconds before the end) outside this is not credits
CHAPTER_LONGEST = 360              # the last chapter counts as credits only when it starts in the last 6 minutes
LEARN_LONGEST = 360                # learning from a stop: only in the last 6 minutes
KEEP = 5


def _store():
    return util.load_json(STORE, {})


def _show(meta):
    return str(meta.get("tmdb") or "")


def chapter_lead(total):
    """Seconds before the end where the last chapter starts. Player.Chapters lists 'from,to' pairs in percent of the video,
    from one chapter start to the next (Kodi's PlayerGUIInfo GetChapters), so its last number is where the last
    chapter starts. At least three chapters: with fewer the last one is no sign of credits."""
    if not total:
        return 0
    try:
        numbers = [float(x) for x in (xbmc.getInfoLabel("Player.Chapters") or "").split(",") if x.strip()]
    except ValueError:
        return 0
    if len(numbers) < 4:
        return 0
    lead = total - max(numbers) * total / 100.0
    return int(lead) if SHORTEST <= lead <= CHAPTER_LONGEST else 0


def in_credits_chapter():
    """The chapter playing now is named like the credits."""
    return bool(NAMES.search(xbmc.getInfoLabel("Player.ChapterName") or ""))


def learned(meta):
    """(seconds before the end, how) learned for this series, or (0, '')."""
    entry = _store().get(_show(meta)) or {}
    if entry.get("marked"):
        return int(entry["marked"]), "marked"
    values = entry.get("learned") or []
    if len(values) >= 2:
        return int(statistics.median(values)), "learned"
    return 0, ""


def remember(meta, lead, marked=False):
    """A lead seen for this series: where you stopped in the credits, or 'Credits start here'."""
    show = _show(meta)
    if not show or not SHORTEST <= lead <= LONGEST:
        return False
    store = _store()
    entry = store.setdefault(show, {})
    if marked:
        entry["marked"] = int(lead)
    else:
        entry["learned"] = (entry.get("learned") or [])[-(KEEP - 1):] + [int(lead)]
    util.save_json(STORE, store)
    util.log("credits: %s %ds before the end for series %s" % ("marked" if marked else "learned", int(lead), show))
    return True


def forget(meta):
    store = _store()
    if store.pop(_show(meta), None) is not None:
        util.save_json(STORE, store)


def tidb_lead(parts, total):
    """TheIntroDB's credits as seconds before the end, only when skipper.py does not offer them itself."""
    import skipper
    if not parts or not parts.get("credits") or skipper.mode("credits") != skipper.OFF:
        return 0
    start = parts["credits"][0][0]
    lead = total - start
    return int(lead) if SHORTEST <= lead <= LONGEST else 0


def lead(meta, total, parts):
    """(seconds before the end to show 'Next episode', why). 0 = use the setting."""
    if parts and parts.get("credits"):
        import skipper
        if skipper.mode("credits") != skipper.OFF:
            return 0, ""                             # skipper.py offers the next episode at TheIntroDB's credits itself
    found = tidb_lead(parts, total)
    if found:
        return found, "TheIntroDB"
    found = chapter_lead(total)
    if found:
        return found, "chapters"
    found, how = learned(meta)
    if found:
        return found, how
    return 0, ""


def submit(meta, start, total):
    """'Credits start here' also to TheIntroDB, after asking, when you have your own key."""
    import skipper
    if not util.setting("tidb_key") or meta.get("kind") != "episode":
        return
    if not skipper._ask(T("Aftiteling aanmelden", "Add the credits"),                        # noqa: SLF001
                        T("Aftiteling vanaf %s ook naar TheIntroDB sturen?", "Also send the credits from %s to TheIntroDB?")
                        % skipper._clock(start), T("Versturen", "Send")):                    # noqa: SLF001
        return
    body = dict(skipper._ids(meta), segment="credits", start_sec=round(start, 1), end_sec=round(total, 1))   # noqa: SLF001
    if 300 <= total <= 21600:
        body["video_duration_ms"] = int(total * 1000)
    ok, reason = skipper._post("/submit", body)                                               # noqa: SLF001
    util.notify(T("Aftiteling aangemeld bij TheIntroDB. Dank je!", "Credits sent to TheIntroDB. Thank you!") if ok
                else T("Aanmelden lukte niet (%s)", "Sending failed (%s)") % reason)
