# -*- coding: utf-8 -*-
"""Fetches playable links from the user's AIOStreams address. AIOStreams does the searching and sorting."""
import re
import time
import urllib.parse
import urllib.request

import mylang
import util

def size_text(size):
    return "%.1f GB" % (size / 1073741824.0) if size else ""


SKIP = {"error", "statistic", "info", "external", "youtube", "p2p", "live"}
FEL = re.compile(r"(?:^|[ ._\-\[(])FEL(?=$|[ ._\-\])])", re.I)
USER_AGENT = "AIOStreams-Lucent/0.1"     # starting with 'AIO' makes AIOStreams send streamData


def base_url(address):
    url = (address or "").strip()
    if not url:
        return ""
    if url.startswith("stremio://"):
        url = "https://" + url[len("stremio://"):]
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    url = url.split("?")[0].rstrip("/")
    for tail in ("/manifest.json", "/configure"):
        if url.endswith(tail):
            url = url[:-len(tail)]
    return url.rstrip("/")


def resolution(parsed, name):
    value = parsed.get("resolution") or ""
    if value:
        return "4K" if value == "2160p" else value
    lower = name.lower()
    for mark, label in (("2160", "4K"), ("4k", "4K"), ("1080", "1080p"), ("720", "720p")):
        if mark in lower:
            return label
    return "SD"


def with_headers(url, hints):
    headers = ((hints or {}).get("proxyHeaders") or {}).get("request") or {}
    return url + "|" + urllib.parse.urlencode(headers) if headers else url


VISUAL = {"DV": ["DV"], "DV ONLY": ["DV"], "HDR+DV": ["DV", "HDR"], "HDR": ["HDR"], "HDR10": ["HDR"], "HDR10+": ["HDR"], "HDR ONLY": ["HDR"],
          "HLG": ["HDR"], "SDR": ["SDR"], "3D": ["3D"], "10BIT": ["aio_10BIT"]}
AUDIO = {"ATMOS": "ATMOS", "TRUEHD": "TRUEHD", "DTS:X": "DTS-X", "DTS-HD MA": "DTS-HDMA", "DTS-HD": "DTS-HD", "DTS-ES": "DTS", "DTS": "DTS",
         "DD+": "DD+", "DD": "DD", "AAC": "AAC", "OPUS": "OPUS"}
QUALITY = {"BLURAY REMUX": "REMUX", "BLURAY": "BLURAY", "WEB-DL": "WEB", "WEBRIP": "WEB", "HDTV": "HDTV", "CAM": "CAM", "TS": "CAM", "TC": "CAM",
           "SCR": "SCR", "DVDRIP": "DVDRIP", "HDRIP": "HD-RIP"}
ENCODE = {"HEVC": "HEVC", "AVC": "AVC", "AV1": "AV1", "XVID": "XVID", "DIVX": "DIVX"}


OTHER_CODES = {"japanese": "JA", "korean": "KO", "chinese": "ZH", "mandarin": "ZH", "cantonese": "YUE", "hindi": "HI",
               "arabic": "AR", "ukrainian": "UK", "greek": "EL", "hebrew": "HE", "thai": "TH", "vietnamese": "VI",
               "indonesian": "ID", "malay": "MS", "tamil": "TA", "telugu": "TE", "persian": "FA", "bulgarian": "BG",
               "croatian": "HR", "serbian": "SR", "slovenian": "SL", "slovak": "SK", "estonian": "ET", "latvian": "LV",
               "lithuanian": "LT", "icelandic": "IS", "catalan": "CA", "latino": "ES-LA", "portuguese (brazil)": "PT-BR"}


def _code(language):
    """'Dutch', 'nld', 'Portuguese (Brazil)' from AIOStreams as a short code: NL, PT-BR; '' when unknown."""
    word = (language or "").strip().lower()
    if word in OTHER_CODES:
        return OTHER_CODES[word]
    for code, row in mylang.LANGS.items():
        if word in row[4] or word == row[0].lower():
            return code.upper()
    return word[:2].upper() if word.isalpha() and len(word) > 2 else ""


