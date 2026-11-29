"""Zip Lucent Trailers into repo/zips/plugin.video.lucent.trailers/ and write repo/addons.xml again.

usage: python3 tools/build_trailers.py   (run from the checkout of Lucent-video)"""
import os
import re
import sys
import zipfile
import shutil

ADDON = 'plugin.video.lucent.trailers'
dst = os.getcwd()
src = os.path.join(dst, ADDON)
zd = os.path.join(dst, 'repo', 'zips', ADDON)
os.makedirs(zd, exist_ok=True)
v = re.search(r'<addon [^>]*version="([^"]+)"', open(os.path.join(src, 'addon.xml'), encoding='utf-8').read()).group(1)
with zipfile.ZipFile(os.path.join(zd, '%s-%s.zip' % (ADDON, v)), 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d not in ('__pycache__', '.git'))
        for f in sorted(files):
            if f.endswith('.pyc'):
                continue
            full = os.path.join(root, f)
            zf.write(full, os.path.join(ADDON, os.path.relpath(full, src)))
shutil.copy(os.path.join(src, 'icon.png'), os.path.join(zd, 'icon.png'))
zips = sorted((n for n in os.listdir(zd) if n.endswith('.zip')),
              key=lambda n: [int(x) for x in re.findall(r'\d+', n[len(ADDON) + 1:-4])])
for old in zips[:-3]:
    os.remove(os.path.join(zd, old))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repo_index  # noqa: E402
print(repo_index.write(dst), 'add-ons in addons.xml;', ADDON, v)
