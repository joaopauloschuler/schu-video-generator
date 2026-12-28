"""Per-beat actions, Step 24: targets of every built-in scene type (kept in sync
with the table in docs/CONFIG.md), ``zoom`` (camera in and back), ``transform``, dimming that
never compounds, highlights that undim, images, the bar outline, and the lint of zoomed stills."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import yaml
from PIL import Image
from pydantic import ValidationError

from conftest import minimal_config, write_clip, write_files
from test_actions import BARS, BULLETS, alpha, apply_beat_actions, beat_total, beats, color_of, laid_out, plays, project_with, render, rgb
from test_json_output import documented
from test_quiz import frame
from vidgen import actions, extensions, registry, schema
from vidgen.cli import check_project, main, project_problems
from vidgen.errors import VidgenError
from vidgen.lint import RULES, StillContext
from vidgen.config import ActionConfig, LintRules
from vidgen.project import Project
from vidgen.theme import Theme

ROOT = Path(__file__).resolve().parents[1]
FPS = 5
NARRATION = {"pad": 0.2, "words_per_second": 4.0}

#: Params for every built-in scene type that give it every kind of target.
SAMPLES: dict[str, dict[str, Any]] = {
    "3d": {"title": "T", "objects": [{"id": "crate"}]},
    "web": {"page": "extensions/page.html"},
    "space": {"bodies": [{"name": "Saturn"}], "camera": {"move": "arc", "subject": "Saturn"}},
    "title": {"kicker": "K", "title": "A title", "subtitle": "Sub", "authors": ["Me"], "icon": "rocket"},
    "text_card": {"text": "Hello there. Goodbye.", "highlight": ["there"], "build": "sentences"},
    "bullets": BULLETS,
    "icon_grid": {"heading": "Grid", "items": [{"icon": "cpu", "label": "One"}, {"icon": "rocket", "label": "Two"}]},
    "bar_chart": {**BARS, "difference": {"from": "720p", "to": "4K", "show": "value"}},
    "line_chart": {"title": "Loss", "x": [1, 2, 3], "series": {"a": [3, 2, 1], "b": [2, 2.5, 1]}},
    "image": {"path": "assets/pic.png", "caption": "A picture", "labels": [{"text": "Part", "at": [0.3, 0.4]}]},
    "image_compare": {"heading": "H", "before": {"path": "assets/pic.png", "label": "2000"}, "after": {"path": "assets/pic.png", "label": "2024"}, "steps": [1, 0.5]},
    "photos": {"heading": "H", "items": [{"path": "assets/pic.png", "label": "One"}, {"path": "assets/pic.png"}]},
    "screenshot": {"path": "assets/pic.png", "title": "T", "previous": "keep",
                   "steps": [{"box": [0.1, 0.1, 0.3, 0.3], "label": "Box"}, [{"arrow": [0.7, 0.7], "label": "Arrow"}, {"circle": [0.5, 0.5]}]]},
    "video_clip": {"path": "assets/clip.mp4", "title": "T", "caption": "C", "previous": "keep",
                   "steps": [{"box": [0.1, 0.1, 0.3, 0.3], "label": "Box"}, [{"arrow": [0.7, 0.7], "label": "Arrow"}, {"circle": [0.5, 0.5]}]]},
    "quote": {"text": "Simple.", "author": "D", "source": "1975"},
    "equation": {"latex": ["(a+b)^2", "a^2 + 2ab + b^2"], "terms": ["2ab"], "caption": "c"},
    "equation_derivation": {"title": "T", "steps": ["{{ a }} + b = c", {"tex": "{{ a }} = c - b", "note": "n"}], "terms": ["c"]},
    "code": {"code": "a = 1\nb = 2\nc = 3", "title": "T"},
    "code_morph": {"versions": ["a = 1", {"code": "a = 1\nb = 2", "highlight": "changed"}], "title": "T"},
    "code_walkthrough": {"code": "a = 1\nb = 2\nc = 3", "title": "T", "steps": [{"lines": 1}, {"lines": "2-3", "note": "n"}]},
    "terminal": {"steps": ["ls", {"command": "cat a", "output": "x\ny"}], "title": "T", "code": {"code": "a = 1"}},
    "terminal_compare": {"title": "T", "left": {"label": "One", "steps": [{"command": "x"}]},
                         "right": {"label": "Two", "steps": [{"command": "x"}]}},
    "function_plot": {"title": "T", "functions": ["x^2", "2x"], "x_range": [-1, 2], "dots": [{"x": 1, "tangent": True}], "areas": [{"between": [0, 1], "label": "A"}],
                      "points": [{"at": [0, 1], "name": "P"}], "vectors": [[1, 1]], "marks": [{"brace": [[0, 0], [1, 0]], "label": "1"}]},
    "number_line": {"title": "T", "range": [0, 5], "points": [1, 2], "intervals": ["[1, 3]"], "jumps": [[1, 4]]},
    "end_card": {"title": "Thanks", "lines": ["one", "two"], "icon": "rocket", "logo": "assets/pic.png"},
    "chapter": {"number": 2, "title": "Results", "subtitle": "Sub", "icon": "rocket"},
    "card": {"text": "Later that day", "subtitle": "Sub"},
    "cell": {"title": "Cell", "contents": "none", "objects": ["nucleus", {"kind": "mitochondrion", "id": "mito", "count": 2}]},
    "molecule": {"title": "Molecules", "membrane": "plasma", "molecules": [{"kind": "gpcr", "id": "receptor"}, "atp"]},
    "pathway": {"title": "Pathway", "nodes": [{"id": "egf", "kind": "ligand", "label": "EGF"}, {"id": "egfr", "kind": "receptor", "label": "EGFR"}],
                "edges": ["egf -> egfr"]},
    "cell_cycle": {"title": "Cycle"},
    "metabolism": {"title": "ETC", "process": "etc", "components": ["complex_iii", "cyt_c", "complex_iv"]},
    "cross": {"title": "Cross", "preset": "pea_seed_shape", "parents": ["Rr", "Rr"]},
    "pedigree": {"title": "Pedigree", "individuals": ["I-1: male", "I-2: female", "II-1: female affected proband of I-1 + I-2"],
                 "analyse": True, "genotypes": True},
    "linkage_map": {"title": "Map", "loci": ["b", "vg"], "counts": {"b vg": 405, "+ +": 415, "b +": 85, "+ vg": 95}},
    "karyotype": {"title": "Karyotype", "karyotype": "47,XX,+21"},
    "mutation": {"title": "Mutation", "gene": "HBB", "variant": "c.20A>T"},
    "crispr": {"title": "Edit", "target": "GACTGCATCAGCTGAAGGTCACCATGGTGCATCTGACTCCTGAGGAGAAG"},
    "dna_lab": {"title": "Gel", "method": "gel", "lanes": {"patient": [450], "control": [450, 300]}},
    "plot": {"title": "Decay", "y": {"scale": "log"}, "series": [{"name": "a", "x": [0, 1, 2, 3], "y": [100, 50, 25, 12], "y_err": 3, "error": "sd"},
                                                               {"name": "b", "points": [[0, 90], [2, 30]], "style": "points"}],
             "fits": [{"series": "a", "model": "exponential", "name": "e"}], "annotations": [{"type": "hline", "y": 50, "text": "half", "id": "h"}]},
    "calculation": {"title": "Speed", "symbols": [{"name": "d", "value": "42.2 km"}, {"name": "t", "value": "2.0 h"}],
                    "calculations": [{"name": "v", "expr": "d/t", "unit": "km/h", "convert": "m/s"}, {"name": "w", "expr": "2*v"}]},
    "population": {"title": "Drift", "model": "drift", "N": 20, "p0": 0.5, "generations": 20, "replicates": 3},
    "orbit": {"title": "Orbits", "central": "sun", "bodies": [{"preset": "earth"}, {"name": "Comet", "a": "2 AU", "e": 0.7, "orbit": False}], "span": "1 yr"},
    "standard_model": {"title": "Particles", "caption": "C"},
    "feynman": {"title": "Diagram", "caption": "C", "preset": "muon_decay"},
    "kinematics": {"title": "Decay", "caption": "C", "decay": "pi+ -> mu+ nu_mu", "momentum": "200 MeV/c"},
    "detector": {"title": "Event", "caption": "C", "event": {"particles": [{"particle": "mu+", "pt": 40}, {"particle": "jet", "pt": 50, "phi": 180}]}},
    "mass_spectrum": {"title": "Spectrum", "channel": "h_to_4l", "subtract": True},
    "decay_chain": {"title": "Chain", "caption": "C", "decays": ["pi+ -> mu+ nu_mu"]},
    "branching": {"title": "BR", "particle": "pi+"},
    "branching_pie": {"title": "BR", "particle": "Z"},
    "gwas": {"title": "GWAS", "plot": "both", "background": 400, "peaks": [{"chromosome": 16, "position": "53.8 Mb", "p": 1e-40, "gene": "FTO"}]},
    "stage": {"characters": [{"name": "pip", "at": "left"}, {"name": "kit", "at": "right", "depth": 0.5}]},
    "levels": {"shape": "funnel", "heading": "H", "levels": [{"label": "One", "value": 4}, {"label": "Two", "value": 3}, {"label": "Three", "value": 1}], "rates": True},
    "ranges": {"heading": "H", "rows": [{"label": "One", "from": "2026-03", "to": "2026-04"}, {"label": "Two", "from": "2026-04", "to": "2026-06", "mark": "2026-05"}], "now": "2026-05-01"},
    "waterfall": {"heading": "H", "start": {"label": "Gross", "value": 4}, "steps": [{"label": "Tax", "change": -2}, {"label": "Benefit", "change": 1}], "total": {"label": "Net"}},
    "stats": {"heading": "H", "items": [{"value": 1, "label": "One", "comparison": 2}, {"value": 2, "label": "Two"}]},
    "stat": {"value": 42, "suffix": "%", "label": "L", "context": "C", "comparison": 30, "icon": "rocket"},
    "comparison": {"heading": "H", "columns": [{"heading": "A", "points": ["x", "y"]}, {"heading": "B", "points": ["z"]}]},
    "table": {"title": "T", "header": ["Name", "N"], "rows": [["a", 1], ["b", 2]], "caption": "C"},
    "timeline": {"heading": "H", "events": [{"date": 1969, "title": "Moon"}, {"date": "1981", "title": "Shuttle", "icon": "rocket"}]},
    "diagram": {"heading": "H", "nodes": ["a", {"id": "b", "icon": "rocket"}], "edges": ["a -> b: go"]},
    "process": {"heading": "H", "stages": ["a", {"label": "b", "icon": "rocket"}], "input": "in"},
    "sequence": {"heading": "H", "participants": ["a", {"id": "b", "icon": "rocket"}], "messages": ["a -> b: go", "b --> a: done"]},
    "chat": {"title": "T", "people": ["a", {"id": "b", "icon": "rocket"}], "messages": ["a: go", {"from": "b", "text": "done", "typing": True}]},
    "excerpt": {"title": "T", "text": "one two three", "marks": ["two"], "source": "S"},
    "quiz": {"question": "Q", "options": ["a", "b"], "answer": 2, "explanation": "E"},
    "network": {"heading": "H", "layers": [2, {"size": 2, "label": "Out"}], "passes": 0},
    "iso_diagram": {"heading": "H", "blocks": ["a", {"id": "b", "shape": "database"}, {"id": "s", "label": "S", "layers": ["l1", "l2"]}],
                    "groups": [{"id": "g", "label": "G", "blocks": ["b"]}], "edges": ["a -> b: go"]},
    "scatter": {"title": "T", "series": {"a": [[1, 2, "p"], [2, 3]], "b": [[1, 1], [3, 2]]}, "trend": "each"},
    "box_plot": {"title": "T", "groups": [{"name": "One", "values": [1, 2, 3, 4, 40]}, {"name": "Two", "values": [1, 2, 3, 4, 5]}]},
    "histogram": {"title": "T", "counts": [1, 3, 2], "edges": [0, 10, 20, 30], "compare": {"counts": [2, 2, 1]}, "mean": True, "median": True},
    "pie": {"title": "T", "labels": ["a", "b"], "values": [3, 1], "donut": True, "legend": True},
    "icon_array": {"title": "T", "total": 10, "groups": [{"count": 3, "label": "a"}, {"count": 2, "label": "b"}]},
    "heatmap": {"title": "T", "rows": ["a", "b"], "columns": ["x", "y"], "values": [[1, 2], [3, 4]]},
    "map": {"title": "T", "countries": ["France"], "values": {"Spain": 1, "Italy": 2},
            "steps": [{"pins": [{"lon": 2.35, "lat": 48.86, "label": "Paris"}]}, {"countries": ["Germany"], "arcs": ["Paris -> Germany"]}]},
}
#: The characters a ``stage`` sample names.
CHARACTERS = [{"name": "pip"}, {"name": "kit"}]
#: Built-in types registered under a second name (same class, params and targets).
ALIASES = {"flowchart": "diagram"}


def with_picture(root: Path) -> Path:
    """Put a small opaque PNG at ``assets/pic.png``."""
    (root / "assets").mkdir(exist_ok=True)
    pixels = np.zeros((30, 40, 4), dtype=np.uint8)
    pixels[..., 0], pixels[..., 1], pixels[..., 2], pixels[..., 3] = 40, 120, 200, 255
    Image.fromarray(pixels, "RGBA").save(root / "assets" / "pic.png")
    write_clip(root / "assets" / "clip.mp4", seconds=2)
    return root


def load(make_project, scenes: list[dict[str, Any]]) -> Project:
    return Project.load(with_picture(make_project(minimal_config(scenes=scenes, narration=NARRATION, characters=CHARACTERS))))


def camera_moves(scene: Any, beat: str) -> list[Any]:
    return [p for p in scene.play_log if p.beat == beat and "MoveCamera" in p.animations]


def beat_end(scene: Any, beat: str) -> float:
    timing = next(t for t in scene.beat_log if t.beat_id == beat)
    return timing.end + scene.pad


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


# ----- the targets table ------------------------------------------------------------------------


def targets_table() -> dict[str, tuple[list[str], list[str]]]:
    """``{scene type: (targets, useful actions)}`` from docs/CONFIG.md "Beat actions"."""
    text = (ROOT / "docs" / "CONFIG.md").read_text(encoding="utf-8")
    table = text[text.index("<!-- targets-table") :].split("\n\n")[0]
    rows: dict[str, tuple[list[str], list[str]]] = {}
    for line in table.splitlines()[3:]:
        cells = [c.strip() for c in line.strip("|").split("|")]
        rows[cells[0].strip("`")] = (re.findall(r"`([^`]+)`", cells[1]), [a.strip() for a in cells[2].split(",")])
    return rows


@pytest.mark.slow
def test_every_builtin_type_has_targets_and_the_docs_table_matches() -> None:
    extensions.load_builtins()
    table = targets_table()
    builtin = {e.name: e.cls for e in registry.all() if e.builtin and e.name not in ALIASES}
    assert all(registry.get(alias).cls is builtin[name] for alias, name in ALIASES.items())
    assert sorted(table) == sorted(builtin) == sorted(SAMPLES)
    known = set(registry.action_names())
    for name, (targets, useful) in table.items():
        assert targets == list(builtin[name].target_patterns), name
        assert useful and set(useful) <= known, name


def test_target_names_of_every_builtin_type() -> None:
    extensions.load_builtins()

    def names(kind: str, **changes: Any) -> list[str]:
        cls = registry.get(kind).cls
        return cls.target_names(cls.validate_params({**SAMPLES[kind], **changes}))

    assert names("title") == ["icon", "kicker", "title", "subtitle", "authors"]
    assert names("title", kicker="", icon=None, subtitle="", authors=[]) == ["title"]
    assert names("text_card") == ["text", "sentence1", "sentence2", "mark1"]
    assert names("text_card", build="all", highlight=[]) == ["text"]
    assert names("quote", source="") == ["mark", "quote", "author"]
    assert names("icon_grid") == ["heading", "item1", "item:One", "item2", "item:Two"]
    assert names("line_chart") == ["title", "axes", "series1", "series:a", "point:a@1", "point:a@2", "point:a@3",
                                   "series2", "series:b", "point:b@1", "point:b@2", "point:b@3"]
    assert names("line_chart", title="", x=["Q1", "Q2", "Q3"])[:3] == ["axes", "series1", "series:a"]
    assert "point:a@Q2" in names("line_chart", x=["Q1", "Q2", "Q3"])
    assert names("image") == ["image", "caption", "label1", "label:Part"]
    assert names("image", caption="", labels=[]) == ["image"]
    assert names("image_compare") == ["heading", "picture", "label:before", "label:after"]
    assert names("image_compare", heading="", after={"path": "a.png"}) == ["picture", "label:before"]
    assert names("photos") == ["heading", "item1", "item:One", "item2"]
    assert names("photos", heading="", layout="slideshow") == ["item1", "item:One", "item2"]
    assert names("screenshot") == ["title", "image", "callout1", "callout:Box", "callout2", "callout:Arrow", "callout3", "step1", "step2"]
    assert names("video_clip") == ["title", "clip", "caption", "callout1", "callout:Box", "callout2", "callout:Arrow", "callout3", "step1", "step2"]
    assert names("equation") == ["step1", "step2", "caption", "term:2ab"]
    assert names("equation_derivation") == ["title", "step1", "step2", "note2", "result", "term:c", "term:a"]
    assert names("code") == ["title", "listing", "line1", "line2", "line3", "lines:1-2", "lines:1-3", "lines:2-3"]
    assert names("space") == ["view"]
    assert names("terminal_compare") == ["title", "left", "right"]
    assert names("terminal_compare", title="") == ["left", "right"]
    assert names("end_card", logo=None) == ["icon", "title", "line1", "line2"]
    assert names("chapter") == ["icon", "number", "title", "subtitle"]
    assert names("chapter", number=None, icon=None, subtitle="") == ["title"]
    assert names("chapter", number="") == ["icon", "title", "subtitle"]
    assert names("levels") == ["heading", "level1", "level:One", "level2", "level:Two", "level3", "level:Three", "rate1", "rate2"]
    assert names("ranges") == ["heading", "row1", "row:One", "row2", "row:Two", "mark2", "now"]
    assert names("waterfall") == ["heading", "start", "step1", "step:Tax", "step2", "step:Benefit", "total"]
    assert names("box_plot") == ["title", "box1", "box:One", "median1", "median:One", "outliers1", "outliers:One", "box2", "box:Two", "median2", "median:Two"]
    assert names("levels", shape="pyramid", rates=False, heading="")[-1] == "level:Three"
    assert names("stats") == ["heading", "item1", "item:One", "value1", "item2", "item:Two", "value2"]
    assert names("stat") == ["icon", "value", "label", "comparison", "context"]
    assert names("stat", label="", context="", comparison=None, icon=None) == ["value"]
    assert names("comparison") == ["heading", "col1", "col:A", "col1.item1", "col1.item2", "col2", "col:B", "col2.item1"]
    assert names("comparison", heading="", verdict="V") == ["col1", "col:A", "col1.item1", "col1.item2", "col2", "col:B", "col2.item1", "verdict"]
    assert names("table") == ["title", "header", "row1", "row:a", "row2", "row:b", "col1", "col:Name", "col2", "col:N",
                              "cell1.1", "cell1.2", "cell2.1", "cell2.2", "caption"]
    assert names("timeline") == ["heading", "axis", "event1", "event:1969", "event2", "event:1981"]
    assert names("timeline", heading="")[:2] == ["axis", "event1"]
    assert names("diagram") == ["heading", "node1", "node:a", "node2", "node:b", "edge:a->b"]
    assert names("process") == ["heading", "input", "stage1", "stage:a", "stage2", "stage:b", "connector1", "token"]
    assert names("process", heading="", input="", token=False, loop=True, output="o") == ["stage1", "stage:a", "stage2", "stage:b", "connector1", "loop", "output"]
    assert names("sequence") == ["heading", "participant:a", "participant:b", "message1", "message2"]
    assert names("chat") == ["title", "message1", "message2"]
    assert names("excerpt") == ["title", "text", "mark1", "source"]
    assert names("excerpt", title="", source="") == ["text", "mark1"]
    assert names("quiz") == ["question", "option1", "option2", "explanation"]
    assert names("quiz", explanation="") == ["question", "option1", "option2"]
    assert names("icon_array") == ["title", "group1", "group:a", "group2", "group:b", "rest"]
    assert names("network") == ["heading", "layer1", "neuron1.1", "neuron1.2", "layer2", "layer:Out", "neuron2.1", "neuron2.2", "edges1"]
    assert names("iso_diagram") == ["heading", "diagram", "block1", "block:a", "block2", "block:b", "block3", "block:l1", "block4", "block:l2",
                                    "stack:s", "group:g", "edge:a->b"]
    assert names("cell") == ["title", "cell", "tissue", "nucleus", "mito", "scale_bar"]
    assert names("molecule") == ["title", "membrane", "receptor", "atp", "scale_bar"]
    assert names("pathway") == ["title", "egf", "egfr", "edge:egf->egfr", "band:extracellular", "band:plasma_membrane", "pathway"]
    assert names("cell_cycle") == ["title", "cycle", "marker", "phase:g1", "phase:s", "phase:g2", "phase:m", "phase:g0", "checkpoint:g1_s",
                                   "checkpoint:g2_m", "checkpoint:spindle", "g1_s", "g2_m", "spindle", "plot", "cyclin:d", "cyclin:e",
                                   "cyclin:a", "cyclin:b"]
    assert names("cell_cycle", mode="mitosis") == ["title", "cell", "chromosomes", "spindle", "pair1", "pair2", "caption"]
    assert names("metabolism") == ["title", "etc", "complex_iii", "cyt_c", "complex_iv", "membrane", "tally"]
    assert names("cross") == ["title", "parents", "both", "parent1", "mother", "parent2", "father", "gametes", "gametes1", "gametes2",
                              "square", "all", "row1", "row2", "col1", "col2", "cell1.1", "cell1.2", "cell2.1", "cell2.2",
                              "cells:round", "cells:wrinkled", "cells:RR", "cells:Rr", "cells:rr", "phenotypes", "class1", "class:round",
                              "class2", "class:wrinkled", "genotypes", "genotype:RR", "genotype:Rr", "genotype:rr"]
    assert names("cross", preset="hemophilia_a", parents=["X^H X^h", "X^H Y"], show="branch")[10:] == [
        "tree", "all", "cells:normal clotting, female", "cells:normal clotting, male", "cells:hemophilia A, male", "phenotypes",
        "class1", "class:normal clotting, female", "class2", "class:normal clotting, male", "class3", "class:hemophilia A, male",
        "genotypes", "genotype:X^H X^H", "genotype:X^H X^h", "genotype:X^H Y", "genotype:X^h Y"]
    assert names("pedigree") == ["title", "chart", "legend", "generation:I", "generation:II", "person:I-1", "person:I-2", "person:II-1",
                                 "proband", "affected", "carriers", "genotypes", "all", "modes", "analysis", "mode:AD", "mode:AR", "mode:XD",
                                 "mode:XR", "mode:YL", "mode:MT"]
    assert names("pedigree", individuals=["dad: male", "mum: female", "kid: male of dad + mum", "next: unknown proposed of dad + mum"],
                 mode="AD", title="")[:8] == ["chart", "legend", "generation:I", "generation:II", "person:dad", "person:I-1", "person:mum",
                                              "person:I-2"]
    assert names("linkage_map") == ["title", "chromosomes", "table", "classes", "distances", "map", "locus:b", "locus:vg",
                                    "interval:b-vg"]
    assert names("linkage_map", loci=None, counts=None, map={"y": 0, "w": 1.5, "v": 33}, chromosomes=False) == [
        "title", "map", "locus:y", "locus:w", "locus:v", "interval:y-w", "interval:y-v", "interval:w-v"]
    kgram = names("karyotype")
    assert kgram[:3] == ["title", "chromosomes", "group:A"] and "chromosome:X" in kgram and "chromosome:Y" not in kgram
    assert kgram[-4:] == ["change:1", "changes", "notation", "reading"]
    assert names("karyotype", karyotype="46,XX,t(9;22)(q34;q11.2)", bands=["9q34"], title="") == [
        "chromosomes", "chromosome:9", "chromosome:22", "change:1", "changes", "notation", "reading", "band:9q34"]
    assert names("calculation") == ["title", "table", "symbol:d", "row:d", "symbol:t", "row:t", "calc1", "calc:v", "formula1", "substitution1",
                                    "result1", "result:v", "conversion1", "symbol:v", "row:v", "calc2", "calc:w", "formula2", "substitution2",
                                    "result2", "result:w", "symbol:w"]
    assert names("orbit") == ["title", "frame", "central", "body:Earth", "orbit:Earth", "body:Comet", "readout"]
    assert names("orbit", title="", readout=False) == ["frame", "central", "body:Earth", "orbit:Earth", "body:Comet"]
    sm = names("standard_model")
    assert sm[:9] == ["title", "chart", "header", "labels", "key", "source", "caption", "particle:u", "particle:up"]
    assert sm[-6:] == ["group:scalar_bosons", "group:bosons", "row:up_type", "row:down_type", "row:charged_leptons", "row:neutrinos"]
    assert names("standard_model", title="", caption="", key=False, source=False)[:3] == ["chart", "header", "labels"]
    assert names("feynman") == ["title", "caption", "process", "diagram", "time_axis", "line:mu", "line:nu_mu", "line:W", "line:e", "line:nu_e",
                                "vertex:v1", "vertex:v2"]
    assert names("feynman", title="", caption="", process=False, time_axis=False, preset="pion_decay")[:2] == ["diagram", "line:u"]
    assert names("feynman", preset="pion_decay")[-1] == "hadron:pi+"
    assert names("kinematics") == ["title", "caption", "process", "panel:rest", "panel:lab", "arrow:1", "arrow:2", "arrow:mu+", "arrow:nu_mu", "sum", "values"]
    assert names("kinematics", title="", caption="", process=False, frames="rest", sum=False, values=False, momentum=None,
                 decay=None, particles=[{"particle": "gamma", "momentum": "1 GeV/c"}, {"particle": "gamma", "momentum": "1 GeV/c", "angle": 120}]) == [
        "panel:rest", "arrow:1", "arrow:2"]
    layers = ["layer:tracker", "layer:solenoid", "layer:ecal", "layer:hcal", "layer:iron", "layer:muon"]
    assert names("detector") == ["title", "caption", "detector", *layers, "layers", "tracks", "ecal", "hcal", "muon_hits", "missing_pt", "readout",
                                 "legend", "label", "particle:1", "particle:2", "particle:mu+", "jet:1"]
    assert names("detector", title="", caption="", layers=False, readout=False, legend=False, label="",
                 event={"preset": "z_to_mumu", "seed": 3})[-5:] == ["particle:1", "particle:2", "particle:mu-", "particle:mu+", "soft"]
    assert names("pie") == ["title", "slice1", "slice:a", "slice2", "slice:b", "center", "legend"]
    assert names("pie", title="", donut=False, legend=None) == ["slice1", "slice:a", "slice2", "slice:b"]
    assert names("heatmap") == ["title", "legend", "row1", "row:a", "row2", "row:b", "col1", "col:x", "col2", "col:y",
                                "cell1.1", "cell1.2", "cell2.1", "cell2.2"]
    assert names("heatmap", title="", legend=False, rows=[], columns=[]) == ["row1", "row2", "col1", "col2", "cell1.1", "cell1.2", "cell2.1", "cell2.2"]
    assert names("map") == ["title", "map", "legend", "country:FRA", "country:FR", "country:France", "country:DEU", "country:DE", "country:Germany",
                            "country:ESP", "country:ES", "country:Spain", "country:ITA", "country:IT", "country:Italy", "pin1", "pin:Paris", "arc1", "step1", "step2"]
    assert names("map", title="", values={}, countries=[], steps=[["CYN"]]) == ["map", "country:CYN", "country:N. Cyprus", "step1"]
    assert names("table", title="", caption="", header=[]) == ["row1", "row:a", "row2", "row:b", "col1", "col2",
                                                               "cell1.1", "cell1.2", "cell2.1", "cell2.2"]


def test_equation_terms_must_occur_in_a_step() -> None:
    extensions.load_builtins()
    cls = registry.get("equation").cls
    with pytest.raises(Exception, match="terms: '3c' is not part of any step"):
        cls.validate_params({"latex": "a + b", "terms": ["3c"]})


def test_code_lines_of_a_file_are_counted_in_the_project(make_project) -> None:
    root = make_project(minimal_config(scenes=[{
        "id": "c", "type": "code", "params": {"path": "assets/x.py"},
        "beats": beats([{"zoom": "lines:2-3"}], [{"highlight": "line4"}]),
    }]))
    write_files(root, {"assets/x.py": "a = 1\nb = 2\nc = 3\n"})
    problems = project_problems(Project.load(root))
    assert [p.location for p in problems] == ["scenes[0].beats[1].actions[0].target"]
    assert "unknown target 'line4' for scene type 'code'" in problems[0].message


@pytest.mark.render
@pytest.mark.parametrize("kind", sorted(SAMPLES))
@pytest.mark.slow
def test_builtin_scenes_register_their_target_names(kind: str, make_project, media: Path) -> None:
    """What ``construct`` registers is what ``target_names`` promised, and every target ends up
    on screen (the scene reveals all of them in its steps)."""
    if kind == "3d":
        pytest.importorskip("playwright.sync_api")   # drawn in Playwright's Chromium (tests/test_scene_3d.py)
    if kind in ("web", "space"):
        pytest.importorskip("playwright.sync_api")   # drawn in Playwright's Chromium (tests/test_scene_web.py)
    project = load(make_project, [{"id": "s", "type": kind, "params": SAMPLES[kind], "beats": beats(None, None)}])
    if kind == "web":   # the page the sample names
        (project.root / "extensions").mkdir(exist_ok=True)
        (project.root / SAMPLES["web"]["page"]).write_text("<p>A page</p>", encoding="utf-8")
    scene = render(project, "s", media)
    registered = sorted({n for t in scene.targets for n in t.names})   # a term: name per step that has the term
    assert registered == sorted(type(scene).target_names(scene.params))
    hidden = [t.name for t in scene.targets if not scene.is_shown(t)]
    expected = {"equation": ["step1"],                                  # an equation step morphs into the next
                "code_morph": ["version1", "version1.line1"],           # version 1 morphed into version 2
                "equation_derivation": ["term:c", "term:a"],            # term: means the current step's part
                "crispr": ["pam", "protospacer", "cas9", "sgrna", "cut"],   # the complex leaves when the break is repaired
                "calculation": ["formula1", "substitution1", "result1", "conversion1", "calc1"]}   # its result moved to the table
    assert hidden == expected.get(kind, [])


@pytest.mark.render
@pytest.mark.parametrize(
    ("kind", "target"),
    [("title", "authors"), ("quote", ["author", "source"]), ("excerpt", "mark1"), ("end_card", "line*"), ("icon_grid", "item2"),
     ("line_chart", "series2"), ("image", "label1"), ("photos", "item2"), ("code", "line3"), ("code_walkthrough", "note2"), ("terminal", "output2"), ("function_plot", ["function2", "dot1", "area1", "point1", "vector1", "brace1"]), ("number_line", ["point2", "interval1", "jump1"]),
     ("chapter", "subtitle"), ("stat", ["comparison", "context"]), ("stats", ["value1", "item2"]), ("levels", ["level3", "rate2"]), ("ranges", "row2"), ("waterfall", ["step2", "total"]), ("comparison", "col2"), ("table", "row2"), ("timeline", "event2"),
     ("diagram", "edge:a->b"), ("sequence", "message2"), ("chat", "message2"), ("network", ["layer2", "edges1"]), ("scatter", ["series2", "trend"]), ("histogram", ["mean", "median", "compare"]), ("box_plot", "box2"),
     ("pie", "slice2"), ("icon_array", "group2"), ("heatmap", "row2"), ("equation_derivation", "note2"),
     ("screenshot", "step2"), ("video_clip", "step2"), ("map", "step2")],   # process: its token still moves (test_process_network); quiz: its last beat marks the answer (test_quiz); text_card: its last step undims the sentences (test_text_card); image_compare: its divider still moves (test_image_compare)
)
@pytest.mark.slow
def test_early_reveal_is_not_repeated_by_the_scene(kind: str, target: str | list[str], make_project, media: Path) -> None:
    project = load(make_project, [{"id": "s", "type": kind, "params": SAMPLES[kind], "beats": beats([{"reveal": target}], None)}])
    scene = render(project, "s", media)
    assert all(scene.is_shown(t) for t in scene.find_targets(target if isinstance(target, str) else target[0]))
    assert plays(scene, "s_b2") == []   # the step meant for it found it on screen
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)


# ----- zoom -------------------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.render
def test_zoom_moves_the_camera_in_and_back_by_the_beat_end(make_project, media: Path) -> None:
    acts = beats(
        [{"zoom": "item1", "scale": 2}],                     # back by the end of this beat
        [{"zoom": "item2", "until": "s_b4", "at": 0.2}],     # back by the end of beat 3
        None,
        None,
        words="one two three four five six seven eight nine ten eleven twelve",
    )
    project = load(make_project, [{"id": "s", "type": "bullets", "params": BULLETS, "beats": acts}])
    scene = render(project, "s", media)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    assert [len(camera_moves(scene, b.id)) for b in scene.beats] == [2, 1, 1, 0]
    for beat in ("s_b1", "s_b3"):
        back = camera_moves(scene, beat)[-1]
        assert back.end == pytest.approx(beat_end(scene, beat), abs=1.5 / FPS) and back.requested is None
    frame = scene.camera.frame
    assert frame.width == pytest.approx(scene.frame_width) and np.allclose(frame.get_center(), 0, atol=1e-6)
    assert frame not in scene.mobjects   # a camera move does not leave the frame in the scene


@pytest.mark.slow
@pytest.mark.render
def test_two_zooms_in_one_beat_come_back_in_one_move(make_project, media: Path) -> None:
    acts = [{"text": " ".join(["word"] * 24), "actions": [
        {"zoom": "image", "area": [0.1, 0.1, 0.4, 0.4], "at": 0.3}, {"zoom": "image", "area": [0.7, 0.7, 0.2, 0.2], "at": 0.55},
    ]}]
    project = load(make_project, [{"id": "s", "type": "image", "params": {"path": "assets/pic.png"}, "beats": acts}])
    scene = render(project, "s", media)
    moves, frame = camera_moves(scene, "s_b1"), scene.camera.frame
    assert len(moves) == 3 and moves[-1].requested is None      # in, on to the next, and back at its own pace
    assert moves[-1].end == pytest.approx(beat_end(scene, "s_b1"), abs=1.5 / FPS)
    assert frame.width == pytest.approx(scene.frame_width) and np.allclose(frame.get_center(), 0, atol=1e-6)


@pytest.mark.render
@pytest.mark.slow
def test_zoom_framing_and_a_short_beat(make_project, media: Path) -> None:
    acts = [{"text": " ".join(["word"] * 16), "actions": [{"zoom": "bar1", "padding": 0.3}]}]
    short = [{"text": "one two three four five six", "actions": [{"zoom": "bar1", "at": 0.5}]}]
    project = load(make_project, [
        {"id": "c", "type": "bar_chart", "params": {**BARS, "values": [0.4, 1.1, 1.3]}, "beats": acts},
        {"id": "q", "type": "bar_chart", "params": BARS, "beats": short},
    ])
    scene = render(project, "c", media)
    zoom_in, zoom_out = camera_moves(scene, "c_b1")
    assert zoom_in.end <= zoom_out.start + 1e-6 and zoom_in.requested is None and zoom_out.requested is None
    # the bar grows for most of a short beat: the zoom and its way back share what is left
    hurried = render(project, "q", media)
    moves = camera_moves(hurried, "q_b1")
    assert len(moves) == 2 and all(m.requested == 1.0 for m in moves)
    assert moves[-1].end <= beat_end(hurried, "q_b1") + 1e-6
    assert float(hurried.renderer.time) == pytest.approx(beat_total(hurried), abs=1.5 / FPS)


class ZoomScene:
    """What the action runner and ``zoom`` / ``shot`` need of a scene, nothing drawn: 10 s beats
    ``b1``, ``b2``... and small targets named by their x (``2``: at x = 2)."""

    frame_width, frame_height = 16.0, 9.0
    target_patterns = ()
    mid_still_actions: frozenset[str] = frozenset()
    capture = camera_shot = shot_home = camera_following = None
    spec = SimpleNamespace(id="s", type="stub")

    def __init__(self, beats: list[list[dict[str, Any]]]) -> None:
        from manim import MovingCamera, Square

        self.renderer = SimpleNamespace(time=0.0)
        self.camera = MovingCamera()
        self.beats = [SimpleNamespace(id=f"b{k + 1}") for k in range(len(beats))]
        self.targets = [actions.Target((str(x),), Square(0.5).move_to([x, 0, 0])) for x in range(-3, 4)]
        self.targets.append(actions.Target(("wall",), Square(20)))
        self.moves: list[tuple[float, float, float]] = []   # start and run time (s), magnification reached
        uses = []
        for beat, written in zip(self.beats, beats):
            for raw in written:
                config = ActionConfig.model_validate(raw).resolved(registry.action_names())
                kind = registry.find_action(config.action)
                uses.append(actions.ActionUse(beat.id, "", config, kind, kind.cls(kind.cls.Options(**config.options), config)))
        self.runner = actions.ActionRunner(self, uses)  # type: ignore[arg-type]

    def views(self) -> list[tuple[float, float]]:
        """Play every beat: the view at the end of each, as (magnification, x)."""
        found = []
        for beat in self.beats:
            self.runner.start_beat(beat.id, 10.0, 0.0)
            self.runner.wait(100)
            self.runner.end_beat()
            found.append((self.magnification(), round(float(self.camera.frame.get_x()), 3)))
        return found

    def magnification(self) -> float:
        return round(self.frame_width / self.camera.frame.width, 3)

    def play(self, *animations: Any, run_time: float) -> None:
        self._apply_now(animations)
        self.moves.append((round(self.renderer.time, 3), run_time, self.magnification()))
        self.renderer.time += run_time

    def _apply_now(self, animations: Any) -> None:
        for animation in animations:
            animation.begin()
            animation.finish()

    def _wait_frames(self, frames: int) -> None:
        self.renderer.time += frames / 10

    def find_targets(self, pattern: str) -> list[Any]:
        return [t for t in self.targets if pattern in t.names]

    def is_shown(self, target: Any) -> bool:
        return True

    def on_screen_parts(self, target: Any) -> list[Any]:
        return [target.mobject]

    def get_mobject_family_members(self) -> list[Any]:
        return [t.mobject for t in self.targets]

    def camera_bounds(self) -> tuple[float, float, float, float]:
        return (-8.0, 8.0, -4.5, 4.5)

    def action_uses(self, name: str) -> list[Any]:
        return [u.action for u in self.runner.uses if u.kind.name == name]

    def shot_framing(self, kind: str, names: list[str]) -> tuple[Any, Any]:
        return SimpleNamespace(scale=1.25, center_x=1.0, center_y=0.0), SimpleNamespace(subjects=[], near=None, layout=lambda: {"kind": kind})

    def auto_sfx(self, *args: Any) -> None: ...

    action_foley = action_motion_effects = shot_clear = follow_with_camera = auto_sfx


WIDE = (1.0, 0.0)


def zoom_to(x: int | str, scale: float | None, at: float = 0.0, **more: Any) -> dict[str, Any]:
    return {"zoom": str(x), "at": at, **({} if scale is None else {"scale": scale}), **more}


@pytest.mark.parametrize(
    ("beats", "views", "returns"),
    [
        # one beat: one move back, at its own pace
        ([[zoom_to(1, 2, 0.1), zoom_to(2, 4, 0.5)]], [WIDE], [(9.0, 1.0, 1.0)]),
        ([[zoom_to(1, 2, 0.1), zoom_to(2, 4, 0.3), zoom_to(3, 3, 0.6)]], [WIDE], [(9.0, 1.0, 1.0)]),
        ([[zoom_to(2, 4, 0.5), zoom_to(1, 2, 0.1)]], [WIDE], [(9.0, 1.0, 1.0)]),   # written in another order than played
        ([[zoom_to(1, 2, cut=True), zoom_to(2, 4, 0.5, cut=True)]], [WIDE], [(9.0, 1.0, 1.0)]),
        ([[zoom_to(1, 2, cut=True), zoom_to(2, 4, cut=True)]], [WIDE], [(9.0, 1.0, 1.0)]),   # both open the scene
        ([[zoom_to("wall", None, 0.1), zoom_to(2, 4, 0.5)]], [WIDE], [(9.0, 1.0, 1.0)]),   # the first did not move the camera
        ([[zoom_to(1, 2, 0.1), zoom_to("wall", None, 0.5, hold=True)]], [WIDE], [(9.0, 1.0, 1.0)]),   # nor the second here
        ([[zoom_to(1, 2, 0.1), zoom_to("wall", None, 0.5)]], [WIDE], [(9.0, 1.0, 1.0)]),
        ([[zoom_to(1, 2, 0.1, until="b3"), zoom_to("wall", None, 0.5)], [], []], [(2.0, 1.0), WIDE, WIDE], [(19.0, 1.0, 1.0)]),
        # a short zoom inside a longer one: back to the longer one's view
        ([[zoom_to(1, 2, 0.1, until="b3")], [zoom_to(2, 4, 0.1, until="b3")], []], [(2.0, 1.0), WIDE, WIDE], [(19.0, 1.0, 1.0)]),
        ([[zoom_to(1, 2, 0.1, until="b3"), zoom_to(2, 4, 0.5)], [], []], [(2.0, 1.0), WIDE, WIDE], [(9.0, 1.0, 2.0), (19.0, 1.0, 1.0)]),
        # the later one ends later: only that one goes back
        ([[zoom_to(1, 2, 0.1), zoom_to(2, 4, 0.5, until="b3")], [], []], [(4.0, 2.0), WIDE, WIDE], [(19.0, 1.0, 1.0)]),
        # longer, inner, then one that ends between them, and one that outlasts both
        ([[zoom_to(1, 2, 0.1, until="b4"), zoom_to(2, 4, 0.3), zoom_to(3, 3, 0.6, until="b3")], [], [], []],
         [(3.0, 3.0), (2.0, 1.0), WIDE, WIDE], [(19.0, 1.0, 2.0), (29.0, 1.0, 1.0)]),
        ([[zoom_to(1, 2, 0.1, until="b3"), zoom_to(2, 4, 0.3), zoom_to(3, 3, 0.6, until="b4")], [], [], []],
         [(3.0, 3.0), (3.0, 3.0), WIDE, WIDE], [(29.0, 1.0, 1.0)]),
        # hold: the camera stays on it, and a later zoom goes back to it
        ([[zoom_to(1, 2, 0.1), zoom_to(2, 4, 0.5, hold=True)], []], [(4.0, 2.0), (4.0, 2.0)], []),
        ([[zoom_to(1, 2, 0.1, hold=True), zoom_to(2, 4, 0.5)], []], [(2.0, 1.0), (2.0, 1.0)], [(9.0, 1.0, 2.0)]),
    ],
)
def test_zooms_that_overlap_go_back_to_the_view_before_the_first(
    beats: list[list[dict[str, Any]]], views: list[tuple[float, float]], returns: list[tuple[float, float, float]],
) -> None:
    from manim import tempconfig

    extensions.load_builtins()
    with tempconfig({"frame_width": 16.0, "frame_height": 9.0, "frame_rate": 10}):
        scene = ZoomScene(beats)
        assert scene.views() == views
    assert [move for move in scene.moves if move[0] % 10 == 9] == returns


def test_a_shot_between_two_zooms_keeps_the_camera_at_the_beats_end() -> None:
    from manim import tempconfig

    extensions.load_builtins()
    with tempconfig({"frame_width": 16.0, "frame_height": 9.0, "frame_rate": 10}):
        scene = ZoomScene([[zoom_to(1, 2, 0.1), {"action": "shot", "kind": "wide", "at": 0.3}, zoom_to(2, 4, 0.5)], [{"action": "shot", "at": 0}]])
        assert scene.views() == [(1.25, 1.0), WIDE]


def test_zoom_fits_the_target_and_stays_inside_the_frame(caplog: pytest.LogCaptureFixture) -> None:
    """The geometry of ``zoom`` without rendering: a fake scene with a camera frame."""
    from manim import ImageMobject, MovingCamera, Square, tempconfig

    extensions.load_builtins()
    zoom_cls = registry.find_action("zoom").cls
    with tempconfig({"pixel_width": 160, "pixel_height": 90, "frame_width": 8 * 16 / 9, "frame_height": 8.0}):
        camera = MovingCamera()

        class FakeScene:
            frame_width, frame_height = 8 * 16 / 9, 8.0
            spec = type("Spec", (), {"id": "s"})()
            project = SimpleNamespace(config=SimpleNamespace(format=SimpleNamespace(width=1920)))
            zooms: list[Any] = []

            def action_uses(self, name: str) -> list[Any]:
                return self.zooms

            def __init__(self) -> None:
                self.camera = camera

            def on_screen_parts(self, target: Any) -> list[Any]:
                return [target.mobject]

            def camera_bounds(self) -> tuple[float, float, float, float]:
                return (-self.frame_width / 2, self.frame_width / 2, -self.frame_height / 2, self.frame_height / 2)

        def end_frame(mob: Any, **options: Any) -> tuple[float, np.ndarray]:
            act = zoom_cls(zoom_cls.Options(**options), None)  # type: ignore[arg-type]
            anims = act.apply(FakeScene(), [actions.Target(("t",), mob)])  # type: ignore[arg-type]
            if not anims:
                return camera.frame.width, camera.frame.get_center()
            return anims[0].target_mobject.width, anims[0].target_mobject.get_center()

        width, center = end_frame(Square(1).move_to([6, 3.5, 0]))         # small, near a corner
        assert width == pytest.approx(16 / 9 * 8 / 3)                       # max_scale 3
        assert center[0] + width / 2 == pytest.approx(8 * 16 / 9 / 2)        # pushed back inside
        assert center[1] + width * 9 / 16 / 2 == pytest.approx(4.0)
        width, _ = end_frame(Square(2), padding=0.25)
        assert width == pytest.approx(8 * 16 / 9 / (0.5 * 8 / 2))            # the square's height fits
        width, _ = end_frame(Square(2), scale=5)
        assert width == pytest.approx(8 * 16 / 9 / 5)

        # area: a part of the target's picture (6 units high, 12 wide, its middle at x = 1)
        full = 8 * 16 / 9
        picture = ImageMobject(np.zeros((2500, 5000, 4), dtype=np.uint8))
        picture.stretch_to_fit_height(6).stretch_to_fit_width(12).move_to([1, 0, 0])

        def tour(cut: bool = True, **options: Any) -> tuple[Any, tuple[float, float, float]]:
            act = zoom_cls(zoom_cls.Options(cut=cut, **options), ActionConfig.model_validate({"action": "zoom", "target": "t"}))
            act.apply(FakeScene(), [actions.Target(("t",), picture)])  # type: ignore[arg-type]
            return act, (camera.frame.width, *camera.frame.get_center()[:2])

        with caplog.at_level(logging.WARNING, logger="vidgen"):
            _, first = tour(area=[0.5, 0.25, 0.25, 0.1])
            assert first == pytest.approx((3 / 0.7, 2.5, 1.2))              # its width fits with the padding
            assert tour(area=[2500, 625, 1250, 250], units="px")[1] == pytest.approx(first)
            assert tour(area=[0.5, 0.25, 0.25, 0.1], scale=2)[1] == pytest.approx((full / 2, 2.5, 1.2))
            assert tour(area=[0.5, 0.25], scale=4)[1] == pytest.approx((full / 4, 1, 1.5))
            assert "too few pixels" not in caplog.text                       # the last: 1.3 px each
            assert tour(area=[0.5, 0.5, 0.01, 0.01])[1][0] == pytest.approx(full / 8)
            assert "each is drawn 2.6 pixels wide" in caplog.text
            _, (width, x, y) = tour(area=[0.97, 0, 0.03, 0.03])              # the picture's corner, at the edge of the frame
            assert width == pytest.approx(full / 8) and (x, y) == pytest.approx((full / 2 - width / 2, 2.91))

            act, whole = tour(area=[0, 0, 1, 1])
            assert whole == pytest.approx((full, 0, 0)) and act.revert(FakeScene(), []) == []   # it stays there
            act, _ = tour(area=[0.5, 0.25, 0.25, 0.1])
            assert tour(area=[0.1, 0, 0.85, 0.9])[1] == pytest.approx((full, 0, 0))   # too large to look closer
            assert act.revert(FakeScene(), []) == []                         # the camera is where it was before
            first_stop, _ = tour(area=[0.5, 0.25, 0.25, 0.1])
            second_stop, _ = tour(area=[0.1, 0.1, 0.1, 0.1])
            FakeScene.zooms = [first_stop, second_stop]
            tour(area=[0, 0, 1, 1])
            assert second_stop.revert(FakeScene(), []) == []                 # not back to the first stop
            assert "already shows the full view" not in caplog.text
            tour(area=[0, 0, 1, 1])
            assert "already shows the full view" in caplog.text

        with pytest.raises(VidgenError, match=r"not inside the picture \(5000 x 2500 pixels\)"):
            tour(area=[4900, 0, 200, 100], units="px")
        picture.scale_to_fit_height(16)   # fit: cover, twice as high as the frame
        assert "outside the frame" not in caplog.text
        with caplog.at_level(logging.WARNING, logger="vidgen"):
            tour(area=[0.5, 0.3, 0.05, 0.05])
            assert "outside the frame" not in caplog.text
            tour(area=[0.5, 0.1, 0.05, 0.05])
            assert "zoom on t: the area lies outside the frame" in caplog.text
        picture = Square(2)
        assert tour(area=[0, 0, 0.5, 0.5])[1][1:] == pytest.approx((-0.5, 0.5))   # a part of the target's box
        with pytest.raises(VidgenError, match="needs a target with a picture made of pixels"):
            tour(area=[0, 0, 1, 1], units="px")


def test_zoom_area_options_and_a_moving_picture(make_project) -> None:
    extensions.load_builtins()
    zoom_cls = registry.find_action("zoom").cls
    bad = [
        ({"area": [0.1, 0.2, 0.3]}, r"\[x, y, w, h\] or \[x, y\]"),
        ({"area": [0.8, 0.2, 0.3, 0.1]}, "does not fit in 0-1"),
        ({"area": [0.8, 0.2]}, "needs scale"),
        ({"area": [0, 0, 1, 1], "x": [1, 2]}, "not both"),
        ({"units": "px"}, "only with an area"),
    ]
    for raw, message in bad:
        with pytest.raises(ValidationError, match=message):
            zoom_cls.Options(**raw)
    assert [zoom_cls(zoom_cls.Options(**o), None).is_temporary() for o in ({}, {"hold": True}, {"hold": True, "x": [1, 2]})] == [True, False, True]
    acts = beats([{"zoom": "image", "area": [0, 0, 0.5, 0.5]}])
    scenes = [{"id": "p", "type": "image", "params": {"path": "assets/pic.png", "ken_burns": True}, "beats": acts}]
    problems = [(p.location, p.message) for p in project_problems(load(make_project, scenes))]
    assert [(where, "ken_burns" in text) for where, text in problems] == [("scenes[0].beats[0].actions[0].area", True)]


@pytest.mark.slow
@pytest.mark.render
def test_a_tour_of_a_picture_holds_every_stop(make_project, media: Path) -> None:
    """Two held areas in one beat: no way back is planned, so neither move is shortened."""
    acts = [{"text": " ".join(["word"] * 14), "actions": [
        {"zoom": "image", "area": [0.1, 0.1, 0.2, 0.2], "hold": True, "at": 0.4},
        {"zoom": "image", "area": [0.7, 0.7, 0.2, 0.2], "hold": True, "at": 0.65},
    ]}]
    project = load(make_project, [{"id": "s", "type": "image", "params": {"path": "assets/pic.png"}, "beats": [*acts, {"text": "One two three four."}]}])
    scene = render(project, "s", media)
    moves = camera_moves(scene, "s_b1")
    assert len(moves) == 2 and all(m.requested is None for m in moves) and not camera_moves(scene, "s_b2")
    assert "display_image_mobject" in vars(scene.renderer.camera)   # drawn only where it shows (picture_drawing)
    picture, frame = scene.find_targets("image")[0].mobject, scene.camera.frame
    assert frame.width < scene.frame_width / 2
    assert frame.get_x() == pytest.approx(picture.get_left()[0] + 0.8 * picture.width, abs=0.01)
    assert frame.get_y() == pytest.approx(picture.get_top()[1] - 0.8 * picture.height, abs=0.01)


def test_zoom_on_a_target_that_fills_the_frame_warns(caplog: pytest.LogCaptureFixture) -> None:
    from manim import MovingCamera, Rectangle, tempconfig

    extensions.load_builtins()
    zoom_cls = registry.find_action("zoom").cls
    with tempconfig({"pixel_width": 160, "pixel_height": 90, "frame_width": 8 * 16 / 9, "frame_height": 8.0}):
        scene = type("S", (), {"frame_width": 8 * 16 / 9, "frame_height": 8.0, "camera": MovingCamera(),
                               "spec": type("Spec", (), {"id": "s"})(), "on_screen_parts": lambda self, t: [t.mobject],
                               "camera_bounds": lambda self: (-8 * 16 / 9 / 2, 8 * 16 / 9 / 2, -4.0, 4.0)})()
        act = zoom_cls(zoom_cls.Options(), None)  # type: ignore[arg-type]
        with caplog.at_level(logging.WARNING, logger="vidgen"):
            assert act.apply(scene, [actions.Target(("big",), Rectangle(width=12, height=7))]) == []
        assert "zoom on big: the targets already fill the frame" in caplog.text
        assert act.revert(scene, []) == []   # the camera never moved: nothing to undo


def test_lint_skips_frame_edges_while_zoomed() -> None:
    from test_lint import layout, text

    cut = text("t", [1800, 500, 2000, 540])
    margin = text("m", [40, 500, 400, 540])
    for zoom, found in ((1.0, 1), (2.0, 0)):
        frame = {"beat": "b", "k": 1, "n": 1, "time": 1.0, "camera": {"zoom": zoom}}
        for rule, obj in (("off_frame", cut), ("safe_area", margin)):
            ctx = StillContext(layout(), frame, [obj])
            assert len(list(RULES[rule].check(ctx, getattr(LintRules(), rule)))) == found
    assert not StillContext(layout(), {"camera": {}}).zoomed


# ----- transform --------------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.render
def test_transform_replaces_a_target_with_a_hidden_one(make_project, media: Path, caplog: pytest.LogCaptureFixture) -> None:
    acts = beats(None, [{"transform": "item1", "into": "item4", "at": 0.3}], [{"transform": "item2", "into": "item4"}], None)
    project = load(make_project, [{"id": "s", "type": "bullets", "params": BULLETS, "beats": acts}])
    with caplog.at_level(logging.WARNING, logger="vidgen"):
        scene = render(project, "s", media)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    assert plays(scene, "s_b2")[-1][0].startswith("TransformMatchingShapes")   # text rows: matching glyphs
    assert not scene.is_shown("item1") and scene.is_shown("item4")
    # item4 already on screen: item2 fades out into its place (warning); beat 4 reveals nothing
    assert plays(scene, "s_b3")[-1] == ("FadeOut",) and "already on screen" in caplog.text
    assert not scene.is_shown("item2") and plays(scene, "s_b4") == []


@pytest.mark.render
@pytest.mark.parametrize(("style", "name"), [("replace", "ReplacementTransform"), ("fade", "FadeTransform"), ("tex", "TransformMatchingShapes")])
@pytest.mark.slow
def test_transform_styles(style: str, name: str, make_project, media: Path) -> None:
    acts = beats([{"transform": "bar1", "into": "bar3", "style": style}])
    project = load(make_project, [{"id": "c", "type": "bar_chart", "params": {**BARS, "reveal": "per_beat"}, "beats": acts}])
    scene = render(project, "c", media)
    assert plays(scene, "c_b1")[-1][0].split("(")[0] == name   # tex needs formulas: matching shapes instead
    assert scene.is_shown("bar3") and not scene.is_shown("bar1")


@pytest.mark.slow
def test_transform_into_is_checked(make_project) -> None:
    scenes = [{"id": "s", "type": "bullets", "params": BULLETS, "beats": beats([{"transform": "item1", "into": "item9"}, {"transform": "item1"}])}]  # one beat, two actions
    problems = {p.location: p.message for p in project_problems(project_with(make_project, scenes))}
    assert "unknown target 'item9' for scene type 'bullets'" in problems["scenes[0].beats[0].actions[0].into"]
    assert "Field required" in problems["scenes[0].beats[0].actions[1].into"]
    with registry.isolated():
        extensions.load_builtins()
        doc = schema.config_schema(registry.all(), [Theme()])
    shorthand = next(s for s in doc["$defs"]["ActionShorthand"]["anyOf"] if s["title"] == "transform (shorthand)")
    assert shorthand["required"] == ["transform", "into"]


@pytest.mark.render
@pytest.mark.slow
def test_example_minimal_math_transform_and_zoom(media: Path) -> None:
    project = Project.load(ROOT / "examples" / "minimal")
    scene = render(project, "math", media)
    # beat 2: the scene's own morph, then the action's; beat 3's own morph is skipped
    assert [p[0].split("(")[0] for p in plays(scene, "math_b2")] == ["TransformMatchingShapes"] * 2
    assert plays(scene, "math_b3") == [("MoveCamera",), ("MoveCamera",)]
    assert scene.is_shown("step3") and not scene.is_shown("step2")
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)


def test_a_term_still_in_the_equation_is_not_reported_as_left(make_project, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    params = {"latex": ["x + a", "x + b"], "terms": ["x", "a"]}
    project = load(make_project, [{"id": "s", "type": "equation", "params": params, "beats": beats([{"highlight": "term:*"}])}])
    with caplog.at_level(logging.WARNING, logger="vidgen"), frame((160, 90), tmp_path):
        scene = laid_out(project, "s")
        for step in ("step1", "step2"):
            scene.settle_steps([scene.entrance(step)])
        (use,) = apply_beat_actions(scene, "s_b1")
    assert [t.name for t in use.targets] == ["term:x"] and "term:a left the screen earlier" in caplog.text


# ----- dim, highlight, images, outline ----------------------------------------------------------


@pytest.mark.render
@pytest.mark.slow
def test_dimming_never_compounds_and_highlight_undims(make_project, media: Path) -> None:
    params = {**BULLETS, "dim_previous": True}
    project = load(make_project, [
        {"id": "a", "type": "bullets", "params": params, "beats": beats([{"dim": "item1", "at": 0.5}], None, None)},
        {"id": "b", "type": "bullets", "params": params, "beats": beats([{"dim": "item1"}], [{"highlight": "item1", "until": "b_b3"}], None)},
        {"id": "c", "type": "bullets", "params": params, "beats": beats([{"dim": "item1"}], [{"highlight": "item1"}])},
    ])
    a = render(project, "a", media)
    rows = {t.name: t.mobject for t in a.targets}
    assert alpha(rows["item1"][-1]) == pytest.approx(0.45, abs=0.01)   # dim + dim_previous: still 0.45
    assert alpha(rows["item2"][-1]) == pytest.approx(0.45, abs=0.01)
    b = render(project, "b", media)
    item1 = next(t.mobject for t in b.targets if t.name == "item1")
    assert alpha(item1[-1]) == pytest.approx(0.45, abs=0.01) and rgb(item1[-1]) == color_of(b.theme, "text")
    c = render(project, "c", media)
    item1 = next(t.mobject for t in c.targets if t.name == "item1")
    assert alpha(item1[-1]) == pytest.approx(1.0) and rgb(item1[-1]) == color_of(c.theme, "highlight")


@pytest.mark.render
def test_images_are_dimmed_and_tinted(make_project, media: Path) -> None:
    project = load(make_project, [
        {"id": "d", "type": "image", "params": {"path": "assets/pic.png"}, "beats": beats([{"dim": "image", "opacity": 0.5}])},
        {"id": "h", "type": "image", "params": {"path": "assets/pic.png"}, "beats": beats([{"dim": "image", "until": "h_b2"}], [{"highlight": "image"}])},
    ])
    dimmed = render(project, "d", media)
    pixels = dimmed.targets[0].mobject.pixel_array
    assert int(pixels[..., 3].max()) == pytest.approx(128, abs=1) and tuple(pixels[0, 0, :3]) == (40, 120, 200)
    tinted = render(project, "h", media)
    pixels = tinted.targets[0].mobject.pixel_array
    assert int(pixels[..., 3].max()) == 255   # dim undone at beat 2
    assert tuple(pixels[0, 0, :3]) != (40, 120, 200) and int(pixels[0, 0, 0]) > 40   # tinted towards the highlight colour


@pytest.mark.slow
@pytest.mark.render
def test_bar_box_sits_on_the_axis(make_project, media: Path) -> None:
    acts = beats([{"highlight": "bar*", "style": "box"}])
    params = {**BARS, "values": [0.4, -1.1, 9.8]}
    project = load(make_project, [{"id": "c", "type": "bar_chart", "params": params, "beats": acts}])
    scene = render(project, "c", media)
    boxes = [m for m in scene.mobjects if type(m).__name__ == "SurroundingRectangle"]
    assert len(boxes) == 3
    bars = [t.mobject[0] for t in scene.targets if t.name.startswith("bar")]
    up, down, tall = bars
    axis = up.get_bottom()[1]
    assert boxes[0].get_bottom()[1] > axis and boxes[2].get_bottom()[1] > axis     # above the axis
    assert boxes[1].get_top()[1] < down.get_top()[1] == pytest.approx(axis)       # a negative bar: below it
    assert boxes[2].get_top()[1] > tall.get_top()[1]                              # the value label is inside


# ----- framework --------------------------------------------------------------------------------


def test_temporary_and_target_option_checks() -> None:
    class NotReversible(actions.Action):
        temporary = True

        def apply(self, scene, targets):  # type: ignore[no-untyped-def]
            return []

    class BadOption(actions.Action):
        target_options = ("into",)

        def apply(self, scene, targets):  # type: ignore[no-untyped-def]
            return []

    with pytest.raises(VidgenError, match="temporary actions must be reversible"):
        actions.check_action_class("x", NotReversible)
    with pytest.raises(VidgenError, match="target_options into are not fields of its Options"):
        actions.check_action_class("x", BadOption)


def test_list_scenes_json_describes_temporary_and_target_options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["list-scenes"]) == 0
    assert re.search(r"^zoom +builtin +\(run_time 1 s, until, undone by the beat's end\)$", capsys.readouterr().out, flags=re.M)
    assert main(["list-scenes", "--json"]) == 0
    acts = {a["name"]: a for a in json.loads(capsys.readouterr().out)["actions"]}
    assert (acts["zoom"]["temporary"], acts["zoom"]["target_options"]) == (True, [])
    assert (acts["transform"]["temporary"], acts["transform"]["target_options"]) == (False, ["into"])
    documented("temporary", "target_options")


def test_a_type_without_targets_rejects_actions(make_project) -> None:
    root = make_project(minimal_config(scenes=[{"id": "p", "type": "plain", "beats": beats([{"dim": "x"}])}]))
    write_files(root, {"extensions/plain.py": '''
        from vidgen.api import *


        @scene("plain")
        class Plain(NarratedScene):
            def construct(self):
                for _ in self.timeline():
                    pass
    '''})
    (problem,) = project_problems(Project.load(root))
    assert problem.message.startswith("scene type 'plain' has no action targets (types with targets: 3d, bar_chart, box_plot, branching, branching_pie, bullets, calculation, card, cell, cell_cycle, chapter, chat, code,")


def test_config_md_action_examples_validate(make_project) -> None:
    text = (ROOT / "docs" / "CONFIG.md").read_text(encoding="utf-8")
    section = text[text.index("## Beat actions") : text.index("**Syntax.**")]
    scenes = [s for block in re.findall(r"```yaml\n(.*?)```", section, flags=re.S) for s in yaml.safe_load(block)]
    assert [s["type"] for s in scenes] == ["bar_chart", "equation", "line_chart"]
    assert check_project(project_with(make_project, scenes)) == []
