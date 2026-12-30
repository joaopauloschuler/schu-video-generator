"""docs/WHAT-EXISTS-ALREADY.md names only functions, classes and tables that are in the files it gives."""

from __future__ import annotations

import ast
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "WHAT-EXISTS-ALREADY.md"
TICKED = re.compile(r"`([^`]+)`")
JS_EXPORT = re.compile(r"^export (?:async )?(?:function\*?|const|let|class) (\w+)", re.MULTILINE)


def named_entries() -> list[tuple[str, str]]:
    """``(name, file)`` of every row: the `Use` and `In` cells, and each "`name` in `file`" of a `Not` cell."""
    entries: list[tuple[str, str]] = []
    for line in PAGE.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")] if line.startswith("|") else []
        if len(cells) < 3 or cells[1] in ("Use", "---", ""):   # a header, a rule or the title of a group
            continue
        [file] = TICKED.findall(cells[2])
        names = TICKED.findall(cells[1])
        assert names, line
        entries += [(name, file) for name in names]
        for cell in cells[3:]:
            found = re.findall(r"`(\w+)` in `([^`]+)`", cell)
            assert found, line
            entries += found
    return entries


@lru_cache(maxsize=None)
def names_in(file: str) -> frozenset[str]:
    """The top-level names that ``file`` defines (``Class.method`` too); of a page module, its exports."""
    text = (ROOT / ("" if file.startswith("tests/") else "src/vidgen") / file).read_text(encoding="utf-8")
    if file.endswith(".js"):
        return frozenset(JS_EXPORT.findall(text))
    names: set[str] = set()
    for node in ast.parse(text).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        if isinstance(node, ast.ClassDef):
            names |= {f"{node.name}.{item.name}" for item in node.body if isinstance(item, ast.FunctionDef)}
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        names |= {target.id for target in targets if isinstance(target, ast.Name)}
    return frozenset(names)


def test_every_named_function_exists() -> None:
    entries = named_entries()
    assert len(entries) > 100   # the tables were read
    missing = [f"{name} in {file}" for name, file in entries if name not in names_in(file)]
    assert not missing, f"{PAGE.name} names what is not there (renamed or removed?): {missing}"


def test_the_coding_guide_links_the_page() -> None:
    assert f"]({PAGE.name})" in (PAGE.parent / "CODING-AND-COMMUNICATION-GUIDE.md").read_text(encoding="utf-8")
