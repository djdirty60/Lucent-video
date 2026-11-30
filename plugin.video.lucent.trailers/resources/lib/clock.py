# -*- coding: utf-8 -*-
"""'Smooth in a small window' (part 2): while a trailer plays in a skin's small window, Kodi keeps the screen at its
menu rate (60 Hz) and must show a 24 frames a second picture 2 and 3 times in turn. Kodi's 'Sync playback to display'
(videoplayer.usedisplayasclock) makes it do that in step with the screen instead of the sound. Lucent Trailers turns it
on just before such a trailer starts (Kodi reads it when the video opens) and puts it back as it was when the trailer
stops. A film with pass-through sound (Dolby, DTS) needs it off: Lucent Video and this service turn it back before
anything else plays, and also when Kodi starts after a crash.
Home property CHANGED = "1" and the file STATE mark that Lucent Trailers turned it on (it was off)."""
import json

import xbmc
import xbmcgui

import common

SETTING = "videoplayer.usedisplayasclock"
CHANGED = "lucent.trailers.clock"
STATE = "clock.json"


def _rpc(method, params):
    answer = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})))
    return answer.get("result")


def windowed():
    """The trailer will play in a small window (a skin's Home or info page), not in full screen."""
    return not xbmc.getCondVisibility("Window.IsVisible(fullscreenvideo)") and \
        xbmc.getCondVisibility("Window.IsActive(home) | Window.IsActive(movieinformation) | Window.IsActive(videos)")


def on():
    """Before a trailer starts in a small window: sync to the display, when it is off."""
    try:
        answer = _rpc("Settings.GetSettingValue", {"setting": SETTING})
    except Exception:  # noqa: BLE001
        answer = None
    value = answer.get("value") if isinstance(answer, dict) else None
    if value is None:
        common.log("smooth: this Kodi does not have the setting 'Sync playback to display' (no answer for %s)" % SETTING)
        return
    if value is True:
        common.log("smooth: sync to display was already on")
        return
    _rpc("Settings.SetSettingValue", {"setting": SETTING, "value": True})
    xbmcgui.Window(10000).setProperty(CHANGED, "1")
    common.save(STATE, {"changed": True})
    common.log("smooth: sync to display on for the trailer in the small window")


def off(why=""):
    """Puts it back (off) when Lucent Trailers turned it on. Safe to call any time."""
    home = xbmcgui.Window(10000)
    if home.getProperty(CHANGED) != "1" and not common.load(STATE, {}).get("changed"):
        return
    try:
        _rpc("Settings.SetSettingValue", {"setting": SETTING, "value": False})
    except Exception:  # noqa: BLE001
        return
    home.clearProperty(CHANGED)
    common.save(STATE, {})
    common.log("smooth: sync to display off again%s" % (" (%s)" % why if why else ""))
