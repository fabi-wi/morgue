#!/bin/sh
# Builds dist/Morgue.app (and dist/Morgue.html). Needs the Xcode command line tools and python3.
#   macos/build.sh            build
#   macos/build.sh install    build, then copy to /Applications
#   macos/build.sh zip        build, then make dist/Morgue-<version>-mac.zip for a release
set -e
cd "$(dirname "$0")/.."
VERSION=$(cat VERSION)
APP=dist/Morgue.app

python3 app/build.py

rm -rf "$APP" dist/AppIcon.iconset
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

# universal binary where the toolchain allows it, otherwise this machine's architecture
SDKFLAGS="-O -swift-version 5 -framework Cocoa -framework WebKit"
if swiftc $SDKFLAGS -target arm64-apple-macos12.3 macos/main.swift -o dist/morgue-arm64 2>dist/build-arm64.log \
   && swiftc $SDKFLAGS -target x86_64-apple-macos12.3 macos/main.swift -o dist/morgue-x86_64 2>dist/build-x86_64.log; then
  lipo -create dist/morgue-arm64 dist/morgue-x86_64 -output "$APP/Contents/MacOS/Morgue"
  echo "binary: universal"
else
  cat dist/build-arm64.log dist/build-x86_64.log 2>/dev/null | grep -E "error" | head -20 || true
  swiftc $SDKFLAGS macos/main.swift -o "$APP/Contents/MacOS/Morgue"
  echo "binary: native architecture only"
fi
rm -f dist/morgue-arm64 dist/morgue-x86_64

sed "s/__VERSION__/$VERSION/g" macos/Info.plist > "$APP/Contents/Info.plist"
cp dist/Morgue.html "$APP/Contents/Resources/Morgue.html"
cp tools/morgue.py "$APP/Contents/Resources/morgue.py"
# the filing guide is the skill text without its header
python3 - "$APP/Contents/Resources/HOW-TO-ADD.md" <<'PY'
import sys, re, pathlib
t = pathlib.Path("plugin/skills/morgue/SKILL.md").read_text("utf-8")
pathlib.Path(sys.argv[1]).write_text(re.sub(r"\A---\n.*?\n---\n+", "", t, flags=re.S), "utf-8")
PY

# icon
ICONSET=dist/AppIcon.iconset
mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s macos/icon/AppIcon.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2))
  sips -z $d $d macos/icon/AppIcon.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns"
rm -rf "$ICONSET"

codesign --force --sign - "$APP" >/dev/null 2>&1 || echo "note: ad-hoc signing failed"
echo "built $APP ($VERSION)"

case "$1" in
  install)
    rm -rf /Applications/Morgue.app
    cp -R "$APP" /Applications/Morgue.app
    echo "installed /Applications/Morgue.app" ;;
  zip)
    rm -f "dist/Morgue-$VERSION-mac.zip"
    ditto -c -k --keepParent "$APP" "dist/Morgue-$VERSION-mac.zip"
    echo "zipped dist/Morgue-$VERSION-mac.zip" ;;
esac
