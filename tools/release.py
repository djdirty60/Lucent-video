"""Make, publish and verify a Lucent Video version. Run from the repo folder.

1. python3 tools/release.py prepare NOTES.json
   NOTES.json: {"version": "1.0.38",
                "news_en": "one line", "news_nl": "één regel",
                "items": [[icon, nl head, nl text, en head, en text], ...]}
   Writes the version in addon.xml, the news lines (EN + nl_NL), whatsnew.json (with "at" = UTC now) and README.md.
2. python3 tools/check_release.py          (must end with ALLES GOED)
3. python3 tools/release.py build           builds the zip and repo/addons.xml, prints the md5
4. commit and push yourself (git push https://github.com/djdirty60/Lucent-video.git main)
5. python3 tools/release.py verify          waits 5 minutes, then checks addons.xml and the zip online (md5)"""
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "plugin.video.lucent")
RAW = "https://raw.githubusercontent.com/djdirty60/Lucent-video/main/repo"


def current():
    text = open(os.path.join(ADDON, "addon.xml"), encoding="utf-8").read()
    return re.search(r'version="([^"]+)" name="Lucent Video"', text).group(1)


def prepare(notes_file):
    notes = json.load(open(notes_file, encoding="utf-8"))
    new, old = notes["version"], current()
    if new == old:
        raise SystemExit("addon.xml already says %s" % new)
    path = os.path.join(ADDON, "addon.xml")
    text = open(path, encoding="utf-8").read()
    for before, after in (('version="%s" name="Lucent Video"' % old, 'version="%s" name="Lucent Video"' % new),
                          ("<news>", "<news>%s: %s\n" % (new, notes["news_en"])),
                          ('<news lang="nl_NL">', '<news lang="nl_NL">%s: %s\n' % (new, notes["news_nl"]))):
        if text.count(before) != 1:
            raise SystemExit("addon.xml: '%s' not found exactly once" % before)
        text = text.replace(before, after, 1)
    open(path, "w", encoding="utf-8").write(text)

    path = os.path.join(ADDON, "resources", "whatsnew.json")
    data = json.load(open(path, encoding="utf-8"))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if now <= data["versions"][0]["at"]:
        raise SystemExit("the newest 'at' in whatsnew.json is not earlier than now")
    data["versions"].insert(0, {"v": new, "label": new, "label_en": new, "date": now[:10], "at": now, "items": notes["items"]})
    with open(path, "w", encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=False, indent=1)
        out.write("\n")

    path = os.path.join(ROOT, "README.md")
    text = open(path, encoding="utf-8").read()
    if "<b>%s</b> · Kodi 20" % old not in text:
        raise SystemExit("README.md: version line <b>%s</b> · Kodi 20 not found" % old)
    open(path, "w", encoding="utf-8").write(text.replace("<b>%s</b> · Kodi 20" % old, "<b>%s</b> · Kodi 20" % new, 1))
    print("prepared %s (was %s), at %s" % (new, old, now))


def zip_path(version):
    return os.path.join(ROOT, "repo", "zips", "plugin.video.lucent", "plugin.video.lucent-%s.zip" % version)


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def build():
    temp = tempfile.mkdtemp()
    try:
        shutil.copytree(ADDON, os.path.join(temp, "plugin.video.lucent"), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        subprocess.check_call([sys.executable, os.path.join(ROOT, "tools", "build_repo.py"),
                               os.path.join(temp, "plugin.video.lucent"), ROOT])
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    subprocess.call(["git", "checkout", "--", "tools/__pycache__", "tools/kodistub/__pycache__"], cwd=ROOT,
                    stderr=subprocess.DEVNULL)
    print("zip md5 %s" % md5(zip_path(current())))


def verify(wait=300):
    version = current()
    if wait:
        print("waiting %d s for GitHub's raw files ..." % wait)
        time.sleep(wait)
    index = urllib.request.urlopen(RAW + "/addons.xml", timeout=30).read().decode("utf-8")
    online = re.search(r'id="plugin.video.lucent"[^>]*version="([^"]+)"', index)
    print("addons.xml online: %s" % (online.group(1) if online else "?"))
    data = urllib.request.urlopen("%s/zips/plugin.video.lucent/plugin.video.lucent-%s.zip" % (RAW, version), timeout=60).read()
    same = hashlib.md5(data).hexdigest() == md5(zip_path(version))
    print("zip online: %d bytes, md5 %s" % (len(data), "gelijk" if same else "ANDERS"))
    good = online and online.group(1) == version and same
    print("ONLINE OK" if good else "NOG NIET GOED: probeer over een paar minuten opnieuw (verify 0)")
    return 0 if good else 1


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("prepare", "build", "verify"):
        raise SystemExit(__doc__)
    if sys.argv[1] == "prepare":
        prepare(sys.argv[2])
    elif sys.argv[1] == "build":
        build()
    else:
        sys.exit(verify(int(sys.argv[2]) if len(sys.argv) > 2 else 300))
