"""Verify the importer and stage library writes before publishing them."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from transactions import digest, read_file, transaction

VERIFIER = Path(__file__).with_name("verified_importer.py").resolve()


def importer_command(cache):
    configured = os.environ.get("EASYEDA_PYTHON")
    candidates = [configured] if configured else [
        sys.executable, shutil.which("python3"),
        "/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
    ]
    for candidate in candidates:
        if not candidate or not Path(candidate).is_absolute() or not Path(candidate).is_file():
            continue
        cmd = [candidate, "-I", "-B", "-X", f"pycache_prefix={cache}", str(VERIFIER)]
        try:
            check = subprocess.run(cmd + ["--check"], capture_output=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if check.returncode == 0:
            return cmd
    raise RuntimeError("Cannot verify easyeda2kicad. Install requirements.lock and set EASYEDA_PYTHON.")


def library_files(base):
    for suffix in (".kicad_sym", ".pretty", ".3dshapes"):
        path = base.with_suffix(suffix)
        if path.is_symlink():
            raise RuntimeError("Choose a library without symbolic links.")
        if not path.exists():
            continue
        if suffix == ".kicad_sym":
            entries = [path]
        else:
            entries = path.iterdir()
        for entry in entries:
            if entry.is_symlink() or not entry.is_file() or entry.stat().st_nlink != 1:
                raise RuntimeError("Choose a library without symbolic links, hard links or nested directories.")
            yield entry.relative_to(base.parent).as_posix()


def import_library(base, ids, overwrite, expected=None, upgrade=None):
    base = Path(base).absolute()
    if base.suffix or base.is_dir() or base.is_symlink():
        raise RuntimeError("Expected a library base name without an extension")
    with transaction(base.parent, expected) as tx, tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / base.name
        original = {}
        for name in library_files(base):
            data = read_file(tx.fd, name)
            if data is None:
                raise RuntimeError("Library changed during import")
            original[name] = digest(data)
            copy = stage.parent / name
            copy.parent.mkdir(exist_ok=True)
            copy.write_bytes(data)
        cmd = importer_command(stage.parent / "cache")
        cmd += ["--full", "--output", str(stage), "--lcsc_id", *ids]
        if overwrite:
            cmd.append("--overwrite")
        result = subprocess.run(cmd, cwd=tmp, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=180)
        if result.returncode:
            raise RuntimeError("Import failed. Check the part IDs and network connection.")
        generated = set(library_files(stage))
        if not original.keys() <= generated or not stage.with_suffix(".kicad_sym").is_file():
            raise RuntimeError("Incomplete importer output")
        if upgrade:
            upgrade(stage)
        updates = {}
        for name in library_files(stage):
            path = stage.parent / name
            data = path.read_bytes()
            if path.suffix == ".kicad_mod":
                # Keep model references valid after the private staging folder is removed.
                for location in sorted({stage, stage.resolve()}, key=lambda p: -len(str(p))):
                    data = data.replace(os.fsencode(location.with_suffix(".3dshapes")),
                                        os.fsencode(base.with_suffix(".3dshapes")))
            if digest(data) != original.get(name):
                updates[name] = (original.get(name), data)
        if not original.keys() <= set(library_files(stage)):
            raise RuntimeError("Library upgrade would remove files")
        if set(library_files(base)) != set(original):
            raise RuntimeError("Library contents changed. Retry the import.")
        tx.commit(updates)