def track_flags(parsed):
    """1.0.25: the real audio and subtitle languages AIOStreams read from the file itself (its media info, from playing
    it once or from StremThru) as language badges: your language first, at most 3 of each, only languages Lucent has a
    badge for. [] when AIOStreams only knows the name."""
    if parsed.get("mediaInfoQuality") != "probe":
        return []
    mine = mylang.code().upper()
    def codes(tracks):
        out = []
        for track in tracks or []:
            code = _code(track.get("lang")) if isinstance(track, dict) else ""
            if code.lower() in mylang.LANGS and code not in out:
                out.append(code)
        out.sort(key=lambda c: c != mine)       # stable: your language first, the rest in the file's order
        return out[:3]
    return (["aio_%s" % c for c in codes(parsed.get("audioTracks"))]
            + ["aio_%s-SUBS" % c for c in codes(parsed.get("subtitleTracks"))])


def flags_of(parsed, name):
    """Names of the badge pictures for this source, in the order they are shown."""
    out = []
    for tag in parsed.get("visualTags") or []:
        out += VISUAL.get(tag.upper(), [])
    if "DV" in out and re.search(r"(?:^|[ ._\-\[(])DV2(?=$|[ ._\-\])])", name, re.I):
        out = ["DV2" if f == "DV" else f for f in out]
    if FEL.search(name):
        out.append("aio_FEL")
    elif re.search(r"(?:^|[ ._\-\[(])MEL(?=$|[ ._\-\])])", name, re.I):
        out.append("aio_MEL")                   # profile 7 with a minimal enhancement layer, as the name says
    elif re.search(r"(?:^|[ ._\-\[(])(?:DV[ ._-]?)?P7(?=$|[ ._\-\])])", name, re.I) or parsed.get("dvProfile") == 7:
        out.append("aio_P7")                    # 1.0.24: also when AIOStreams read profile 7 from the file itself
    if parsed.get("dvProfile") and not any(f in out for f in ("DV", "DV2")):
        out.insert(0, "DV")                     # the file has Dolby Vision even when the name does not say so
    if "IMAX" in [t.upper() for t in parsed.get("visualTags") or []] or re.search(r"(?:^|[ ._\-\[(])IMAX(?=$|[ ._\-\])])", name, re.I):
        out.append("aio_IMAX")
    encode = ENCODE.get((parsed.get("encode") or "").upper())
    if encode:
        out.append(encode)
    quality = QUALITY.get((parsed.get("quality") or "").upper())
    if quality:
        out.append(quality)
    for tag in parsed.get("audioTags") or []:
        if AUDIO.get(tag.upper()):
            out.append(AUDIO[tag.upper()])
    out += [c for c in parsed.get("audioChannels") or [] if c in ("2.0", "5.1", "7.1")]
    languages = [l.lower() for l in parsed.get("languages") or []]
    if any(mylang.is_mine(l) for l in languages):
        out.append(mylang.audio_flag())
    elif "multi" in languages:
        out.append("aio_MULTI")
    if any(mylang.is_mine(l) for l in parsed.get("subtitles") or []):
        out.append(mylang.subs_flag())
    out += track_flags(parsed)
    seen = []
    return [f for f in out if not (f in seen or seen.append(f))]


