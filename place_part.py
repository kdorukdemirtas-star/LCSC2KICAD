#!/usr/bin/env python3
"""Import LCSC parts into a closed KiCad project."""

from __future__ import annotations

from contextlib import contextmanager
import json
from hierarchy import rectangles, sheets
import fcntl
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

def project_name(folder):
    pairs = [path.stem for path in folder.glob("*.kicad_sch")
             if path.with_suffix(".kicad_pcb").is_file()]
    if len(pairs) != 1:
        raise RuntimeError("Choose a folder with exactly one matching schematic and board pair.")
    return pairs[0]


def find_import_python() -> str:
    configured = os.environ.get("EASYEDA_PYTHON")
    candidates = [configured] if configured else [sys.executable, shutil.which("python3"), "/Library/Frameworks/Python.framework/Versions/Current/bin/python3"]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            check = subprocess.run([candidate, "-c", "import easyeda2kicad"], capture_output=True)
            if check.returncode == 0:
                return candidate
    raise RuntimeError("easyeda2kicad was not found. Install it or set EASYEDA_PYTHON to a Python that has it installed.")

KICAD_PY = os.environ.get("KICAD_PYTHON", "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3")
KICAD_CLI = os.environ.get("KICAD_CLI", "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli")
LIB_BASE = Path(os.environ.get("EASYEDA_LIBRARY", str(Path.home() / "KiCad/EasyEDA"))).expanduser()
PROJECT = Path(os.environ.get("EASYEDA_PROJECT", "")).expanduser()
EXTRA_LIBS = []


def run(cmd: list[str]) -> str:
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    log = ((result.stdout or "") + (result.stderr or "")).strip()
    if result.returncode != 0:
        raise RuntimeError(log or f"command failed: {cmd[0]}")
    return log


def kicad_running() -> bool:
    for name in ("kicad", "eeschema", "pcbnew"):
        result = subprocess.run(["pgrep", "-x", name], capture_output=True)
        if result.returncode == 0:
            return True
    return False


@contextmanager
def library_snapshot():
    destinations = [LIB_BASE.with_suffix(ext) for ext in (".kicad_sym", ".pretty", ".3dshapes")]
    for path in destinations:
        if path.is_symlink() or (path.is_dir() and any(f.is_symlink() for f in path.rglob("*"))):
            raise RuntimeError(f"Refusing linked library: {path}")
    backup = Path(tempfile.mkdtemp(prefix="easyeda-backup-", dir=LIB_BASE.parent))
    for path in destinations:
        if path.is_dir():
            shutil.copytree(path, backup / path.name)
        elif path.is_file():
            shutil.copy2(path, backup / path.name)
    try:
        yield
    except BaseException:
        for path in destinations:
            if path.exists() or path.is_symlink():
                path.rename(backup / ("failed-" + path.name))
            saved = backup / path.name
            if saved.exists():
                saved.rename(path)
        raise


def upgrade_libs() -> None:
    symbol = LIB_BASE.with_suffix(".kicad_sym")
    pretty = LIB_BASE.with_suffix(".pretty")
    if symbol.is_symlink() or pretty.is_symlink() or not pretty.is_dir():
        raise RuntimeError("Expected a local symbol file and footprint directory")
    with tempfile.TemporaryDirectory(dir=LIB_BASE.parent) as tmp:
        stage = Path(tmp)
        new_sym = stage / "EasyEDA.kicad_sym"
        new_fp = stage / "pretty"
        run([KICAD_CLI, "sym", "upgrade", "--force", "-o", str(new_sym), str(symbol)])
        run([KICAD_CLI, "fp", "upgrade", "--force", "-o", str(new_fp), str(pretty)])
        expected = {f.name for f in pretty.glob("*.kicad_mod")}
        if not expected or not expected.issubset(f.name for f in new_fp.glob("*.kicad_mod")):
            raise RuntimeError("Incomplete footprint upgrade")
        if not extract_symbols(symbol.read_text()).keys() <= extract_symbols(new_sym.read_text()).keys():
            raise RuntimeError("Incomplete symbol upgrade")
        for name in expected:
            if not (new_fp / name).read_text().lstrip().startswith("(footprint"):
                raise RuntimeError("Invalid upgraded footprint")
        backup = Path(tempfile.mkdtemp(prefix="easyeda-backup-", dir=LIB_BASE.parent))
        moved = []
        try:
            for original, replacement in [(pretty, new_fp), (symbol, new_sym)]:
                original.rename(backup / original.name)
                moved.append((original, replacement))
                replacement.rename(original)
        except BaseException:
            for original, replacement in reversed(moved):
                if original.exists():
                    original.rename(replacement)
                (backup / original.name).rename(original)
            raise


