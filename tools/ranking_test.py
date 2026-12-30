"""Every rule of the order of sources, checked on the whole chain the source list uses:
ranking.apply -> learn.adjust -> ranking.heavy_last -> subcheck.first (and scrapers.rerank for the file check).

Run outside Kodi with the stubs in tools/kodistub:
    PYTHONPATH=tools/kodistub:plugin.video.lucent/resources/lib python3 tools/ranking_test.py
Each case states the rule in words; a failure shows the order that came out."""
import copy
import sys

import learn
import mylang
import ranking
import util

G = 1073741824
SUB = mylang.flags()[1]
FAILED = []
_flags = {"learn": True, "subs_first": True}
util.flag = lambda name: _flags.get(name, False)
_learned = {}
util.load_json = (lambda real: (lambda name, default=None: copy.deepcopy(_learned) if name == learn.FILE else real(name, default)))(util.load_json)


def src(name, gb=50, res="4K", flags=(), **extra):
    return dict(name=name, size=gb * G, resolution=res, cached=True, scraper=extra.pop("scraper", "Usenet"),
                flags=list(flags), **extra)


def profile(base, groups=None, orders=None, **filters):
    prof = copy.deepcopy(ranking.presets()[base])
    if groups:
        prof["groups"].sort(key=lambda g: groups.index(g["id"]) if g["id"] in groups else len(groups))
    for gid, order in (orders or {}).items():
        next(g for g in prof["groups"] if g["id"] == gid)["order"] = order
    prof["filters"].update(filters)
    return prof


def chain(sources, prof, kind="movie", original="en"):
    import subcheck
    ranked = ranking.heavy_last(learn.adjust(ranking.apply([dict(s) for s in sources], prof, kind, ["Usenet", "Easynews"], original)))
    return subcheck.first(ranked, {id(s) for s in ranked if s.get("subs_online")})


def expect(title, sources, prof, wanted, **kw):
    got = [s["name"].split("-")[-1] for s in chain(sources, prof, **kw)]
    ok = got[:len(wanted)] == wanted
    print("%s  %s" % ("ok  " if ok else "FOUT", title))
    if not ok:
        print("        verwacht: %s\n        kreeg:    %s" % (wanted, got))
        FAILED.append(title)


FEL = ["resolution", "visual", "source", "audio", "channels", "language", "size", "speed", "scraper", "codec"]
FEL_ORDERS = {"visual": ["fel", "p7", "dv2", "dv", "imax", "hdr10plus", "hdr", "hlg", "sdr", "10bit"],
              "audio": ["dtsx", "truehd", "atmos", "dtsma", "flac", "pcm", "dtshd", "dts", "ddplus", "dd", "aac", "opus"]}
BEST = ["resolution", "visual", "source", "audio", "channels", "language", "speed", "size", "codec", "scraper"]
TAAL_TOP = ["language"] + [g for g in FEL if g != "language"]

remux_nosub = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-RMX", 60, flags=["DV", "HDR", "REMUX", "TRUEHD", "ATMOS", "7.1"])
bluray_sub = src("Film.2160p.UHD.BluRay.DV.HDR.x265.TrueHD.Atmos.7.1-BRS", 30, flags=["DV", "HDR", "BLURAY", "TRUEHD", "ATMOS", "7.1", SUB])
bluray_10bit = src("Film.2160p.UHD.BluRay.DV.HDR.x265.10bit.TrueHD.Atmos.7.1-TEN", 30, flags=["DV", "HDR", "aio_10BIT", "BLURAY", "TRUEHD", "ATMOS", "7.1", SUB])
web_sub = src("Film.2160p.WEB-DL.DDP5.1.Atmos.DV.HDR.H.265-WEBS", 20, flags=["DV", "HDR", "WEB", "DD+", "ATMOS", "5.1", SUB])

print("1. Volgorde van de groepen beslist")
expect("Bron boven Taal: Remux zonder NL-subs boven Blu-ray met NL-subs",
       [bluray_sub, web_sub, remux_nosub], profile("fel", FEL, FEL_ORDERS), ["RMX", "BRS", "WEBS"])
