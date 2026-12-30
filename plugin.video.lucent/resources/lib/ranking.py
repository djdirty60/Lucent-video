# -*- coding: utf-8 -*-
"""Decides which sources are shown and in what order. Knows nothing about Kodi screens.

A scraper only has to give a file name; everything else is read from that name when it is missing.
"""
import copy
import re

import mylang
import util

T = util.T
FILE = "profiles.json"
MARKS = r"(?:^|[ ._\-\[(])%s(?=$|[ ._\-\])])"
FROM_FLAG = {"DV": "dv", "DV2": "dv2", "HDR": "hdr", "HLG": "hlg", "SDR": "sdr", "3D": "3d", "aio_FEL": "fel", "aio_P7": "p7", "aio_MEL": "p7", "aio_IMAX": "imax", "aio_10BIT": "10bit",
             "REMUX": "remux", "BLURAY": "bluray", "WEB": "web", "HDTV": "hdtv", "DVDRIP": "dvd", "CAM": "cam", "SCR": "cam", "ATMOS": "atmos",
             "TRUEHD": "truehd", "DTS-X": "dtsx", "DTS-HDMA": "dtsma", "DTS-HD": "dtshd", "DTS": "dts", "DD+": "ddplus", "DD": "dd", "AAC": "aac", "FLAC": "flac", "PCM": "pcm", "LPCM": "pcm",
             "OPUS": "opus", "7.1": "71", "5.1": "51", "2.0": "20", "aio_MULTI": "multi", "HEVC": "hevc",
             "AVC": "avc", "AV1": "av1"}
BY_NAME = {"remux": "(?:BD-?|UHD)?REMUX", "bluray": "(?:BLU-?RAY|BDRIP|BRRIP)", "web": "WEB(?:-?DL|-?RIP)?", "hdtv": "HDTV", "cam": "(?:CAM|HDCAM|HDTS|TS|TELESYNC|TC|SCREENER|SCR)",
           "dv": "(?:DV|DOVI|DOLBY[ ._]?VISION)", "dv2": "DV2", "fel": "FEL", "p7": "(?:DV[ ._-]?)?P7", "mel": "MEL", "hdr10plus": r"HDR10(?:\+|PLUS)", "hdr": r"HDR(?:10)?", "hlg": "HLG",
           "sdr": "SDR", "3d": "3D", "imax": "IMAX", "10bit": r"(?:10[- ]?BIT|HI10P?)", "atmos": r"(?:ATMOS|DDPA|DD\+A|TRUE[-. ]?HDA)(?:[257][. ]?[01])?", "truehd": r"TRUE[-. ]?HDA?(?:[257][. ]?[01])?", "dtsx": r"DTS[-.: ]?X(?:[257][. ]?[01])?", "dtsma": r"DTS[-. ]?(?:HD[-. ]?)?MA(?:[257][. ]?[01])?", "dtshd": r"DTS[-. ]?HD(?:[-. ]?(?:HRA?|HI[-. ]?RES))?(?:[257][. ]?[01])?",
           "dts": r"DTS(?:[-. ]?ES)?(?:[257][. ]?[01])?", "flac": r"FLAC(?:[257][. ]?[01])?", "pcm": r"L?PCM(?:[257][. ]?[01])?", "ddplus": r"(?:DDPA?|DD\+A?|E-?AC-?3)(?:[257][. ]?[01])?", "dd": r"(?:DD|AC-?3)(?:[257][. ]?[01])?", "aac": r"(?:HE-?)?AAC(?:-?LC)?(?:[257][. ]?[01])?", "opus": r"OPUS(?:[257][. ]?[01])?", "hevc": "(?:HEVC|X265|H[. ]?265)", "avc": "(?:AVC|X264|H[. ]?264)",
           "av1": "AV1", "upscale": "(?:UPSCALED?|REGRADED?|AI[. ]?UPSCALE)", "hardcoded": "(?:HC|HARDCODED|HARDSUBS?)", "71": r"(?:7[. ]1|8CH)", "51": r"(?:5[. ]1|6CH)", "20": r"(?:2[. ]0|2CH)", "dvd": "(?:DVD(?:RIP|5|9|R)?)", "multi": "MULTI"}
COMPILED = {tag: re.compile(MARKS % pattern, re.I) for tag, pattern in BY_NAME.items()}
# channels glued to the sound format, as in DDP5.1, DD+5.1, AAC2.0 or TrueHD7.1
GLUED = r"(?:^|[ ._\-\[(]|(?<=DDP)|(?<=DDPA)|(?<=DD\+)|(?<=DD)|(?<=AC3)|(?<=EAC3)|(?<=AAC)|(?<=OPUS)|(?<=TRUEHD)|(?<=HDA)|(?<=ATMOS)|(?<=DTS)|(?<=HDMA)|(?<=-MA)|(?<=\.MA)|(?<=TS-X)|(?<=DTSX)|(?<=FLAC)|(?<=PCM))%s(?=$|[ ._\-\])])"
COMPILED.update({tag: re.compile(GLUED % BY_NAME[tag], re.I) for tag in ("71", "51", "20")})
WEBRIP_RE = re.compile(r"(?:^|[ ._\-\[(])WEB-?RIP(?=$|[ ._\-\])])", re.I)
# HDR10+ written as HDR10P / HDR10P+ and a codec glued to it (HDR10Px265), as some web groups do
HDR10P_RE = re.compile(r"(?:^|[ ._\-\[(])HDR10(?:\+|PLUS|P\+?)(?=$|[ ._\-\])]|X26[45]|H\.?26[45]|HEVC)", re.I)
GLUED_CODEC_RE = re.compile(r"HDR10(?:\+|PLUS|P\+?)?(X26[45]|H\.?26[45]|HEVC)(?=$|[ ._\-\])])", re.I)
GROUP_RE = re.compile(r"-([A-Za-z0-9]{2,20})(?:\.[a-z0-9]{2,4})?$")


