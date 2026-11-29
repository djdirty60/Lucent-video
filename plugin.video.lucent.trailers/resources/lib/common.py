# -*- coding: utf-8 -*-
"""Lucent Trailers: small shared helpers (settings, log, web requests, a little file cache)."""
import gzip
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import xbmc
import xbmcaddon
import xbmcvfs

ID = "plugin.video.lucent.trailers"
ADDON = xbmcaddon.Addon(ID)
PROFILE = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
os.makedirs(PROFILE, exist_ok=True)
NL = xbmc.getLanguage(xbmc.ISO_639_1) == "nl"
BROWSER = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
           "Chrome/131.0.0.0 Safari/537.36")


def T(nl, en):
    return nl if NL else en


def log(text, level=xbmc.LOGINFO):
    xbmc.log("[Lucent Trailers] %s" % text, level)


def setting(name):
    """Read fresh each time: the add-on object keeps old values in a long running process."""
    try:
        return xbmcaddon.Addon(ID).getSetting(name)
    except RuntimeError:
        return ""


def number(name, default=0):
    try:
        return int(setting(name) or default)
    except ValueError:
        return default


class WebError(Exception):
    def __init__(self, code, text=""):
        Exception.__init__(self, "%s %s" % (code, text[:200]))
        self.code = code
        self.text = text


def fetch(url, data=None, headers=None, timeout=20, as_json=True):
    """GET (or POST of a JSON body). Returns the parsed JSON, or the text when as_json is False."""
    head = {"User-Agent": BROWSER, "Accept-Encoding": "gzip"}
    head.update(headers or {})
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        head.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=body, headers=head)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
    except urllib.error.HTTPError as error:
        try:
            text = error.read().decode("utf-8", "replace")
        except OSError:
            text = ""
        raise WebError(error.code, text) from None
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise WebError(type(error).__name__) from None
    text = raw.decode("utf-8", "replace")
    if not as_json:
        return text
    try:
        return json.loads(text)
    except ValueError:
        raise WebError("json") from None


def _cache_path(name):
    return os.path.join(PROFILE, name)


def load(name, default):
    try:
        with open(_cache_path(name), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def save(name, value):
    path = _cache_path(name)
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as handle:
            json.dump(value, handle)
        os.replace(path + ".tmp", path)
    except OSError as error:
        log("could not save %s: %s" % (name, error), xbmc.LOGWARNING)


def remember(key, value, store="memo.json", keep=400):
    """Small cache of answers (TMDb lists, IMDb video ids) so a trailer opens quicker the second time."""
    memo = load(store, {})
    memo[key] = [time.time(), value]
    if len(memo) > keep:
        for old in sorted(memo, key=lambda k: memo[k][0])[:len(memo) - keep]:
            memo.pop(old, None)
    save(store, memo)


def recall(key, ttl, store="memo.json"):
    hit = load(store, {}).get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    return None


def quote(text):
    return urllib.parse.quote(str(text), safe="")