expect("Taal bovenaan: NL-subs gaan voor, ook op een Remux",
       [remux_nosub, bluray_sub, web_sub], profile("fel", TAAL_TOP, FEL_ORDERS), ["BRS", "WEBS", "RMX"])
expect("Extra's (10-bit) beslissen niet vóór Bron",
       [bluray_10bit, remux_nosub], profile("fel", FEL, FEL_ORDERS), ["RMX", "TEN"])

print("2. Volgorde binnen een groep beslist")
expect("Dolby Vision + HDR gaat boven alleen Dolby Vision, ook als die groter is (1.0.21)",
       [src("Show.S01E01.2160p.WEB-DL.DDP5.1.Atmos.DoVi.H.265-DVONLY", 10.6, "4K", []),
        src("Show.S01E01.2160p.WEB-DL.DDP5.1.Atmos.DoVi.HDR.H.265-DVHDR", 10.4, "4K", [])],
       profile("fel"), ["DVHDR", "DVONLY"], kind="episode")
expect("Seizoenspakket boven een even goede losse aflevering, ook als die groter is (1.0.21)",
       [src("Show.S01E01.2160p.WEB-DL.DDP5.1.Atmos.DoVi.HDR.H.265-EPISODE", 10.4, "4K", []),
        src("Show.S01.2160p.WEB-DL.DDP5.1.Atmos.DoVi.HDR.H.265-PACK", 9.4, "4K", [], resolve={"pack": True})],
       profile("fel"), ["PACK", "EPISODE"], kind="episode")
expect("Een betere losse aflevering blijft boven een slechter seizoenspakket (1.0.21)",
       [src("Show.S01.2160p.WEB-DL.DDP5.1.H.265-PACK", 9.4, "4K", [], resolve={"pack": True}),
        src("Show.S01E01.2160p.WEB-DL.DDP5.1.Atmos.DoVi.HDR.H.265-EPISODE", 10.4, "4K", [])],
       profile("fel"), ["EPISODE", "PACK"], kind="episode")
expect("10-bit is een extra, geen beeldsoort: een REMUX zonder HDR gaat boven een 10-bit x265-encode (Blindspot, 1.0.20)",
       [src("Show.S01E01.1080p.10bit.BluRay.AAC5.1.x265-ENC", 1.4, "1080p", ["aio_10BIT", "BLURAY", "HEVC", "AAC", "5.1"]),
        src("Show.S01E01.1080p.BluRay.REMUX.AVC.DTS-HD.MA.5.1-RMX", 6.4, "1080p", ["REMUX", "AVC", "DTS-HDMA", "5.1"])],
       profile("fel"), ["RMX", "ENC"], kind="episode")
dtsx = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.DTS-X.7.1-DTSX", 60, flags=["DV", "HDR", "REMUX", "DTS-X", "7.1"])
thd_atmos = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-THDA", 60, flags=["DV", "HDR", "REMUX", "TRUEHD", "ATMOS", "7.1"])
thd = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.7.1-THD", 60, flags=["DV", "HDR", "REMUX", "TRUEHD", "7.1"])
expect("DTS:X bovenaan bij Geluid: DTS:X boven TrueHD Atmos",
       [thd_atmos, thd, dtsx], profile("fel", FEL, FEL_ORDERS), ["DTSX", "THDA", "THD"])
expect("TrueHD bovenaan bij Geluid: TrueHD Atmos boven TrueHD zonder Atmos (zelfde plek, punten)",
       [thd, thd_atmos, dtsx], profile("fel", FEL, {"audio": ["truehd", "atmos", "dtsx"] + FEL_ORDERS["audio"][3:]}),
       ["THDA", "THD", "DTSX"])
fel = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-FELR", 60, flags=["DV", "aio_FEL", "HDR", "REMUX", "TRUEHD", "ATMOS", "7.1"])
expect("FEL bovenaan bij Beeld: FEL-Remux boven gewone DV-Remux",
       [thd_atmos, fel], profile("fel", FEL, FEL_ORDERS), ["FELR", "THDA"])
