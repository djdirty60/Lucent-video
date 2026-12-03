"""What Lucent reads from a release name: sound, channels, picture, source and codec, for every way groups write them.
Run outside Kodi:  PYTHONPATH=tools/kodistub:plugin.video.lucent/resources/lib python3 tools/name_test.py
Each line: a name, the tags it must give, and tags it must not give."""
import ranking

CASES = [
    # --- DTS-HD Master Audio
    ("Show.S01E01.1080p.BluRay.DTS-HD.MA.5.1.AVC-GRP", {"dtsma", "51", "bluray", "avc"}, {"dts", "dd"}),
    ("Show.S01E01.1080p.BluRay.Dts-HDMa5.1.AVC-PiR8", {"dtsma", "51"}, set()),
    ("Film.2019.1080p.BluRay.DTS-HDMA.5.1.x264-GRP", {"dtsma", "51", "avc"}, set()),
    ("Film.2019.1080p.BluRay.DTSHDMA5.1.x264-GRP", {"dtsma", "51"}, set()),
    ("Film.2019.1080p.BluRay.DTS-HD.MA.7.1-GRP", {"dtsma", "71"}, set()),
    ("Film 2019 1080p BluRay DTS-HD MA 5.1 x264-GRP", {"dtsma", "51"}, set()),
    ("Film.2019.1080p.BluRay.DTS.HD.MA.5.1-GRP", {"dtsma", "51"}, set()),
    ("Film.2019.1080p.BluRay.DTS-HD-MA.5.1-GRP", {"dtsma", "51"}, set()),
    ("Film.2019.1080p.BluRay.DTSHD-MA.5.1-GRP", {"dtsma", "51"}, set()),
    ("Film.2019.1080p.BluRay.DTS-MA.5.1-GRP", {"dtsma", "51"}, set()),
    ("Film.2019.1080p.BluRay.DTS-HD.MA5.1-GRP", {"dtsma", "51"}, set()),
    ("Film.2019.1080p.BluRay.DTS-HDMA7.1-GRP", {"dtsma", "71"}, set()),
    # --- DTS-HD High Resolution, DTS:X, DTS, DTS-ES
    ("Film.2019.1080p.BluRay.DTS-HD.HRA.7.1-GRP", {"dtshd", "71"}, {"dtsma"}),
    ("Film.2019.1080p.BluRay.DTS-HD.HR.5.1-GRP", {"dtshd", "51"}, {"dtsma"}),
    ("Film.2019.2160p.UHD.BluRay.REMUX.DTS-X.7.1-GRP", {"dtsx", "71", "remux"}, set()),
    ("Film.2019.2160p.BluRay.DTS.X.7.1-GRP", {"dtsx", "71"}, set()),
    ("Film.2019.2160p.BluRay.DTS:X.7.1-GRP", {"dtsx", "71"}, set()),
    ("Film.2019.2160p.BluRay.DTSX.7.1-GRP", {"dtsx", "71"}, set()),
    ("Film.2019.2160p.BluRay.DTS-X-GRP", {"dtsx", "71"}, set()),
    ("Film.2019.1080p.BluRay.DTS.5.1-GRP", {"dts", "51"}, {"dtsma", "dtshd"}),
    ("Film.2019.1080p.BluRay.DTS5.1-GRP", {"dts", "51"}, set()),
    ("Film.2019.1080p.BluRay.DTS-ES.6.1-GRP", {"dts"}, set()),
    # --- TrueHD and Atmos
    ("Film.2019.2160p.BluRay.REMUX.TrueHD.7.1.Atmos-GRP", {"truehd", "atmos", "71"}, set()),
    ("Film.2019.2160p.BluRay.REMUX.TrueHD.Atmos.7.1-GRP", {"truehd", "atmos", "71"}, set()),
    ("Film.2019.2160p.BluRay.REMUX.TrueHD7.1.Atmos-GRP", {"truehd", "atmos", "71"}, set()),
    ("Film.2019.2160p.BluRay.REMUX.TrueHD.Atmos7.1-GRP", {"truehd", "atmos", "71"}, set()),
    ("Film.2019.2160p.BluRay.REMUX.TrueHDA7.1-GRP", {"truehd", "atmos", "71"}, set()),
    ("Film.2019.2160p.BluRay.True-HD.7.1-GRP", {"truehd", "71"}, set()),
    ("Film.2019.2160p.BluRay.TrueHD.5.1-GRP", {"truehd", "51"}, {"atmos"}),
    ("Film 2019 2160p BluRay REMUX TrueHD Atmos 7.1-GRP", {"truehd", "atmos", "71"}, set()),
    # --- Dolby Digital Plus, Dolby Digital
    ("Show.S01E01.2160p.WEB-DL.DDP5.1.Atmos.H.265-GRP", {"ddplus", "atmos", "51", "web", "hevc"}, {"dd"}),
    ("Show.S01E01.2160p.WEB-DL.DDPA5.1.H.265-GRP", {"ddplus", "atmos", "51"}, set()),
    ("Show.S01E01.1080p.WEB-DL.DD+5.1.H.264-GRP", {"ddplus", "51", "avc"}, set()),
    ("Show.S01E01.1080p.WEB-DL.DD+.5.1.H.264-GRP", {"ddplus", "51"}, set()),
    ("Show.S01E01.1080p.WEB-DL.DDP.5.1.H.264-GRP", {"ddplus", "51"}, set()),
    ("Show.S01E01.1080p.WEB-DL.DDP2.0.H.264-GRP", {"ddplus", "20"}, set()),
    ("Show.S01E01.1080p.WEB-DL.DDP7.1.H.264-GRP", {"ddplus", "71"}, set()),
    ("Show.S01E01.1080p.WEB.EAC3.5.1.x264-GRP", {"ddplus", "51"}, set()),
    ("Show.S01E01.1080p.WEB.E-AC3.5.1.x264-GRP", {"ddplus", "51"}, set()),
    ("Show.S01E01.1080p.WEB.E-AC-3.5.1.x264-GRP", {"ddplus", "51"}, set()),
    ("Show.S01E01.1080p.WEB.DDP.Atmos.5.1.x265-GRP", {"ddplus", "atmos", "51"}, set()),
    ("Show.S01E01.1080p.WEB.EAC3.Atmos-GRP", {"ddplus", "atmos"}, set()),
    ("Film.2019.1080p.BluRay.DD5.1.x264-GRP", {"dd", "51"}, {"ddplus"}),
    ("Film.2019.1080p.BluRay.DD.5.1.x264-GRP", {"dd", "51"}, set()),
    ("Film.2019.1080p.BluRay.AC3.5.1.x264-GRP", {"dd", "51"}, set()),
    ("Film.2019.1080p.BluRay.AC-3.5.1.x264-GRP", {"dd", "51"}, set()),
    ("Film.2019.720p.HDTV.AC3.2.0.x264-GRP", {"dd", "20", "hdtv"}, set()),
    ("Show.S01E01.CUSTOM.MULTi.1080p.BLURAY.REMUX.AC3.2.0.H264.AVC-GRP", {"dd", "20", "remux", "avc", "multi"}, set()),
    # --- AAC, FLAC, PCM, Opus
    ("Show.S01E01.1080p.WEB-DL.AAC2.0.H.264-GRP", {"aac", "20"}, set()),
    ("Show.S01E01.1080p.WEB-DL.AAC.5.1.H.264-GRP", {"aac", "51"}, set()),
    ("Show.S01E01.1080p.BluRay.x265.HEVC.10bit.AAC.5.1-GRP", {"aac", "51", "hevc", "10bit", "bluray"}, set()),
    ("Show.S01E01.1080p.10bit.BluRay.AAC5.1.HEVC-GRP", {"aac", "51", "hevc", "10bit"}, set()),
    ("Show.S01E01.1080p.WEB-DL.HE-AAC.2.0.H.264-GRP", {"aac", "20"}, set()),
    ("Film.2019.1080p.BluRay.FLAC.2.0.x264-GRP", {"flac", "20"}, set()),
    ("Film.2019.1080p.BluRay.FLAC2.0.x264-GRP", {"flac", "20"}, set()),
    ("Film.2019.1080p.BluRay.FLAC5.1.x264-GRP", {"flac", "51"}, set()),
    ("Film.2019.1080p.BluRay.LPCM.2.0.x264-GRP", {"pcm", "20"}, set()),
    ("Film.2019.1080p.BluRay.LPCM2.0.x264-GRP", {"pcm", "20"}, set()),
    ("Film.2019.1080p.BluRay.PCM.5.1-GRP", {"pcm", "51"}, set()),
    ("Show_S01E01_x265_1080p_BluRay_OPUS_5.1", {"opus", "51", "hevc"}, set()),
    ("Show.S01E01.1080p.WEB.Opus5.1.x265-GRP", {"opus", "51"}, set()),
    # --- channels written as 6CH / 8CH / 2CH
    ("Film.2019.1080p.BluRay.6CH.x265-GRP", {"51"}, set()),
    ("Film.2019.1080p.BluRay.8CH.x265-GRP", {"71"}, set()),
    ("Film.2019.720p.BluRay.2CH.x265-GRP", {"20"}, set()),
    # --- picture: Dolby Vision, HDR10+, HDR, HLG, SDR, 10-bit, FEL/MEL/P7, IMAX
    ("Film.2019.2160p.UHD.BluRay.REMUX.DV.HDR10+.HEVC-GRP", {"dv", "hdr10plus", "hdr", "remux", "hevc"}, set()),
    ("Film.2019.2160p.WEB-DL.DoVi.HDR10.HEVC-GRP", {"dv", "hdr"}, set()),
    ("Film.2019.2160p.WEB-DL.Dolby.Vision.HEVC-GRP", {"dv"}, set()),
    ("Film.2019.2160p.WEB-DL.DolbyVision.HEVC-GRP", {"dv"}, set()),
    ("Film.2019.2160p.WEB-DL.DV.HDR.H.265-GRP", {"dv", "hdr", "hevc"}, set()),
    ("Film.2019.2160p.WEB-DL.HDR-DV.H.265-GRP", {"dv", "hdr"}, set()),
    ("Film.2019.2160p.WEB-DL.DV-HDR10P.H.265-GRP", {"dv", "hdr10plus"}, set()),
    ("Film.2019.2160p.WEB-DL.HDR10Plus.H.265-GRP", {"hdr10plus", "hdr"}, set()),
    ("Film.2019.2160p.WEB-DL.HDR10P+.x265-GRP", {"hdr10plus"}, set()),
    ("Film.2019.2160p.WEB-DL.HDR10+.H265-GRP", {"hdr10plus", "hevc"}, set()),
    ("Film.2019.2160p.WEB-DL.HDR10.H265-GRP", {"hdr", "hevc"}, {"hdr10plus"}),
    ("Film.2019.2160p.WEB-DL.HLG.H265-GRP", {"hlg"}, set()),
    ("Film.2019.2160p.WEB-DL.SDR.H265-GRP", {"sdr"}, set()),
    ("Film.2019.2160p.BluRay.REMUX.DV.P7.FEL.HDR-GRP", {"dv", "fel", "p7", "remux"}, set()),
    ("Film.2019.2160p.BluRay.REMUX.DV.FEL-GRP", {"dv", "fel"}, set()),
    ("Film.2019.2160p.BluRay.REMUX.DV.MEL-GRP", {"dv", "p7"}, set()),
    ("Film.2019.2160p.BluRay.DV2.HDR-GRP", {"dv2", "dv"}, set()),
    ("Film.2019.2160p.IMAX.WEB-DL.DV.H.265-GRP", {"imax", "dv"}, set()),
    ("Film.2019.1080p.BluRay.10-bit.x265-GRP", {"10bit", "hevc"}, set()),
    ("Film.2019.1080p.BluRay.Hi10P.x264-GRP", {"10bit"}, set()),
    ("Film.2019.1080p.BluRay.HEVC.(10bit).DV-GRP", {"10bit", "dv"}, set()),
    # --- source
    ("Film.2019.2160p.UHD.BluRay.REMUX.HEVC-GRP", {"remux", "bluray"}, set()),
    ("Film.2019.2160p.BDRemux.HEVC-GRP", {"remux"}, set()),
    ("Film (2019) BDRemux 2160p.mkv", {"remux"}, set()),
    ("Film.2019.1080p.BD-Remux.AVC-GRP", {"remux"}, set()),
    ("Film.2019.2160p.UHDRemux.HYBRID.HDR.DV-GRP", {"remux", "dv"}, set()),
    ("Film.2019.1080p.Blu-ray.Remux.AVC-GRP", {"remux", "bluray"}, set()),
    ("Film.2019.1080p.BDRip.x264-GRP", {"bluray"}, {"remux"}),
    ("Film.2019.1080p.BRRip.x264-GRP", {"bluray"}, set()),
    ("Film.2019.1080p.WEBDL.x264-GRP", {"web"}, set()),
    ("Film.2019.1080p.WEB-DL.x264-GRP", {"web"}, set()),
    ("Film.2019.1080p.AMZN.WEBRip.x264-GRP", {"web", "webrip"}, set()),
    ("Film.2019.1080p.WEB.H264-GRP", {"web", "avc"}, set()),
    ("Show.S01E01.720p.HDTV.x264-GRP", {"hdtv"}, set()),
    ("Film.2001.DVDRip.XviD-GRP", {"dvd"}, set()),
    ("Film.2001.PAL.DVD9-GRP", {"dvd"}, set()),
    # --- codec
    ("Film.2019.1080p.BluRay.x265-GRP", {"hevc"}, {"avc"}),
    ("Film.2019.1080p.BluRay.H.265-GRP", {"hevc"}, set()),
    ("Film.2019.1080p.BluRay.h265-GRP", {"hevc"}, set()),
    ("Film.2019.1080p.BluRay.x264-GRP", {"avc"}, {"hevc"}),
    ("Film.2019.1080p.BluRay.H.264-GRP", {"avc"}, set()),
    ("Film.2019.1080p.WEB.AV1-GRP", {"av1"}, set()),
    # --- words that must not be read as a format
    ("The.Dts.Story.2019.1080p.WEB-DL-GRP", {"web"}, set()),
    ("Madam.Secretary.S01E01.1080p.WEB-DL-GRP", {"web"}, {"dd", "dtsma"}),
    ("Mel.Brooks.Story.2019.1080p.WEB-DL-GRP", {"web"}, {"p7", "dv", "hdr"}),
    ("Hdtv.Kings.2019.1080p.BluRay-GRP", {"bluray"}, set()),
]


def main():
    bad = 0
    for name, must, never in CASES:
        tags = ranking.tags_of({"name": name, "resolution": "1080p", "cached": True, "size": 0})
        missing, wrong = must - tags, never & tags
        if missing or wrong:
            bad += 1
            print("FOUT  %s\n      mist: %s  te veel: %s" % (name, sorted(missing), sorted(wrong)))
    print("%d namen, %d fout" % (len(CASES), bad) if bad else "ALLES GOED (%d namen)" % len(CASES))


if __name__ == "__main__":
    main()
