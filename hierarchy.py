"""Read KiCad sheet dependencies and reserve electrical and drawing geometry."""
import math
import re
from pathlib import Path


def sheets(root, children, prop):
    files = {}
    def visit(path):
        path = path.resolve()
        if path in files:
            return
        if not path.is_relative_to(root.parent.resolve()):
            raise RuntimeError(f"External sheet needs a project-local copy: {path.name}")
        if path.suffix != ".kicad_sch" or not path.is_file() or path.stat().st_nlink != 1:
            raise RuntimeError(f"Expected a regular KiCad schematic: {path.name}")
        text = path.read_text()
        files[path] = text
        for sheet in children(text, "sheet"):
            filename = prop(sheet, "Sheetfile") or prop(sheet, "Sheet file")
            if not filename:
                raise RuntimeError("Missing sheet filename")
            visit(path.parent / filename.replace("${KIPRJMOD}", str(root.parent.resolve())))
    visit(root)
    return files


def rectangles(sch, children, atom, extract_symbols):
    library = extract_symbols(next(children(sch, "lib_symbols")))
    def pairs(node, tags):
        return [(float(x), float(y)) for x, y in re.findall(
            rf'\((?:{tags})\s+([-0-9.]+)\s+([-0-9.]+)', node)]

    for node in children(sch, ""):
        kind = node[1:].split()[0]
        if kind in ("lib_symbols", "instances", "sheet_instances"):
            continue
        points = pairs(node, "at|start|end|xy|mid|center")
        if not points:
            continue
        x, y = points[0]
        if kind == "symbol":
            key = atom(node, "lib_id")
            if key not in library:
                raise RuntimeError(f"Missing embedded geometry for {key}")
            angle = float(next(children(node, "at"))[3:-1].split()[2])
            sine, cosine = math.sin(math.radians(angle)), math.cos(math.radians(angle))
            mirror = atom(node, "mirror")
            for u, v in pairs(library[key], "at|start|end|xy|mid|center"):
                if mirror == "x":
                    v = -v
                if mirror == "y":
                    u = -u
                points.append((x + u*cosine - v*sine, y - u*sine - v*cosine))
        elif kind in ("sheet", "image"):
            for dx, dy in pairs(node, "size")[:1]:
                points.append((x+dx, y+dy))
        elif kind == "circle":
            radius = float(atom(node, "radius") or 0)
            points.extend([(x-radius, y-radius), (x+radius, y+radius)])
        elif kind in ("wire", "bus"):
            # Rendered strokes already cover segments. Reserve their endpoints too.
            for px, py in points:
                yield [px, py, px, py]
            continue
        xs, ys = zip(*points)
        yield [min(xs), min(ys), max(xs), max(ys)]