hdr_only = src("Film.2160p.UHD.BluRay.REMUX.HDR.HEVC.TrueHD.Atmos.7.1-HDRR", 60, flags=["HDR", "REMUX", "TRUEHD", "ATMOS", "7.1"])
expect("Beeld boven Bron: DV-WEB-DL boven HDR10-Remux",
       [hdr_only, web_sub], profile("best", BEST), ["WEBS", "HDRR"])

print("3. Zelflerend en ondertitels eerst gaan nooit boven je keuzes")
_learned.clear()
_learned["rmx|4K|usenet"] = {"good": 5, "bad": 0, "at": 1}
remux_sub = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-RSUB", 55, flags=["DV", "HDR", "REMUX", "TRUEHD", "ATMOS", "7.1", SUB])
expect("Geleerd +5 zonder NL-subs blijft onder gelijke Remux met NL-subs (Taal op 6)",
       [remux_nosub, remux_sub], profile("best", BEST), ["RSUB", "RMX"])
twin = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-OTHER", 70, flags=["DV", "HDR", "REMUX", "TRUEHD", "ATMOS", "7.1"])
expect("Geleerd +5 gaat niet voor op een gelijke release die groter is (rc1.68: groter eerst)",
       [twin, remux_nosub], profile("best", BEST), ["OTHER", "RMX"])
_learned.clear()
_learned["rmx|4K|usenet"] = {"good": 0, "bad": 3, "at": 1}
expect("Een release die steeds mislukte zakt naar het eind van zijn resolutie",
       [remux_nosub, bluray_sub, web_sub], profile("fel", FEL, FEL_ORDERS), ["BRS", "WEBS", "RMX"])
_learned.clear()
_learned["rmx|4K|usenet"] = {"good": 0, "bad": 1, "at": 1}
plain_br = src("Film.2160p.UHD.BluRay.HEVC.TrueHD.Atmos.7.1-PLAIN", 80, flags=["BLURAY", "TRUEHD", "ATMOS", "7.1"])
expect("Een keer mislukt: de DV-Remux blijft boven een gewone Blu-ray, alleen onder een gelijke Remux",
       [plain_br, remux_nosub, twin], profile("best", BEST), ["OTHER", "RMX", "PLAIN"])
_learned.clear()
online = src("Film.2160p.UHD.BluRay.DV.HDR.x265.TrueHD.Atmos.7.1-ONL", 30, flags=["DV", "HDR", "BLURAY", "TRUEHD", "ATMOS", "7.1", SUB], subs_online=True)
expect("Passende online ondertitel gaat niet boven een Remux (Bron boven Taal)",
       [online, remux_nosub], profile("fel", FEL, FEL_ORDERS), ["RMX", "ONL"])

print("4. Rode vlaggen, slechte groepen, nasynchronisatie")
cam = src("Film.2026.2160p.HDCAM.x264-CAMR", 3, flags=["CAM"])
tiny = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos-TINY", 2, flags=["DV", "HDR", "REMUX", "TRUEHD", "ATMOS"])
expect("CAM en een veel te kleine 4K-'Remux' onderaan",
       [cam, tiny, web_sub], profile("fel", FEL, FEL_ORDERS, hide=[]), ["WEBS"])
dub = src("Film.2160p.GERMAN.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-DUB", 60, flags=["DV", "HDR", "REMUX", "TRUEHD", "ATMOS", "7.1"])
expect("Duitse nasynchronisatie van een Engelse film onder de Engelse",
       [dub, web_sub], profile("fel", FEL, FEL_ORDERS), ["WEBS", "DUB"])
multi = src("Film.2160p.MULTi.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1.GERMAN-MUL", 60, flags=["DV", "HDR", "REMUX", "TRUEHD", "ATMOS", "7.1", "aio_MULTI"])
expect("MULTi houdt het origineel: niet als nasynchronisatie behandeld",
       [web_sub, multi], profile("fel", FEL, FEL_ORDERS), ["MUL", "WEBS"])

