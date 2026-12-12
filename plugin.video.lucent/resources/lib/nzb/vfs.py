# -*- coding: utf-8 -*-
"""Hand an opened release to the add-on vfs.lucent (C++), when it is installed and the setting is on.

Lucent still finds and opens the release (NZB, first article, RAR or 7z layout). Then it writes a small plan beside
its settings, usenet-vfs/<token>.plan, and Kodi plays lucentv://<token>/<name>: vfs.lucent reads the articles itself,
so the film never passes through Python or the local web server. Spoelen in big films goes much faster that way.

The plan holds the provider's sign-in (as vfs.tmdbm does: base64, not secret). So it lives only in Lucent's own
profile folder, is never logged, and is removed as soon as the film has stopped for a minute, when the next film is
opened, and when the service stops.
"""
import base64
import os
import re
import secrets
import ssl
import time
import urllib.parse
import zlib

import util

ADDON_ID = "vfs.lucent"
SCHEME = "lucentv"
CHECK_ID = "vfs.lucentcheck"            # the separate add-on for the full article check of the source list (C++)
CHECK_SCHEME = "lucentc"
FOLDER = "usenet-vfs"
HARD_PREFETCH = 96 * 1024 * 1024        # vfs.lucent reads at most this far ahead
PER_SLOT = 1536 * 1024                  # read-ahead per connection (two articles in flight each)
CACHE_MARGIN = 32 * 1024 * 1024
MAX_WORKERS = 48
WARM = 4                                # first articles that Lucent already has, handed over beside the plan
GONE_AFTER = 60                         # seconds without playback before the plan (with the sign-in) is removed

_state = {"token": "", "stopped": 0.0, "hosts": {}}


def available():
    try:
        import xbmc
        return bool(xbmc.getCondVisibility("System.AddonIsEnabled(%s)" % ADDON_ID))
    except Exception:                   # noqa: BLE001 - outside Kodi: never
        return False


LOADED = "lucent.video.vfs.loaded"      # Home property: the vfs.lucent version Kodi loaded in this run
ASKED = "lucent.video.vfs.asked"


def _installed():
    try:
        import xbmcaddon
        return xbmcaddon.Addon(ADDON_ID).getAddonInfo("version") if available() else ""
    except Exception:                   # noqa: BLE001 - not installed
        return ""


def check_restart(playing):
    """Kodi keeps the vfs.lucent it loaded at start until it restarts: an update only counts after that. When the
    installed version is newer than the loaded one, say so once (never while a video plays) and offer the restart."""
    installed = _installed()
    if not installed:
        return
    loaded = util.HOME.getProperty(LOADED)
    if not loaded:
        util.HOME.setProperty(LOADED, installed)        # the first look in this Kodi run: that is what Kodi loaded
        return
    if loaded == installed or playing or util.HOME.getProperty(ASKED) == installed:
        return
    util.HOME.setProperty(ASKED, installed)
    util.log("usenet: vfs.lucent %s installed, Kodi still uses %s until it restarts" % (installed, loaded))
    import threading
    threading.Thread(target=_ask_restart, args=(installed,), daemon=True).start()     # the service keeps running


def _ask_restart(installed):
    import xbmc
    import xbmcgui
    short = installed.split("+")[0]
    if xbmc.getCondVisibility("System.Platform.Android"):
        xbmcgui.Dialog().ok("Lucent Video VFS", util.T(
            "Lucent Video VFS is bijgewerkt naar %s. Kodi gebruikt de nieuwe versie pas als je Kodi helemaal afsluit en opnieuw opent." % short,
            "Lucent Video VFS was updated to %s. Kodi uses the new version only after you close Kodi completely and open it again." % short))
        return
    if xbmcgui.Dialog().yesno("Lucent Video VFS", util.T(
            "Lucent Video VFS is bijgewerkt naar %s. Kodi gebruikt de nieuwe versie pas na een herstart.[CR][CR]Kodi nu opnieuw starten?" % short,
            "Lucent Video VFS was updated to %s. Kodi uses the new version only after a restart.[CR][CR]Restart Kodi now?" % short),
            nolabel=util.T("Later", "Later"), yeslabel=util.T("Nu herstarten", "Restart now")):
        xbmc.executebuiltin("RestartApp")


def wanted():
    return util.flag("nzb_native") and available()


def folder():
    path = os.path.join(util.PROFILE, FOLDER)
    os.makedirs(path, exist_ok=True)
    return path