# The order badges are shown in, the same for every source (AIOStreams, Usenet, Easynews, TorBox, scraper packs):
# picture, then source, then codec, then sound, then channels, then language. Like TMDb Movies does, one family each:
# a release name and the indexer's own details often say the same thing twice ("DTS-HD.MA" and "DTS-HD").
BADGE_ORDER = ["DV", "DV2", "aio_FEL", "aio_MEL", "aio_P7", "HDR", "SDR", "3D", "aio_IMAX", "aio_10BIT",
               "REMUX", "BLURAY", "WEB", "HDTV", "HD-RIP", "DVDRIP", "SCR", "CAM",
               "HEVC", "AVC", "AV1", "XVID", "DIVX",
               "ATMOS", "TRUEHD", "DTS-X", "DTS-HDMA", "DTS-HD", "DTS", "DD+", "DD", "AAC", "OPUS",
               "7.1", "5.1", "2.0",
               ] + ["aio_%s" % c.upper() for c in mylang.LANGS] + ["aio_MULTI"] + ["aio_%s-SUBS" % c.upper() for c in mylang.LANGS]
_RANK = {flag: n for n, flag in enumerate(BADGE_ORDER)}
_FAMILIES = (("DTS-X", "DTS-HDMA", "DTS-HD", "DTS"), ("DD+", "DD"), ("7.1", "5.1", "2.0"), ("DV", "DV2"), ("REMUX", "BLURAY"),
             ("aio_FEL", "aio_MEL", "aio_P7"))


def tidy_flags(flags):
    """Badges for the list: each once, in BADGE_ORDER, only the best of a family (DTS-HD MA, not also DTS-HD and DTS;
    7.1, not also 5.1; REMUX, not also BLURAY), SDR not next to HDR or DV. Badges this list does not know keep their place at the end."""
    seen = []
    for flag in flags or []:
        if flag not in seen:
            seen.append(flag)
    for family in _FAMILIES:
        present = [f for f in family if f in seen]
        for extra in present[1:]:
            seen.remove(extra)
    if "SDR" in seen and ({"HDR", "DV", "DV2"} & set(seen)):
        seen.remove("SDR")
    known = sorted((f for f in seen if f in _RANK), key=_RANK.get)
    return known + [f for f in seen if f not in _RANK]


