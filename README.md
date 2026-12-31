# EasyEDA Chat · Easyeda2Kicad

[![MIT License](https://img.shields.io/badge/license-MIT-blue)](LICENSE-MIT) [![Apache License 2.0](https://img.shields.io/badge/license-Apache_2.0-blue)](LICENSE-APACHE)
![macOS 14+](https://img.shields.io/badge/macOS-14%2B-333333)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB)

Turn an LCSC part number such as `C2040` into a KiCad symbol, footprint, and available 3D model. EasyEDA Chat uses [easyeda2kicad](https://github.com/uPesy/easyeda2kicad.py) to download and convert parts.

| If you want to… | Use | What changes |
| --- | --- | --- |
| Build a reusable library | [Local browser importer](#import-a-library) | Library files in a folder you choose |
| Add a part to a design | [macOS app or CLI](#place-a-part) | The EasyEDA library, root schematic, and PCB |

**Project placement is experimental.** Start with a copy of your project. Check the symbol, pin mapping, footprint, model, and final position in KiCad before manufacturing.

## Install

Use macOS 14 or later, Python 3.10 or later with pip, and Git. Building the app also requires Swift from Xcode or Command Line Tools. Placement requires [KiCad](https://www.kicad.org/download/macos/) with its CLI and bundled Python bindings. Development testing used KiCad 10.0.6.

```sh
git clone https://github.com/kdorukdemirtas-star/Easyeda2Kicad.git
cd Easyeda2Kicad
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --only-binary=:all: --require-hashes -r requirements.lock
export EASYEDA_PYTHON="$PWD/.venv/bin/python"
```

Run the commands below from this directory in the same terminal. For a new terminal, repeat the activation and export lines. Both import paths verify the installed files against the pinned 1.0.1 wheel. Downloads require an internet connection.

## Import a library

```sh
python server.py
```

1. Open the private link printed in the terminal. Keep the link private and reopen it after a reload or restart.
2. Click **Folder** and choose the destination. Choosing another folder invalidates earlier selections across tabs.
3. Enter up to 20 codes, for example `C2040 C1525`, and click **Import**. Add the word `overwrite` only when replacing existing parts.

Look for `easyeda2kicad.kicad_sym`, `easyeda2kicad.pretty/`, and any models in `easyeda2kicad.3dshapes/`. Register the symbol and footprint libraries in KiCad. Press Ctrl+C in the terminal to stop the server.

## Place a part

Save your work and close KiCad. Choose a folder with exactly one matching pair, such as `Board.kicad_sch` and `Board.kicad_pcb`.

```sh
./build.sh
"build/EasyEDA Chat.app/Contents/MacOS/EasyEDAChat"
```

Launching the local build from the terminal passes your Python setting to the app. Click **Choose project folder**, enter `C2040`, and press **Place**. Reopen KiCad to inspect the result. The app stages the footprint beside the board for you to position and route.

For command-line placement, set the project directory first.

```sh
export EASYEDA_PROJECT="/absolute/path/to/your/project"
python place_part.py C2040
```

The default library base is `~/KiCad/EasyEDA`. Register the libraries under the nickname `EasyEDA`. Set `EASYEDA_LIBRARY` to change the base path without an extension. Use `KICAD_CLI` and `KICAD_PYTHON` for nonstandard installations.

### Limits and recovery

- Placement targets the root sheet. A matching part on a child sheet or a crowded sheet can stop placement. Repeating a code checks the existing link and can restore a missing root-sheet footprint.
- The app keeps timestamped project backups. Project and library updates recover separately. Reopening the same destination for an operation triggers recovery of interrupted writes. If files changed afterward, preserve the backups and the journal in `~/Library/Application Support/EasyEDAChat/transactions` while reviewing the conflict.
- If importer verification fails, check `EASYEDA_PYTHON` and repeat the locked installation in a clean virtual environment.

## Contributing and support

Read the [contribution guide](CONTRIBUTING.md) and [code of conduct](CODE_OF_CONDUCT.md). [Report a bug or request a feature](https://github.com/kdorukdemirtas-star/Easyeda2Kicad/issues/new/choose). Follow the [security policy](SECURITY.md) for private reports. See the [changelog](CHANGELOG.md) for changes.

## License

You may use EasyEDA Chat under either the [MIT License](LICENSE-MIT) or the [Apache License 2.0](LICENSE-APACHE), at your choice (`MIT OR Apache-2.0`).

© 2026 Doruk Demirtas. Third-party software and downloaded component assets retain their respective licenses.
