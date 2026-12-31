import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import place_part
import server


class ImportTests(unittest.TestCase):
    def test_failed_download_restores_library(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "EasyEDA"
            symbol = base.with_suffix(".kicad_sym")
            symbol.write_text("original")
            with patch.object(place_part, "LIB_BASE", base):
                with self.assertRaises(RuntimeError):
                    with place_part.library_snapshot():
                        symbol.write_text("partial")
                        base.with_suffix(".pretty").mkdir()
                        raise RuntimeError("import failed")
            self.assertEqual(symbol.read_text(), "original")
            self.assertFalse(base.with_suffix(".pretty").exists())

    def test_linked_output_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "easyeda2kicad.pretty").symlink_to(folder)
            with self.assertRaisesRegex(RuntimeError, "symbolic links"):
                server.run_import(folder, ["C123"], False)