def convert(raw, include_uncached=True):
    """AIOStreams' answer, in AIOStreams' own order, as simple source dicts."""
    out = []
    for stream in raw or []:
        data = stream.get("streamData") or {}
        kind = (data.get("type") or "").lower()
        service = data.get("service") or {}
        if not stream.get("url") or kind in SKIP:
            continue
        if not include_uncached and service and service.get("cached") is False:
            continue
        hints = stream.get("behaviorHints") or {}
        parsed = data.get("parsedFile") or {}
        name = (data.get("filename") or hints.get("filename") or data.get("folderName")
                or (stream.get("description") or "").split("\n")[0] or stream.get("name") or "AIOStreams").strip()
        tags = [t.upper() for t in parsed.get("visualTags") or []]
        badges = []
        if FEL.search(name):
            badges.append("FEL")
        elif any("DV" in t for t in tags):
            badges.append("DV")
        elif any("HDR" in t for t in tags):
            badges.append("HDR")
        if "IMAX" in tags or re.search(r"\bIMAX\b", name, re.I):
            badges.append("IMAX")
        if "REMUX" in (parsed.get("quality") or "").upper():
            badges.append("REMUX")
        badges += [a for a in (parsed.get("audioTags") or [])[:2]]
        size = data.get("size") or hints.get("videoSize") or 0
        service_name = str(service.get("id") or data.get("addon") or "").upper()
        size_label = size_text(size if isinstance(size, (int, float)) else 0)
        indexer = str(data.get("indexer") or "").strip()[:24]      # which indexer or tracker found it, when AIOStreams says
        # which add-on inside AIOStreams found it (Debridio, StremThru Torz, Torrentio ...): for everything but Usenet,
        # where the indexer already says it; never twice, never 'AIOStreams' itself
        addon = str(data.get("addon") or "").strip()[:24] if kind != "usenet" else ""
        if addon.lower() in (service_name.lower(), indexer.lower(), "aiostreams"):
            addon = ""
        # 1.0.35: AIOStreams also says whether the file is in your own debrid library (starts at once), whether it
        # comes from a season pack (a folder much bigger than the file) and how long it plays (bitrate)
        library = data.get("library") is True
        folder_size = data.get("folderSize") if isinstance(data.get("folderSize"), (int, float)) else 0
        pack = parsed.get("seasonPack") is True or bool(folder_size and isinstance(size, (int, float)) and size and folder_size > size * 2.5)
        seconds = data.get("duration") if isinstance(data.get("duration"), (int, float)) else 0
        if seconds > 86400:                     # AIOStreams keeps durations in milliseconds
            seconds = seconds / 1000.0
        extra = []
        if library:
            extra.append(util.T("in je bibliotheek", "in your library"))
        if pack:
            extra.append(util.T("seizoenspakket", "season pack"))
        flags = flags_of(parsed, name)
        if not parsed:                          # no parsedFile from this AIOStreams: the labels from the name
            import usenet
            flags = flags + [f for f in usenet._flags(name) if f not in flags]      # noqa: SLF001 - same add-on
        torrent = data.get("torrent") if isinstance(data.get("torrent"), dict) else {}
        seeders = torrent.get("seeders") if isinstance(torrent.get("seeders"), int) else None
        group = str(parsed.get("releaseGroup") or "").strip()[:24]
        hours = age_hours(data.get("age"))
        if seeders is not None and service.get("cached") is False:
            extra.append("%d seeders" % seeders)
        out.append({
            "flags": flags,
            "kind": kind,
            "seeders": seeders,
            "group": group,
            "posted": time.time() - hours * 3600 if hours is not None else 0,
            "meta": " · ".join(p for p in [service_name, addon, indexer, size_label] + extra if p),
            "library": library,
            "pack": pack,
            "seconds": seconds,
            "always": kind in ("usenet", "http"),        # nothing to cache: 'CACHED' would say nothing
            "url": with_headers(stream["url"], hints),
            "name": name,
            "resolution": resolution(parsed, name),
            "badges": badges,
            "size": size if isinstance(size, (int, float)) else 0,
            "service": str(service.get("id") or data.get("addon") or "").upper(),
            # no word about the cache at all (an AIOStreams without streamData): not 'not ready', it may well be
            "cached": service.get("cached") is True or kind in ("usenet", "http") or (not data and service.get("cached") is None),
        })
    return out


FIELDS_LOGGED = "aiostreams_fields.json"


def _log_fields(raw):
    """Once a day: which fields AIOStreams sends (names only), to see why labels or 'ready to play' are missing."""
    import time
    if not raw or time.time() - util.load_json(FIELDS_LOGGED, {}).get("at", 0) < 86400:
        return
    util.save_json(FIELDS_LOGGED, {"at": time.time()})
    first = raw[0] if isinstance(raw[0], dict) else {}
    data = first.get("streamData") or {}
    util.log("AIOStreams gives: %s; streamData: %s; service: %s; parsedFile: %s" % (
        ", ".join(sorted(first))[:200], ", ".join(sorted(data))[:200] or "none",
        ", ".join(sorted(data.get("service") or {}))[:80] or "none", ", ".join(sorted(data.get("parsedFile") or {}))[:200] or "none"))


def stream_id(meta):
    show_part = meta.get("imdb") or "tmdb:%s" % meta["tmdb"]
    if meta["kind"] == "movie":
        return "movie", show_part
    return "series", "%s:%s:%s" % (show_part, meta["season"], meta["episode"])


def fetch(meta):
    """Returns the sources, or raises util.HttpError. Short-lived cache: links stay valid for a while."""
    PROBLEMS[:] = []
    base = base_url(util.setting("manifest_url"))
    if not base:
        return None
    media, sid = stream_id(meta)
    url = "%s/stream/%s/%s.json" % (base, media, urllib.parse.quote(sid, safe=":"))
    key = "streams" + url
    raw = util.cache_get(key, 600)
    if raw is None:
        answer, _ = util.http(url, headers={"User-Agent": USER_AGENT}, timeout=max(5, util.number("timeout", 30)))
        raw = (answer or {}).get("streams") or []
        if raw:
            util.cache_set(key, raw)
    _log_fields(raw)
    _log_errors(raw)
    found = convert(raw)
    if (meta or {}).get("kind") != "episode":
        not_packs(found)                    # 1.0.37: a film is never a season pack (a big folder there is a collection)
    with_bitrate(found, meta)
    return found