def tags_of(source):
    """Every property of a source, as a list of short names."""
    name, tags = source.get("name") or "", set()
    for flag in source.get("flags") or []:
        if flag in FROM_FLAG:
            tags.add(FROM_FLAG[flag])
    for tag, pattern in COMPILED.items():
        if tag not in tags and pattern.search(name):
            tags.add(tag)
    # your language (mylang.py): 'nl' / 'nlsubs' mean audio / subtitles in it, whatever the language is
    audio_flag, subs_flag = mylang.flags()
    flags = source.get("flags") or []
    audio_re, subs_re = mylang.compiled(MARKS)
    if audio_flag in flags or audio_re.search(name):
        tags.add("nl")
    if subs_flag in flags or subs_re.search(name):
        tags.add("nlsubs")
    if WEBRIP_RE.search(name):
        tags.add("webrip")                      # a WEBRip (re-encoded) next to a WEB-DL: only the 'Like Tamtaro' order tells them apart
    if "hdr10plus" not in tags and HDR10P_RE.search(name):
        tags.add("hdr10plus")
    glued = GLUED_CODEC_RE.search(name)
    if glued:
        tags.add("avc" if glued.group(1)[-1] == "4" else "hevc")
    if "mel" in tags:
        tags.discard("mel")
        if "dv" in tags:
            tags.add("p7")                  # MEL next to Dolby Vision: profile 7 with a minimal layer ('Mel' alone is a name)
    if tags & {"dtsx", "dtsma", "dtshd"}:
        tags.discard("dts")                 # 'DTS-HD.MA' also reads as plain DTS: the better one says it
    if tags & {"fel", "p7", "dv2"}:
        tags.add("dv")
    if tags & {"fel", "p7"} or ("dv" in tags and tags & {"remux", "bluray"}):
        tags.add("hdr")                     # Dolby Vision from a Blu-ray (profile 7) always has an HDR10 base layer
    if tags & {"hdr10plus"}:
        tags.add("hdr")
    if tags & {"atmos", "dtsx"} and not tags & {"71", "51", "20"}:
        tags.add("71")                      # Atmos / DTS:X without a channel count in the name: as good as 7.1 (rc1.68)
    tags.add({"4K": "4k", "1440p": "1440p", "1080p": "1080p", "720p": "720p"}.get(source.get("resolution"), "sd"))
    tags.add("cached" if source.get("cached") else "uncached")
    if 0 < (source.get("size") or 0) < 1073741824:
        tags.add("under1gb")
    return tags


class _Pattern:
    """A TRaSH (.NET) pattern. Python has no lookbehind of any length, so '(?<!X.*)Y' is checked as: Y matches and X
    is not in the text before it."""

    def __init__(self, text):
        self.before = None
        found = re.match(r"^\(\?<!(.*?)\.\*\??\)(.*)$", text)
        if found:
            self.before = re.compile(found.group(1), re.I)
            text = found.group(2)
        self.main = re.compile(text, re.I)

    def search(self, text):
        hit = self.main.search(text)
        if hit and self.before is not None and self.before.search(text[:hit.start()]):
            return None
        return hit


def _patterns(texts):
    out = []
    for text in texts:
        try:
            out.append(_Pattern(text))
        except re.error:
            pass
    return out


_trash = {}


def _trash_lists():
    if not _trash:
        import trash_groups
        _trash["tiers"] = [(kind, tier, score, _patterns(groups)) for kind, tier, score, groups in trash_groups.TIERS]
        _trash["lq_groups"] = _patterns(trash_groups.LQ_GROUPS)
        _trash["lq_titles"] = _patterns(trash_groups.LQ_TITLES)
    return _trash


TIER_BONUS = {1: 75, 2: 50, 3: 25}     # on top of the source points (web 1650, Blu-ray 1750, remux 1900): below the
#                                         gap between two sources, so a good group wins among its own kind, never over a better source
TIER_KIND = {"web": "WEB", "remux": "Remux", "hdbluray": "Blu-ray", "uhdbluray": "Blu-ray 4K"}


SOURCE_RANK = {"remux": 0, "bluray": 1, "webdl": 2, "webrip": 3, "hdtv": 4, "dvd": 5, "other": 6, "cam": 7}


def source_class(tags):
    """The kind of source, as Tamtaro groups them: Remux, Blu-ray, WEB-DL, WEBRip, HDTV, DVD, CAM or other."""
    for name in ("cam", "remux", "bluray"):
        if name in tags:
            return name
    if "web" in tags:
        return "webrip" if "webrip" in tags else "webdl"
    for name in ("hdtv", "dvd"):
        if name in tags:
            return name
    return "other"


def trash_tier(source, tags):
    """(tier 1-3, label) when TRaSH lists the release group as a good group for this kind of release, else (0, '')."""
    group = release_group(source)
    if not group:
        return 0, ""
    if "remux" in tags:
        kind = "remux"
    elif "bluray" in tags:
        kind = "uhdbluray" if "4k" in tags else "hdbluray"
    elif "web" in tags:
        kind = "web"
    else:
        return 0, ""
    for tier_kind, tier, _score, patterns in _trash_lists()["tiers"]:
        if tier_kind == kind and any(p.search(group) for p in patterns):
            return tier, "%s Tier %02d" % (TIER_KIND[kind], tier)
    return 0, ""


def trash_low(source):
    """True for a release TRaSH marks as low quality (LQ): by its group, or by its name (like Ben.The.Men)."""
    name, group = source.get("name") or "", release_group(source)
    lists = _trash_lists()
    if group and any(p.search(group) for p in lists["lq_groups"]):
        return True
    return any(p.search(name) for p in lists["lq_titles"])


# tags an uploader puts behind the release name ('...-CiNEPHiLES-xpost'): not the release group
POSTER_TAGS = re.compile(r"(?:[-.](?:xpost|repost|postbot|obfuscated))+(?=(?:\.[a-z0-9]{2,4})?$)", re.I)


def release_group(source):
    if source.get("group"):                 # 1.0.36: the group AIOStreams read from the release itself
        return source["group"]
    found = GROUP_RE.search(POSTER_TAGS.sub("", source.get("name") or ""))
    return found.group(1) if found else ""


