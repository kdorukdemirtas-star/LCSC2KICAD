import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import library_import
import subprocess
import transactions
import server


class ImportTests(unittest.TestCase):
    def test_failed_download_restores_library(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "EasyEDA"
            symbol = base.with_suffix(".kicad_sym")
            symbol.write_text("original")
            def fail(cmd, **kwargs):
                target = Path(cmd[cmd.index("--output") + 1])
                target.with_suffix(".kicad_sym").write_text("partial")
                target.with_suffix(".pretty").mkdir()
                return subprocess.CompletedProcess(cmd, 1)

            with patch.object(library_import, "importer_command", return_value=["importer"]), patch(
                    "library_import.subprocess.run", side_effect=fail):
                with self.assertRaises(RuntimeError):
                    library_import.import_library(base, ["C123"], False)
            self.assertEqual(symbol.read_text(), "original")
            self.assertFalse(base.with_suffix(".pretty").exists())

    def test_linked_output_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "easyeda2kicad.pretty").symlink_to(folder)
            with self.assertRaisesRegex(RuntimeError, "symbolic links"):
                server.run_import(folder, ["C123"], False)

    def test_staged_model_paths_and_old_library(self):
        def write(cmd, **kwargs):
            target = Path(cmd[cmd.index("--output") + 1])
            target.with_suffix(".kicad_sym").write_text("new")
            pretty = target.with_suffix(".pretty")
            pretty.mkdir()
            (pretty / "new.kicad_mod").write_text(str(target) + ".3dshapes/model.step")
            return subprocess.CompletedProcess(cmd, 0)

        with tempfile.TemporaryDirectory() as folder, patch.object(
                library_import, "importer_command", return_value=["importer"]), patch(
                "library_import.subprocess.run", side_effect=write):
            base = Path(folder) / "EasyEDA"
            base.with_suffix(".kicad_sym").write_text("old")
            library_import.import_library(base, ["C123"], True)
            self.assertEqual(base.with_suffix(".kicad_sym").read_text(), "new")
            mod = base.with_suffix(".pretty") / "new.kicad_mod"
            self.assertEqual(mod.read_text(), str(base) + ".3dshapes/model.step")


    def test_destination_changed_before_publish(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "selected"
            target.mkdir()
            moved = Path(folder) / "moved"

            def move_while_importing(cmd, **kwargs):
                staged = Path(cmd[cmd.index("--output") + 1])
                staged.with_suffix(".kicad_sym").write_text("new")
                target.rename(moved)
                target.mkdir()
                return subprocess.CompletedProcess(cmd, 0)

            with patch.object(library_import, "importer_command", return_value=["importer"]), patch(
                    "library_import.subprocess.run", side_effect=move_while_importing):
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    library_import.import_library(target / "EasyEDA", ["C123"], True)
            self.assertEqual(list(target.iterdir()), [])
            self.assertEqual(list(moved.iterdir()), [])


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.files = ["small.kicad_sch", "small.kicad_pcb"]
        for name in self.files:
            (self.root / name).write_bytes(b"old")
        self.changes = {name: (transactions.digest(b"old"), b"new") for name in self.files}

    def interrupt(self):
        # Run the writer in a separate process and exit between the two replacements.
        import os
        import sys
        code = """
import os, sys
from pathlib import Path
import transactions as t
replace = t.replace_file
def first_only(*args):
    replace(*args)
    os._exit(17)
t.replace_file = first_only
with t.transaction(Path(sys.argv[1])) as tx:
    tx.commit({name: (t.digest(b'old'), b'new') for name in sys.argv[2:]})
"""
        result = subprocess.run([sys.executable, "-B", "-S", "-c", code, str(self.root),
                                 *self.files], cwd=Path(__file__).resolve().parents[1], timeout=10)
        self.assertEqual(result.returncode, 17)
        self.assertEqual([(self.root / n).read_bytes() for n in self.files], [b"new", b"old"])

    def test_restart_after_interruption(self):
        self.interrupt()
        with transactions.transaction(self.root):
            self.assertEqual([(self.root / n).read_bytes() for n in self.files], [b"old", b"old"])

    def test_recovery_preserves_intervening_edit(self):
        self.interrupt()
        first = self.root / self.files[0]
        first.write_bytes(b"user edit")
        with self.assertRaisesRegex(RuntimeError, "Recovery paused"):
            with transactions.transaction(self.root):
                self.fail("Unexpected commit")
        self.assertEqual(first.read_bytes(), b"user edit")

    def test_before_commit_edit_preserved(self):
        (self.root / self.files[1]).write_bytes(b"changed")
        with transactions.transaction(self.root) as tx:
            with self.assertRaisesRegex(RuntimeError, "changed"):
                tx.commit(self.changes)
        self.assertEqual((self.root / self.files[0]).read_bytes(), b"old")
