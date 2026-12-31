# Easyeda2Kicad (EasyEDA Chat)

Experimental macOS tool to import LCSC components into a KiCad library, with an experimental project placement workflow. Back up your project and verify symbol, footprint, pin mappings and 3D models in KiCad before using a design.

## Requirements

macOS 14 or later for the Swift app; Python 3.10 or later; KiCad with its Python bindings; and the `easyeda2kicad` Python package. Install the locked importer into your chosen environment with `python3 -m pip install --only-binary=:all: --require-hashes -r requirements.lock`. Set `EASYEDA_PYTHON` to that interpreter for placement. Both entry points check the selected interpreter’s package version and files against the manifest for the locked 1.0.1 wheel. Set the interpreter path explicitly for a virtual environment.

## Library importer

Run `python3 server.py` and open the private link printed in the terminal for that session. Choose a library output folder and enter one or more LCSC identifiers. Add `overwrite` to replace existing parts. Open the private link again after a reload or restart. Selecting a different folder invalidates earlier selections across browser tabs.

## Experimental placement

Close KiCad first. Select a folder with one matching schematic and PCB pair. Placement targets the root sheet and checks local child sheets for duplicates. Set `EASYEDA_PROJECT` to that folder, then run `python3 place_part.py C2040`. The script saves a timestamped backup before placement and attempts to restore both project files on failure. It writes the EasyEDA library under `~/KiCad/EasyEDA`; override this with `EASYEDA_LIBRARY`. Set `EASYEDA_PYTHON`, `KICAD_PYTHON` and `KICAD_CLI` if your installations differ from the defaults. Configure the EasyEDA library in KiCad as needed.

The placement code edits schematic text and is not yet validated across KiCad versions, complex sheets, or all components. Board association needs independent verification. Do not rely on this workflow for production designs yet. Imports use a private staging folder. Project and library updates recover separately. On the next operation in the same folder, the app checks its recovery journal under `~/Library/Application Support/EasyEDAChat/transactions`. It restores interrupted updates if files still match the recorded states and stops if it detects a conflicting edit. Retain the journal and project backups until you have reviewed any conflict.

## Building the app

From this directory, run `./build.sh`. The resulting app is unsigned. It bundles the script but requires Python, easyeda2kicad and KiCad installed separately. Launch it from an environment that can resolve those dependencies; select the project folder in the app.

## Contributing

Please describe your macOS, Python, KiCad and easyeda2kicad versions and provide a minimal example when reporting issues. Do not include private project files. Run `python3 -m unittest discover -s tests` before submitting changes. The source is licensed under [Apache 2.0](LICENSE).