def children(text: str, kind: str):
    """Yield direct child expressions, preserving quoted and escaped content."""
    depth = 0
    start = None
    for token in re.finditer(r'"(?:[^"\\]|\\.)*"|[()]|"', text):
        value = token.group()
        if value == '"':
            raise ValueError("Unterminated KiCad string")
        if value == "(":
            if depth == 1:
                start = token.start()
            depth += 1
        elif value == ")":
            depth -= 1
            if depth < 0:
                raise ValueError("Unexpected closing parenthesis")
            if depth == 1 and start is not None:
                block = text[start:token.end()]
                if not kind or re.match(rf'\({re.escape(kind)}(?=[\s)])', block):
                    yield block
    if depth:
        raise ValueError("Incomplete KiCad expression")


def extract_symbols(text: str) -> dict[str, str]:
    found = {}
    for block in children(text, "symbol"):
        match = re.match(r'\(symbol\s+"([^"]+)"', block)
        if match:
            found[match.group(1)] = block
    return found


def prop(block: str, key: str) -> str:
    match = re.search(rf'\(property\s+"{re.escape(key)}"\s+"([^"]*)"', block, re.S)
    return match.group(1) if match else ""


def merge_extra(lcsc: str) -> None:
    """Copy a part that was imported into another folder into the KiCad EasyEDA library."""
    dest_sym = LIB_BASE.with_suffix(".kicad_sym")
    dest_pretty = LIB_BASE.with_suffix(".pretty")
    dest_pretty.mkdir(parents=True, exist_ok=True)
    existing = extract_symbols(dest_sym.read_text()) if dest_sym.exists() else {}
    for extra in EXTRA_LIBS:
        sym_path = extra.with_suffix(".kicad_sym")
        if not sym_path.exists():
            continue
        for name, block in extract_symbols(sym_path.read_text()).items():
            if prop(block, "LCSC Part").upper() != lcsc.upper() and lcsc.upper() not in name.upper():
                continue
            if name in existing:
                return
            footprint = prop(block, "Footprint")
            item = footprint.split(":", 1)[-1]
            src_mod = extra.with_suffix(".pretty") / f"{item}.kicad_mod"
            if src_mod.exists():
                shutil.copy(src_mod, dest_pretty / src_mod.name)
            block = re.sub(
                r'(\(property\s+"Footprint"\s+")[^"]+"',
                rf'\1EasyEDA:{item}"',
                block,
                count=1,
                flags=re.S,
            )
            text = dest_sym.read_text() if dest_sym.exists() else "(kicad_symbol_lib\n\t(version 20211014)\n)\n"
            text = text.rstrip()
            if text.endswith(")"):
                text = text[: text.rfind(")")] + "\n" + block + "\n)\n"
            dest_sym.write_text(text)
            return


def find_symbol(lcsc: str) -> tuple[str, str]:
    merge_extra(lcsc)
    text = LIB_BASE.with_suffix(".kicad_sym").read_text()
    symbols = extract_symbols(text)
    for name, block in symbols.items():
        if prop(block, "LCSC Part").upper() == lcsc.upper() or (not prop(block, "LCSC Part") and re.search(rf"(?<![A-Z0-9]){lcsc}(?![0-9])", name.upper())):
            item = prop(block, "Footprint").split(":")[-1]
            if item:
                block = re.sub(
                    r'(\(property\s+"Footprint"\s+")[^"]+"',
                    lambda m, item=item: m.group(1) + f"EasyEDA:{item}" + '"',
                    block,
                    count=1,
                    flags=re.S,
                )
            return name, block
    raise RuntimeError(f"Could not find {lcsc} in {LIB_BASE}.kicad_sym")


def next_reference(sch: str) -> str:
    used = {int(n) for n in re.findall(r'\(property "Reference" "U(\d+)"', sch)}
    for child in project_sheets().values():
        used.update(int(n) for n in re.findall(r'\(reference\s+"U(\d+)"', child))
    board_path = PROJECT / f"{project_name(PROJECT)}.kicad_pcb"
    if board_path.exists():
        used.update(int(n) for n in re.findall(r'\(property\s+"Reference"\s+"U(\d+)"', board_path.read_text()))
    n = 1
    while n in used:
        n += 1
    return f"U{n}"