# id -> (label, tags of which one must match)
RULES = {
    "4k": ("4K", ["4k"]), "1440p": ("1440p", ["1440p"]), "1080p": ("1080p", ["1080p"]), "720p": ("720p", ["720p"]), "sd": ("SD", ["sd"]),
    "remux": ("Remux", ["remux"]), "webrip": ("WEBRip", ["webrip"]), "bluray": ("Blu-ray", ["bluray"]), "web": ("WEB-DL", ["web"]), "hdtv": ("HDTV", ["hdtv"]), "dvd": ("DVD", ["dvd"]), "cam": ("CAM / TS", ["cam"]),
    "felp7": ("P7 / FEL", ["fel", "p7"]), "fel": ("FEL", ["fel"]), "p7": ("P7 (MEL)", ["p7"]), "dv2": ("Dolby Vision 2", ["dv2"]), "dvany": ("Dolby Vision", ["dv"]), "dv": ("Dolby Vision", ["dv"]),
    "hdr10plus": ("HDR10+", ["hdr10plus"]), "hdr": ("HDR10", ["hdr"]), "hlg": ("HLG", ["hlg"]), "sdr": ("SDR", ["sdr"]), "3d": ("3D", ["3d"]), "imax": ("IMAX", ["imax"]), "10bit": ("10-bit", ["10bit"]),
    "lossless": ("TrueHD / DTS-HD", ["truehd", "dtsx", "dtsma", "dtshd", "flac", "pcm"]), "atmos": ("Atmos", ["atmos"]), "truehd": ("TrueHD", ["truehd"]), "dtsx": ("DTS:X", ["dtsx"]), "dtsma": ("DTS-HD MA", ["dtsma"]),
    "dtshd": ("DTS-HD", ["dtshd"]), "flac": ("FLAC", ["flac"]), "pcm": ("PCM", ["pcm"]), "dts": ("DTS", ["dts"]), "ddplus": ("Dolby Digital Plus", ["ddplus"]), "dd": ("Dolby Digital", ["dd"]), "aac": ("AAC", ["aac"]), "opus": ("Opus", ["opus"]),
    "71": ("7.1", ["71"]), "51": ("5.1", ["51"]), "20": ("Stereo", ["20"]), "hevc": ("HEVC", ["hevc"]), "avc": ("H.264", ["avc"]), "av1": ("AV1", ["av1"]),
    "cached": (T("Direct speelbaar", "Ready to play"), ["cached"]), "uncached": (T("Niet direct speelbaar", "Not ready to play"), ["uncached"]),
    "nl": (mylang.audio_label(), ["nl"]), "nlsubs": (mylang.subs_label(), ["nlsubs"]), "multi": (T("Meerdere talen", "Multiple languages"), ["multi"]),
    "upscale": (T("Upscales", "Upscales"), ["upscale"]), "hardcoded": (T("Ingebrande ondertitels", "Hardcoded subtitles"), ["hardcoded"]), "under1gb": (T("Kleiner dan 1 GB", "Under 1 GB"), ["under1gb"]),
    "largest": (T("Grootste bestand", "Largest file"), []), "smallest": (T("Kleinste bestand", "Smallest file"), []),
}
GROUPS = [("resolution", T("Resolutie", "Resolution"), ["4k", "1440p", "1080p", "720p", "sd"]), ("source", T("Bron", "Source"), ["remux", "bluray", "web", "hdtv", "dvd", "cam"]),
          ("visual", T("Beeld", "Picture"), ["fel", "p7", "dv2", "dv", "hdr10plus", "hdr", "hlg", "sdr", "imax", "10bit"]), ("audio", T("Geluid", "Sound"), ["atmos", "truehd", "dtsx", "dtsma", "flac", "pcm", "dtshd", "dts", "ddplus", "dd", "aac", "opus"]),
          ("speed", T("Direct speelbaar", "Ready to play"), ["cached", "uncached"]), ("language", T("Taal", "Language"), ["nl", "nlsubs", "multi"]), ("size", T("Grootte", "Size"), ["largest", "smallest"]),
          ("channels", T("Kanalen", "Channels"), ["71", "51", "20"]), ("codec", "Codec", ["hevc", "av1", "avc"]),
          ("scraper", "Scraper", [])]
GROUP_NAMES = {g[0]: g[1] for g in GROUPS}
HIDE_CHOICES = ["cam", "upscale", "3d", "av1", "uncached", "hardcoded", "webrip", "hdtv", "dvd"]
STATE_NAMES = {"pref": T("Voorkeur", "Preferred"), "need": T("Verplicht", "Required"), "hide": T("Verbergen", "Hide"), "off": T("Uit", "Off")}


def _preset(name, about, rules, hide=None, tags=None, first=None, lead=None, **limits):
    filters = {"hide": hide or [], "size_movie": [0, 0], "size_episode": [0, 0], "min_res": "", "max_res": "", "max_per_res": 0, "prefer_groups": [], "hide_groups": [],
               "trash_groups": True, "per_res_src": 0, "lower_if_needed": 0, "keep_lang": 0}
    filters.update(limits)
    groups = default_groups(rules)
    groups.sort(key=lambda g: 0 if g["id"] == first else 1)
    if lead:                                    # these groups first, in this order (e.g. picture before source)
        groups.sort(key=lambda g: lead.index(g["id"]) if g["id"] in lead else len(lead))
    return {"name": name, "about": about, "tags": tags or [], "filters": filters, "groups": groups, "scrapers": {"order": [], "per": {}, "dedupe": True, "wait": 30}}


def default_groups(rules=None):
    """Groups in the usual order; rules that belong to a group move to the front of that group."""
    wanted = [r for r in rules or []]
    out = []
    for group, _label, inner in GROUPS:
        out.append({"id": group, "order": [r for r in wanted if r in inner] + [r for r in inner if r not in wanted]})
    return out


