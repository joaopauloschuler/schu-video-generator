"""The test helper ``run_in_node`` finds the files a page gets by the same names, and hides no result."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import run_in_node

from vidgen.web.inputs import IMPORT_MAP
from vidgen.web.loaded import VIDGEN_PREFIX, vidgen_file


def test_every_import_name_leads_to_the_file_a_page_gets(tmp_path: Path) -> None:
    examples = {"three/addons/": "controls/OrbitControls.js", "three/examples/jsm/": "controls/OrbitControls.js", "vidgen/parts/": "three-kit.js"}
    names = {name + examples.get(name, ""): url + examples.get(name, "")
             for name, url in IMPORT_MAP["imports"].items() if name.startswith(("three", "vidgen/"))}
    [found] = run_in_node(tmp_path, """
import fs from 'fs';
out.push(data.map((name) => fs.readFileSync(new URL(import.meta.resolve(name)), 'utf8')));
""", list(names))
    for (name, url), text in zip(names.items(), found, strict=True):
        assert text == vidgen_file(url.removeprefix(f"/{VIDGEN_PREFIX}")).read_text(encoding="utf-8"), name


def test_links_are_copies_where_the_system_refuses_them(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise OSError("a required privilege is not held by the client")

    monkeypatch.setattr(Path, "symlink_to", refuse)
    assert run_in_node(tmp_path, "import * as M from 'vidgen/motion'; out.push(M.ramp(0, 2, 1));") == [0.5]


def test_results_arrive_as_they_are_or_fail(tmp_path: Path) -> None:
    assert run_in_node(tmp_path, "out.push(new Float32Array([1, 0.5]), undefined, {a: [null]}, err(() => { throw new Error('no'); }));") == [[1, 0.5], None, {"a": [None]}, "no"]
    for value in ("NaN", "-Infinity"):
        with pytest.raises(pytest.fail.Exception, match=rf"out\[1\] holds {value}"):
            run_in_node(tmp_path, f"out.push(1, {{x: [{value}]}});")
    with pytest.raises(pytest.fail.Exception, match=r"script\.mjs:2\b[\s\S]*missing is not defined"):
        run_in_node(tmp_path, "const a = 1;\nmissing(a);")
