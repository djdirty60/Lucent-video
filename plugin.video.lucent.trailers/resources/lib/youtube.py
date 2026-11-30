# -*- coding: utf-8 -*-
"""Lucent Trailers: play a YouTube video without the YouTube add-on and without a key.

How it works comes from TMDbM Trailers by Angelitto (MIT licence, github.com/angelitto2005/repository.angelitto):
- YouTube is asked for the video the way its iPhone app asks (InnerTube 'IOS' client). That answer holds plain
  stream addresses (no cipher, no PO token, no JavaScript needed), up to 4K.
- Picture and sound come as separate streams. A small DASH manifest ties them together for InputStream Adaptive.
- The streams go through a little web server inside Kodi (proxy.py) that retries the 403/429 answers YouTube gives
  now and then, so a trailer does not stop halfway.
"""
import random
import re

import common

PLAYER = "https://www.youtube.com/youtubei/v1/player?prettyPrint=false"
SEARCH = "https://www.youtube.com/youtubei/v1/search?prettyPrint=false"
VERSION = "20.20.7"
IOS_UA = "com.google.ios.youtube/%s (iPhone16,2; U; CPU iOS 18_5_0 like Mac OS X)" % VERSION
STREAM_HEADERS = {"User-Agent": IOS_UA, "Origin": "https://www.youtube.com", "Referer": "https://www.youtube.com/"}


class Blocked(Exception):
    """YouTube asks this address to 'confirm you are not a bot': every video fails for a while."""


class Unavailable(Exception):
    """This one video cannot be played (removed, private, not in this country ...). Another one may."""


def _client():
    return {"clientName": "IOS", "clientVersion": VERSION, "deviceMake": "Apple", "deviceModel": "iPhone16,2",
            "osName": "iOS", "osVersion": "18.5.0.22F76", "platform": "MOBILE", "hl": "en", "gl": "US"}


def _cpn():
    return "".join(random.choice("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_") for _ in range(16))


def _headers():
    return {"Origin": "https://m.youtube.com", "User-Agent": IOS_UA, "X-YouTube-Client-Name": "5",
            "X-YouTube-Client-Version": VERSION, "Content-Type": "application/json"}


def _is_gate(text):
    low = (text or "").lower()
    return "not a bot" in low or "confirm you" in low or ("login_required" in low and "sign in" in low)


def extract(video_id):
    """The streams of one video: {'title', 'duration', 'formats': [...]}. Raises Blocked or Unavailable."""
    body = {"context": {"client": _client()}, "cpn": _cpn(), "params": "2AMB", "videoId": video_id,
            "contentCheckOk": True, "racyCheckOk": True}
    try:
        answer = common.fetch(PLAYER, data=body, headers=_headers(), timeout=20)
    except common.WebError as error:
        if error.code in (403, 429) or _is_gate(error.text):
            raise Blocked(str(error)) from None
        raise Unavailable(str(error)) from None
    playable = answer.get("playabilityStatus") or {}
    status = playable.get("status") or ""
    if status != "OK":
        reason = "%s %s" % (status, playable.get("reason") or "")
        if _is_gate(reason):
            raise Blocked(reason)
        raise Unavailable(reason)
    streams = answer.get("streamingData") or {}
    formats = []
    for item in (streams.get("adaptiveFormats") or []) + (streams.get("formats") or []):
        fmt = _format(item)
        if fmt:
            formats.append(fmt)
    originals = [f for f in formats if f["kind"] == "audio" and f.get("role") == "4"]
    if originals:                                       # only the original sound, never a dubbed track
        formats = [f for f in formats if f["kind"] != "audio" or f.get("role") == "4"]
    if not any(f["kind"] == "video" for f in formats):
        raise Unavailable("no usable streams")
    details = answer.get("videoDetails") or {}
    return {"id": video_id, "title": details.get("title") or "", "duration": int(details.get("lengthSeconds") or 0),
            "formats": formats}


def _format(item):
    url = item.get("url")
    if not url:
        return None                                     # needs JavaScript deciphering: skipped
    mime = item.get("mimeType") or ""
    match = re.search(r'codecs="([^"]+)"', mime)
    codecs = match.group(1) if match else ""
    kind, _, sub = mime.partition("/")
    sub = sub.split(";")[0].strip()
    fmt = {"itag": str(item.get("itag")), "url": url, "mime": "%s/%s" % (kind, sub), "codecs": codecs,
           "width": item.get("width") or 0, "height": item.get("height") or 0, "fps": int(item.get("fps") or 0),
           "bitrate": int(item.get("bitrate") or 0), "kind": kind}
    if "," in codecs:
        fmt["kind"] = "muxed"                           # picture and sound in one (itag 18): the emergency way
        return fmt
    init, index = item.get("initRange"), item.get("indexRange")
    if not (init and index):
        return None
    fmt["init"] = "%s-%s" % (init["start"], init["end"])
    fmt["index"] = "%s-%s" % (index["start"], index["end"])
    if kind == "audio":
        track = (item.get("audioTrack") or {}).get("id") or ""
        fmt["role"] = track.rsplit(".", 1)[-1] if "." in track else "4"
        fmt["channels"] = int(item.get("audioChannels") or 2)
    if codecs.startswith("av01"):
        return None                                     # AV1: many boxes have no hardware for it
    return fmt