def collect():
    """The counts vfs.lucent left (one .stats file each time the player stopped) go to the statistics."""
    from . import stats
    base = os.path.join(util.PROFILE, FOLDER)
    try:
        names = [n for n in os.listdir(base) if n.endswith(".stats")]
    except OSError:
        return
    for name in names:
        path = os.path.join(base, name)
        try:
            with open(path, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
            os.remove(path)
        except (OSError, ValueError):
            continue
        if not lines or not lines[0].startswith("lucent-stats 1"):
            continue
        for line in lines[1:]:
            parts = line.split()
            if len(parts) != 9 or parts[0] != "provider":
                continue
            host = _state["hosts"].get(parts[1])
            try:
                b, a, m, e, ln, ls_ms, busy_ms = (int(p) for p in parts[2:])
            except ValueError:
                continue
            stats.provider(host, b=b, a=a, m=m, e=e, ln=ln, ls=ls_ms / 1000.0, busy=busy_ms / 1000.0)


def clear():
    """Remove every plan and article file (and with that the sign-in)."""
    collect()
    _state["token"], _state["stopped"] = "", 0.0
    try:
        base = os.path.join(util.PROFILE, FOLDER)
        for name in os.listdir(base):
            try:
                os.remove(os.path.join(base, name))
            except OSError:
                pass
    except OSError:
        pass


def exists(url):
    """Is the plan for this lucentv:// address still there (so vfs.lucent can still read it)?"""
    token = urllib.parse.urlsplit(url).hostname or ""
    if not re.fullmatch(r"[0-9a-f]{8,64}", token):
        return False
    base = os.path.join(util.PROFILE, FOLDER)
    # <token>.failed: vfs.lucent (0.1.3 and later) could not read on (too many articles gone): the link is dead
    return os.path.exists(os.path.join(base, token + ".plan")) and not os.path.exists(os.path.join(base, token + ".failed"))


def tick(playing):
    """From the service: a minute after the film stopped, the plan goes."""
    if not _state["token"]:
        return
    collect()
    if playing:
        _state["stopped"] = 0.0
    elif not _state["stopped"]:
        _state["stopped"] = time.time()
    elif time.time() - _state["stopped"] > GONE_AFTER:
        clear()
        util.log("usenet: fast reader plan removed (film stopped)")


def _b64(value):
    return base64.b64encode(str(value or "").encode("utf-8")).decode("ascii") or "===="


def _safe_name(name):
    """The name in the address: letters, digits, dot, dash and underscore only (vfs.lucent compares it)."""
    name = os.path.basename(name or "") or "film.mkv"
    name = re.sub(r"[^A-Za-z0-9._-]+", ".", name).strip(".") or "film.mkv"
    if "." not in name:
        name += ".mkv"
    return name[-180:]


def _cacert():
    """The certificate file Python itself trusts (vfs.lucent also looks in the usual places of the system)."""
    try:
        found = ssl.get_default_verify_paths().cafile
    except Exception:                   # noqa: BLE001
        found = None
    return found if found and os.path.isfile(found) and " " not in found else ""


def _container(name):
    ext = name.rsplit(".", 1)[-1].lower()
    return ext if ext in ("mkv", "mp4", "m4v", "avi", "ts", "m2ts", "mov", "wmv") else "mkv"


RESERVES_FROM = (0, 1, 11)              # vfs.lucent 0.1.11: last-resort backup providers (asked only for what others lack)


def _spares(backup):
    """The backup provider(s) as a list: backup may be one provider (a dict), a list of them (server.backups()) or None."""
    if not backup:
        return []
    return [backup] if isinstance(backup, dict) else [b for b in backup if b]


def _label(number):
    return "provider" if number < 0 else ("backup" if number == 0 else "reserve%d" % number)


def _version(text):
    return tuple(int(n) for n in re.findall(r"\d+", (text or "").split("+")[0])[:3])


def reserves_ok():
    """True when the vfs.lucent that Kodi runs knows last-resort providers. An older one would use them for every
    article (a block account would run out), so then they are left out of the plan."""
    loaded = util.HOME.getProperty(LOADED) or _installed()
    return bool(loaded) and _version(loaded) >= RESERVES_FROM


def _servers(provider, backup, reserves=True):
    """The server lines. Backup provider 2 and 3 get their place in the order as a last field (vfs.lucent 0.1.11);
    reserves=False leaves them out."""
    out = []
    items = [(provider, -1)] + [(item, number) for number, item in enumerate(_spares(backup)) if reserves or number == 0]
    for item, number in items:
        if not item or not item.get("host"):
            continue
        out.append("server %s %d %d %d %d %s %s %s%s" % (
            item["host"], int(item.get("port") or 563), 1 if item.get("ssl", True) else 0,
            max(1, int(item.get("connections") or 1)), 0 if number < 0 else 1,
            _b64(item.get("user")), _b64(item.get("password")), _b64(_label(number)),
            " %d" % number if number > 0 else ""))
    return out


def pipeline():
    """Requests at once per connection (the setting, 1 to 8; 2 is the normal value)."""
    return max(1, min(8, util.number("nzb_pipeline", 2)))


def _sizes(release, provider, backup):
    """(workers, prefetch, cache): as many workers as connections, read-ahead from Lucent's own settings."""
    first = _spares(backup)[:1]             # last-resort providers are not read from in the normal way: no workers
    connections = sum(max(1, int(p.get("connections") or 1)) for p in [provider] + first if p and p.get("host"))
    workers = max(1, min(MAX_WORKERS, connections))
    prefetch = min(HARD_PREFETCH, max(int(release.ahead), min(HARD_PREFETCH, workers * pipeline() * PER_SLOT // 2)))
    cache = max(int(release.cache_limit), prefetch + CACHE_MARGIN)
    return workers, prefetch, cache


def plan_text(release, provider, backup, token, name, fill=True):
    """The plan for vfs.lucent, or None when this release cannot be described (then the web server plays it)."""
    if not release.pieces:
        return None
    workers, prefetch, cache = _sizes(release, provider, backup)
    lines = ["lucent-plan 1",
             "token " + token,
             "name " + name,
             "container " + _container(name),
             "length %d" % int(release.size),
             "timeout 20",
             "prefetch %d" % prefetch,
             "cache %d" % cache,
             "pipeline %d" % pipeline(),
             "workers %d" % workers,
             "holefilling %d" % (1 if fill else 0),
             "holepercent 2",
             "holeconsecutive 4"]
    if _cacert():
        lines.append("cacert " + _cacert())
    if getattr(release, "minutes", 0):
        lines.append("seconds %d" % (int(release.minutes) * 60))       # vfs.lucent 0.1.3: ready for skips forward
    reserves = reserves_ok()
    if len(_spares(backup)) > 1 and not reserves:
        util.log("usenet: the fast reader is older than 0.1.11 and does not know backup provider 2 and 3: they are left out")
    lines += _servers(provider, backup, reserves)
    if not any(line.startswith("server ") for line in lines):
        return None
    for number, piece in enumerate(release.pieces):
        posted = piece.posted
        if posted.index in release.uneven:
            return None                 # articles of uneven size: vfs.lucent works with one size per file
        part = int(release.part.get(posted.index) or 0)
        lines.append("part %d %d %d %d" % (number, int(piece.data_offset), int(piece.data_length), part))
        prefix = "a %d " % number
        ids = [message_id for _n, _size, message_id in posted.segments]
        if not ids:
            continue
        block = prefix + ("\n" + prefix).join(ids)          # one join for 100,000+ articles (slow boxes)
        if "<" in block or ">" in block or " " in block[len(prefix):].replace("\n" + prefix, "\n"):
            block = "\n".join(prefix + str(message_id).strip().strip("<>") for message_id in ids)
        lines.append(block)
    return "\n".join(lines) + "\n"



def check_available():
    try:
        import xbmc
        return bool(xbmc.getCondVisibility("System.AddonIsEnabled(%s)" % CHECK_ID))
    except Exception:                   # noqa: BLE001 - outside Kodi: never
        return False


def check_articles(ids, provider, backup, connections, seconds, stop):
    """The full check done by vfs.lucentcheck: (present, total), or None when it could not answer (then Lucent checks
    in Python as before). Raises InterruptedError when it was stopped (a film started), TimeoutError when the provider
    did not answer in time (no second try in Python then). The job holds the sign-in, as
    a plan does: it lives only in Lucent's own profile folder and is removed straight after."""
    import json
    import threading
    servers = _servers(provider, backup)
    if not ids or not servers:
        return None
    token = secrets.token_hex(16)
    base = os.path.join(folder(), token)
    lines = ["lucent-plan 1", "token " + token, "name check", "container mkv", "length %d" % len(ids), "timeout 20",
             "workers %d" % max(1, int(connections)), "seconds %d" % max(10, int(seconds))]
    if _cacert():
        lines.append("cacert " + _cacert())
    lines += servers
    lines.append("part 0 0 %d 0" % len(ids))
    lines += ["a 0 " + str(message_id).strip().strip("<>") for message_id in ids]
    finished = threading.Event()

    def watch():                        # a film starts: vfs.lucentcheck stops within a moment and frees the line
        while not finished.wait(0.15):
            if stop():
                try:
                    _write(base + ".stop", b"stop\n")
                except OSError:
                    pass
                return

    watcher = threading.Thread(target=watch, daemon=True)
    try:
        _write(base + ".check", ("\n".join(lines) + "\n").encode("utf-8"))
        watcher.start()
        import xbmcvfs
        handle = xbmcvfs.File("%s://%s/check.json" % (CHECK_SCHEME, token))
        try:
            text = handle.read()
        finally:
            handle.close()
        answer = json.loads(text or "{}")
    except InterruptedError:
        raise
    except Exception as error:          # noqa: BLE001 - not installed, an old Kodi, an odd answer: Python checks
        util.log("usenet: vfs.lucentcheck gave no answer (%s)" % type(error).__name__)
        return None
    finally:
        finished.set()
        for end in (".check", ".stop"):
            try:
                os.remove(base + end)
            except OSError:
                pass
    if stop() or answer.get("error") == "stopped":
        raise InterruptedError
    if answer.get("error") or int(answer.get("total") or 0) != len(ids):
        # the provider did not answer in time or refused: Python would only ask the same provider again
        util.log("usenet: vfs.lucentcheck could not finish (%s)" % str(answer.get("error"))[:300])
        raise TimeoutError
    util.log("usenet: full check (vfs.lucentcheck): %d of %d articles there, %d at the backup (%.1f s)"
             % (int(answer["present"]), len(ids), int(answer.get("backup") or 0), float(answer.get("seconds") or 0)))
    return int(answer["present"]), len(ids)

def _write(path, data):
    temp = path + ".tmp"
    with open(temp, "wb") as handle:
        handle.write(data)
    os.replace(temp, path)


def _write_first(base, token, release):
    """The first articles Lucent already read, so vfs.lucent can start without waiting for them."""
    posted = release.pieces[0].posted
    first = release.cache.get((posted.index, 0))
    segments = posted.segments
    if not first or not segments:
        return
    _write(os.path.join(base, token + ".first"),
           ("lucent-first 1 %s %d %08x\n" % (str(segments[0][2]).strip("<>"), len(first), zlib.crc32(first) & 0xffffffff)).encode("ascii")
           + first)
    warm = [(n, release.cache.get((posted.index, n))) for n in range(1, min(len(segments), WARM + 1))]
    warm = [(n, data) for n, data in warm if data]
    if not warm:
        return
    head = ["lucent-warm 1 %d %d" % (len(warm), sum(len(d) for _n, d in warm))]
    head += ["%d %s %d %08x" % (n, str(segments[n][2]).strip("<>"), len(d), zlib.crc32(d) & 0xffffffff) for n, d in warm]
    _write(os.path.join(base, token + ".first2"), ("\n".join(head) + "\n").encode("ascii") + b"".join(d for _n, d in warm))


def hand_over(release, provider, backup, fill=True):
    """The lucentv:// address for this release, or None (then the local web server plays it as before)."""
    started = time.time()
    clear()
    token = secrets.token_hex(16)
    name = _safe_name(release.name)
    try:
        text = plan_text(release, provider, backup, token, name, fill)
        made = time.time()
        if not text:
            util.log("usenet: fast reader cannot describe this release, the normal way plays it")
            return None
        base = folder()
        try:
            _write_first(base, token, release)
        except Exception as error:      # noqa: BLE001 - only a quicker start
            util.log("usenet: fast reader start articles not saved (%s)" % type(error).__name__)
        _write(os.path.join(base, token + ".plan"), text.encode("utf-8"))
        _write(os.path.join(base, "active"), ("lucent-active 1\n%s\n" % token).encode("ascii"))
        util.log("usenet: plan for the fast reader: made in %.2f s, written in %.2f s (%.1f MB)"
                 % (made - started, time.time() - made, len(text) / 1048576.0))
    except OSError as error:
        util.log("usenet: fast reader plan not written (%s), the normal way plays it" % type(error).__name__)
        clear()
        return None
    _state["token"], _state["stopped"] = token, 0.0
    _state["hosts"] = dict([("provider", (provider or {}).get("host"))] +
                           [(_label(number), item.get("host")) for number, item in enumerate(_spares(backup))])
    util.log("usenet: handed to the fast reader (vfs.lucent): %d piece(s), %.2f GB" % (len(release.pieces), release.size / 1e9))
    return "%s://%s/%s" % (SCHEME, token, urllib.parse.quote(name))