def presets():
    return {
        "aio": dict(_preset(T("Zoals AIOStreams", "As AIOStreams"), T("Niets veranderen aan de volgorde.", "Leave the order alone."), []), as_is=True),
        "fel": _preset(T("FEL eerst", "FEL first"), T("Voor een speler die FEL aankan.", "For a player that handles FEL."), ["4k", "remux", "fel", "p7", "atmos", "truehd", "cached"], ["cam"],
                       tags=["4K", "Remux", "P7 / FEL", "Atmos"], lead=["resolution", "visual", "source"]),
        "best": _preset(T("Beste kwaliteit", "Best quality"), T("Grootste en mooiste bestand.", "Largest and best file."), ["4k", "remux", "dv", "truehd", "largest"], ["cam", "upscale"],
                        tags=["4K", "Remux", "DV", T("Lossless geluid", "Lossless sound")], lead=["resolution", "visual", "source"]),
        "small": _preset(T("Snel en zuinig", "Fast and small"), T("Kleine bestanden, start snel.", "Small files, quick to start."), ["1080p", "web", "cached", "smallest"], ["cam"],
                         tags=["1080p", "WEB-DL", T("Onder 10 GB", "Under 10 GB")], size_movie=[0, 10], size_episode=[0, 4]),
        "dutch": _preset(T("Alleen Nederlands", "Dutch first") if mylang.code() == "nl" else T("Eerst %s" % mylang.label(), "%s first" % mylang.label()),
                         T("Nederlandse audio of ondertitels.", "Dutch audio or subtitles.") if mylang.code() == "nl" else
                         T("Audio of ondertitels in het %s." % mylang.label(), "%s audio or subtitles." % mylang.label()), ["nl", "nlsubs", "4k", "1080p"], ["cam"],
                         tags=[T("NL-audio", "Dutch audio"), T("NL-subs", "Dutch subs"), "4K"] if mylang.code() == "nl" else
                         ["%s-audio" % mylang.short(), "%s-subs" % mylang.short(), "4K"], first="language"),
        "tamtaro": dict(_preset(T("Zoals Tamtaro", "Like Tamtaro"), T("Bron en groep eerst, minder en betere resultaten.", "Source and group first, fewer and better results."),
                                ["4k", "1080p", "cached", "largest"], ["cam", "upscale"], tags=[T("Bron eerst", "Source first"), "TRaSH", T("3 per soort", "3 per kind")],
                                first="resolution", per_res_src=3, lower_if_needed=6, keep_lang=5), strict=True),
        "anime": _preset("Anime", T("Meerdere talen en ondertitels.", "Multiple languages and subtitles."), ["multi", "1080p", "cached"], ["cam"],
                         tags=["Dual-audio", "1080p", "Subs"], first="language"),
    }


# Lossless sound added later (FLAC, PCM): in a saved profile they go right after DTS-HD MA, where TRaSH puts them
NEXT_TO = {"flac": "dtsma", "pcm": "flac"}
# A dub: the name says the sound is in another language than yours and than the original. Full words only, no
# NORDIC/Nordic languages (those releases mostly keep the original sound) and not with MULTI / DL / DUAL (original kept).
DUB_WORDS = {"de": r"(?:GERMAN|DEUTSCH)", "fr": r"(?:FRENCH|TRUEFRENCH|VFF|VFQ|VFI)", "es": r"(?:SPANISH|CASTELLANO|LATINO)",
             "it": r"ITALIAN", "pt": r"(?:PORTUGUESE|DUBLADO)", "pl": r"(?:POLISH|LEKTOR)", "ru": r"RUSSIAN", "cs": r"CZECH",
             "hu": r"HUNGARIAN", "tr": r"TURKISH", "ro": r"ROMANIAN", "en": r"ENGLISH", "nl": r"(?:DUTCH|FLEMISH)"}
DUB_RE = {code: re.compile(MARKS % word, re.I) for code, word in DUB_WORDS.items()}
KEEPS_ORIGINAL_RE = re.compile(MARKS % r"(?:MULTI|(?<!WEB-)(?<!WEB\.)DL|DUAL|DUAL[. -]?AUDIO|MULTI[. -]?AUDIO)", re.I)
SUBS_WORD_RE = re.compile(r"[. -]?SUB(?:S|BED)?(?=$|[ ._\-\])])", re.I)


def dub_language(source, original):
    """The language of a dub ('de' for '...German.AC3.1080p...' of a Dutch film), or ''. Nothing when the original
    language is not known, when the name keeps the original (MULTI, DL), or for your own language."""
    if not original:
        return ""
    name = source.get("name") or ""
    if KEEPS_ORIGINAL_RE.search(name):
        return ""
    mine = mylang.code()
    for code, pattern in DUB_RE.items():
        if code in (original, mine):
            continue
        hit = pattern.search(name)
        if hit and not SUBS_WORD_RE.match(name, hit.end()):
            return code
    return ""


def _store():
    return util.load_json(FILE, {"active": "aio", "profiles": {}})


def _complete(profile):
    """A saved profile from an older version: new choices are added at the end of their group and new groups at the end,
    so what you set up keeps its order and nothing jumps ahead of it."""
    groups = profile.get("groups")
    if not isinstance(groups, list):
        return profile
    known = {g.get("id"): g for g in groups}
    for group, _label, inner in GROUPS:
        if group not in known:
            groups.append({"id": group, "order": list(inner)})
            continue
        order = known[group].setdefault("order", [])
        if group not in ("size", "scraper"):
            for rule in [r for r in inner if r not in order]:
                after = NEXT_TO.get(rule)
                if after in order:
                    order.insert(order.index(after) + 1, rule)
                else:
                    order.append(rule)
    return profile


OLD_GROUP_ORDER = ["resolution", "source", "visual", "audio", "speed", "language", "size", "scraper"]


def _picture_first(profile_id, profile):
    """'FEL first' and 'Best quality' put Picture before Source since 0.38.9 (a Blu-ray encode with only HDR no longer
    beats a WEB-DL with Dolby Vision). A saved copy whose groups are still in the old built-in order gets the same;
    a copy whose groups you moved yourself is left alone."""
    if profile_id not in ("fel", "best"):
        return profile
    ids = [g.get("id") for g in profile.get("groups") or [] if g.get("id") not in ("channels", "codec")]
    if ids == OLD_GROUP_ORDER:
        groups = profile["groups"]
        source = next(g for g in groups if g.get("id") == "source")
        visual = next(g for g in groups if g.get("id") == "visual")
        a, b = groups.index(source), groups.index(visual)
        groups[a], groups[b] = visual, source
    return profile


def all_profiles():
    """Built-in ones first, your edits on top. {id: profile}"""
    out = presets()
    out.update({k: _picture_first(k, _complete(v)) for k, v in _store()["profiles"].items()})
    return out


