#!/bin/sh
set -eu
cd "$(dirname "$0")"
app="build/LCSC2KICAD.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp Info.plist "$app/Contents/Info.plist"
cp hierarchy.py transactions.py library_import.py verified_importer.py requirements.lock importer-manifest.json "$app/Contents/Resources/"
cp place_part.py "$app/Contents/Resources/place_part.py"
swiftc -parse-as-library LCSC2KICAD.swift -o "$app/Contents/MacOS/LCSC2KICAD"
swiftc -O Clearance.swift -o "$app/Contents/Resources/Clearance"