def sheet_uuid(sch: str) -> str:
    match = re.search(r'\(uuid "([^"]+)"\)', sch)
    if not match:
        raise RuntimeError("Schematic has no sheet uuid")
    return match.group(1)


def atom(block, key):
    match = re.search(r'\(' + key + r'\s+"?([^"\s)]+)', block)
    return match.group(1) if match else ""


def existing_part(sch, code):
    library = next(children(sch, "lib_symbols"))
    ids = {key for key, block in extract_symbols(library).items()
           if prop(block, "LCSC Part").upper() == code}
    for symbol in children(sch, "symbol"):
        if atom(symbol, "lib_id") in ids or prop(symbol, "LCSC Part").upper() == code:
            return prop(symbol, "Reference"), atom(symbol, "uuid"), prop(symbol, "Footprint")
    return None


def linked(board, ref, uid, footprint):
    for fp in children(board, "footprint"):
        if prop(fp, "Reference") == ref or atom(fp, "path").endswith("/" + uid):
            if (prop(fp, "Reference") == ref and atom(fp, "path") == "/" + uid
                    and fp.startswith(f'(footprint "{footprint}"')):
                return True
            raise RuntimeError(f"Conflicting footprint or symbol link for {ref}")
    return False


def project_sheets():
    return sheets(PROJECT / f"{project_name(PROJECT)}.kicad_sch", children, prop)


def clear_site(source, sch, instance):
    helper = Path(__file__).with_name("Clearance")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        probe = root / source.name
        keep = {"version", "generator", "generator_version", "uuid", "paper",
                "lib_symbols", "sheet_instances", "embedded_fonts", "embedded_files"}
        fields = [node for node in children(sch, "")
                  if node[1:].split()[0].rstrip(")") in keep]
        probe.write_text("(kicad_sch\n" + "\n".join(fields) + instance + ")")
        board_pdf = root / "sheet.pdf"
        part_pdf = root / "part.pdf"
        for path, output in [(source, board_pdf), (probe, part_pdf)]:
            args = [KICAD_CLI, "sch", "export", "pdf", "--black-and-white", "--pages", "1"]
            if path == probe:
                args.append("--exclude-drawing-sheet")
            run(args + ["-o", str(output), str(path)])
        if not helper.exists():
            helper = root / "Clearance"
            run(["/usr/bin/swiftc", str(Path(__file__).with_name("Clearance.swift")), "-o", str(helper)])
        geometry = root / "geometry.json"
        geometry.write_text(json.dumps(list(rectangles(sch, children, atom, extract_symbols))))
        return tuple(map(int, run([str(helper), str(board_pdf), str(part_pdf), str(geometry)]).split()))


def place_on_schematic(name: str, block: str, footprint: str, stage: Path) -> tuple[str, str]:
    sch_path = stage / f"{project_name(PROJECT)}.kicad_sch"
    sch = sch_path.read_text()
    lib_id = f"EasyEDA:{name}"
    if f'(lib_id "{lib_id}")' in sch:
        raise RuntimeError(f"Existing {lib_id} needs manual reconciliation before adding {name}.")

    embedded = block.replace(f'(symbol "{name}"', f'(symbol "{lib_id}"', 1)
    if f'(symbol "{lib_id}"' not in sch:
        sch = sch.replace("(lib_symbols", "(lib_symbols\n\t\t" + embedded, 1)
        if "(lib_symbols)" in sch:
            sch = sch.replace("(lib_symbols)", "(lib_symbols\n\t\t" + embedded + "\n\t)", 1)

    ref = next_reference(sch)
    uid = str(uuid.uuid4())
    sheet = sheet_uuid(sch)
    def render(x, y):
        return f'''
	(symbol
		(lib_id "{lib_id}")
		(at {x} {y} 0)
		(unit 1)
		(body_style 0)
		(exclude_from_sim no)
		(in_bom yes)
		(on_board yes)
		(dnp no)
		(uuid "{uid}")
		(property "Reference" "{ref}"
			(at {x} {y - 28} 0)
			(effects (font (size 1.27 1.27)))
		)
		(property "Value" "{name}"
			(at {x} {y + 28} 0)
			(effects (font (size 1.27 1.27)))
		)
		(property "Footprint" "{footprint}"
			(at {x} {y} 0)
			(effects (font (size 1.27 1.27)) (hide yes))
		)
		(instances
			(project "{project_name(PROJECT)}"
				(path "/{sheet}"
					(reference "{ref}")
					(unit 1)
				)
			)
		)
	)
'''
    instance = render(*clear_site(sch_path, sch, render(100, 100)))
    marker = "(sheet_instances"
    if marker not in sch:
        raise RuntimeError("Schematic is missing sheet_instances")
    sch = sch.replace(marker, instance + "\t" + marker, 1)
    sch_path.write_text(sch)
    return ref, uid