def active_id():
    store = _store()
    return store["active"] if store["active"] in all_profiles() else "aio"


def active():
    return copy.deepcopy(all_profiles()[active_id()])


def set_active(profile_id):
    store = _store()
    store["active"] = profile_id
    util.save_json(FILE, store)


def save(profile_id, profile):
    store = _store()
    store["profiles"][profile_id] = profile
    util.save_json(FILE, store)


def delete(profile_id):
    """A built-in profile goes back to how it was; your own disappears."""
    store = _store()
    store["profiles"].pop(profile_id, None)
    if store["active"] == profile_id and profile_id not in presets():
        store["active"] = "aio"
    util.save_json(FILE, store)


def new_id():
    number = 1
    while "own%d" % number in all_profiles():
        number += 1
    return "own%d" % number


def _match(rule_id, tags):
    if rule_id not in RULES:
        return False
    return bool(set(RULES[rule_id][1]) & tags)


LADDER = ["4k", "1440p", "1080p", "720p", "sd"]


def _step(tags):
    """Where a source stands on the ladder of qualities (0 = 4K); every source has one of them, 'sd' when unknown."""
    return LADDER.index(next(t for t in LADDER if t in tags))


def _above_max(tags, filters):
    """'Maximum quality' (1.0.48, GitHub #16): better than you want to see."""
    top = filters.get("max_res")
    return top in LADDER and _step(tags) < LADDER.index(top)


def within_max(sources):
    """Sources that were kept earlier, without the ones above the maximum quality of the profile in use now."""
    filters = active()["filters"]
    return [s for s in sources if not _above_max(tags_of(s), filters)]


def only_above_max(sources, profile, kind):
    """True when nothing is left because of the maximum quality: without it there would be sources."""
    if profile["filters"].get("max_res") not in LADDER:
        return False
    free = dict(profile, filters=dict(profile["filters"], max_res=""))
    return any(_passes(s, tags_of(s), free, kind) for s in sources)


def _passes(source, tags, profile, kind):
    filters = profile["filters"]
    if set(filters.get("hide") or []) & tags:
        return False
    for rule_id in filters.get("hide") or []:
        if _match(rule_id, tags):
            return False
    group = release_group(source).lower()
    if group and group in [g.lower() for g in filters.get("hide_groups") or []]:
        return False
    low, high = filters.get("size_movie" if kind == "movie" else "size_episode") or [0, 0]
    gigabytes = (source.get("size") or 0) / 1073741824.0
    if gigabytes and ((low and gigabytes < low) or (high and gigabytes > high)):
        return False
    if filters.get("min_res") and _step(tags) > LADDER.index(filters["min_res"]):
        return False
    return not _above_max(tags, filters)


def _size_key(rule_id, source):
    return -(source.get("size") or 0) if rule_id == "largest" else (source.get("size") or 0)


# Points per choice, from the research (TRaSH Guides / Vidhin's scores, see 'Bronnen rangschikken van goed naar slecht').
# Picture adds up (HDR + Dolby Vision + IMAX ...); every other group counts only its best match.
VALUES = {
    "visual": {"fel": 200, "p7": 0, "dv2": 1000, "dv": 1000, "hdr10plus": 100, "hdr": 500, "hlg": 0, "sdr": 0, "imax": 300, "10bit": 100},
    "source": {"remux": 1900, "bluray": 1750, "web": 1650, "hdtv": 500, "dvd": 300, "cam": 0},
    "audio": {"atmos": 3000, "truehd": 2750, "dtsx": 4500, "dtsma": 2500, "flac": 2250, "pcm": 2250, "dtshd": 2000, "dts": 1250, "ddplus": 1750, "dd": 750,
              "aac": 1000, "opus": 250},
    "speed": {"cached": 1000, "uncached": 0},
    "language": {"nl": 1000, "nlsubs": 800, "multi": 500},
    "channels": {"71": 100, "51": 100, "20": 0},
    "codec": {"hevc": 100, "av1": 0, "avc": 50},
}
SCALE = {"visual": 1500, "source": 1900, "audio": 5000, "speed": 1000, "language": 1000, "channels": 100, "codec": 100}
STACKS = ("visual",)
TRUEHD_ATMOS = 5000
# Red flags: always below every other source (or hidden with the filters).
RED_GENERATED = re.compile(r"(?:^|[ ._\-\[(])(?:BiTOR|VECTOR|VisionXpert)(?=$|[ ._\-\])])", re.I)


def _factor(position):
    """Your order inside a group still counts: the top choice in full, each step lower 5 % less (at least 55 %)."""
    return max(0.55, 1.0 - 0.05 * position)


def _points(group_id, order, tags):
    """(points 0..~14, the choice that counted most) of one group."""
    values = VALUES.get(group_id)
    if values is None:                                      # a group without values: by place, as before
        n = len(order)
        found = [(10.0 * (n - pos) / n, rule) for pos, rule in enumerate(order) if _match(rule, tags)]
        return (max(found)[0], max(found)[1]) if found else (0.0, None)
    found = [(values.get(rule, 0) * _factor(pos), rule) for pos, rule in enumerate(order) if _match(rule, tags)]
    if group_id == "visual" and "dv" in tags:
        found = [f for f in found if f[1] != "hdr10plus"]   # with Dolby Vision the player uses that: HDR10+ adds nothing
    if group_id == "audio" and "atmos" in tags:
        place = order.index("atmos") if "atmos" in order else len(order)
        if tags & {"truehd"}:
            found.append((TRUEHD_ATMOS * _factor(place), "atmos"))
    if not found:
        return 0.0, None
    best = max(found)
    total = sum(v for v, _r in found) if group_id in STACKS else best[0]
    return 10.0 * total / SCALE[group_id], best[1]


def _place(group_id, order, tags):
    """Where the best choice this source has stands in your order of the group (0 = your first choice); a source
    with none of them comes after all that have one."""
    for position, rule in enumerate(order):
        if group_id == "visual" and rule == "hdr10plus" and "dv" in tags:
            continue                                        # with Dolby Vision the player uses that: HDR10+ adds nothing
        if group_id == "visual" and rule == "10bit":
            continue    # 1.0.20: 10-bit is an extra (see apply), not a picture kind: a 10-bit x265 encode stood above a
            #             REMUX because it had '10-bit' in Picture and the remux nothing there (Blindspot, 03-12-2026)
        if _match(rule, tags):
            return position
    return len(order)