print("5. Gelijke stand")
big = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-BIG", 80, flags=["DV", "HDR", "REMUX", "TRUEHD", "ATMOS", "7.1"])
small = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-SMALL", 50, flags=["DV", "HDR", "REMUX", "TRUEHD", "ATMOS", "7.1"])
expect("Alles gelijk, Grootte 'grootste': grootste eerst",
       [small, big], profile("best", BEST), ["BIG", "SMALL"])
tier1 = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-FraMeSToR", 50, flags=["DV", "HDR", "REMUX", "TRUEHD", "ATMOS", "7.1"])
expect("TRaSH-groep (tier 1) gaat niet boven NL-subs (Taal op 6)",
       [tier1, remux_sub], profile("best", BEST), ["RSUB", "FraMeSToR"])

print("5b. Grootte hoger in je volgorde (GitHub #4)")
web_big = src("Film.2160p.WEB-DL.HDR.DDP5.1-WBIG", 25, flags=["HDR", "WEB", "DD+", "5.1"])
remux_mid = src("Film.2160p.UHD.BluRay.REMUX.DV.HDR.HEVC.TrueHD.Atmos.7.1-RMID", 60, flags=["DV", "HDR", "REMUX", "TRUEHD", "ATMOS", "7.1"])
bluray_big = src("Film.2160p.UHD.BluRay.HDR.x265.DTS-BRBIG", 75, flags=["HDR", "BLURAY", "DTS"])
expect("Grootte als eerste groep: grootste eerst, ook boven een Remux met Dolby Vision",
       [web_big, remux_mid, bluray_big], profile("best", ["size"] + [g for g in BEST if g != "size"]), ["BRBIG", "RMID", "WBIG"])
expect("Grootte als tweede groep (na resolutie): grootste eerst binnen 4K",
       [web_big, remux_mid, bluray_big], profile("best", ["resolution", "size"] + [g for g in BEST if g not in ("resolution", "size")]), ["BRBIG", "RMID", "WBIG"])
expect("Grootte laag (standaard Beste kwaliteit): Remux met Dolby Vision blijft boven een grotere Blu-ray",
       [bluray_big, remux_mid], profile("best", BEST), ["RMID", "BRBIG"])

print("6. Te zwaar voor je lijn")
heavy = dict(remux_nosub, heavy=True)
expect("Te zwaar zakt naar het eind van zijn resolutie (bewuste uitzondering)",
       [heavy, web_sub], profile("fel", FEL, FEL_ORDERS), ["WEBS", "RMX"])

print("7. Maximale kwaliteit (GitHub #16)")
import streams
import usenet


def named(name, **extra):
    return src(name, 6, res=streams.resolution({}, name), flags=["WEB"], **extra)


def exact(title, sources, prof, wanted):
    got = sorted(s["name"].split("-")[-1] for s in chain(sources, prof))
    print("%s  %s" % ("ok  " if got == sorted(wanted) else "FOUT", title))
    if got != sorted(wanted):
        print("        verwacht: %s\n        kreeg:    %s" % (wanted, got))
        FAILED.append(title)


ALL = [named("Film.2026.2160p.WEB-DL.x265-UHD"), named("Film.2026.1440p.WEB-DL.x265-QHD"), named("Film.2026.1080p.WEB-DL.x264-FHD"),
       named("Film.1990.4K.Remastered.1080p.BluRay.x264-REMA"), named("Film.2026.720p.WEB-DL.x264-HD"), named("Film.2026.WEB-DL.x264-SD")]
for base in ("fel", "best"):
    exact("%s, geen maximum: alles blijft" % base, ALL, profile(base, lower_if_needed=0, per_res_src=0), ["UHD", "QHD", "FHD", "REMA", "HD", "SD"])
    exact("%s, maximum 1080p: 4K en 1440p weg" % base, ALL, profile(base, lower_if_needed=0, per_res_src=0, max_res="1080p"), ["FHD", "REMA", "HD", "SD"])
    exact("%s, maximum 1440p: alleen 4K weg" % base, ALL, profile(base, lower_if_needed=0, per_res_src=0, max_res="1440p"), ["QHD", "FHD", "REMA", "HD", "SD"])
    exact("%s, minimum en maximum 1080p: alleen 1080p" % base, ALL, profile(base, min_res="1080p", max_res="1080p"), ["FHD", "REMA"])