def place_on_board(footprint: str, reference: str, symbol_uuid: str, value: str, stage: Path) -> str:
    nick, item = footprint.split(":", 1)
    code = f'''
import pcbnew
board = pcbnew.LoadBoard({str(stage / f"{project_name(PROJECT)}.kicad_pcb")!r})
existing = None
for fp in board.GetFootprints():
    if fp.GetReference() == {reference!r}:
        existing = fp
        break
if existing is None:
    fp = pcbnew.FootprintLoad({str(LIB_BASE.with_suffix(".pretty"))!r}, {item!r})
    if fp is None:
        raise SystemExit("footprint not in library: {item}")
    fp.SetFPID(pcbnew.LIB_ID({nick!r}, {item!r}))
    fp.SetReference({reference!r})
    fp.SetPath(pcbnew.KIID_PATH("/" + {symbol_uuid!r}))
    fp.SetValue({value!r})
    bounds = board.ComputeBoundingBox()
    box = fp.GetBoundingBox()
    offset = pcbnew.VECTOR2I(bounds.GetRight() + pcbnew.FromMM(5) - box.GetLeft(), pcbnew.FromMM(50) - box.GetTop())
    fp.SetPosition(fp.GetPosition() + offset)
    board.Add(fp)
    pcbnew.SaveBoard({str(stage / f"{project_name(PROJECT)}.kicad_pcb")!r}, board)
    print("placed")
else:
    raise SystemExit("PCB reference conflict: {reference}")
'''
    log = run([KICAD_PY, "-c", code])
    return "already on the PCB" if "already" in log else "placed on the PCB"


def known_parts() -> dict[str, str]:
    found: dict[str, str] = {}
    for base in [LIB_BASE, *EXTRA_LIBS]:
        sym_path = base.with_suffix(".kicad_sym")
        if not sym_path.exists():
            continue
        for name, block in extract_symbols(sym_path.read_text()).items():
            lcsc = prop(block, "LCSC Part").upper()
            if re.fullmatch(r"C\d+", lcsc):
                found[lcsc] = name
    return found


def on_schematic() -> set[str]:
    sch_path = PROJECT / f"{project_name(PROJECT)}.kicad_sch"
    if not sch_path.exists():
        return set()
    text = sch_path.read_text()
    return {item.upper() for item in re.findall(r'\(property\s+"LCSC Part"\s+"([^"]+)"', text, re.S)}