def red_flag(source, tags, kind="movie"):
    """True for what is never the better choice: CAM/TS, upscales, 3D, burned-in subtitles, home-made Dolby Vision or
    HDR10+, H.264 10-bit, and a 4K or 1080p file far too small for what it says it is."""
    if tags & {"cam", "upscale", "3d", "hardcoded"}:
        return True
    name = source.get("name") or ""
    if RED_GENERATED.search(name) and tags & {"dv", "hdr10plus"}:
        return True
    if "avc" in tags and "10bit" in tags:
        return True
    size = source.get("size") or 0
    if size:
        floor = {("movie", "4k"): 4.0, ("movie", "1080p"): 1.3, ("episode", "4k"): 1.2, ("episode", "1080p"): 0.35}
        limit = floor.get(("movie" if kind == "movie" else "episode", "4k" if "4k" in tags else "1080p" if "1080p" in tags else ""))
        minutes = int((source.get("resolve") or {}).get("minutes") or 0)
        if limit and kind != "movie" and 0 < minutes < 30:
            limit *= max(minutes, 5) / 45.0     # rc1.69: short episodes (8 minutes, Quibi) are small files, not fakes
        if limit and size < limit * 1073741824:
            return True
    return False


def is_pack(source):
    """A season pack: one NZB with the whole season (Usenet), ranked by the size of one episode, or a file AIOStreams
    found inside a season pack (1.0.35)."""
    job = source.get("resolve")
    return (isinstance(job, dict) and job.get("pack") is True) or source.get("pack") is True


def _order_key(source, tags, profile, scraper_order, kind="movie"):
    """Smaller sorts first.
    1. Red flags always go below everything else.
    2. The group on top decides on its own (usually resolution: 4K above 1080p; 4K in SDR counts as 1080p).
    3. Every other group gives points from the research values; a group higher in your list counts more, and inside
       a group your own order still counts. Picture adds up (Dolby Vision + HDR + IMAX), sound counts its best track
       (TrueHD Atmos above TrueHD above DD+). So Dolby Vision + IMAX + Atmos beat 'only Blu-ray'.
    4. Size decides at the place it has in your list; the scraper only decides between equal sources."""
    trash = profile["filters"].get("trash_groups", True)
    low = trash and trash_low(source)
    flagged = red_flag(source, tags, kind) or low
    key, why, total, tie = [1 if flagged else 0], [], 0.0, []
    if low:
        why.append((T("Slechte release-groep (TRaSH)", "Low-quality release group (TRaSH)"), T("Onderaan", "At the bottom")))
    elif flagged:
        why.append((T("Rode vlag", "Red flag"), T("Onderaan", "At the bottom")))
    wanted = [g.lower() for g in profile["filters"].get("prefer_groups") or []]
    rgroup = release_group(source)
    tier, tier_label = trash_tier(source, tags) if trash else (0, "")
    if rgroup and rgroup.lower() in wanted:
        tier, tier_label = 1, rgroup                # your own preferred groups count as the best tier
    groups = profile["groups"]
    scored = [g for g in groups[1:] if g["id"] not in ("size", "scraper")]
    ladder, extras, size_at = [], [], None
    for number, group in enumerate(groups, 1):
        if group["id"] == "scraper":
            tie.append(scraper_order.index(source.get("scraper")) if source.get("scraper") in scraper_order else 99)
            continue
        if group["id"] == "size":
            # size counts at the place you gave it, like every other group: first, it decides alone; lower, it parts
            # only what the groups above it left equal (before 1.0.0~rc1.8 it only ever parted equal sources at the end)
            if group["order"]:
                if number > 1:
                    # 1.0.21 (Wilfried): a season pack goes above a single episode that is just as good, before size
                    ladder.append(0 if source.get("library") is True else 1)     # 1.0.35: in your own debrid library: starts at once
                    ladder.append(0 if is_pack(source) else 1)
                    size_at = len(ladder)       # learned choices and subtitles-first may still part sources that
                    #                             only differ in size (see 'equal' below); as first group size is binding
                (key if number == 1 else ladder).append(_size_key(group["order"][0], source))
                if number > 1:
                    ladder.append(-(source.get("posted") or 0))     # same size: the newer release first
                if number == 1 and source.get("size"):
                    why.append((RULES[group["order"][0]][0], T("Regel %d", "Rule %d") % number))
            continue
        if number == 1:
            looked = tags
            if group["id"] == "resolution" and "4k" in tags and "sdr" in tags and not tags & {"hdr", "dv"}:
                looked = (tags - {"4k"}) | {"1080p"}               # 4K without HDR: no better than good 1080p
            position = next((n for n, r in enumerate(group["order"]) if _match(r, looked)), len(group["order"]))
            key.append(position)
            if position < len(group["order"]):
                why.append((RULES[group["order"][position]][0], T("Regel %d", "Rule %d") % number))
            continue
        weight = len(scored) - scored.index(group)
        points, best = _points(group["id"], group["order"], tags)
        if group["id"] == "source" and tier and best:
            points += 10.0 * TIER_BONUS[tier] / SCALE["source"]     # same scale as _points: a top group's WEB-DL
            #                                                           beats an unknown group's WEB-DL
        total += weight * points
        # Your order decides: a group higher in your list wins before a lower one is even looked at, and inside a
        # group the choice of yours that stands highest decides. The research points only part what all your groups
        # left equal (Dolby Vision + HDR above Dolby Vision alone, 10-bit, IMAX); in Sound they part one place at once
        # (TrueHD Atmos above DD+ Atmos).
        ladder.append(_place(group["id"], group["order"], tags))
        if group["id"] == "visual" and "fel" in group["order"]:
            # FEL is Dolby Vision plus: with 'Dolby Vision' above 'FEL' in your order both stand on the same place, yet
            # the FEL one is the better file. Your choice, so 'played well' or a group that failed once never jumps
            # over it (rc1.41: a FEL remux of a group that failed here stood under a plain DV remux)
            ladder.append(0 if "fel" in tags else 1)
        if group["id"] == "visual":
            # 1.0.21 (Wilfried): Dolby Vision with an HDR10 base above Dolby Vision alone, right at the picture step,
            # before source, sound or size are looked at
            ladder.append(0 if {"dv", "hdr"} <= tags else 1)
        group_points = -round(_points(group["id"], group["order"], tags)[0], 3)
        if group["id"] == "audio":
            ladder.append(group_points)         # one place ('Atmos') holds TrueHD Atmos and DD+ Atmos: the better track first
        else:
            extras.append(group_points)         # extras (10-bit, IMAX next to Dolby Vision) only once all groups are equal
        if best:
            why.append((RULES[best][0], T("Regel %d", "Rule %d") % number))
    if tier_label:
        why.append((tier_label, T("Release-groep", "Release group")))
    if profile.get("strict"):
        # 'Like Tamtaro' (AIOStreams + Tamtaro's SEL template): ready to play, resolution, kind of source, release group,
        # language, and only then picture and sound
        language = _points("language", next((g["order"] for g in groups if g["id"] == "language"), []), tags)[0]
        key = key[:2] + [0 if "uncached" not in tags else 1, SOURCE_RANK.get(source_class(tags), 9), tier or 9, -round(language, 3), -round(total, 3)]
        key[2], key[1] = key[1], key[2]         # ready to play before resolution
        equal = list(key)
        if size_at is not None:
            tie[:0] = ladder[size_at:size_at + 2]   # this profile keeps its own order: size, then newer, part equal sources
    else:
        # rc1.68: size (and then the newer release) counts in 'equal' too: 'played well' or 'failed once' only parts
        # sources your groups left equal, size included (Wilfried: equal badges, the bigger file goes first)
        equal = key + list(ladder)
        key += ladder
    # equal: what your own groups decide; extras such as 'played well' may only change the order among sources that
    # are equal here
    if not profile.get("strict"):
        key += extras
        key.append(-(TIER_BONUS.get(tier, 0)))  # a TRaSH tier group only parts what your groups left equal
    key += tie
    key.append(0 if rgroup and rgroup.lower() in wanted else 1)
    return key, why, equal