def pick(data, max_height, hdr=False):
    """With hdr: only the HDR picture streams (VP9 profile 2, 'vp09.02...') when the video has them.
The picture streams to offer: H.264 up to 1080p; VP9 only above what H.264 covers (YouTube has no H.264 above
    1080p). The highest height under the limit is the target; lower ones stay so the player can step down."""
    videos = [f for f in data["formats"] if f["kind"] == "video"]
    if not videos:
        return [], []
    heights = sorted({f["height"] for f in videos if f["height"]})
    under = [h for h in heights if h <= max_height]
    target = max(under) if under else min(heights)
    if hdr:
        bright = [f for f in videos if f["codecs"].startswith("vp09.02") and f["height"] <= target]
        if bright:
            audio = sorted((f for f in data["formats"] if f["kind"] == "audio" and f["mime"] == "audio/mp4"),
                           key=lambda f: -f["bitrate"])[:2]
            return bright, audio
    avc = [f for f in videos if f["codecs"].startswith("avc1") and f["height"] <= target]
    avc_heights = {f["height"] for f in avc}
    vp9 = [f for f in videos if f["codecs"].startswith("vp") and not f["codecs"].startswith("vp09.02")
           and f["height"] <= target and f["height"] not in avc_heights]     # vp09.02 = HDR: only with the HDR setting
    if max_height < 1440:
        vp9 = []                                        # VP9 only when 4K is allowed: software VP9 is slow on weak boxes
    audio = sorted((f for f in data["formats"] if f["kind"] == "audio" and f["mime"] == "audio/mp4"),
                   key=lambda f: -f["bitrate"])[:2]
    return avc + vp9, audio


def has_hdr(data):
    return any(f["kind"] == "video" and f["codecs"].startswith("vp09.02") for f in data["formats"])


def manifest(data, max_height, relay, hdr=False):
    """A DASH manifest (MPD) for InputStream Adaptive. relay(url) gives the address through the local proxy."""
    videos, audio = pick(data, max_height, hdr)
    if not videos or not audio:
        return None, 0, 0

    def esc(text):
        return text.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")

    sets = []
    groups = [("video/mp4", [f for f in videos if f["mime"] == "video/mp4"]),
              ("video/webm", [f for f in videos if f["mime"] == "video/webm"]),
              ("audio/mp4", audio)]
    for number, (mime, formats) in enumerate(g for g in groups if g[1]):
        content = "audio" if mime.startswith("audio") else "video"
        reps = []
        for f in formats:
            rep = '<Representation id="%s" codecs="%s" bandwidth="%d"' % (f["itag"], esc(f["codecs"]), f["bitrate"])
            if content == "video":
                rep += ' width="%d" height="%d"' % (f["width"], f["height"])
                if f["fps"]:
                    rep += ' frameRate="%d"' % f["fps"]
            rep += ">"
            if content == "audio":
                rep += ('<AudioChannelConfiguration schemeIdUri="urn:mpeg:dash:23003:3:audio_channel_configuration:2011"'
                        ' value="%d"/>' % f.get("channels", 2))
            rep += ('<BaseURL>%s</BaseURL><SegmentBase indexRange="%s"><Initialization range="%s"/></SegmentBase>'
                    '</Representation>' % (esc(relay(f["url"])), f["index"], f["init"]))
            reps.append(rep)
        sets.append('<AdaptationSet id="%d" contentType="%s" mimeType="%s" subsegmentAlignment="true" '
                    'subsegmentStartsWithSAP="1"><Role schemeIdUri="urn:mpeg:dash:role:2011" value="main"/>%s'
                    '</AdaptationSet>' % (number, content, mime, "".join(reps)))
    duration = data.get("duration") or 0
    mpd = ('<?xml version="1.0" encoding="UTF-8"?>\n<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" minBufferTime="PT1.5S" '
           'mediaPresentationDuration="PT%dS" type="static" profiles="urn:mpeg:dash:profile:isoff-on-demand:2011">'
           '<Period>%s</Period></MPD>\n' % (duration, "".join(sets)))
    best = max(videos, key=lambda f: f["height"])
    return mpd, best["width"], best["height"]


def muxed(data):
    """The emergency stream: picture and sound in one file (360p), when the separate ones are missing."""
    found = [f for f in data["formats"] if f["kind"] == "muxed"]
    return max(found, key=lambda f: f["height"]) if found else None


def search(query, limit=8):
    """[(video id, title, seconds)] of a YouTube search."""
    body = {"context": {"client": _client()}, "cpn": _cpn(), "query": query}
    try:
        answer = common.fetch(SEARCH, data=body, headers=_headers(), timeout=20)
    except common.WebError as error:
        if error.code in (403, 429) or _is_gate(error.text):
            raise Blocked(str(error)) from None
        return []
    found, seen = [], set()

    def text_of(node):
        if not isinstance(node, dict):
            return ""
        if node.get("simpleText"):
            return node["simpleText"]
        return "".join(run.get("text", "") for run in node.get("runs") or [])

    def seconds(text):
        total = 0
        for part in (text or "").split(":"):
            if not part.strip().isdigit():
                return 0
            total = total * 60 + int(part)
        return total

    def walk(node, title=""):
        if len(found) >= limit:
            return
        if isinstance(node, dict):
            renderer = node.get("videoRenderer") or node.get("compactVideoRenderer")
            if isinstance(renderer, dict) and renderer.get("videoId") not in seen:
                seen.add(renderer.get("videoId"))
                found.append((renderer["videoId"], text_of(renderer.get("title")),
                              seconds(text_of(renderer.get("lengthText")))))
            model = node.get("compactVideoModel")
            if isinstance(model, dict):
                try:
                    title = model["compactVideoData"]["videoData"]["metadata"]["title"]
                except (KeyError, TypeError):
                    title = ""
            watch = node.get("watchEndpoint")
            if isinstance(watch, dict) and watch.get("videoId") and watch["videoId"] not in seen and title:
                seen.add(watch["videoId"])
                found.append((watch["videoId"], title, 0))
            for value in node.values():
                walk(value, title)
        elif isinstance(node, list):
            for value in node:
                walk(value, title)
    walk(answer.get("contents") or {})
    return found[:limit]
