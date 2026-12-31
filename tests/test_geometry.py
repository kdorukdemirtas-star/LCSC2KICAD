import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import place_part as part
from hierarchy import rectangles


class GeometryTests(unittest.TestCase):
    def test_rotated_hidden_pin_and_empty_body(self):
        sch = '''(kicad_sch
            (lib_symbols (symbol "Test:IC" (symbol "IC_1_1"
                (pin input line (at 70 0 0) (hide yes))
                (rectangle (start -25 25) (end 25 -25)))))
            (symbol (lib_id "Test:IC") (at 100 100 90))
            (sheet (at 180 30) (size 80 90)))'''
        boxes = list(rectangles(sch, part.children, part.atom, part.extract_symbols))
        self.assertEqual(boxes[0], [75, 30, 125, 125])
        self.assertEqual(boxes[1], [180, 30, 260, 120])

    def test_nested_reference_and_part(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(part, "PROJECT", Path(folder)):
            root = Path(folder)
            (root / "PCB.kicad_pcb").write_text("(kicad_pcb)")
            (root / "PCB.kicad_sch").write_text(
                '(kicad_sch (lib_symbols) (sheet (property "Sheetfile" "child.kicad_sch")))')
            (root / "child.kicad_sch").write_text(
                '(kicad_sch (lib_symbols) (symbol (property "LCSC Part" "C123") '
                '(property "Reference" "U1") (instances (project "PCB" (path "/abc" (reference "U1"))))))')
            self.assertEqual(part.next_reference("(kicad_sch)"), "U2")
            with patch.object(part, "kicad_running", return_value=False), patch.object(
                    part.sys, "argv", ["place_part.py", "C123"]), patch.dict(
                    part.os.environ, {"EASYEDA_PROJECT": folder}):
                with self.assertRaisesRegex(SystemExit, "child.kicad_sch"):
                    part.main()
