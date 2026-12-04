#!/bin/zsh
# สร้างแอป macOS "Moka pot 3D" โดยไม่ต้องเปิด Xcode (ใช้ swiftc ที่มากับ Xcode)
# ใช้: ./build.sh            → build/Moka3D.app
#      ./build.sh run        → build แล้วเปิดแอป
set -e
cd "$(dirname "$0")"
export DEVELOPER_DIR=${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}
APP=build/Moka3D.app
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
xcrun swiftc -O -parse-as-library -target arm64-apple-macos26.0 \
  -framework SwiftUI -framework RealityKit \
  Sources/*.swift -o "$APP/Contents/MacOS/Moka3D"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Moka3D</string>
  <key>CFBundleDisplayName</key><string>Moka pot 3D</string>
  <key>CFBundleIdentifier</key><string>local.coffeeagent.moka3d</string>
  <key>CFBundleExecutable</key><string>Moka3D</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>26.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
codesign --force -s - "$APP" >/dev/null
echo "built $APP"
[[ "$1" == "run" ]] && open "$APP"
exit 0