exact("Ook bij 'Zoals AIOStreams'", ALL, profile("aio", max_res="1080p"), ["FHD", "REMA", "HD", "SD"])
nl4k = named("Film.2026.2160p.DUTCH.WEB-DL.x265-NL4K")
exact("'Altijd in jouw taal' haalt geen 4K terug", [nl4k] + ALL, profile("fel", max_res="1080p", keep_lang=3, lower_if_needed=0), ["FHD", "REMA", "HD", "SD"])
old = profile("fel", lower_if_needed=0, per_res_src=0)
old["filters"].pop("max_res")
exact("Een profiel van voor deze versie: niets verborgen", ALL, old, ["UHD", "QHD", "FHD", "REMA", "HD", "SD"])


def yes(title, ok):
    print("%s  %s" % ("ok  " if ok else "FOUT", title))
    if not ok:
        FAILED.append(title)


top = profile("fel", max_res="1080p")
yes("Alleen 4K gevonden: dat komt door het maximum", ranking.only_above_max(ALL[:2], top, "movie"))
yes("Alleen een CAM in 4K: dat komt niet door het maximum", not ranking.only_above_max([src("Film.2160p.HDCAM-C", 3, flags=["CAM"])], top, "movie"))
yes("Niets gevonden: geen melding over het maximum", not ranking.only_above_max([], top, "movie"))
for text, want in (("Film.2160p.x265", "4K"), ("Film.4K.HDR", "4K"), ("Film.1440p", "1440p"), ("Film 2560x1440", "1440p"), ("Film.4K.Remastered.1080p", "1080p"),
                   ("Film.4k.restoration.720p", "720p"), ("Film.1080i.HDTV", "1080p"), ("Film.1920x1080", "1080p"), ("Film.DVDRip", "SD"), ("Film.2160p.from.1080p", "4K"),
                   ("Film.UHD.BluRay.REMUX", "4K"), ("Film.UHD.BluRay.1080p", "1080p"), ("COMPLETE.UHD.BLURAY-X", "4K"), ("Film.3840x1600", "4K"),
                   ("Film.4320p", "4K"), ("Film.8K", "4K"), ("Film.4K.1080pWEB", "1080p"), ("Film.UHDTV.x264", "SD")):
    yes("%s = %s" % (text, want), streams.resolution({}, text) == want)
for wide, high, name, want in ((3840, 1600, "Film.2160p", "4K"), (2560, 1440, "Film.x264", "1440p"), (2560, 1440, "Film.2160p", "1440p"), (1920, 800, "Film.2160p", "1080p"),
                               (1920, 1080, "Film.1440p", "1080p"), (1280, 720, "Film", "720p"), (3840, 2160, "Film.1080p", "4K"),
                               (2880, 2160, "Film.2160p", "4K"), (1920, 1440, "Film", "1440p")):
    item = {"name": name, "resolution": streams.resolution({}, name), "flags": [], "meta": ""}
    usenet._en_tech({"xres": wide, "yres": high}, item)
    yes("Easynews %s met beeld %dx%d = %s" % (name, wide, high, want), item["resolution"] == want)

from nzb import source as nzb_source
for wide, high, want in ((3840, 1600, "4K"), (2560, 1440, "1440p"), (2560, 1072, "1440p"), (1920, 1080, "1080p"), (1920, 800, "1080p"), (1440, 1080, "1080p"), (1280, 720, "720p"), (720, 576, "SD")):
    yes("Usenet-bestand %dx%d = %s" % (wide, high, want), nzb_source._real_resolution({"width": wide, "height": high}) == want)

print()
print("ALLES GOED" if not FAILED else "%d FOUT: %s" % (len(FAILED), "; ".join(FAILED)))
sys.exit(1 if FAILED else 0)
