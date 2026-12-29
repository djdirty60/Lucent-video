"""All checks before Lucent Video goes online. Run from the repo folder:  python3 tools/check_release.py
Exit 0 = everything right; otherwise it prints each FOUT and exits 1. Also used by the push hook (.claude/hooks)."""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "plugin.video.lucent")
LIB = os.path.join(ADDON, "resources", "lib")
FAILS = []
# what may never be added: long hex strings (keys), e-mail addresses, the word secret. The TMDB key in keys.py is the
# one allowed exception and is already in the code, so it is not in a new diff.
SECRET = re.compile(r"[A-Fa-f0-9]{32,}|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}|[Ss]ecret")


def fail(text):
    FAILS.append(text)
    print("FOUT  " + text)


def ok(text):
    print("ok    " + text)


def run(command, env=None):
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, env=env)
    return result.returncode, (result.stdout + result.stderr).strip()


def version():
    text = open(os.path.join(ADDON, "addon.xml"), encoding="utf-8").read()
    return re.search(r'version="([^"]+)" name="Lucent Video"', text).group(1), text


def main():
    current, addon_xml = version()
    print("Lucent Video %s" % current)

    if shutil.which("xmllint"):
        code, out = run(["xmllint", "--noout", os.path.join(ADDON, "addon.xml")])
        (ok if code == 0 else fail)("addon.xml is valid XML" if code == 0 else "addon.xml: " + out[:300])
    for lang in ("<news>", '<news lang="nl_NL">'):
        at = addon_xml.find(lang)
        line = addon_xml[at + len(lang):at + len(lang) + 40] if at >= 0 else ""
        (ok if line.startswith(current + ":") else fail)("%s starts with %s" % (lang, current))

    news = json.load(open(os.path.join(ADDON, "resources", "whatsnew.json"), encoding="utf-8"))["versions"]
    top = news[0]
    (ok if top.get("v") == current else fail)("whatsnew.json starts with %s (found %s)" % (current, top.get("v")))
    later = all(news[n]["at"] > news[n + 1]["at"] for n in range(min(len(news) - 1, 30)))
    (ok if later else fail)("every 'at' in whatsnew.json is later than the one below it")
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    (ok if top.get("at", "") <= now else fail)("the newest 'at' is not in the future")
    full = all(len(item) == 5 and all(item) for item in top.get("items", []))
    (ok if full and top.get("items") else fail)("every whatsnew item has an icon, Dutch and English text")

    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    (ok if "<b>%s</b> · Kodi 20" % current in readme else fail)("README.md names version %s" % current)

    for folder, _dirs, _files in os.walk(ADDON):
        if os.path.basename(folder) == "__pycache__":
            shutil.rmtree(folder, ignore_errors=True)
    code, out = run([sys.executable, "-m", "pyflakes"] + sorted(
        os.path.join(LIB, name) for name in os.listdir(LIB) if name.endswith(".py")) + [os.path.join(LIB, "nzb")])
    (ok if code == 0 else fail)("pyflakes: no problems" if code == 0 else "pyflakes:\n" + out[:2000])

    env = dict(os.environ, PYTHONPATH=os.pathsep.join([os.path.join(ROOT, "tools", "kodistub"), LIB]))
    for test in ("ranking_test.py", "name_test.py", "aio_test.py", "drop_test.py", "busy_test.py", "skip_test.py", "speed_test.py"):
        code, out = run([sys.executable, os.path.join("tools", test)], env=env)
        last = out.splitlines()[-1] if out else ""
        (ok if code == 0 and last.startswith("ALLES GOED") else fail)("%s: %s" % (test, last[:120]))

    code, diff = run(["git", "diff", "origin/main", "--", "plugin.video.lucent", "tools", "README.md"])
    found = [line for line in diff.splitlines() if line.startswith("+") and SECRET.search(line)]
    (ok if not found else fail)("no keys, e-mail addresses or secrets added" if not found else
                                "possible secret in %d added line(s) (not shown here)" % len(found))
    run(["git", "checkout", "--", "tools/__pycache__", "tools/kodistub/__pycache__"])

    print("ALLES GOED" if not FAILS else "%d FOUT" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
