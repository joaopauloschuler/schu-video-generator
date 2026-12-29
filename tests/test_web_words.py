"""``ctx.word`` and ``ctx.end`` of a web scene's page: ``words.js`` finds the words
``vidgen.word_anchors`` finds (both run on one table, in Node when it is installed), its errors,
the timing units and the end a scene gives its page, and one tiny page in Chromium."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vidgen import extensions
from vidgen.browser import chromium
from vidgen.project import Project
from vidgen.text_units import timing_units
from vidgen.web.entry import WebEntry
from vidgen.web.inputs import scene_page_inputs
from vidgen.web.page import WORDS_FILE, WebPage
from vidgen.word_anchors import _keys, find_words, parse_word_anchor

#: (text, what to look for, which time)
SAID = [
    ("Follow the gradient down; the Gradient knows the way.", "gradient", 2),
    ("Follow the gradient down; the Gradient knows the way.", "the way", 1),
    ("Follow the gradient down.", "grad", 1),                      # whole words only
    ("The learning rate, the \"learning\" rate!", "Learning rate", 2),
    ("It falls—gradient by gradient -- all night.", "gradient", 1),
    ("It falls—gradient by gradient -- all night.", "falls—gradient by", 1),
    ("A well-known state-of-the-art net", "well-known", 1),
    ("It’s cold, don`t go", "it's", 1), ("It’s cold, don`t go", "don’t go", 1),
    ("From -5 to 5 degrees, --5", "-5", 1), ("From -5 to 5 degrees", "5", 1), ("From 3.5 to 4%", "3.5", 1),
    ("Você já viu o Gómez na praça?", "voce ja", 1), ("Você já viu o Gómez na praça?", "GOMEZ", 1),
    ("Die Straße ist GROẞ", "strasse", 1), ("Die Straße ist GROẞ", "gross", 1), ("Ο ΟΔΟΣ και ο οδός", "οδος", 2),
    ("İstanbul ve ısı", "istanbul", 1), ("The eﬃcient ｆｕｌｌ width", "efficient full", 1),
    ("कल कला की बात", "कला", 1), ("कल कला की बात", "कल", 1), ("हिन्दी भाषा", "हिन्दी", 1),
    ("使用GPU很快。真的很快！", "很快", 2), ("使用GPU很快。真的很快！", "gpu", 1), ("使用GPU很快。", "GPU很", 1),
    ("模型\"很\"好（非常）好", "很好", 1), ("ガラスとカラスが、いる。", "カラス", 1), ("がっこうへ行った", "かっこう", 1), ("がっこうへ行った", "がっこう", 1),
    ("이것은 GPU는 빠르다", "이것은", 1), ("이것은 GPU는 빠르다", "이", 1), ("ＡＢＣ全角", "ＡＢＣ", 1),
    ("Hello… (world) — again", "world again", 1), ("ha ha ha ha", "ha ha", 3), ("ha ha ha", "ha ha", 3),
]


def _beat(text: str, sid: str = "b") -> dict[str, Any]:
    """A beat as the page gets it; unit ``i`` is said from ``i`` to ``i + 0.5``."""
    timed = [{"text": unit, "start": i, "end": i + 0.5} for i, unit in enumerate(timing_units(text))]
    same = [w["text"] for w in timed] == text.split()
    return {"id": sid, "text": text, "words": timed if same else [], **({} if same else {"units": timed})}


def _in_node(tmp_path: Path, script: str, data: Any) -> Any:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    body = WORDS_FILE.read_text(encoding="utf-8") + f"\nconst data = {json.dumps(data)};\n" + script
    (tmp_path / "t.mjs").write_text(body, encoding="utf-8")
    done = subprocess.run([node, "t.mjs"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _by_find_words(text: str, query: str, nth: int) -> int | None:
    try:
        return find_words(parse_word_anchor(f"@{query}#{nth}"), timing_units(text), "b")
    except ValueError:
        return None


def test_the_page_finds_the_words_an_anchor_finds(tmp_path: Path) -> None:
    cases = [{"beat": _beat(text), "query": query, "nth": nth} for text, query, nth in SAID]
    units = [text for text, _, _ in SAID]
    got = _in_node(tmp_path, """
      const at = data.cases.map(({beat, query, nth}) => { try { return wordTime([beat], 'b', query, {nth}); } catch { return null; } });
      console.log(JSON.stringify({at, keys: data.units.map((text) => wordKeys(timingUnits(text)))}));""", {"cases": cases, "units": units})
    assert got["at"] == [_by_find_words(*case) for case in SAID]
    assert got["keys"] == [[list(pair) for pair in _keys(timing_units(text))] for text in units]
    assert None in got["at"] and got["at"][0] == 5


def test_the_edge_and_the_errors(tmp_path: Path) -> None:
    beats = [_beat("Follow the gradient down; the Gradient knows.", "intro"), _beat("It falls—fast", "more")]
    calls = [["intro", "the gradient"], ["intro", "the gradient", {"edge": "end"}], ["intro", "the gradient", {"nth": 2, "edge": "end"}],
             ["more", "falls", {"edge": "end"}], ["outro", "x"], ["intro", "gradients"], ["intro", "xylophone"], ["intro", "gradient", {"nth": 3}],
             ["intro", "knows", {"nth": 2}], ["intro", "gradient", {"nth": 0}], ["intro", "gradient", {"edge": "middle"}], ["intro", "gradient", {"n": 2}], ["intro", "..."]]
    got = _in_node(tmp_path, """
      const run = (beats, args) => { try { return wordTime(beats, ...args); } catch (error) { return error.message; } };
      console.log(JSON.stringify([...data.calls.map((args) => run(data.beats, args)), run([], ['intro', 'x'])]));""", {"beats": beats, "calls": calls})
    assert got == [
        1, 2.5, 5.5, 1.5,
        'ctx.word: no beat "outro" in this scene (beats: intro, more)',
        'ctx.word: beat "intro" does not say "gradients" (words like it: gradient, Gradient)',
        'ctx.word: beat "intro" does not say "xylophone" (it says: Follow the gradient down; the Gradient knows.)',
        'ctx.word: beat "intro" says "gradient" 2 times, so there is no nth: 3',
        'ctx.word: beat "intro" says "knows" once, so there is no nth: 2',
        "ctx.word: nth is 0; it counts from 1",
        'ctx.word: edge is "middle"; use "start" or "end"',
        "ctx.word: unknown option n (options: nth, edge)",
        'ctx.word: which word of beat "intro"? "..." has no letters or digits',
        'ctx.word: no beat "intro" in this scene (beats: none)',
    ]


def test_only_beats_cut_finer_than_their_words_carry_units(make_project: Any) -> None:
    beats = [{"id": "plain", "text": "One two."}, {"id": "dash", "text": "It falls—fast"}]
    project = Project.load(make_project({"title": "W", "scenes": [{"id": "w", "type": "title", "params": {"title": "Hi"}, "beats": beats}]}))
    scene = SimpleNamespace(project=project, beats=project.scene("w").beats, theme=extensions.activate(project))
    spans = [SimpleNamespace(id="plain", start=0.0, end=1.0), SimpleNamespace(id="dash", start=1.5, end=3.0)]
    _, (plain, dash) = scene_page_inputs(scene, spans)
    assert "units" not in plain
    assert [w["text"] for w in dash["words"]] == ["It", "falls—fast"] and [u["text"] for u in dash["units"]] == ["It", "falls—", "fast"]
    assert (dash["units"][0]["start"], dash["units"][-1]["end"]) == (1.5, 3.0) == (dash["words"][0]["start"], dash["words"][-1]["end"])


SPACE = {"bodies": [{"name": "Mars", "radius": 1}], "camera": [{"move": "arc", "subject": "Mars"}]}


@pytest.mark.parametrize("params", [{}, {"fade": False}])
def test_a_scene_gives_its_page_the_end_without_the_spare_frames(make_project: Any, params: dict[str, Any]) -> None:
    from vidgen.web.still import page_setup

    scenes = [{"id": "w", "type": "web", "duration": 2, "params": {"script": "extensions/p.js", **params}, "beats": []},
              {"id": "s", "type": "space", "duration": 2, "params": {**SPACE, **params}, "beats": []}]
    root = make_project({"title": "W", "format": {"width": 160, "height": 90, "fps": 10}, "scenes": scenes})
    (root / "extensions").mkdir()
    (root / "extensions" / "p.js").write_text("", encoding="utf-8")
    project = Project.load(root)
    for sid in ("w", "s"):
        args, _, _ = page_setup(project, False, sid)
        assert args["end"] == pytest.approx(2.0) == (args["frames"] - 2) / 10


PAGE = """export function load(ctx) {
  window.seen = [ctx.frames, ctx.duration, ctx.end, ctx.beats.length ? ctx.word("b", "falls") : null];
}
export function frame(t, ctx) { if (t > 0.3) ctx.word("b", "rises"); }
"""


@pytest.mark.slow
@pytest.mark.render
def test_a_page_reads_its_end_and_a_word(tmp_path: Path) -> None:
    from vidgen.errors import VidgenError

    hint = chromium.missing_dependency()
    if hint is not None:
        pytest.skip(hint)
    (tmp_path / "p.js").write_text(PAGE, encoding="utf-8")
    beats = [{"index": 0, "start": 0.0, "end": 2.0, **_beat("It falls—fast")}]
    entry = WebEntry("script", "p.js")
    with WebPage(tmp_path, entry, scene_id="w", size=(160, 90), fps=5, frames=12, beats=beats, end=2.0) as page:
        assert page._page.evaluate("window.seen") == [12, 2.4, 2, 1]
        page.advance(0)
        with pytest.raises(VidgenError, match=r'ctx\.word: beat "b" does not say "rises"'):
            page.advance(2)
    with WebPage(tmp_path, entry, scene_id="w", size=(160, 90), fps=5, frames=12) as page:
        assert page._page.evaluate("window.seen") == [12, 2.4, 2.4, None]