def _is_plain(profile):
    return profile.get("as_is")


def quality_class(source):
    """(picture, source) class of a source: what an extra like 'learned good' or 'subtitle fits' may never jump over.
    Picture: Dolby Vision, HDR or neither; source: Remux, Blu-ray, WEB or other."""
    tags = tags_of(source)
    picture = "dv" if tags & {"dv", "dv2", "fel", "p7"} else ("hdr" if tags & {"hdr", "hdr10plus", "hlg"} else "sdr")
    origin = "remux" if "remux" in tags else ("bluray" if "bluray" in tags else ("web" if "web" in tags else "other"))
    return picture, origin, bool(source.get("dub"))     # a dub never jumps over a source in the original language


def within_class(sources, first, apart=lambda s: None):
    """Moves the sources for which first(source) is True to the front, but only among sources of the same resolution
    and quality_class (and the same apart(source)): the order between those groups stays as it is. Sources ranked by
    your profile also carry what your groups decided (_equal): they only move among sources your groups left equal,
    so 'played well before' or 'a subtitle fits' never beats a choice of yours (Taal, Bron, Beeld ...)."""
    def group(s):
        return s.get("resolution"), quality_class(s), apart(s), s.get("_equal")
    anchor = {}
    for number, source in enumerate(sources):
        anchor.setdefault(group(source), number)
    # only the chosen ones move: each goes just before the first source of its own group, the rest keeps its place
    keys = {id(s): (anchor[group(s)] - 0.5, n) if first(s) else (n, 0) for n, s in enumerate(sources)}
    return sorted(sources, key=lambda s: keys[id(s)])


FEW_SEEDERS = 5                         # 1.0.36: a torrent that is not ready yet with fewer seeders starts slowly or never


def few_seeders(source):
    """A torrent that still has to be fetched by your debrid service, with fewer than FEW_SEEDERS seeders."""
    seeders = source.get("seeders")
    return source.get("cached") is False and isinstance(seeders, int) and seeders < FEW_SEEDERS


def heavy_last(sources):
    """Usenet releases that need more per second than this box ever got from Usenet (measured while Kodi was waiting)
    go to the end of their own resolution: the best one that plays smoothly on your line comes first. 1.0.36: so does
    a torrent that is not ready yet and has almost no seeders, after the heavy ones."""
    if not any(s.get("heavy") or few_seeders(s) for s in sources):
        return sources
    groups = {}
    for source in sources:
        groups.setdefault(source.get("resolution"), len(groups))
        if source.get("why") is None:
            continue
        if source.get("heavy"):
            source["why"] = list(source["why"]) + [(T("Te zwaar voor je lijn", "Too heavy for your line"), T("Lager gezet", "Moved down"))]
        if few_seeders(source):
            source["why"] = list(source["why"]) + [(T("Weinig seeders (%d)", "Few seeders (%d)") % source["seeders"], T("Lager gezet", "Moved down"))]
    order = {id(s): n for n, s in enumerate(sources)}
    return sorted(sources, key=lambda s: (groups[s.get("resolution")], few_seeders(s), bool(s.get("heavy")), order[id(s)]))


