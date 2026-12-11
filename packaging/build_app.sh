#!/bin/sh
# Builds dist/Text Recap.app and dist/Text-Recap.zip, a standalone app friends can double-click (no Python needed).
# Run on a Mac: sh packaging/build_app.sh. Uses Apple's own Python by default, so the app is universal (Apple silicon
# and Intel) and runs on macOS 14+. A Homebrew Python would tie it to the build Mac's macOS version and chip.
set -eu
cd "$(dirname "$0")/.."
rm -rf build/venv
"${PYTHON:-/usr/bin/python3}" -m venv build/venv
build/venv/bin/pip install --quiet "pyinstaller>=6,<7"
build/venv/bin/pyinstaller --noconfirm --clean --windowed --target-arch "${ARCH:-universal2}" --name "Text Recap" \
  --osx-bundle-identifier io.textrecap.app \
  --add-data "$PWD/text_recap/web:text_recap/web" --paths "$PWD" \
  --distpath dist --workpath build/pyinstaller --specpath build \
  "$PWD/packaging/launcher.py"
# No Dock icon or menu: the app is just a local server, quit from the page or by closing the tab.
/usr/libexec/PlistBuddy -c "Add :LSUIElement bool true" "dist/Text Recap.app/Contents/Info.plist"
codesign --force --deep --sign - "dist/Text Recap.app"   # ad-hoc signature, required on Apple silicon
(cd dist && rm -f Text-Recap.zip && ditto -c -k --keepParent "Text Recap.app" Text-Recap.zip)
echo "Built dist/Text Recap.app and dist/Text-Recap.zip"
