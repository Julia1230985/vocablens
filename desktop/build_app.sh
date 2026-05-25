#!/bin/bash
# Build VocabLens.app using PyInstaller
# Run: bash build_app.sh

set -e

echo "Installing build dependencies..."
pip3 install pyinstaller requests pynput pyobjc-core pyobjc-framework-Cocoa \
    pyobjc-framework-Quartz pyobjc-framework-ApplicationServices \
    pyobjc-framework-Vision pyperclip

echo "Building VocabLens.app..."
pyinstaller \
    --name "VocabLens" \
    --windowed \
    --onedir \
    --noconfirm \
    --add-data "config.py:." \
    --add-data "capture.py:." \
    --add-data "popup.py:." \
    --add-data "cloud_api.py:." \
    --add-data "login_gui.py:." \
    --hidden-import "AppKit" \
    --hidden-import "Quartz" \
    --hidden-import "Vision" \
    --hidden-import "HIServices" \
    --hidden-import "ApplicationServices" \
    --hidden-import "pynput.keyboard._darwin" \
    --hidden-import "pynput.mouse._darwin" \
    --osx-bundle-identifier "com.vocablens.desktop" \
    vocablens.py

echo ""
echo "Done! App is at: dist/VocabLens.app"
echo "To distribute: zip -r VocabLens.zip dist/VocabLens.app"