def age_hours(age):
    """AIOStreams' age of a release in hours: a number of hours, or a text such as '5d', '3 weeks', '12h'. None when
    unknown. 1.0.36: used like Usenet's posting date, newer first among equal sources."""
    if isinstance(age, (int, float)) and not isinstance(age, bool):
        return float(age) if age >= 0 else None
    found = re.match(r"\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)", str(age or ""))
    if not found:
        return None
    number, unit = float(found.group(1)), found.group(2).lower()[:2]
    per = {"": 1, "h": 1, "ho": 1, "m": 24 * 30, "mo": 24 * 30, "mi": 1 / 60.0, "d": 24, "da": 24, "w": 24 * 7, "we": 24 * 7,
           "y": 24 * 365, "ye": 24 * 365}
    if unit not in per and unit[:1] not in per:
        return None
    return number * per.get(unit, per.get(unit[:1], 1))


PROBLEMS = []                               # 1.0.36: the last search's AIOStreams problems, for the sources window


def not_packs(sources):
    """Takes the season-pack mark and its label off (for a film)."""
    label = util.T("seizoenspakket", "season pack")
    for source in sources:
        if source.get("pack"):
            source["pack"] = False
            source["meta"] = " · ".join(part for part in source["meta"].split(" · ") if part != label)


def mbps(source):
    """The average bitrate of the whole file in Mbps (size / playing time), 0 when unknown."""
    seconds, size = source.get("seconds") or 0, source.get("size") or 0
    return size * 8.0 / seconds / 1e6 if seconds > 60 and size else 0.0


def with_bitrate(sources, meta):
    """1.0.35: the bitrate on each AIOStreams source: from AIOStreams' own playing time, or else the title's runtime
    (a season pack: the size of the file, which is the episode itself). A file that needs more per second than this
    box got in its last speed measurement is marked 'heavy', like Easynews results: it goes down in its own resolution
    (ranking.heavy_last). No measurement yet: nothing is marked."""
    import usenet
    runtime = float((meta or {}).get("runtime") or 0) * 60
    easynews = (util.load_json(usenet.EN_SPEED, {}) or {}).get("rate") or 0      # bytes per second
    debrid = debrid_speed(sources)
    heavy = 0
    for source in sources:
        # 1.0.36: a debrid file against the debrid measurement, Usenet and Easynews through AIOStreams against Easynews'
        line = (debrid or easynews) if source.get("kind") == "debrid" else easynews
        if not source.get("seconds") and runtime:
            source["seconds"] = runtime
        rate = mbps(source)
        if not rate:
            continue
        source["meta"] += " · %.0f Mbps" % rate
        if line and rate * 1e6 / 8 > line * 0.9:
            source["heavy"] = True
            source["meta"] += " · " + util.T("mogelijk te zwaar", "may be too heavy")
            heavy += 1
    if heavy:
        util.log("AIOStreams: %d of %d result(s) may be too heavy (debrid %.1f MB/s, Easynews %.1f MB/s)" % (
            heavy, len(sources), debrid / 1048576, easynews / 1048576))


DEBRID_SPEED = "debrid_speed.json"          # {"rate": bytes per second of one debrid download, "at": when measured}
DEBRID_SPEED_DAYS = 7
DEBRID_SPEED_SIZE = 64 * 1048576


