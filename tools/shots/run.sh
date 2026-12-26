#!/bin/bash
# Pictures of Lucent Video's own windows in a real Kodi (Kodi 20.5 from Ubuntu: apt-get install kodi xauth imagemagick rsync).
# usage: tools/shots/run.sh <estuary|lucent> [test,test]   - pictures go to /tmp/lucent-shots
# lucent needs a checkout of the skin in SKIN_DIR (default /tmp/skinlook: git clone --depth 1 https://github.com/djdirty60/lucent.git)
# Test data is made up; TMDB and other services are not reachable, so screens that need them show their empty state.
REPO=$(cd "$(dirname "$0")/../.." && pwd); SKIN_DIR=${SKIN_DIR:-/tmp/skinlook}
SKIN=${1:-estuary}; export SHOTS_ONLY=$2; export SHOTS_OUT=${SHOTS_OUT:-/tmp/lucent-shots}
export HOME=/tmp/kh-$SKIN; K=$HOME/.kodi
rm -rf $HOME; mkdir -p $K/addons $K/userdata/addon_data/plugin.video.lucent /tmp/shots-art $SHOTS_OUT
[ -f /tmp/shots-art/fanart.jpg ] || convert -size 1920x1080 gradient:'#1b2a4a'-'#5b3a6a' -blur 0x20 /tmp/shots-art/fanart.jpg
[ -f /tmp/shots-art/poster.jpg ] || convert -size 500x750 gradient:'#2a4a5b'-'#a0603a' /tmp/shots-art/poster.jpg
cp -r $REPO/plugin.video.lucent $K/addons/
# XML_OVERRIDE=<folder>: try other layouts of Lucent windows without changing the add-on
[ -n "$XML_OVERRIDE" ] && cp "$XML_OVERRIDE"/*.xml $K/addons/plugin.video.lucent/resources/skins/Default/1080i/
cp -r $REPO/tools/shots/driver $K/addons/service.lucentshots
if [ "$SKIN" = lucent ]; then
  rsync -a --exclude .git --exclude repo --exclude screenshots --exclude "*.zip" $SKIN_DIR/ $K/addons/skin.lucent/
  sed -i 's#<import addon="xbmc.gui" version="[^"]*"#<import addon="xbmc.gui" version="5.15.0"#' $K/addons/skin.lucent/addon.xml
  python3 - $K/addons/skin.lucent/addon.xml <<'P'
import re,sys
p=sys.argv[1]; s=open(p).read()
s=re.sub(r'\s*<import addon="(?!xbmc\.)[^"]*"[^>]*/>','',s)
open(p,"w").write(s)
P
  # BIGLIST=1: the skin's setting "Grote tekst in lijsten" on
  if [ -n "$BIGLIST" ]; then mkdir -p $K/userdata/addon_data/skin.lucent; echo '<settings version="2"><setting id="lucent.biglist" type="bool">true</setting></settings>' > $K/userdata/addon_data/skin.lucent/settings.xml; fi
  mkdir -p $K/userdata && echo '<settings version="2"><setting id="lookandfeel.skin">skin.lucent</setting><setting id="locale.language">resource.language.nl_nl</setting></settings>' > $K/userdata/guisettings.xml
fi
# first start: Kodi makes its database and sees the add-ons as installed but disabled; then switch them on
timeout 35 xvfb-run -a -s "-screen 0 1920x1080x24" kodi --windowing=x11 > /tmp/kodi-$SKIN-first.out 2>&1
python3 - $K/userdata/Database <<'P'
import glob,sqlite3,sys
db=sorted(glob.glob(sys.argv[1]+"/Addons*.db"))[-1]
c=sqlite3.connect(db)
cols=[r[1] for r in c.execute("PRAGMA table_info(installed)")]
c.execute("UPDATE installed SET enabled=1"+(", disabledReason=0" if "disabledReason" in cols else "")+" WHERE addonID IN ('plugin.video.lucent','service.lucentshots','skin.lucent')")
c.commit(); print("enabled:", list(c.execute("SELECT addonID,enabled FROM installed WHERE addonID LIKE '%lucent%'")))
P
rm -f $SHOTS_OUT/$SKIN*
timeout 420 xvfb-run -a -s "-screen 0 1920x1080x24" kodi --windowing=x11 > /tmp/kodi-$SKIN.out 2>&1
grep -h "lucentshots\|ERROR <general>.*lucent" $K/temp/kodi.log | tail -20
