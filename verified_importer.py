"""Run using the selected interpreter in isolated mode, before loading the importer."""
import hashlib
import importlib.metadata
import importlib.util
import json
import runpy
import sys
from pathlib import Path


def verify():
    here = Path(__file__).resolve().parent
    manifest = json.loads((here / "importer-manifest.json").read_text())
    lock = (here / "requirements.lock").read_text().splitlines()
    if not any(line.strip() == "easyeda2kicad==" + manifest["version"] + " \\" for line in lock):
        raise RuntimeError("Importer version differs from requirements.lock")
    if not any(line.strip().rstrip(" \\") == "--hash=sha256:" + manifest["wheel"] for line in lock):
        raise RuntimeError("Importer wheel differs from requirements.lock")
    dist = importlib.metadata.distribution("easyeda2kicad")
    base = Path(dist.locate_file("")).resolve()
    root = base / "easyeda2kicad"
    spec = importlib.util.find_spec("easyeda2kicad")
    if (dist.version != manifest["version"] or spec is None or not spec.origin
            or Path(spec.origin) != root / "__init__.py" or root.is_symlink()):
        raise RuntimeError("Unexpected importer version or location")
    actual = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise RuntimeError("Linked importer file")
        if path.is_file() and "__pycache__" not in path.relative_to(root).parts:
            actual[path.relative_to(base).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != manifest["files"]:
        raise RuntimeError("Installed importer files differ from the pinned wheel")


if __name__ == "__main__":
    try:
        verify()
    except (OSError, ImportError, RuntimeError, ValueError) as error:
        raise SystemExit(f"Importer verification failed: {error}") from None
    if sys.argv[1:] != ["--check"]:
        runpy.run_module("easyeda2kicad", run_name="__main__", alter_sys=True)
