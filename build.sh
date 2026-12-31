#!/bin/sh
set -eu
cd "$(dirname "$0")"
app="build/EasyEDA Chat.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp Info.plist "$app/Contents/Info.plist"
cp hierarchy.py transactions.py library_import.py verified_importer.py requirements.lock importer-manifest.json "$app/Contents/Resources/"
cp place_part.py "$app/Contents/Resources/place_part.py"
swiftc -parse-as-library EasyEDAChat.swift -o "$app/Contents/MacOS/EasyEDAChat"
swiftc -O Clearance.swift -o "$app/Contents/Resources/Clearance"
