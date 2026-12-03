# -*- coding: utf-8 -*-
"""A small watch journal for 'Your year of watching': how long you really watched (pauses not counted), how much of it in
Dolby Vision, FEL or HDR, and your longest session (videos after each other with less than GAP between them).
Kept per year and per profile in watchlog.json, as totals only: no titles, no times of day."""
import datetime
import re
import time

import xbmc

import util

FILE = "watchlog.json"
GAP = 20 * 60                   # a break longer than this ends a session
FLUSH = 60                      # write the counted seconds once a minute
FEL = re.compile(r"(?:^|[ ._\-\[(])FEL(?=$|[ ._\-\])])", re.I)
DV = re.compile(r"(?:^|[ ._\-\[(])(?:DV|DoVi|Dolby[ ._]?Vision)(?=$|[ ._\-\])])", re.I)


def picture(meta):
    """'fel', 'dv', 'hdr' or 'sdr', from what Kodi plays and the name of the release."""
    hdr = (xbmc.getInfoLabel("VideoPlayer.HdrType") or "").lower()
    release = (meta or {}).get("release") or ""
    if "dolby" in hdr or (not hdr and DV.search(release)):
        return "fel" if FEL.search(release) else "dv"
    return "hdr" if hdr else "sdr"


class Log(object):
    def __init__(self):
        self.reset()

    def reset(self):
        self.kind, self.pending, self.last = None, 0.0, 0.0

    def tick(self, meta, position):
        now = time.time()
        step, self.last = (now - self.last if self.last else 0.0), now
        if position < 10:
            return
        if self.kind is None:
            self.kind = picture(meta)
            util.log("watch journal: picture %s" % self.kind)
        if xbmc.getCondVisibility("Player.Paused"):
            return
        self.pending += min(step, 5.0)
        if self.pending >= FLUSH:
            self.flush()

    def flush(self):
        """Adds the counted seconds to this year's totals of the current profile."""
        seconds, self.pending = int(self.pending), 0.0
        if seconds < 1 or not self.kind:
            return
        now = time.time()
        data = util.load_json(FILE, {})
        year = data.setdefault(str(datetime.date.today().year), {})
        mine = year.setdefault(str(util.current_user()), {})
        mine["total"] = mine.get("total", 0) + seconds
        if self.kind != "sdr":
            mine[self.kind] = mine.get(self.kind, 0) + seconds
        if now - seconds - mine.get("run_end", 0) > GAP:
            mine["run"] = 0
        mine["run"] = mine.get("run", 0) + seconds
        mine["run_end"] = now
        if mine["run"] > mine.get("longest", 0):
            mine["longest"], mine["longest_day"] = mine["run"], datetime.date.today().isoformat()
        util.save_json(FILE, data)

    def end(self):
        self.flush()
        self.reset()


def totals(user_ids, year):
    """For the year screen: seconds in total, dv (FEL included), fel, hdr, and the longest session with its day."""
    year_data = util.load_json(FILE, {}).get(str(year)) or {}
    out = {"total": 0, "dv": 0, "fel": 0, "hdr": 0, "longest": 0, "longest_day": ""}
    for user_id in user_ids:
        mine = year_data.get(str(user_id)) or {}
        out["total"] += mine.get("total", 0)
        out["fel"] += mine.get("fel", 0)
        out["dv"] += mine.get("dv", 0) + mine.get("fel", 0)
        out["hdr"] += mine.get("hdr", 0)
        if mine.get("longest", 0) > out["longest"]:
            out["longest"], out["longest_day"] = mine["longest"], mine.get("longest_day", "")
    return out