def debrid_speed(sources):
    """1.0.36: bytes per second this box gets from your debrid service, measured once a week like Easynews: one
    file that is ready (in your library first), one connection, the clock from the first byte, up to 64 MB or 5
    seconds. Only debrid files that are ready are used: those cost nothing (no torrent is added, no Usenet import).
    0 when unknown. The address is never written in the log."""
    saved = util.load_json(DEBRID_SPEED, {}) or {}
    if saved.get("rate") and time.time() - saved.get("at", 0) < DEBRID_SPEED_DAYS * 86400:
        return saved["rate"]
    ready = [s for s in sources if s.get("kind") == "debrid" and s.get("cached") is True and s.get("url")]
    if not ready:
        return saved.get("rate") or 0
    ready.sort(key=lambda s: not s.get("library"))
    url, _, extra = ready[0]["url"].partition("|")
    head = {"User-Agent": USER_AGENT, "Range": "bytes=0-%d" % (DEBRID_SPEED_SIZE - 1)}
    for key, value in urllib.parse.parse_qsl(extra):
        if key.lower() != "range":
            head[key] = value
    asked, started, got = time.time(), None, 0
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=8) as response:
            while True:
                block = response.read(262144)
                if not block:
                    break
                if started is None:
                    started = time.time()
                else:
                    got += len(block)
                if time.time() - started >= 5:
                    break
    except (OSError, ValueError) as error:
        util.log("Debrid speed: not measured (%s)" % type(error).__name__)
        return saved.get("rate") or 0
    seconds = time.time() - (started or asked)
    if got < 4 * 1048576 or seconds <= 0.2:
        util.log("Debrid speed: too little to measure (%.1f MB)" % (got / 1048576))
        return saved.get("rate") or 0
    rate = got / seconds
    util.save_json(DEBRID_SPEED, {"rate": rate, "at": time.time()})
    util.log("Debrid speed: %.1f MB/s (%.1f MB in %.1f s)" % (rate / 1048576, got / 1048576, seconds))
    return rate


def _log_errors(raw):
    """1.0.35: what went wrong inside AIOStreams (an add-on that failed or was too slow) into the log, for a report.
    AIOStreams sends that as streams of the type 'error'; they are never shown as sources."""
    lines = []
    for stream in raw or []:
        data = stream.get("streamData") or {}
        error = data.get("error") if isinstance(data.get("error"), dict) else {}
        if (data.get("type") or "").lower() != "error" and not error:
            continue
        who = str(data.get("addon") or stream.get("name") or "?").replace("\n", " ")[:40]
        what = str(error.get("title") or "").strip()
        why = str(error.get("description") or stream.get("description") or "").replace("\n", " ").strip()
        lines.append("%s: %s" % (who, (what + (" - " if what and why else "") + why)[:160]))
    PROBLEMS[:] = lines
    if lines:
        util.log("AIOStreams reported %d problem(s): %s" % (len(lines), " | ".join(lines[:8])))


def notice():
    """One short line for the sources window: which add-ons inside AIOStreams failed this search."""
    if not PROBLEMS:
        return ""
    names = [line.split(":", 1)[0] for line in PROBLEMS]
    shown = ", ".join(names[:3]) + (" +%d" % (len(names) - 3) if len(names) > 3 else "")
    return util.T("AIOStreams: %s gaf geen bronnen (te traag of fout)", "AIOStreams: %s gave no sources (too slow or an error)") % shown


def check():
    """For the Test button: (ok, text). Never shows the address."""
    base = base_url(util.setting("manifest_url"))
    if not base:
        return False, util.T("Vul eerst je AIOStreams-adres in.", "Enter your AIOStreams address first.")
    try:
        answer, _ = util.http(base + "/stream/movie/tt0111161.json", headers={"User-Agent": USER_AGENT}, timeout=30)
    except util.HttpError as error:
        return False, util.T("Geen verbinding: %s", "No connection: %s") % error
    count = len(convert((answer or {}).get("streams"), True))
    return count > 0, util.T("Verbonden. Testfilm: %d bronnen.", "Connected. Test film: %d sources.") % count
