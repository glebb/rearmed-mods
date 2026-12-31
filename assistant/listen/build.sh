#!/bin/sh
# Builds Song Assistant's listener into $RS_BUILD_DIR/assistant (default build/assistant), with what else goes into the
# assistant folder of RS Re-ARMed's: its server and the guide. Needs only the Xcode tools.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
out=${RS_BUILD_DIR:-$root/build}/assistant
app="$out/Song Assistant.app"
mkdir -p "$app/Contents/MacOS"
clang -arch arm64 -O2 -Wall -fobjc-arc -mmacosx-version-min=14.0 "$here/listen.m" -framework AppKit -framework AVFoundation \
  -framework CoreMedia -framework CoreAudio -framework Speech -o "$app/Contents/MacOS/rs-listen"
cp "$here/Info.plist" "$app/Contents/Info.plist"
codesign --force -s - -o runtime --entitlements "$here/listen.entitlements" "$app"
cp "$here/start.sh" "$here"/../*.py "$here/../GUIDE.md" "$out/"
rm -f "$out"/test_*.py
echo "built: $out"
