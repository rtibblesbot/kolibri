#!/bin/bash
DMG="$1"; K=/Applications/Kolibri.app/Contents/MacOS/kolibri; FAILS=0
check() { if eval "$1"; then echo "PASS: $2"; else echo "FAIL: $2"; FAILS=$((FAILS+1)); fi; }
hdiutil attach "$DMG" -mountpoint /Volumes/K -quiet; cp -R /Volumes/K/Kolibri.app /Applications/; hdiutil detach /Volumes/K -quiet
plutil -p /Applications/Kolibri.app/Contents/Info.plist | grep -E "CFBundleExecutable|LSBackgroundOnly|HighRes"
ls -la /Applications/Kolibri.app/Contents/MacOS; codesign -dv "$K" 2>&1 | head -4
open /Applications/Kolibri.app; sleep 45
lsappinfo info -only ApplicationType Kolibri; lsappinfo list | grep -A6 -i kolibri | head -12
check 'lsappinfo list | grep -A12 "\"Kolibri\"" | grep -q "type=\"Foreground\""' "the app is a foreground app, with a Dock icon"
PID=$(pgrep -f 'MacOS/Kolibri-' | head -1); echo "app pid $PID"
"$K" --version; check '"$K" --version | grep -q version' "kolibri --version"
for c in start stop restart services; do O=$("$K" $c 2>&1); R=$?; echo "$c -> $R $O"; check '[ $R -ne 0 ] && echo "$O" | grep -q "Kolibri app"' "$c blocked"; done
sleep 3; check 'kill -0 $PID' "the app is still running"
"$K" status; echo "status exit $?"
"$K" manage help > help.txt; R=$?; check '[ $R -eq 0 ] && grep -q deletefacility help.txt' "manage help redirects"
"$K" manage nosuch 2>/dev/null; R=$?; check '[ $R -ne 0 ]' "failing command exits non-zero ($R)"
"$K" manage provisiondevice --facility Alpha --superusername admin --superuserpassword password --preset nonformal --language_id en --noinput | tail -3
"$K" manage shell -c 'from kolibri.core.auth.models import Facility; Facility.objects.create(name="Beta")' | tail -2
O=$(printf '2\nyes\nyes\n' | "$K" manage deletefacility 2>&1); R=$?; echo "$O"; echo "exit $R"
check 'echo "$O" | grep -q Alpha && echo "$O" | grep -q Beta' "deletefacility lists the facilities"
check '[ $R -eq 0 ] && echo "$O" | grep -q "Deletion complete"' "deletefacility returns after finishing"
check 'kill -0 $PID' "the app is still running at the end"
echo "failures: $FAILS"; exit $FAILS
