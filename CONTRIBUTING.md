# Contributing to EasyEDA Chat

Start with the [installation guide](README.md#install). Fork the repository, create a branch from main, and keep each pull request focused on one behavior.

## Check your change

```sh
python -m unittest discover -s tests -v
./build.sh
git diff --check
```

The Python tests use disposable files and loopback HTTP. Run the build on macOS. For placement changes, use a disposable KiCad project and verify a fresh import, a repeat import, and the schematic-to-board link. Describe which checks you ran and any skipped checks in the pull request.

Include a regression test for bug fixes. For importer upgrades, update the lockfile and manifest together using a verified upstream wheel. Keep project data, terminal session links, generated bundles, and local paths out of commits and screenshots.

Report ordinary bugs through Issues. Follow [SECURITY.md](SECURITY.md) for sensitive reports.

## Contribution licensing

By submitting a contribution, you agree to make it available under both the [MIT License](LICENSE-MIT) and the [Apache License 2.0](LICENSE-APACHE), so recipients can choose either license.