def apply(sources, profile, kind="movie", scraper_order=None, original=""):
    """The sources that stay, best first. Each gets 'why': [(what, which rule)]. A dub in another language than yours
    and the original (original: TMDB's original_language) goes to the bottom of its group (usually its resolution)."""
    scraper_order = scraper_order or []
    per = profile["scrapers"].get("per") or {}
    kept, seen = [], set()
    for position, source in enumerate(sources):
        tags = tags_of(source)
        if not _passes(source, tags, profile, kind):
            continue
        fingerprint = ((source.get("name") or "").lower(), source.get("size") or 0)
        if profile["scrapers"].get("dedupe", True) and fingerprint in seen:
            continue
        seen.add(fingerprint)
        key, why, equal = _order_key(source, tags, profile, scraper_order, kind)
        dub = dub_language(source, original) if not profile.get("as_is") else ""
        key.insert(3 if profile.get("strict") else 2, 1 if dub else 0)
        equal.insert(3 if profile.get("strict") else 2, 1 if dub else 0)
        if dub:
            why = why + [(T("Nagesynchroniseerd (%s)" % mylang.NL_NAMES.get(dub, dub), "Dubbed (%s)" % mylang.LANGS[dub][0]),
                         T("Onderaan de groep", "Bottom of the group"))]
        kept.append((key, position, dict(source, why=why, dub=dub, trash_low=any(w[0] in LOW_LABELS for w in why),
                                         _equal=None if profile.get("as_is") else tuple(equal))))
    if profile.get("as_is"):
        kept = [([], row[1], dict(row[2], why=[])) for row in kept]
    kept.sort(key=lambda row: (row[0], row[1]))
    ranked = [row[2] for row in kept]
    if _is_plain(profile) or not any(per.get(s.get("scraper"), {}).get("own") for s in ranked):
        result = [s for s in ranked]
    else:
        result = []
        names = scraper_order + [s.get("scraper") for s in ranked if s.get("scraper") not in scraper_order]
        for name in dict.fromkeys(names):
            own = per.get(name, {}).get("own")
            block = [row[2] for row in sorted(kept, key=lambda r: r[1]) if row[2].get("scraper") == name] if own else [s for s in ranked if s.get("scraper") == name]
            result += block
    return _trim(result, profile["filters"])


HIGH = ("4K", "1440p", "1080p")
DROP_LOW_FROM = 3
LOW_LABELS = ("Slechte release-groep (TRaSH)", "Low-quality release group (TRaSH)")


def _trim(result, filters):
    """The limits after sorting. 'Always in your language': the best few with sound or subtitles in your language stay,
    whatever the other limits say."""
    keep_lang = int(filters.get("keep_lang") or 0)
    safe = set()
    if keep_lang:
        mine = [s for s in result if tags_of(s) & {"nl", "nlsubs"}][:keep_lang]
        safe = {id(s) for s in mine}

    def limit(rows, size, key):
        counts, out = {}, []
        for source in rows:
            k = key(source)
            counts[k] = counts.get(k, 0) + 1
            if counts[k] <= size or id(source) in safe:
                out.append(source)
        return out

    if int(filters.get("per_res_src") or 0) and filters.get("trash_groups", True):
        good = [s for s in result if not s.get("trash_low")]
        if len(good) >= DROP_LOW_FROM:          # enough from decent groups: the low-quality ones (TRaSH LQ) go
            result = [s for s in result if not s.get("trash_low") or id(s) in safe]
    per_res = int(filters.get("max_per_res") or 0)
    if per_res:
        result = limit(result, per_res, lambda s: s.get("resolution"))
    per_src = int(filters.get("per_res_src") or 0)
    if per_src:                                 # e.g. 3 x 4K Remux, 3 x 4K WEB-DL, 3 x 1080p Blu-ray ...
        result = limit(result, per_src, lambda s: (s.get("resolution"), source_class(tags_of(s))))
    enough = int(filters.get("lower_if_needed") or 0)
    if enough and sum(1 for s in result if s.get("resolution") in HIGH) >= enough:
        result = [s for s in result if s.get("resolution") in HIGH or id(s) in safe]     # 720p and lower only when needed
    return result


_SAMPLES = [
    {"name": "Demo.2160p.BluRay.REMUX.DV.FEL.TrueHD.Atmos-GROUP.mkv", "resolution": "4K", "flags": ["DV", "aio_FEL", "REMUX", "ATMOS", "TRUEHD"], "size": 62e9, "cached": True, "scraper": "AIOStreams"},
    {"name": "Demo.2160p.BluRay.REMUX.DV.P7.DTS-HD.MA-GROUP.mkv", "resolution": "4K", "flags": ["DV", "aio_P7", "REMUX", "DTS-HDMA"], "size": 55e9, "cached": True, "scraper": "AIOStreams"},
    {"name": "Demo.2160p.BluRay.REMUX.HDR.TrueHD-GROUP.mkv", "resolution": "4K", "flags": ["HDR", "REMUX", "TRUEHD"], "size": 48e9, "cached": True, "scraper": "AIOStreams"},
    {"name": "Demo.2160p.WEB-DL.DV.DDP5.1-GROUP.mkv", "resolution": "4K", "flags": ["DV", "WEB", "DD+", "5.1"], "size": 16e9, "cached": True, "scraper": "AIOStreams"},
    {"name": "Demo.2160p.WEB-DL.HDR.NL-SUBS.DDP5.1-GROUP.mkv", "resolution": "4K", "flags": ["HDR", "WEB", "DD+", "aio_NL-SUBS"], "size": 14e9, "cached": False, "scraper": "AIOStreams"},
    {"name": "Demo.1080p.BluRay.REMUX.DTS-HD.MA-GROUP.mkv", "resolution": "1080p", "flags": ["AVC", "REMUX", "DTS-HDMA"], "size": 28e9, "cached": True, "scraper": "AIOStreams"},
    {"name": "Demo.1080p.WEB-DL.DUTCH.DDP5.1-GROUP.mkv", "resolution": "1080p", "flags": ["AVC", "WEB", "DD+", "aio_NL"], "size": 5e9, "cached": True, "scraper": "AIOStreams"},
    {"name": "Demo.720p.HDTV.AAC-GROUP.mkv", "resolution": "720p", "flags": ["AVC", "HDTV", "AAC"], "size": 0.9e9, "cached": True, "scraper": "AIOStreams"},
    {"name": "Demo.2160p.HDCAM-GROUP.mkv", "resolution": "4K", "flags": ["CAM"], "size": 4e9, "cached": True, "scraper": "AIOStreams"},
]


def samples():
    """The demo sources for 'How it will look', with your language's labels (NL-SUBS / RO-SUBS ...)."""
    audio, subs = mylang.flags()
    word = mylang.LANGS[mylang.code()][0].upper()
    out = []
    for row in _SAMPLES:
        row = dict(row, flags=[{"aio_NL": audio, "aio_NL-SUBS": subs}.get(f, f) for f in row["flags"]])
        row["name"] = row["name"].replace("NL-SUBS", "%s-SUBS" % mylang.short()).replace("DUTCH", word)
        out.append(row)
    return out

