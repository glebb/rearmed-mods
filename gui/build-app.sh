#!/bin/bash
# Builds "Re-ARMed Mods.app" (arm64) into gui/build/, with rearmed-mods.dylib (../build.sh)
# inside it: the app installs the library into RS Re-ARMed's mods folder. Song Stems' helper goes in too (stems/: rs-stems,
# its model compiled, Demucs' licence), which the app installs on macOS 15 and later. The model isn't in the repository:
# RS_STEMS_MODEL is its Core ML package (stems/convert) or an .mlmodelc, default build/stems/htdemucs_6s.mlpackage; without
# it the app is built without the helper, with a warning.
#   ./build-app.sh           build
#   ./build-app.sh --open    build and open
#   ./build-app.sh --zip     build and make build/Re-ARMed-Mods-<version>.zip, the release download
set -euo pipefail
cd "$(dirname "$0")"
version=$(cat ../VERSION)

../build.sh
swift build -c release --arch arm64
BIN="$(swift build -c release --arch arm64 --show-bin-path)/RSModsMac"

APP="build/Re-ARMed Mods.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BIN" "$APP/Contents/MacOS/Re-ARMed Mods"
cp ../build/rearmed-mods.dylib "$APP/Contents/Resources/"
../assistant/listen/build.sh  # Song Assistant's part outside the game
cp -R ../build/assistant "$APP/Contents/Resources/assistant"
model=${RS_STEMS_MODEL:-../build/stems/htdemucs_6s.mlpackage}
if [ -e "$model" ]; then
  ../stems/build.sh
  stems="$APP/Contents/Resources/stems"
  mkdir -p "$stems"
  cp ../build/stems/rs-stems ../stems/LICENSE-demucs "$stems/"
  case "$model" in
    *.mlmodelc) cp -R "$model" "$stems/htdemucs_6s.mlmodelc" ;;
    *)
      stage=$(mktemp -d)
      xcrun coremlcompiler compile "$model" "$stage" >/dev/null
      mv "$stage"/*.mlmodelc "$stems/htdemucs_6s.mlmodelc"
      rm -rf "$stage" ;;
  esac
else
  echo "warning: no Song Stems model at $model (RS_STEMS_MODEL): the app is built without rs-stems" >&2
fi
# Tone Host: the host, and what makes Helix Native's presets, for the app to set up from (ToneHostInstaller.swift)
../tonehost/build.sh
th="$APP/Contents/Resources/tonehost"
mkdir -p "$th/helix"
cp -R "../build/tonehost/RS Tone Host.app" "$th/"
cp ../build/tonehost/start.sh ../build/tonehost/stop.sh ../tonehost/config.default.json "$th/"
cp ../tonehost/helix/make_presets.py ../tonehost/helix/make_config.py ../tonehost/helix/gear.json ../tonehost/helix/base.hlx "$th/helix/"
cp icon/AppIcon.icns "$APP/Contents/Resources/"  # icon/make_icon.py draws it
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>Re-ARMed Mods</string>
    <key>CFBundleDisplayName</key><string>Re-ARMed Mods</string>
    <key>CFBundleIdentifier</key><string>io.github.glebb.rearmed-mods</string>
    <key>CFBundleExecutable</key><string>Re-ARMed Mods</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleIconFile</key><string>AppIcon</string>
    <key>CFBundleShortVersionString</key><string>$version</string>
    <key>CFBundleVersion</key><string>$version</string>
    <key>LSMinimumSystemVersion</key><string>13.0</string>
    <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST
codesign --force --sign - "$APP"
echo "Built $APP ($version)"

case "${1:-}" in
  --open) open "$APP" ;;
  --zip)
    zip="build/Re-ARMed-Mods-$version.zip"
    rm -f "$zip"
    ditto -c -k --keepParent "$APP" "$zip"
    echo "Release: $zip" ;;
esac