def place_one(lcsc: str) -> str:
    original = (PROJECT / f"{project_name(PROJECT)}.kicad_sch").read_text()
    prior = existing_part(original, lcsc)
    name, block = find_symbol(lcsc)
    footprint = prior[2] if prior else prop(block, "Footprint")
    if ":" not in footprint:
        raise RuntimeError(f"{name} has no footprint")
    from datetime import datetime
    backup = PROJECT / ("easyeda-backup-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    backup.mkdir()
    paths = [PROJECT / f"{project_name(PROJECT)}.kicad_sch", PROJECT / f"{project_name(PROJECT)}.kicad_pcb"]
    for path in paths:
        shutil.copy2(path, backup / path.name)
    with tempfile.TemporaryDirectory(dir=PROJECT) as folder:
        stage = Path(folder)
        for path in paths:
            shutil.copy2(backup / path.name, stage / path.name)
        dependencies = project_sheets()
        for path, content in dependencies.items():
            if path == paths[0].resolve():
                continue
            target = stage / path.relative_to(PROJECT.resolve())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        if prior:
            reference, symbol_uuid, _ = prior
            if not reference or not symbol_uuid or footprint != prop(block, "Footprint"):
                raise RuntimeError("Existing symbol and imported footprint disagree")
        else:
            reference, symbol_uuid = place_on_schematic(name, block, footprint, stage)
        board_note = place_on_board(footprint, reference, symbol_uuid, name, stage)
        net = stage / "check.net"
        run([KICAD_CLI, "sch", "export", "netlist", "-o", str(net), str(stage / paths[0].name)])
        if symbol_uuid not in net.read_text() or not linked((stage / paths[1].name).read_text(), reference, symbol_uuid, footprint):
            raise RuntimeError("KiCad failed to verify the symbol and footprint link")
        if kicad_running() or dependencies != project_sheets() or any(path.read_bytes() != (backup / path.name).read_bytes() for path in paths):
            raise RuntimeError("Project changed during placement. Close KiCad and retry.")
        committed = []
        try:
            for path in paths[1 if prior else 0:]:
                os.replace(stage / path.name, path)
                committed.append(path)
        except BaseException:
            for path in committed:
                shutil.copy2(backup / path.name, path)
            raise
    if prior:
        return f"Restored missing PCB footprint for {reference} ({lcsc}). Backup: {backup}"
    return f"{reference} {name} ({lcsc}) was added to the schematic and {board_note}. Backup: {backup}"


def sync_missing() -> list[str]:
    lock_path = Path("/tmp/easyeda-place.lock")
    lock_path.touch()
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        missing = [lcsc for lcsc in known_parts() if lcsc not in on_schematic()]
        if not missing:
            return []
        if kicad_running():
            raise RuntimeError("Close KiCad before placement.")
        notes = []
        for lcsc in missing:
            if lcsc in on_schematic():
                continue
            notes.append(place_one(lcsc))
        return notes


def watch() -> None:
    print("Watching for new LCSC parts.", flush=True)
    seen = {path: path.stat().st_mtime if path.exists() else 0 for path in library_files()}
    while True:
        time.sleep(2)
        changed = False
        for path in library_files():
            mtime = path.stat().st_mtime if path.exists() else 0
            if mtime != seen.get(path, 0):
                seen[path] = mtime
                changed = True
        if not changed:
            continue
        time.sleep(1)
        notes = sync_missing()
        for note in notes:
            print(note, flush=True)


def library_files() -> list[Path]:
    files = []
    for base in [LIB_BASE, *EXTRA_LIBS]:
        files.append(base.with_suffix(".kicad_sym"))
        files.append(base.with_suffix(".pretty"))
    return files


def main() -> None:
    if not os.environ.get("EASYEDA_PROJECT"):
        raise SystemExit("Set EASYEDA_PROJECT to a directory containing PCB.kicad_sch and PCB.kicad_pcb.")
    for extension in (".kicad_sch", ".kicad_pcb"):
        target = PROJECT / (project_name(PROJECT) + extension)
        if target.is_symlink() or not target.is_file() or target.stat().st_nlink != 1:
            raise SystemExit("Choose regular, unlinked KiCad project files.")
    if kicad_running():
        raise SystemExit("Close KiCad before placement to protect unsaved changes.")
    if len(sys.argv) == 2 and sys.argv[1] == "--watch":
        watch()
        return
    if len(sys.argv) != 2 or not re.fullmatch(r"C\d+", sys.argv[1], re.I):
        raise SystemExit("Usage: place_part.py C12345")
    lcsc = sys.argv[1].upper()
    hierarchy = project_sheets()
    for child, contents in list(hierarchy.items())[1:]:
        match = existing_part(contents, lcsc)
        if match:
            raise SystemExit(f"{lcsc} already exists in {child.name} as {match[0]}. Check its sheet instance in KiCad.")
    prior = existing_part((PROJECT / f"{project_name(PROJECT)}.kicad_sch").read_text(), lcsc)
    if prior and linked((PROJECT / f"{project_name(PROJECT)}.kicad_pcb").read_text(), *prior):
        print(f"{lcsc} is already linked on both schematic and PCB.")
        return
    log_path = Path.home() / "Library" / "Caches" / "EasyEDAChat" / "placement.log"
    try:
        LIB_BASE.parent.mkdir(parents=True, exist_ok=True)
        with library_snapshot():
            run([
                find_import_python(), "-m", "easyeda2kicad", "--full", "--overwrite",
                "--lcsc_id", lcsc, "--output", str(LIB_BASE),
            ])
            if LIB_BASE.with_suffix(".kicad_sym").exists():
                upgrade_libs()
        notes = place_one(lcsc)
        if lcsc not in on_schematic():
            raise SystemExit(f"Could not place {lcsc}")
        print(notes)
        log_path.write_text(notes + "\n")
    except Exception as exc:
        log_path.write_text(f"{type(exc).__name__}: {exc}\n")
        raise


if __name__ == "__main__":
    lock_dir = Path.home() / "Library" / "Caches" / "EasyEDAChat"
    lock_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.umask(0o077)
    with (lock_dir / "placement.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        main()
