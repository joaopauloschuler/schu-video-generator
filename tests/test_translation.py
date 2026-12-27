"""Step 51: multi-language variants — ``language:``, language-aware cues / lint / TTS, and
translation files (``vidgen translate-template``, keys, applying, merging, warnings)."""

from __future__ import annotations

import json
import shutil
import subprocess
import typing
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import BaseModel

from conftest import minimal_config
from test_tts import FakeAPI, api, run  # noqa: F401  (fixture)
from vidgen import extensions, registry, tts
from vidgen.cli import main, validate_warnings
from vidgen.config import NarrationSpeedRule, VoiceConfig, parse_config
from vidgen.cues import COST_CLAUSE, COST_CLINGING, COST_CONJUNCTION, COST_PLAIN, COST_SENTENCE, phrase_break_cost, split_cues
from vidgen.describe import nested_models
from vidgen.errors import VidgenError
from vidgen.languages import elevenlabs_language_code, language_matches, language_rules, normalize_language, primary_language
from vidgen.lint.rules import SceneContext
from vidgen.lint.timing_rules import narration_speed
from vidgen.project import Project
from vidgen.speech import syllables
from vidgen.subtitles import cues_from_timings
from vidgen.translation import (
    TRANSLATABLE,
    MergeStats,
    RemovedTranslation,
    Reworded,
    TextItem,
    TextMarker,
    TranslationEntry,
    TranslationFile,
    TranslationReport,
    _shown_change,
    apply_translations,
    dump_translation_file,
    extract_texts,
    format_key,
    merge_template,
    parse_key,
    project_texts,
    read_text,
    reworded_warnings,
    source_hash,
    translation_warnings,
    untranslated_warnings,
)
from vidgen.tts.elevenlabs import ElevenLabsProvider
from vidgen.voices import resolve_voice
from vidgen.yamlload import load_yaml

ROOT = Path(__file__).resolve().parents[1]


def write_yaml(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def load_doc(path: Path) -> TranslationFile:
    return TranslationFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


# ----- languages ---------------------------------------------------------------------------------


def test_language_tags() -> None:
    assert normalize_language("PT-br") == "pt-BR" and normalize_language("zh-hant-tw") == "zh-Hant-TW"
    assert normalize_language("es-419") == "es-419"
    with pytest.raises(ValueError):
        normalize_language("portuguese brazil")
    assert primary_language("pt-BR") == "pt" and primary_language(None) == "en"
    assert language_matches("pt", "pt-BR") and language_matches("pt-BR", "pt-BR") and not language_matches("pt-BR", "pt-PT")
    assert language_matches("en", None) and not language_matches("pt", None)
    config = parse_config(minimal_config(language="PT-br"))
    assert config.language == "pt-BR"
    with pytest.raises(VidgenError, match="language"):
        parse_config(minimal_config(language="Português"))


def test_language_rules() -> None:
    assert language_rules(None) is language_rules("en-US")
    pt = language_rules("pt-BR")
    assert pt.known and pt.iso639_2 == "por" and pt.words_per_second == (1.7, 3.4)
    other = language_rules("ja")
    assert not other.known and other.words_per_second is None and other.iso639_2 == "jpn"
    assert language_rules("xx").iso639_2 is None


def test_portuguese_break_costs() -> None:
    assert phrase_break_cost("de", "dados", "pt-BR") == COST_CLINGING   # "de | dados": never
    assert phrase_break_cost("vídeo", "que", "pt-BR") == COST_CONJUNCTION
    assert phrase_break_cost("o", "vídeo", "pt-BR") == COST_CLINGING
    assert phrase_break_cost("o", "vídeo", None) == COST_PLAIN       # English rules know no "o"
    assert phrase_break_cost("de", "dados", "ja") == COST_PLAIN       # neutral: punctuation only
    assert phrase_break_cost("fim.", "Depois", "ja") == COST_SENTENCE
    assert phrase_break_cost("終わり。", "次", "ja") == COST_SENTENCE
    assert phrase_break_cost("dijo", "¿qué?", "es") == COST_CLAUSE
    assert phrase_break_cost("the", "video", None) == COST_CLINGING  # English unchanged


def test_periods_of_titles_and_abbreviations_per_language() -> None:
    assert phrase_break_cost("Sr.", "Silva", "pt-BR") == phrase_break_cost("Sr.", "Pérez", "es") == COST_CLINGING
    assert phrase_break_cost("z.B.", "Der", "de") == phrase_break_cost("z.B.", "Hunde", "de") == COST_PLAIN
    assert phrase_break_cost("Av.", "La", "es") == phrase_break_cost("Abb.", "Das", "de") == COST_PLAIN
    assert phrase_break_cost("usw.", "Dann", "de") == phrase_break_cost("B.", "C'est", "fr") == COST_SENTENCE
    assert phrase_break_cost("Dr.", "Tanaka", "ja") == COST_SENTENCE  # neutral: no abbreviations


def test_portuguese_cues_never_end_on_an_article_or_preposition() -> None:
    text = (
        "Depois você renderiza uma prévia rápida do vídeo com as legendas e, por fim, gera o vídeo "
        "completo para a plataforma de vídeos que escolher"
    )
    clinging = language_rules("pt").clinging
    for width in (20, 26, 32, 42):
        for cue in split_cues(text, width, language="pt-BR"):
            for line in cue:
                assert line.split()[-1].lower() not in clinging, (width, cue)
    # the English rules would cut after "a" / "de" here
    english = [line for cue in split_cues(text, 26) for line in cue]
    assert any(line.split()[-1] in ("a", "de", "o", "do", "com", "as", "para") for line in english)


def test_syllables_by_language() -> None:
    assert syllables("pode", "pt-BR") == 2 and syllables("pode") == 1   # final e: said in Portuguese
    assert syllables("cidade", "pt") == 3


def test_srt_cues_follow_the_timings_language() -> None:
    text = "Escolha um tipo de cena para cada parte do vídeo e gere a voz uma vez só"
    timings = {"language": "pt-BR", "scenes": [{"beats": [{"id": "b", "start": 0.0, "end": 6.0, "text": text}]}]}
    clinging = language_rules("pt").clinging
    for cue in cues_from_timings(timings):
        for line in cue.text.splitlines():
            assert line.split()[-1] not in clinging


def test_narration_speed_by_language(tmp_path: Path) -> None:
    rule = NarrationSpeedRule()
    assert rule.limits(None) == ("words", 1.8, 3.5)
    assert rule.limits("pt-BR") == ("words", 1.7, 3.4)
    assert rule.limits("ja") == ("characters", 8.0, 17.0)
    assert NarrationSpeedRule(unit="characters", max_rate=20).limits("en") == ("characters", 8.0, 20.0)
    beat = {"id": "b1", "start": 0.0, "end": 2.0, "busy": 1.0, "source": "estimate", "text": "um dois três quatro cinco seis sete"}
    doc = {"fps": 10, "beats": [beat], "plays": [], "pad": 0.35}
    found = list(narration_speed(SceneContext("s", doc, tmp_path, {}, "pt-BR"), rule))   # 7 words / 2 s = 3.5 > 3.4
    assert len(found) == 1 and "words/s" in found[0].message and found[0].limit == 3.4
    assert list(narration_speed(SceneContext("s", doc, tmp_path, {}, None), rule)) == []   # English: 3.5 is fine
    long = {**beat, "text": "一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十 x y z w v"}
    found = list(narration_speed(SceneContext("s", {**doc, "beats": [long]}, tmp_path, {}, "ja"), rule))
    assert len(found) == 1 and "characters/s" in found[0].message


# ----- ElevenLabs language_code ------------------------------------------------------------------


def test_language_code_resolution() -> None:
    assert elevenlabs_language_code(None, "eleven_turbo_v2_5", "pt-BR") == "pt"
    assert elevenlabs_language_code(None, "eleven_multilingual_v2", "pt-BR") is None
    assert elevenlabs_language_code("PT", "eleven_multilingual_v2", None) == "pt"
    assert elevenlabs_language_code(False, "eleven_turbo_v2_5", "pt-BR") is None
    config = parse_config(minimal_config(language="pt-BR", voice={"model_id": "eleven_flash_v2_5"}, voices={"x": {"language_code": False}}))
    assert resolve_voice(config, None).language_code == "pt" and resolve_voice(config, "x").language_code is None
    plain = parse_config(minimal_config(language="pt-BR"))
    assert resolve_voice(plain, None) is plain.voice   # nothing sent: the voice is unchanged


def test_language_code_in_request_and_hash() -> None:
    base = ElevenLabsProvider(VoiceConfig())
    coded = ElevenLabsProvider(VoiceConfig(language_code="pt"))
    assert "language_code" not in base.request_body("Olá")
    assert coded.request_body("Olá")["language_code"] == "pt"
    assert coded.cache_key("Olá") != base.cache_key("Olá")
    assert coded.legacy_cache_key("Olá") is None and base.legacy_cache_key("Olá") is not None


def test_language_code_gives_a_variant_its_own_audio(make_project) -> None:
    variants = {"pt": {"language": "pt-BR"}, "turbo": {"language": "pt-BR", "voice": {"model_id": "eleven_turbo_v2_5"}}}
    root = make_project(minimal_config(voice={"model_id": "eleven_turbo_v2_5"}, variants={"pt": {"language": "pt-BR"}}))
    assert Project.load(root, variant="pt").has_own_audio   # the code "pt" is sent and hashed
    root = make_project(minimal_config(variants=variants), folder="other")
    assert not Project.load(root, variant="pt").has_own_audio   # multilingual_v2: nothing sent


# ----- pronunciation per language ----------------------------------------------------------------


def test_pronunciation_entries_by_language(make_project) -> None:
    pron = {"LaTeX": {"say": "lah-tek", "language": "en"}, "JSON": {"say": "djêisson", "language": ["pt", "es"]}}
    data = minimal_config(pronunciation=pron, variants={"pt": {"language": "pt-BR"}})
    data["scenes"][0]["beats"][0]["text"] = "LaTeX and JSON."
    root = make_project(data)
    assert Project.load(root).spoken_texts()["intro_b1"] == "lah-tek and JSON."
    assert Project.load(root, variant="pt").spoken_texts()["intro_b1"] == "LaTeX and djêisson."


@pytest.mark.slow
def test_variant_keeping_base_pronunciation_warns(make_project) -> None:
    data = minimal_config(pronunciation={"Hello": "heh-low"}, variants={"pt": {"language": "pt-BR"}, "ok": {"language": "pt-BR", "pronunciation": {"Hello": "olá"}}})
    root = make_project(data)
    warnings = validate_warnings(Project.load(root, variant="pt"))
    assert any("pronunciation: 'Hello' from the base config" in w for w in warnings)
    assert not any("from the base config" in w for w in validate_warnings(Project.load(root, variant="ok")))


# ----- keys --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key",
    [
        "title",
        "scenes.intro.beats.intro_b1.text",
        "scenes.s.params.items[0].text",
        'scenes.s.params.series["a b"][2][2]',
        'scenes.s.params.series{"a b"}',
        "scenes.d.params.nodes[0]=id.label",
        "scenes.d.params.edges[1]$:",
        "overlays.lower_third.name",
    ],
)
def test_key_round_trip(key: str) -> None:
    assert format_key(parse_key(key)) == key


def test_bad_keys() -> None:
    for key in ("", "[0]", "scenes..x", 'scenes.s{"a"}.b', "scenes.s$:.x"):
        with pytest.raises(ValueError):
            parse_key(key)
    with pytest.raises(Exception, match="not a translation key"):
        TranslationFile.model_validate({"entries": {"scenes..x": "y"}})


# ----- every built-in text is listed -------------------------------------------------------------

BOX = [0.1, 0.1, 0.2, 0.2]
#: Raw params per built-in scene type using every translatable param (all "T:..." strings are
#: texts; ``EXTRA`` lists texts that cannot carry the prefix).
SAMPLES: dict[str, list[dict[str, Any]]] = {
    "bar_chart": [{"title": "T:title", "labels": ["T:a", "T:b"], "values": [1, 2], "unit": "T:unit", "caption": "T:caption", "highlight": "T:b",
                   "reference_lines": [{"value": 1, "label": "T:line"}],
                   "difference": {"from": "T:a", "to": "T:b", "show": "both", "label": "T:change", "unit": "T:points"}},
                  {"labels": ["T:a"], "series": [{"name": "T:one", "values": [1]}, {"name": "T:two", "values": [2]}], "highlight": "T:two"}],
    "bullets": [{"heading": "T:heading", "items": ["T:one", {"text": "T:two", "icon": "pencil"}]}],
    "card": [{"text": "T:text", "subtitle": "T:sub"}],
    "chapter": [{"title": "T:chapter", "number": "T:Part II", "subtitle": "T:sub"}],
    "code": [{"code": "print('hi')", "language": "python", "title": "T:title"}],
    "code_morph": [{"versions": ["a = 1", {"code": "a = 2", "highlight": "changed"}], "title": "T:title"}],
    "code_walkthrough": [{"code": "a = 1\nb = 2\n", "title": "T:title", "steps": ["1", {"lines": "2", "note": "T:note"}]}],
    "terminal": [{"steps": ["ls", {"command": "cat a", "output": "x"}], "title": "T:title"}],
    "terminal_compare": [{"title": "T:title", "left": {"label": "T:left", "steps": [{"command": "run", "stderr": "missing"}]},
                          "right": {"label": "T:right", "path": "log.txt"}}],
    "function_plot": [{"functions": ["x^2", {"expr": "2x", "label": "T:line"}], "x_range": [0, 1], "title": "T:title", "x_label": "T:x", "y_label": "T:y",
                       "dots": [{"x": 0.5, "label": "T:{y}"}], "areas": [{"between": [0, 1], "label": "T:area"}],
                       "points": [{"at": [0, 1], "label": "T:point"}, [1, 1]], "vectors": [{"to": [1, 0], "label": "T:vector"}],
                       "marks": [{"angle": [[1, 0], [0, 0], [0, 1]], "label": "T:{angle}"}]}],
    "number_line": [{"title": "T:title", "range": [0, 5], "points": [{"at": 1, "label": "T:p"}, 2], "intervals": [{"from": 0, "to": 1, "label": "T:i"}, "(1, 2]"],
                     "jumps": [{"from": 1, "to": 2, "label": "T:{by}"}, [2, 3]]}],
    "comparison": [
        {
            "columns": [{"heading": "T:left", "points": ["T:p1", {"text": "T:p2"}]}, {"heading": "T:right", "points": ["T:p3"]}],
            "heading": "T:heading",
            "verdict": "T:verdict",
            "vs": "T:vs",
        }
    ],
    "diagram": [
        {
            "nodes": ["Alpha", {"id": "b", "label": "T:b label"}, {"id": "Gamma"}],
            "edges": ["Alpha -> b: T:edge", {"from": "b", "to": "Gamma", "label": "T:edge2"}, "Alpha -> Gamma"],
            "heading": "T:heading",
        }
    ],
    "end_card": [{"title": "T:title", "lines": ["T:line"]}],
    "equation": [{"latex": "x = 1", "caption": "T:caption"}],
    "equation_derivation": [{"steps": ["x + 1 = 2", {"tex": "x = 1", "note": "T:note"}], "title": "T:title"}],
    "heatmap": [
        {
            "rows": ["T:r1", "T:r2"], "columns": ["T:c1", "T:c2"], "values": [[1, 2], [3, 4]], "title": "T:title", "unit": "T:unit",
            "legend_label": "T:legend", "caption": "T:caption", "highlight": ["row:T:r1"],
        }
    ],
    "histogram": [
        {
            "values": [1, 2, 3, 4], "name": "T:name", "compare": {"values": [2, 3], "name": "T:name2"}, "title": "T:title",
            "x_label": "T:x", "y_label": "T:y", "x_unit": "T:u", "caption": "T:caption",
            "mean": True, "median": True, "mean_label": "T:mean", "median_label": "T:median",
        }
    ],
    "icon_grid": [
        {
            "items": [{"icon": "cpu", "label": "T:a", "sublabel": "T:sa"}, {"icon": "cpu", "label": "T:b"}],
            "heading": "T:heading", "groups": [[0], ["T:b"]], "highlight": "T:a",
        }
    ],
    "image": [{"path": "x.png", "caption": "T:caption", "labels": [{"text": "T:part", "at": [0.5, 0.5]}]}],
    "levels": [
        {
            "shape": "funnel", "heading": "T:heading", "highlight": "T:b", "unit": "T:unit",
            "levels": [{"label": "T:a", "value": 12, "text": "T:text"}, {"label": "T:b", "value": 3}],
        }
    ],
    "ranges": [
        {
            "heading": "T:heading", "rows": [{"label": "T:a", "from": "2026", "to": "2027"}, {"label": "T:b", "from": "2026", "to": "2028"}],
            "highlight": "T:b", "now": "2026", "now_label": "T:now", "unit": "T:unit", "x_label": "T:x",
        }
    ],
    "waterfall": [
        {
            "heading": "T:heading", "start": {"label": "T:a", "value": 3}, "steps": [{"label": "T:b", "change": -1}, {"label": "T:c", "subtotal": True}],
            "total": {"label": "T:d"}, "highlight": "T:b", "unit": "T:unit", "points_unit": "T:points",
        }
    ],
    "box_plot": [
        {
            "title": "T:title", "x_label": "T:x", "unit": "T:unit", "highlight": "T:b", "explain": True, "median_label": "T:median", "quartiles_label": "T:quartiles",
            "whisker_label": "T:whisker", "outlier_label": "T:outlier", "groups": [{"name": "T:a", "values": [1, 2, 3, 4, 5]}, {"name": "T:b", "values": [1, 2, 3, 4, 5]}],
        }
    ],
    "line_chart": [
        {"x": ["T:jan", "T:feb", "T:mar"], "series": {"T:s1": [1, 2, 1]}, "title": "T:title", "x_label": "T:x", "y_label": "T:y", "unit": "T:unit", "caption": "T:caption",
         "reference_lines": [{"value": 1, "label": "T:line"}], "events": [{"at": "T:feb", "label": "T:event"}],
         "periods": [{"from": "T:jan", "to": "T:feb", "label": "T:period"}], "forecast_from": "T:feb", "forecast_label": "T:forecast"},
        {"x": [1, 2], "series": [{"name": "T:named", "values": [1, 2]}]},
        {"x": ["T:q1", "T:q2", "T:q3"], "series": {"T:s2": [1, 2, 1]}, "stops": ["T:q2"]},
    ],
    "map": [
        {
            "title": "T:title",
            "countries": ["DE", {"country": "FR", "label": "T:France"}],
            "pins": [{"lon": 0, "lat": 0, "label": "T:pin"}],
            "arcs": [{"from": "T:pin", "to": "FR", "label": "T:arc"}, "DE -> FR"],
            "steps": [["PT"], {"pins": [{"country": "ES", "label": "T:pin2"}]}],
            "caption": "T:caption",
        },
        {"values": {"DE": 1, "FR": 2}, "unit": "T:unit", "legend_label": "T:legend"},
    ],
    "network": [{"layers": [3, {"size": 2, "label": "T:hidden"}], "heading": "T:heading"}],
    "cell": [{"title": "T:title", "contents": "none", "objects": [{"kind": "mitochondrion", "label": "T:mito"}, {"kind": "lysosome", "label": False}]}],
    "molecule": [{"title": "T:title", "membrane": "plasma", "molecules": [{"kind": "gpcr", "label": "T:receptor"}, {"kind": "atp", "label": False}]}],
    "pathway": [{"title": "T:title", "template": "gpcr_camp_pka", "edges": [{"from": "pde", "to": "camp", "type": "inhibits", "label": "T:arc"}]}],
    "cell_cycle": [{"title": "T:title", "mode": "meiosis"}],
    "metabolism": [{"title": "T:title", "process": "glycolysis"}],
    "cross": [{"title": "T:title", "preset": "pea_seed_shape", "parents": ["Rr", "Rr"]}],
    "pedigree": [{"title": "T:title", "condition": "T:condition", "individuals": ["a: male", "b: female", "c: female affected of a + b"]}],
    "linkage_map": [{"title": "T:title", "map": {"y": 0, "w": 1.5}}],
    "karyotype": [{"title": "T:title", "karyotype": "46,XX"}],
    "mutation": [{"title": "T:title", "gene": "HBB", "variant": "c.20A>T"}],
    "crispr": [{"title": "T:title", "target": "GACTGCATCAGCTGAAGGTCACCATGGTGCATCTGACTCCTGAGGAGAAG"}],
    "dna_lab": [{"title": "T:title", "method": "gel", "lanes": {"patient": [450]}}],
    "plot": [
        {"title": "T:title", "caption": "T:caption", "x": {"label": "T:x", "unit": "s"}, "y": {"label": "T:y"},
         "series": [{"name": "T:s", "x": [0, 1], "y": [1, 2]}]},
        {"panels": [{"x": {"label": "T:px"}, "y": {"label": "T:py"}, "series": [{"name": "T:p", "points": [[0, 1], [1, 2]]}]}], "share": False},
        {"series": [{"name": "T:d", "x": [0, 1, 2], "y": [1, 2, 4]}], "fits": [{"series": "T:d", "name": "T:fit"}],
         "annotations": [{"type": "note", "text": "T:note"}]},
    ],
    "calculation": [{"title": "T:title", "caption": "T:caption", "symbols": [{"name": "d", "value": "4.0 m", "meaning": "T:meaning"}],
                     "calculations": [{"name": "a", "expr": "d^2", "meaning": "T:result"}]}],
    "population": [{"title": "T:title", "condition": "T:condition", "incidence": "1/2500"}],
    "orbit": [{"title": "T:title", "caption": "T:caption", "central": {"preset": "sun", "label": "T:sun"}, "bodies": [{"preset": "earth", "label": "T:earth"}]}],
    "standard_model": [{"title": "T:title", "caption": "T:caption"}],
    "feynman": [{"title": "T:title", "caption": "T:caption", "preset": "bhabha"}],
    "kinematics": [{"title": "T:title", "caption": "T:caption", "decay": "pi0 -> gamma gamma", "frames": "rest"}],
    "detector": [{"title": "T:title", "caption": "T:caption", "label": "T:label", "event": "dijet"}],
    "mass_spectrum": [{"title": "T:title", "caption": "T:caption simulated", "label": "T:label simulated", "channel": "h_to_4l",
                       "x": {"label": "T:x"}, "annotations": [{"type": "note", "text": "T:note"}]}],
    "decay_chain": [{"title": "T:title", "caption": "T:caption", "decays": ["pi+ -> mu+ nu_mu"]}],
    "branching": [{"title": "T:title", "caption": "T:caption", "unit": "T:unit", "particle": "Z",
                   "reference_lines": [{"value": 1, "label": "T:line"}]}],
    "branching_pie": [{"title": "T:title", "caption": "T:caption", "unit": "T:unit", "center": "T:center", "center_label": "T:center label",
                       "other_label": "T:other", "particle": "Z", "donut": True},
                      {"particle": "Z", "modes": 2, "rest": "T:rest"}],
    "gwas": [{"title": "T:title", "trait": "T:trait", "background": 400}],
    "iso_diagram": [
        {
            "blocks": ["Alpha", {"id": "b", "label": "T:b label"}, {"id": "s", "label": "T:stack", "layers": ["Gamma", {"id": "l", "label": "T:layer"}]}],
            "groups": [{"id": "g", "label": "T:group", "blocks": ["b"]}],
            "edges": ["Alpha -> b: T:edge", {"from": "b", "to": "s", "label": "T:edge2"}],
            "heading": "T:heading",
        }
    ],
    "icon_array": [
        {"title": "T:title", "total": 10, "groups": [{"count": 1, "label": "T:a"}], "rest_label": "T:rest", "count_format": "T:{count}"},
        {"total": 10, "compare": [{"label": "T:p", "groups": [{"count": 1, "label": "T:a"}]}, {"label": "T:q", "groups": [{"count": 2, "label": "T:a"}]}]},
    ],
    "pie": [
        {
            "labels": ["T:a", "T:b"], "values": [1, 2], "donut": True, "title": "T:title", "center": "T:center", "center_label": "T:cl", "unit": "T:unit",
            "other_label": "T:other", "caption": "T:caption", "highlight": "T:a",
        },
        {"labels": ["T:a"], "values": [30], "unit": "%", "rest": "T:rest", "highlight": "T:rest"},
    ],
    "process": [
        {
            "stages": ["T:s1", {"label": "T:s2", "text": "T:t2"}], "heading": "T:heading", "loop": True, "loop_label": "T:loop",
            "input": "T:in", "output": "T:out", "token_label": "T:token",
        },
        {"stages": ["T:s1", "T:s2"], "layout": "circle", "center": "T:center"},
    ],
    "chat": [{"title": "T:title", "people": ["Alpha", {"id": "b", "label": "T:b label"}, {"id": "Gamma"}], "messages": ["Alpha: T:message", {"from": "b", "text": "T:message2"}]}],
    "excerpt": [{"title": "T:title", "text": "T:one T:two", "marks": ["T:one", {"text": "T:two"}], "source": "T:source"}],
    "quiz": [{"question": "T:question", "options": ["T:a", "T:b"], "answer": "T:b", "explanation": "T:explanation"}],
    "quote": [{"text": "T:text", "author": "T:author", "source": "T:source"}],
    "sequence": [
        {
            "participants": ["Alpha", {"id": "b", "label": "T:b label"}, {"id": "Gamma"}],
            "messages": ["Alpha -> b: T:message", {"from": "b", "to": "Gamma", "label": "T:message2"}, "Gamma --> Alpha"],
            "heading": "T:heading",
        }
    ],
    "scatter": [
        {
            "series": {"T:s": [[1, 2, "T:p"], {"x": 2, "y": 3, "label": "T:q"}, [3, 1]]}, "title": "T:title", "x_label": "T:x",
            "y_label": "T:y", "x_unit": "T:xu", "y_unit": "T:yu", "caption": "T:caption", "highlight": "T:p",
        },
        {"series": [{"name": "T:named", "points": [[1, 2], [2, 3, "T:pt"]]}]},
    ],
    "image_compare": [{"before": {"path": "x.png", "label": "T:a"}, "after": {"path": "y.png", "label": "T:b"}, "heading": "T:heading"}],
    "photos": [{"items": [{"path": "x.png", "label": "T:a"}, {"path": "y.png", "label": "T:b"}], "heading": "T:heading", "highlight": "T:b"}],
    "screenshot": [
        {
            "path": "x.png", "title": "T:title", "caption": "T:caption", "url": "example.com",
            "steps": [[{"box": BOX, "label": "T:c1"}], {"box": BOX, "label": "T:c2"}, {"callouts": [{"box": BOX, "label": "T:c3"}]},
                      {"click": [0.5, 0.5], "path": "y.png", "type": "T:typed", "at": BOX}],
        }
    ],
    "stage": [{"background": "primary", "characters": ["pip", {"name": "kit", "at": "right", "pose": "waving"}]}],   # no text
    "stat": [
        {
            "value": 12, "label": "T:label", "context": "T:context", "prefix": "T:p", "suffix": "T:s", "unit": "T:u",
            "thousands": "T:", "decimal_mark": ",", "comparison": {"points_unit": "T:points", "value": 10, "label": "T:cmp", "word": "T:word"},
        }
    ],
    "stats": [
        {
            "heading": "T:heading", "highlight": "T:b",
            "items": [
                {"value": 12, "label": "T:a", "prefix": "T:p", "suffix": "T:s", "unit": "T:u",
                 "comparison": {"points_unit": "T:points", "value": 10, "label": "T:cmp", "word": "T:word"}},
                {"value": 3, "label": "T:b"},
            ],
        }
    ],
    "table": [{"rows": [["T:a", 1], ["T:b", 2.5]], "header": ["T:h1", "T:h2"], "title": "T:title", "caption": "T:caption", "highlight": "col:T:h2"}],
    "text_card": [{"text": "T:one T:two", "highlight": ["T:one", {"text": "T:two"}]}],
    "timeline": [
        {
            "events": [{"date": "T:d1", "title": "T:e1", "text": "T:x1"}, {"date": 2020, "title": "T:e2"}],
            "heading": "T:heading", "highlight": "T:e1", "now": "T:d1", "now_label": "T:now",
        }
    ],
    "title": [{"title": "T:title T:hl", "subtitle": "T:sub", "kicker": "T:kicker", "authors": ["T:a"], "highlight": "T:hl"}],
    "web": [{"page": "extensions/page.html"},
            {"page": "extensions/page.html", "orbit_data": {"central": {"preset": "earth", "label": "T:earth"}, "bodies": [
                {"name": "Ship", "altitude": "400 km", "label": "T:ship", "burns": [{"at": "10 min", "prograde": "0.1 km/s", "label": "T:burn"}]}]}}],
    "space": [{"bodies": [{"name": "Saturn"}], "camera": {"move": "arc", "subject": "Saturn"}},
              {"orbits": {"central": {"preset": "earth", "label": "T:earth"}, "bodies": [
                  {"name": "Ship", "altitude": "400 km", "label": "T:ship", "burns": [{"at": "10 min", "prograde": "0.1 km/s", "label": "T:burn"}]}]},
               "bodies": [{"name": "Earth"}], "camera": {"move": "follow", "subject": "Ship"},
               "title": {"title": "T:title", "subtitle": "T:sub"}, "end_card": {"title": "T:end", "subtitle": "T:esub", "lines": ["T:line"]}}],
    "3d": [{"title": "T:title", "objects": [{"id": "crate"}, {"id": "tag", "shape": "label", "text": "T:text"}, {"id": "ana", "shape": "standin", "name": "T:name"}]}],
    "video_clip": [{"path": "x.mp4", "title": "T:title", "caption": "T:caption", "steps": [[{"box": BOX, "label": "T:c"}]]}],
}
SAMPLES["flowchart"] = SAMPLES["diagram"]
EXTRA: dict[str, set[str]] = {"diagram": {"Alpha", "Gamma", "T:edge"}, "flowchart": {"Alpha", "Gamma", "T:edge"}, "stat": {","},
                              "iso_diagram": {"Alpha", "Gamma", "T:edge"}, "sequence": {"Alpha", "Gamma", "T:message"}, "chat": {"Alpha", "Gamma", "T:message"}}
#: References the TextRef params of each type's first sample make (place -> text key, relative to the scene); ``type#k``: of its sample k.
REFS: dict[str, dict[str, str]] = {
    "bar_chart": {"params.highlight": "params.labels[1]", "params.difference.from": "params.labels[0]", "params.difference.to": "params.labels[1]"},
    "heatmap": {"params.highlight[0]": "params.rows[0]"},
    "icon_grid": {"params.groups[1][0]": "params.items[1].label", "params.highlight": "params.items[0].label"},
    "line_chart": {"params.events[0].at": "params.x[1]", "params.periods[0].from": "params.x[0]", "params.periods[0].to": "params.x[1]", "params.forecast_from": "params.x[1]"},
    "line_chart#2": {"params.stops[0]": "params.x[1]"},
    "photos": {"params.highlight": "params.items[1].label"},
    "pie": {"params.highlight": "params.labels[0]"},
    "pie#1": {"params.highlight": "params.rest"},
    "quiz": {"params.answer": "params.options[1]"},
    "scatter": {"params.highlight": "params.series[\"T:s\"][0][2]"},
    "levels": {"params.highlight": "params.levels[1].label"},
    "ranges": {"params.highlight": "params.rows[1].label"},
    "waterfall": {"params.highlight": "params.steps[0].label"},
    "box_plot": {"params.highlight": "params.groups[1].name"},
    "stats": {"params.highlight": "params.items[1].label"},
    "table": {"params.highlight": "params.header[1]"},
    "timeline": {"params.highlight": "params.events[0].title", "params.now": "params.events[0].date"},
    "map": {"params.arcs[0].from": "params.pins[0].label"},
}


def _strings(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value}
    if isinstance(value, dict):
        return {k for k in value if isinstance(k, str)} | {s for v in value.values() for s in _strings(v)}
    if isinstance(value, list):
        return {s for v in value for s in _strings(v)}
    return set()


def _marked(annotation: Any, metadata: Any = ()) -> bool:
    if any(m == TRANSLATABLE for m in metadata):
        return True
    if typing.get_origin(annotation) is typing.Annotated:
        args = typing.get_args(annotation)
        return any(m == TRANSLATABLE for m in args[1:]) or _marked(args[0])
    return any(_marked(a) for a in typing.get_args(annotation))


def _text_fields(model: type[BaseModel], seen: set[type] | None = None) -> set[tuple[str, str]]:
    seen = set() if seen is None else seen
    if model in seen:
        return set()
    seen.add(model)
    out = {(model.__name__, name) for name, info in model.model_fields.items() if _marked(info.annotation, info.metadata)}
    for info in model.model_fields.values():
        for sub in nested_models(info.annotation):
            out |= _text_fields(sub, seen)
    return out


def _lookups() -> tuple[Any, Any, Any]:
    return (
        lambda n: (e.params_model if (e := registry.find(n)) else None),
        lambda n: (e.cls.Options if (e := registry.find_action(n)) else None),
        lambda n: (e.cls.Options if (e := registry.find_overlay(n)) else None),
    )


def _builtins() -> list[str]:
    with registry.isolated():
        extensions.load_builtins()
        return registry.names()


def test_every_builtin_type_has_a_sample() -> None:
    assert sorted(SAMPLES) == sorted(_builtins())


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_every_translatable_param_is_listed(name: str) -> None:
    extensions.load_builtins()
    entry = registry.get(name)
    keys: list[str] = []
    for k, params in enumerate(SAMPLES[name]):
        entry.cls.validate_params(params)   # the sample is a valid config
        data = {"title": "x", "scenes": [{"id": "s", "type": name, "params": params, "duration": 1}]}
        items, refs = extract_texts(data, *_lookups())
        expected = {s for s in _strings(params) if s.startswith("T:")} | EXTRA.get(name, set())
        assert {i.source for i in items} - {"x", "%"} == expected, (name, k)
        for item in items:
            assert read_text(data, item.key) == item.source, item.key   # every key leads back to its text
        keys += [i.key for i in items]
        place_of = name if k == 0 else f"{name}#{k}"
        if k == 0 or place_of in REFS:
            want = {f"scenes.s.{place}": f"scenes.s.{key}" for place, key in REFS.get(place_of, {}).items()}
            assert refs == want
    # every param marked translatable in the type's models is used by a sample
    used = {seg.value for key in keys for seg in parse_key(key) if seg.kind in ("field", "item")}
    missing = sorted(f"{model}.{field}" for model, field in _text_fields(entry.params_model) if field not in used)
    assert not missing, f"{name}: translatable params not in its sample: {missing}"


def test_actions_overlays_and_top_level_texts_are_listed() -> None:
    extensions.load_builtins()
    data = minimal_config(
        metadata={"title": "Meta", "artist": "Jane"},
        chapters={"intro": "Opening"},
        thumbnail={"title": "Thumb", "subtitle": "Sub", "highlight": ["Thumb"]},
        publish={"title": "Upload", "description": "About", "tags": ["tag"], "credits": ["Music: Jane"]},
        overlays=[{"type": "lower_third", "name": "Ana", "title": "Host", "scene": "intro"}, {"type": "watermark", "text": "Mark"}],
    )
    data["scenes"][0]["chapter"] = "Part one"
    data["scenes"][1]["chapter"] = {"title": "Part two", "number": 2}
    data["scenes"][1]["overlays"] = {"lower_third": {"title": "Guest"}, "tag": {"type": "watermark", "text": "Local"}}
    data["scenes"][0]["beats"][0]["actions"] = [{"callout": "text", "label": "Look"}, {"highlight": "text"}]
    items, _ = extract_texts(data, *_lookups())
    got = {i.key: i.source for i in items}
    assert got == {
        "title": "Test video",
        "metadata.title": "Meta",
        "publish.title": "Upload",
        "publish.description": "About",
        "thumbnail.title": "Thumb",
        "thumbnail.subtitle": "Sub",
        "thumbnail.highlight[0]": "Thumb",
        "chapters.intro": "Opening",
        "overlays.lower_third.name": "Ana",
        "overlays.lower_third.title": "Host",
        "overlays.watermark.text": "Mark",
        "scenes.intro.chapter": "Part one",
        "scenes.intro.params.text": "Hello",
        "scenes.intro.beats.intro_b1.text": "Hello there.",
        "scenes.intro.beats.intro_b1.actions[0].label": "Look",
        "scenes.intro.beats.intro_b2.text": "Second beat.",
        "scenes.main.chapter.title": "Part two",
        "scenes.main.params.text": "Main",
        "scenes.main.beats.custom.text": "One two three four.",
        "scenes.main.overlays.lower_third.title": "Guest",
        "scenes.main.overlays.tag.text": "Local",
    }


def test_text_markers_in_the_json_schema() -> None:
    extensions.load_builtins()
    schema = registry.get("bullets").params_model.model_json_schema()
    assert schema["properties"]["heading"]["x-vidgen-text"] == "text"
    assert TextMarker("ref") != TRANSLATABLE


# ----- applying ----------------------------------------------------------------------------------


def chart_config() -> dict[str, Any]:
    """A bar chart and a diagram whose labels are used as targets / references."""
    return minimal_config(
        scenes=[
            {
                "id": "bars",
                "type": "bar_chart",
                "params": {"title": "Speed", "labels": ["Fast", "Slow"], "values": [1, 2], "highlight": "Slow"},
                "beats": [{"text": "Look at the fast bar.", "actions": [{"highlight": "bar:Fast"}, {"action": "dim", "target": ["bar:Slow", "bar1"]}]}],
            },
            {
                "id": "flow",
                "type": "diagram",
                "params": {"nodes": ["Start", {"id": "end", "label": "End"}], "edges": ["Start -> end: go"]},
                "beats": [{"text": "It flows."}],
            },
            {
                "id": "trend",
                "type": "line_chart",
                "params": {"x": [1, 2], "series": {"base": [1, 2]}},
                "beats": [{"text": "A line.", "actions": [{"callout": "point:base@2", "label": "Top"}]}],
            },
        ]
    )


PT = {
    "title": "Vídeo de teste",
    "scenes.bars.params.title": "Velocidade",
    "scenes.bars.params.labels[0]": "Rápido",
    "scenes.bars.params.labels[1]": "Lento",
    "scenes.bars.beats.bars_b1.text": "Veja a barra rápida.",
    "scenes.flow.params.nodes[0]=id.label": "Início",
    "scenes.flow.params.nodes[1]=id.label": "Fim",
    "scenes.flow.params.edges[0]$:": "vai",
    'scenes.trend.params.series{"base"}': "base PT",
    "scenes.trend.beats.trend_b1.actions[0].label": "Topo",
}


def translated_project(make_project, texts: dict[str, str] = PT, data: dict[str, Any] | None = None) -> tuple[Path, Project]:
    data = chart_config() if data is None else data
    data["variants"] = {"pt": {"language": "pt-BR", "translations": "translations/pt.yaml"}}
    root = make_project(data)
    assert main(["translate-template", str(root), "--variant", "pt"]) == 0
    path = root / "translations" / "pt.yaml"
    doc = load_doc(path)
    entries = {k: e.model_copy(update={"text": texts.get(k)}) for k, e in doc.entries.items()}
    write_yaml(path, {"version": 1, "language": "pt-BR", "entries": {k: e.model_dump(exclude_defaults=True) for k, e in entries.items()}, "references": doc.references})
    return root, Project.load(root, variant="pt")


def test_translations_are_applied(make_project) -> None:
    root, project = translated_project(make_project)
    config = project.config
    bars, flow, trend = config.scenes
    assert config.title == "Vídeo de teste"
    assert bars.params["labels"] == ["Rápido", "Lento"] and bars.params["highlight"] == "Lento"
    assert bars.beats[0].text == "Veja a barra rápida."
    assert [a.targets() for a in bars.beats[0].actions] == [["bar:Rápido"], ["bar:Lento", "bar1"]]
    assert flow.params["nodes"] == [{"id": "Start", "label": "Início"}, {"id": "end", "label": "Fim"}]
    assert flow.params["edges"] == ["Start -> end: vai"]
    assert list(trend.params["series"]) == ["base PT"]
    assert trend.beats[0].actions[0].targets() == ["point:base PT@2"] and trend.beats[0].actions[0].options["label"] == "Topo"
    # untranslated texts keep their source; the base config is untouched
    assert flow.beats[0].text == "It flows." and Project.load(root).config.title == "Test video"
    report = project.translation
    assert report is not None and not report.stale and not report.unknown and not report.broken
    assert set(report.applied) == set(PT)
    # the translated project is valid (targets resolve) and its own audio folder holds the new beats
    from vidgen.cli import project_problems

    assert project_problems(project) == []
    assert project.has_own_audio and project.audio_dir == root / "audio" / "pt"


def test_a_translation_follows_a_label_of_a_data_file_to_its_new_row(make_project) -> None:
    pie = {"id": "chart", "type": "pie", "params": {"data": {"file": "users.csv", "labels": "Month", "values": "Users", "last": 2}}, "beats": [{"text": "Look."}]}
    csv = make_project(minimal_config()) / "users.csv"
    csv.write_text("Month,Users\nMay,1\nJune,2\n", encoding="utf-8")
    root, project = translated_project(
        make_project, {"scenes.chart.params.labels[0]": "maio", "scenes.chart.params.labels[1]": "junho"}, minimal_config(scenes=[pie]))
    assert project.config.scenes[0].params["labels"] == ["maio", "junho"]
    csv.write_text("Month,Users\nMay,1\nJune,2\nJuly,3\n", encoding="utf-8")
    moved = Project.load(root, variant="pt")
    assert moved.config.scenes[0].params == {"labels": ["junho", "July"], "values": [2, 3]}
    assert any("not translated" in warning and "scenes.chart.params.labels[1]" in warning for warning in validate_warnings(moved))


def test_untranslated_and_stale_texts_keep_the_source(make_project) -> None:
    root, project = translated_project(make_project, texts={"scenes.bars.params.title": "Velocidade"})
    assert project.config.scenes[0].params["title"] == "Velocidade" and not project.has_own_audio   # no beat text changed
    warnings = validate_warnings(project)
    assert any("texts are not translated and show the source text: title, scenes.bars.params.labels[0]" in w for w in warnings)
    # the source changes: the translation is stale and not used
    data = yaml.safe_load((root / "video.yaml").read_text(encoding="utf-8"))
    data["scenes"][0]["params"]["title"] = "Speed of renders"
    write_yaml(root / "video.yaml", data)
    project = Project.load(root, variant="pt")
    assert project.config.scenes[0].params["title"] == "Speed of renders"
    assert project.translation is not None and project.translation.stale == ["scenes.bars.params.title"]
    assert any("1 translations are not used because their source text changed (stale)" in w for w in validate_warnings(project))


def test_short_entries_unknown_keys_and_a_missing_file(make_project) -> None:
    data = chart_config()
    data["translations"] = "tr.yaml"
    root = make_project(data)
    project = Project.load(root)
    assert project.translation is not None and project.translation.missing
    assert any("the file does not exist" in w for w in validate_warnings(project))
    write_yaml(root / "tr.yaml", {"entries": {"title": "Título", "scenes.nope.params.title": "x", "scenes.bars.params.title": None}})
    project = Project.load(root)
    assert project.config.title == "Título" and project.translation.untranslated == ["scenes.bars.params.title"]
    assert project.translation.unknown == ["scenes.nope.params.title"]
    assert any("1 entries name nothing in the config: scenes.nope.params.title" in w for w in validate_warnings(project))
    write_yaml(root / "tr.yaml", {"entries": {"title": {"txt": "x"}}})
    with pytest.raises(VidgenError) as info:
        Project.load(root)
    assert info.value.problems[0].location.startswith("translations (tr.yaml)")


def test_apply_keeps_spaces_and_needs_no_scene_types() -> None:
    data = {"scenes": [{"id": "s", "params": {"unit": " min", "x": {"a": [1]}}}]}
    doc = TranslationFile(entries={"scenes.s.params.unit": TranslationEntry(source=" min", hash=source_hash(" min"), text=" min.\n")})
    out, report = apply_translations(data, doc)
    assert out["scenes"][0]["params"]["unit"] == " min." and data["scenes"][0]["params"]["unit"] == " min"
    assert list(report.applied) == ["scenes.s.params.unit"]


# ----- the template command and merging ----------------------------------------------------------


def series_file(texts: dict[str, str], references: dict[str, str] | None = None) -> TranslationFile:
    """Translations of the names of the mapping ``series`` of scene ``s``."""
    entries = {f'scenes.s.params.series{{"{name}"}}': TranslationEntry(source=name, text=text) for name, text in texts.items()}
    return TranslationFile(entries=entries, references=references or {})


@pytest.mark.parametrize(
    ("texts", "names", "clashing"),
    [
        ({"A": "B", "B": "A"}, ["B", "A", "D"], []),   # swapped
        ({"A": "B", "B": "E"}, ["B", "E", "D"], []),   # A takes the name B leaves
        ({"A": "C", "B": "C"}, ["A", "B", "D"], ["A", "B"]),
        ({"A": "B"}, ["A", "B", "D"], ["A"]),   # B is not translated
        ({"A": "D", "B": "A"}, ["A", "B", "D"], ["A", "B"]),   # A stays, so B cannot take its name
        ({"A": "A", "B": "E"}, ["A", "E", "D"], []),
    ],
)
def test_translated_mapping_keys_lose_no_entry(texts: dict[str, str], names: list[str], clashing: list[str]) -> None:
    data = {"scenes": [{"id": "s", "params": {"series": {"A": [1], "B": [2], "D": [3]}}}]}
    out, report = apply_translations(data, series_file(texts))
    assert list(out["scenes"][0]["params"]["series"].items()) == list(zip(names, ([1], [2], [3])))
    assert sorted(report.clashing) == [f'scenes.s.params.series{{"{name}"}}' for name in clashing]
    assert len(report.applied) == len(texts) - len(clashing)


def test_a_table_highlight_follows_its_translated_header(make_project) -> None:
    params = {"header": ["Feature", "Pro"], "rows": [["Export", True]], "highlight": "col:Pro"}
    data = minimal_config(scenes=[{"id": "t", "type": "table", "params": params, "beats": [{"text": "Look."}]}])
    _, project = translated_project(make_project, {"scenes.t.params.header[1]": "Profi"}, data)
    assert project.config.scenes[0].params["highlight"] == "col:Profi"


def test_references_follow_swapped_mapping_keys() -> None:
    params = {"series": {"A": {"after": "B"}, "B": {}}, "colors": {"A": "red", "B": "blue"}, "highlight": "A"}
    key = {name: f'scenes.s.params.series{{"{name}"}}' for name in "AB"}
    references = {
        'scenes.s.params.colors{"A"}': key["A"],
        'scenes.s.params.colors{"B"}': key["B"],
        "scenes.s.params.highlight": key["A"],
        "scenes.s.params.series.A.after": key["B"],   # a path through a renamed key
    }
    out, report = apply_translations({"scenes": [{"id": "s", "params": params}]}, series_file({"A": "B", "B": "A"}, references))
    assert out["scenes"][0]["params"] == {"series": {"B": {"after": "A"}, "A": {}}, "colors": {"B": "red", "A": "blue"}, "highlight": "B"}
    assert not report.broken and not report.clashing


SHARED_PARAMS = """\
scenes:
  - {id: a, params: &p {title: Speed, labels: &l [Fast, Slow], series: {base: [1]}}}
  - {id: b, params: *p}
  - {id: c, params: {title: Other, labels: *l}}
"""


def test_scenes_sharing_an_anchor_keep_their_own_translations() -> None:
    data = load_yaml(SHARED_PARAMS)
    texts = {
        "scenes.a.params.title": ("Speed", "A"),
        "scenes.b.params.title": ("Speed", "B"),
        "scenes.a.params.labels[0]": ("Fast", "A fast"),
        "scenes.c.params.labels[0]": ("Fast", "C fast"),
        'scenes.a.params.series{"base"}': ("base", "A base"),
    }
    doc = TranslationFile(entries={key: TranslationEntry(source=source, hash=source_hash(source), text=text) for key, (source, text) in texts.items()})
    out, report = apply_translations(data, doc)
    assert [scene["params"] for scene in out["scenes"]] == [
        {"title": "A", "labels": ["A fast", "Slow"], "series": {"A base": [1]}},
        {"title": "B", "labels": ["Fast", "Slow"], "series": {"base": [1]}},
        {"title": "Other", "labels": ["C fast", "Slow"]},
    ]
    assert list(report.applied) == list(texts) and not report.stale and not report.unknown
    assert data == load_yaml(SHARED_PARAMS)


def test_scenes_sharing_beats_keep_their_own_translations_and_word_times(make_project) -> None:
    root = make_project()
    (root / "video.yaml").write_text(
        """\
title: Shared
scenes:
  - {id: a, type: bullets, params: &p {heading: H, items: [One, Two]}, beats: &b [{text: Follow the gradient down., actions: [{reveal: item2, at: "@gradient"}]}]}
  - {id: b, type: bullets, params: *p, beats: *b}
  - {id: c, type: bullets, params: *p, beats: *b}
variants: {pt: {language: pt-BR, translations: pt.yaml}}
""",
        encoding="utf-8",
    )
    write_yaml(root / "pt.yaml", {"entries": {
        "scenes.a.beats.a_b1.text": {"source": "Follow the gradient down.", "text": "Siga o declive."},
        "scenes.b.beats.b_b1.text": {"source": "Follow the gradient down.", "text": "Desça com ele."},
    }})
    source = Project.load(root).config.scenes[0].beats[0].actions[0].at
    project = Project.load(root, variant="pt")
    beats = [scene.beats[0] for scene in project.config.scenes]
    assert [beat.text for beat in beats] == ["Siga o declive.", "Desça com ele.", "Follow the gradient down."]
    assert [beat.actions[0].at for beat in beats] == [pytest.approx(source, abs=1e-4)] * 3
    assert project.translation is not None and not project.translation.stale


def test_clashing_names_are_reported(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    data = chart_config()
    data["scenes"][2]["params"]["series"]["other"] = [2, 3]
    keys = [f'scenes.trend.params.series{{"{name}"}}' for name in ("base", "other")]
    root, project = translated_project(make_project, texts=dict.fromkeys(keys, "linha"), data=data)
    assert list(project.config.scenes[2].params["series"]) == ["base", "other"]
    assert project.config.scenes[2].beats[0].actions[0].targets() == ["point:base@2"]
    assert any("2 names keep the source text" in w and keys[0] in w for w in validate_warnings(project))
    capsys.readouterr()
    assert main(["validate", str(root)]) == 0
    assert "0 translated, 2 clashing)" in capsys.readouterr().out
    assert main(["validate", str(root), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["variants"][0]["translations"]["clashing"] == keys


def test_translate_template_writes_and_merges(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    data = chart_config()
    data["variants"] = {"pt": {"language": "pt-BR"}}
    root = make_project(data)
    assert main(["translate-template", str(root), "--variant", "pt"]) == 0
    out = capsys.readouterr().out
    path = root / "translations" / "pt.yaml"
    assert path.is_file() and "next: add `translations: translations/pt.yaml` to the variant 'pt'" in out
    doc = load_doc(path)
    assert doc.language == "pt-BR" and doc.entries["title"].source == "Test video" and doc.entries["title"].text is None
    assert doc.entries["title"].hash == source_hash("Test video")
    assert doc.references == {
        "scenes.bars.params.highlight": "scenes.bars.params.labels[1]",
        "scenes.bars.beats.bars_b1.actions[0].highlight": "scenes.bars.params.labels[0]",
        "scenes.bars.beats.bars_b1.actions[1].target[0]": "scenes.bars.params.labels[1]",
        "scenes.trend.beats.trend_b1.actions[0].callout": 'scenes.trend.params.series{"base"}',
    }
    assert path.read_text(encoding="utf-8").startswith("# Translation of 'Test video' (variant 'pt')")
    # translate two texts, then change the config: one source edited, one item inserted before another
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["entries"]["scenes.bars.params.title"]["text"] = "Velocidade"
    raw["entries"]["scenes.bars.params.labels[1]"]["text"] = "Lento"
    raw["entries"]["scenes.bars.beats.bars_b1.text"]["text"] = "Veja."
    raw["entries"]["scenes.trend.beats.trend_b1.actions[0].label"]["text"] = "Topo"
    write_yaml(path, raw)
    data["scenes"].pop()
    data["scenes"][0]["params"]["title"] = "Render speed"
    data["scenes"][0]["params"]["labels"] = ["Fast", "Medium", "Slow"]
    data["scenes"][0]["params"]["values"] = [1, 2, 3]
    data["scenes"][0]["beats"] = [{"text": "New text."}]
    write_yaml(root / "video.yaml", data)
    assert main(["translate-template", str(root), "--variant", "pt", "--json"]) == 0
    doc_json = json.loads(capsys.readouterr().out)
    assert doc_json["stale"] == ["scenes.bars.params.title", "scenes.bars.beats.bars_b1.text"]
    assert doc_json["moved"] == ["scenes.bars.params.labels[2]"] and doc_json["translated"] == 1
    assert doc_json["obsolete"] == ["scenes.trend.beats.trend_b1.actions[0].label"]
    assert "scenes.trend.params.series{\"base\"}" in doc_json["dropped"]
    assert doc_json["linked"] is False and doc_json["language"] == "pt-BR"
    doc = load_doc(path)
    title = doc.entries["scenes.bars.params.title"]
    assert (title.text, title.stale, title.old_source, title.source) == ("Velocidade", True, "Speed", "Render speed")
    assert doc.entries["scenes.bars.params.labels[2]"].text == "Lento" and doc.entries["scenes.bars.params.labels[1]"].text is None
    beat = doc.entries["scenes.bars.beats.bars_b1.text"]
    assert (beat.text, beat.stale, beat.old_source) == ("Veja.", True, "Look at the fast bar.")
    assert doc.entries["scenes.trend.beats.trend_b1.actions[0].label"].obsolete
    # a third run keeps everything as it is
    assert main(["translate-template", str(root), "--variant", "pt", "--lang", "pt-BR"]) == 0
    assert load_doc(path) == doc


def test_translations_do_not_count_pause_items(make_project) -> None:
    beats = [{"text": "one"}, {"pause": 1}, {"text": "two"}, {"text": "three"}]
    root, _ = translated_project(make_project, {}, minimal_config(scenes=[{"id": "a", "type": "text_card", "params": {"text": "x"}, "beats": beats}]))
    path = root / "translations" / "pt.yaml"

    def key(n: int) -> str:
        return f"scenes.a.beats.a_b{n}.text"

    assert [k for k in load_doc(path).entries if ".beats." in k] == [key(1), key(2), key(3)]
    # a file whose keys counted the pause item as beat 2
    texts = {1: ("one", "um"), 3: ("two", "dois"), 4: ("three", "três")}
    write_yaml(path, {"language": "pt-BR", "entries": {key(n): {"source": s, "hash": source_hash(s), "text": t} for n, (s, t) in texts.items()}})
    project = Project.load(root, variant="pt")
    assert [b.text for b in project.config.scenes[0].beats] == ["um", "dois", "três"]
    assert project.translation is not None and project.translation.moved == {key(2): key(3), key(3): key(4)}
    assert not project.translation.stale and not project.translation.unknown and not project.translation.reworded
    assert main(["translate-template", str(root), "--variant", "pt"]) == 0
    project = Project.load(root, variant="pt")
    assert [b.text for b in project.config.scenes[0].beats] == ["um", "dois", "três"]
    assert project.translation is not None and not project.translation.stale and not project.translation.moved


# ----- translations after an edit of the source ---------------------------------------------------

COFFEE = ["Coffee is the most popular drnk in the world.", "Two billion cups are drunk every day.", "Most of it comes from Brazil."]
CAFE = ["O café é a bebida mais popular do mundo.", "Dois bilhões de xícaras por dia.", "A maior parte vem do Brasil."]


def beat_key(n: int) -> str:
    return f"scenes.a.beats.a_b{n}.text"


def translated(source: str, text: str, **more: Any) -> TranslationEntry:
    return TranslationEntry(source=source, hash=source_hash(source), text=text, **more)


def applied_to(beats: list[str], entries: dict[str, TranslationEntry] | None = None) -> tuple[list[str], TranslationReport]:
    """The beat texts of scene ``a`` after applying ``entries`` (of ``COFFEE``, one per beat), and the report."""
    if entries is None:
        entries = {beat_key(n): translated(*pair) for n, pair in enumerate(zip(COFFEE, CAFE), start=1)}
    out, report = apply_translations({"scenes": [{"id": "a", "beats": [{"text": text} for text in beats]}]}, TranslationFile(entries=entries))
    return [beat["text"] for beat in out["scenes"][0]["beats"]], report


def test_a_typo_fix_keeps_the_translation() -> None:
    fixed = COFFEE[0].replace("drnk", "drink")
    texts, report = applied_to([fixed, *COFFEE[1:]])
    assert texts == CAFE and report.reworded == {beat_key(1): (COFFEE[0], fixed, False)}
    assert list(report.applied) == [beat_key(n) for n in (1, 2, 3)] and not report.moved and not report.stale


def test_an_inserted_and_a_deleted_beat_move_the_translations() -> None:
    texts, report = applied_to(["Good morning.", *COFFEE])
    assert texts == ["Good morning.", *CAFE] and report.moved == {beat_key(n + 1): beat_key(n) for n in (1, 2, 3)}
    assert not (report.reworded or report.stale or report.unknown)
    texts, report = applied_to([COFFEE[0], COFFEE[2]])
    assert texts == [CAFE[0], CAFE[2]] and report.moved == {beat_key(2): beat_key(3)}
    assert report.unknown == [beat_key(2)] and not report.stale   # the text of beat 2 is gone


def test_an_inserted_beat_after_a_typo_fix() -> None:
    texts, report = applied_to([COFFEE[0].replace("drnk", "drink"), "It wakes people up.", *COFFEE[1:]])
    assert texts == [CAFE[0], "It wakes people up.", *CAFE[1:]]
    assert list(report.reworded) == [beat_key(1)] and report.moved == {beat_key(3): beat_key(2), beat_key(4): beat_key(3)}


def test_a_replaced_beat_stays_stale() -> None:
    texts, report = applied_to([COFFEE[0], "Tea came to Europe much later than that.", COFFEE[2]])
    assert texts[1].startswith("Tea") and report.stale == [beat_key(2)] and len(report.applied) == 2


@pytest.mark.parametrize(
    ("old", "new", "kept"),
    [
        ("First we load the data.", "Then we train the model.", False),
        ("Speed", "Render speed", False),
        ("Colour chart", "Color chart", True),
        ("Layer 1", "Layer 2", False),   # a short text with another number is another text
        ("コーヒーは世界で最も人気のある飲物です。", "コーヒーは世界で最も人気のある飲み物です。", True),
    ],
)
def test_how_much_a_source_may_change(old: str, new: str, kept: bool) -> None:
    texts, report = applied_to([new], {beat_key(1): translated(old, "T")})
    assert (texts == ["T"], list(report.reworded), report.stale) == ((True, [beat_key(1)], []) if kept else (False, [], [beat_key(1)]))


def test_a_marked_translation_is_compared_with_its_old_source() -> None:
    fixed = COFFEE[0].replace("drnk", "drink")
    marked = {beat_key(1): translated(fixed, CAFE[0], stale=True, old_source=COFFEE[0])}   # as translate-template leaves it
    texts, report = applied_to([fixed], marked)
    assert texts == [CAFE[0]] and report.reworded == {beat_key(1): (COFFEE[0], fixed, False)}
    texts, report = applied_to(["Good morning.", fixed], marked)
    assert texts[1] == CAFE[0] and report.moved == {beat_key(2): beat_key(1)} and list(report.reworded) == [beat_key(2)]
    texts, report = applied_to([COFFEE[0]], marked)   # the edit undone
    assert texts == [CAFE[0]] and not report.reworded
    for old_source in (None, "Tea came to Europe much later than that."):
        texts, report = applied_to([fixed], {beat_key(1): translated(fixed, CAFE[0], stale=True, old_source=old_source)})
        assert texts == [fixed] and report.stale == [beat_key(1)]


def test_a_text_takes_one_entry_and_stays_in_its_scene() -> None:
    entries = {beat_key(1): translated("Yes.", "Sim."), beat_key(2): translated("Yes.", "É."), "scenes.b.beats.b_b1.text": translated("No.", "Não.")}
    texts, report = applied_to(["No.", "Yes.", "Yes."], entries)
    assert texts == ["No.", "Sim.", "É."]   # in their order, not swapped
    assert report.moved == {beat_key(2): beat_key(1), beat_key(3): beat_key(2)} and report.unknown == ["scenes.b.beats.b_b1.text"]
    assert applied_to(["Yes.", "Yes.", "Yes."], entries)[0] == ["Sim.", "É.", "Yes."]
    assert applied_to(["Yes."], entries)[0] == ["Sim."]


STEPS = ["First, the encoder reads the text.", "Then, the decoder reads the text.", "Finally, the model writes the text."]


@pytest.mark.parametrize(
    ("beats", "untranslated", "kept"),
    [
        ([STEPS[0], STEPS[2].replace("writes", "writs")], None, ["T1", None]),   # beat 2 deleted, a typo in beat 3
        ([STEPS[0], STEPS[2]], 3, ["T1", None]),   # beat 2 deleted, beat 3 never translated
        ([STEPS[0], STEPS[2].replace("writes", "writs")], 3, ["T1", None]),
        (["Now, the embedder reads the text.", STEPS[0].replace("reads", "reds"), *STEPS[1:]], None, [None, None, "T2", "T3"]),   # a similar beat inserted
        ([STEPS[0].replace("reads", "reds"), STEPS[1].replace("reads", "reds"), STEPS[2]], None, ["T1", "T2", "T3"]),
    ],
)
def test_a_translation_is_not_used_for_a_similar_other_beat(beats: list[str], untranslated: int | None, kept: list[str | None]) -> None:
    entries = {beat_key(n): translated(source, "" if n == untranslated else f"T{n}") for n, source in enumerate(STEPS, start=1)}
    expected = [text or source for text, source in zip(kept, beats)]
    assert applied_to(beats, entries)[0] == expected
    items = [TextItem(beat_key(n), text) for n, text in enumerate(beats, start=1)]
    doc = TranslationFile(entries=entries)
    for _ in range(2):   # translate-template files them in the same way and loses none
        doc, _ = merge_template(items, {}, doc, "pt", "en")
        assert applied_to(beats, doc.entries)[0] == expected
        texts = [entry.text for entry in [*doc.entries.values(), *doc.removed] if entry.translated]
        assert sorted(texts) == sorted(entry.text for entry in entries.values() if entry.translated)


def test_a_similar_other_beat_in_a_file_marked_before() -> None:
    fixed = STEPS[2].replace("writes", "writs")   # beat 2 was deleted: its translation was filed under the text of beat 3
    entries = {beat_key(2): translated(fixed, "T2", stale=True, old_source=STEPS[1]), beat_key(3): translated(STEPS[2], "T3", obsolete=True)}
    texts, report = applied_to([STEPS[0], fixed], entries)
    assert texts == [STEPS[0], fixed] and report.stale == [beat_key(2)]


def test_an_untranslated_text_that_moved_is_untranslated_at_its_place() -> None:
    texts, report = applied_to(["Hello.", STEPS[0]], {beat_key(1): translated(STEPS[0], "")})
    assert texts == ["Hello.", STEPS[0]] and report.untranslated == [beat_key(2)] and not report.stale and not report.unknown


def test_top_level_overlays_without_an_id_move() -> None:
    lines = ["Watch the red line here", "Watch the blue line here"]
    data = {"scenes": [], "overlays": [{"type": "note", "text": text} for text in ["New", *lines]]}
    out, report = apply_translations(data, TranslationFile(entries={f"overlays.note{n}.text": translated(text, f"T{n}") for n, text in enumerate(lines, start=1)}))
    assert [overlay["text"] for overlay in out["overlays"]] == ["New", "T1", "T2"] and not report.reworded


def test_a_checked_translation_is_marked_with_the_source_it_was_checked_against() -> None:
    checked = translated(STEPS[0], "T1", old_source="Quite another text, long ago.")   # only the `stale` line was deleted
    fixed = STEPS[0].replace("reads", "reds")
    doc, _ = merge_template([TextItem(beat_key(1), fixed)], {}, TranslationFile(entries={beat_key(1): checked}), "pt", "en")
    assert doc.entries[beat_key(1)].old_source == STEPS[0] and applied_to([fixed], doc.entries)[0] == ["T1"]


def test_moved_items_of_every_key_form() -> None:
    params = {"nodes": ["New", "Start", {"id": "end", "label": "End"}], "edges": ["New -> Start: come", "Start -> end: go"], "items": ["x", {"text": "One"}]}
    entries = {
        "scenes.s.params.nodes[0]=id.label": translated("Start", "Início"),
        "scenes.s.params.nodes[1]=id.label": translated("End", "Fim"),
        "scenes.s.params.edges[0]$:": translated("go", "vai"),
        "scenes.s.params.items[0]=text.text": translated("One", "Um"),   # now a full mapping: another key, needs translate-template
    }
    out, report = apply_translations({"scenes": [{"id": "s", "params": params}]}, TranslationFile(entries=entries))
    assert out["scenes"][0]["params"] == {
        "nodes": ["New", {"id": "Start", "label": "Início"}, {"id": "end", "label": "Fim"}], "edges": ["New -> Start: come", "Start -> end: vai"],
        "items": ["x", {"text": "One"}],
    }
    assert report.stale == ["scenes.s.params.items[0]=text.text"] and len(report.moved) == 3


def test_references_follow_an_inserted_beat_and_item(make_project) -> None:
    root, _ = translated_project(make_project)
    data = yaml.safe_load((root / "video.yaml").read_text(encoding="utf-8"))
    bars = data["scenes"][0]
    bars["params"].update(labels=["Medium", "Fast", "Slow"], values=[3, 1, 2])
    bars["beats"].insert(0, {"text": "Hello.", "actions": [{"highlight": "bar:Medium"}]})
    write_yaml(root / "video.yaml", data)
    project = Project.load(root, variant="pt")
    first, second = project.config.scenes[0].beats
    assert project.config.scenes[0].params["labels"] == ["Medium", "Rápido", "Lento"]
    assert [a.targets() for a in first.actions + second.actions] == [["bar:Medium"], ["bar:Rápido"], ["bar:Lento", "bar1"]]
    assert project.translation is not None and not project.translation.broken
    assert not any("keep its source name" in w for w in validate_warnings(project))


def test_the_warning_of_a_translation_whose_source_changed(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    old = {PT_KEYS[0]: ("In 2019 we sold 40 of these.", "Em 2019 vendemos 40."), PT_KEYS[1]: ("Second beta.", "Segunda.")}
    entries = {key: {"source": source, "hash": source_hash(source), "text": text} for key, (source, text) in old.items()}
    scenes = minimal_config()["scenes"]
    scenes[0]["beats"][0]["text"] = "In 2019 we sold 45 of these."
    root = pt_project(make_project, entries, base={"scenes": scenes})
    project = Project.load(root, variant="pt")
    start, end = "translations (pt.yaml): {} keeps its translation, but its source changed: ", "check it, run `vidgen translate-template --variant pt`, then delete its `stale: true`"
    expected = [
        start.format(PT_KEYS[0]) + f'"…40…" -> "…45…"; {end}; the numbers differ',
        start.format(PT_KEYS[1]) + f'"…beta." -> "…beat."; {end}',
    ]
    assert reworded_warnings(project) == expected and set(expected) <= set(validate_warnings(project))
    assert untranslated_warnings(project) == [source_text_warning("custom")]
    assert main(["script", str(root), "--variant", "pt"]) == 0
    assert capsys.readouterr().err.count("keeps its translation") == 2
    assert project.translation is not None
    project.translation.reworded = {f"scenes.a.params.items[{n}]": Reworded("a b", "a  b", False) for n in range(10)}
    shown = reworded_warnings(project)
    assert len(shown) == 9 and "changed: only its spaces;" in shown[0] and "and 2 more texts" in shown[-1]
    assert reworded_warnings(project, spoken_only=True) == []


@pytest.mark.parametrize(
    ("old", "new", "shown"),
    [
        ("We load data.", "We quickly load data.", ('"We…"', '"We quickly…"')),
        ("Load the data.", "Now load the data.", ('"Load…"', '"Now load…"')),
        ("a b c d", "a d", ('"a b c…"', '"a…"')),
        ("これはとても長い文章で、単語の間に空白がないので文字で比べます。飲物です。", "これはとても長い文章で、単語の間に空白がないので文字で比べます。飲み物です。", ('"…飲…"', '"…飲み…"')),
    ],
)
def test_the_words_a_warning_shows(old: str, new: str, shown: tuple[str, str]) -> None:
    assert _shown_change(old, new) == shown


def test_merge_template_unit() -> None:
    old = TranslationFile(
        entries={
            "a": TranslationEntry(source="One", hash=source_hash("One"), text="Um"),
            "b": TranslationEntry(source="Two", hash=source_hash("Two"), text=None),
            "c": TranslationEntry(text="Três"),   # hand-written: no source / hash
        }
    )
    doc, stats = merge_template([TextItem("a", "One"), TextItem("c", "Three")], {}, old, "pt", "en")
    assert doc.entries["a"].text == "Um" and doc.entries["c"].text == "Três" and not doc.entries["c"].stale
    assert stats.kept == ["a", "c"] and stats.dropped == ["b"] and doc.language == "pt" and doc.source_language == "en"


def merge_texts(old: TranslationFile | None, texts: dict[str, str]) -> tuple[TranslationFile, MergeStats]:
    """The merge of ``old`` with a config of these texts; a second merge must change nothing."""
    items = [TextItem(key, source) for key, source in texts.items()]
    doc, stats = merge_template(items, {}, old, "pt", "en")
    loaded = TranslationFile.model_validate(yaml.safe_load(dump_translation_file(doc, "T", "variant 'pt'")))
    assert loaded == doc
    again, again_stats = merge_template(items, {}, loaded, "pt", "en")
    assert again == doc and again_stats.removed == stats.removed
    return doc, stats


def translated_file(texts: dict[str, tuple[str, str]]) -> TranslationFile:
    return TranslationFile(entries={k: TranslationEntry(source=s, hash=source_hash(s), text=t) for k, (s, t) in texts.items()})


def item_key(n: int, scene: str = "a") -> str:
    return f"scenes.{scene}.params.items[{n}]"


THREE_ITEMS = {item_key(0): ("One", "Um"), item_key(1): ("Two", "Dois"), item_key(2): ("Three", "Três")}


def test_a_deleted_items_translation_is_kept_and_returns() -> None:
    doc, stats = merge_texts(translated_file(THREE_ITEMS), {item_key(0): "Two", item_key(1): "Three"})
    assert [doc.entries[item_key(n)].text for n in (0, 1)] == ["Dois", "Três"] and stats.moved == [item_key(0), item_key(1)]
    assert doc.removed == [RemovedTranslation(key=item_key(0), source="One", hash=source_hash("One"), text="Um")]
    assert stats.removed == [item_key(0)] and not stats.dropped and not stats.obsolete
    # another scene does not take it
    other, stats = merge_texts(doc, {item_key(0): "Two", item_key(1): "Three", item_key(0, "b"): "One"})
    assert other.entries[item_key(0, "b")].text is None and stats.removed == [item_key(0)]
    # the source returns to the scene, before the key's own text would become stale
    back, stats = merge_texts(doc, {item_key(0): "Two", item_key(1): "One"})
    assert back.entries[item_key(1)] == TranslationEntry(source="One", hash=source_hash("One"), text="Um")
    assert stats.moved == [item_key(1)] and not stats.stale and [r.text for r in back.removed] == ["Três"]


def test_a_removed_stale_translation_returns_stale() -> None:
    old = translated_file(THREE_ITEMS)
    old.entries[item_key(0)] = TranslationEntry(source="One!", hash=source_hash("One!"), text="Um", stale=True, old_source="One")
    doc, _ = merge_texts(old, {item_key(0): "Two", item_key(1): "Three"})
    assert (doc.removed[0].stale, doc.removed[0].old_source) == (True, "One")
    back, stats = merge_texts(doc, {item_key(0): "One!", item_key(1): "Two", item_key(2): "Three"})
    assert back.entries == old.entries and not back.removed
    assert stats.stale == [item_key(0)] and stats.moved == [item_key(1), item_key(2)]


def test_a_stale_translation_that_moves_counts_as_stale() -> None:
    old = translated_file(THREE_ITEMS)
    old.entries[item_key(0)] = TranslationEntry(source="One!", hash=source_hash("One!"), text="Um", stale=True, old_source="One")
    doc, stats = merge_texts(old, {item_key(0): "New", item_key(1): "One!", item_key(2): "Two", item_key(3): "Three"})
    assert doc.entries[item_key(1)] == old.entries[item_key(0)]
    assert stats.stale == [item_key(1)] and stats.moved == [item_key(2), item_key(3)] and stats.translated == 2


def test_removed_translations_of_one_source() -> None:
    def removed(n: int, text: str) -> RemovedTranslation:
        return RemovedTranslation(key=item_key(n), source="One", hash=source_hash("One"), text=text)

    # an exact duplicate is listed once, another translation of the same source stays
    old = translated_file(THREE_ITEMS)
    old.removed = [removed(0, "Um"), removed(0, "Uma")]
    doc, stats = merge_texts(old, {item_key(0): "Two", item_key(1): "Three"})
    assert [r.text for r in doc.removed] == ["Um", "Uma"] and stats.removed == [item_key(0)] * 2
    # each key takes its own translation before an earlier item can
    doc, _ = merge_texts(TranslationFile(removed=[removed(1, "Um"), removed(3, "Uma")]), {item_key(0): "One", item_key(1): "One"})
    assert [doc.entries[item_key(n)].text for n in (0, 1)] == ["Uma", "Um"] and not doc.removed


def test_an_emptied_removed_list_loads() -> None:
    assert TranslationFile.model_validate(yaml.safe_load("entries: {a: x}\nremoved:\n")).removed == []


def test_removed_keys_are_checked() -> None:
    with pytest.raises(ValueError, match="is not a translation key"):
        TranslationFile.model_validate({"removed": [{"key": "a b", "text": "x"}]})


def test_translate_template_keeps_a_displaced_beat(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    def config(*beats: str) -> dict[str, Any]:
        return minimal_config(
            scenes=[{"id": "a", "type": "text_card", "params": {"text": "x"}, "beats": [{"text": text} for text in beats]}],
            variants={"pt": {"language": "pt-BR", "translations": "pt.yaml"}},
        )

    first, second = "First we load the data.", "Then we train the model."
    keys = [f"scenes.a.beats.a_b{n}.text" for n in (1, 2)]
    root = make_project(config(second, "But first we load the clean data."))
    path = root / "pt.yaml"
    old = translated_file({keys[0]: (first, "Primeiro carregamos os dados."), keys[1]: (second, "Depois treinamos o modelo.")})
    path.write_text(dump_translation_file(old, "T", "variant 'pt'"), encoding="utf-8")
    command = ["translate-template", str(root), "--variant", "pt"]
    assert main(command) == 0
    assert "1 moved, 1 removed" in capsys.readouterr().out
    written = path.read_text(encoding="utf-8")
    assert [(r.key, r.source, r.text) for r in load_doc(path).removed] == [(keys[0], first, "Primeiro carregamos os dados.")]
    assert main([*command, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["removed"] == [keys[0]] and path.read_text(encoding="utf-8") == written
    # loading and validating the project ignore the list
    project = Project.load(root, variant="pt")
    assert [b.text for b in project.config.scenes[0].beats] == ["Depois treinamos o modelo.", "But first we load the clean data."]
    assert project.translation is not None and not project.translation.stale and not project.translation.unknown
    # the sentence returns: its translation too, and the empty list is not written
    write_yaml(root / "video.yaml", config(second, first))
    assert main(command) == 0
    assert load_doc(path).entries[keys[1]].text == "Primeiro carregamos os dados."
    assert "removed" not in yaml.safe_load(path.read_text(encoding="utf-8"))


def test_template_needs_a_valid_lang(make_project) -> None:
    root = make_project(minimal_config(variants={"pt": {}}))
    assert main(["translate-template", str(root), "--variant", "pt", "--lang", "Portuguese please"]) == 1


def template_json(capsys: pytest.CaptureFixture[str], root: Path, *options: str) -> dict[str, Any]:
    capsys.readouterr()
    assert main(["translate-template", str(root), *options, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("name", ["video.yaml", "video.json"])
def test_template_starts_a_variant_in_a_new_language(make_project, capsys: pytest.CaptureFixture[str], name: str) -> None:
    root = make_project(minimal_config(), name=name)
    config = (root / name).read_text(encoding="utf-8")
    assert main(["translate-template", str(root), "--lang", "PT-br"]) == 0
    out, pasted = capsys.readouterr().out.split(
        f"next: add this to {name} (under an existing `variants:`, only the inner part), fill in the texts, then `vidgen validate`\n"
    )
    assert "note:" not in out and "next:" not in out + pasted
    entry = {"pt": {"language": "pt-BR", "translations": "translations/pt.yaml"}}
    assert (json.loads if name.endswith(".json") else yaml.safe_load)(pasted) == {"variants": entry}
    path = root / "translations" / "pt.yaml"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Translation of 'Test video' (variant 'pt')")
    assert (root / name).read_text(encoding="utf-8") == config   # never edited
    # again before the entry is in the config: the translation stays
    raw = yaml.safe_load(text)
    raw["entries"]["title"]["text"] = "Vídeo de teste"
    write_yaml(path, raw)
    doc = template_json(capsys, root, "--lang", "pt-BR")
    assert (doc["variant"], doc["new_variant"], doc["variants_entry"], doc["linked"], doc["translated"]) == (None, "pt", entry, False, 1)
    # the entry in the config: a variant, which the same command now updates
    make_project({**json.loads(config), **json.loads(pasted)} if name.endswith(".json") else yaml.safe_load(config + pasted), name=name)
    assert Project.load(root, variant="pt").config.title == "Vídeo de teste" and Project.load(root).config.title == "Test video"
    doc = template_json(capsys, root, "--lang", "pt-BR")
    assert (doc["variant"], doc["new_variant"], doc["variants_entry"], doc["linked"], doc["translated"]) == ("pt", None, None, True, 1)


def test_template_starts_a_named_variant(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(minimal_config(variants={"tall": {}}))
    command = ["translate-template", str(root), "--variant", "brasil"]
    assert main(command) == 1
    assert "unknown variant 'brasil'; available variants: tall; add --lang TAG to start it" in capsys.readouterr().err
    assert not (root / "translations").exists()
    doc = template_json(capsys, root, "--variant", "brasil", "--lang", "pt-BR", "--output", str(root / "br.yaml"))
    assert doc["variants_entry"] == {"brasil": {"language": "pt-BR", "translations": "br.yaml"}} and (root / "br.yaml").is_file()
    assert main(["translate-template", str(root), "--variant", "pt-BR", "--lang", "pt-BR"]) == 1
    assert "--variant pt-BR: a variant name has only letters, digits and _ (e.g. pt_BR)" in capsys.readouterr().err


def test_template_starts_a_variant_of_an_audio_only_project(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project({"title": "Talk", "sections": [{"title": "One", "beats": [{"text": "Hello."}]}]})
    assert template_json(capsys, root, "--variant", "pt", "--lang", "pt")["new_variant"] == "pt"


@pytest.mark.parametrize(
    ("variants", "lang", "variant", "new_variant"),
    [
        ({"pt": {"language": "pt-BR"}}, "pt-PT", None, "pt_PT"),
        ({"brasil": {"language": "PT-br"}, "tall": {}}, "pt-BR", "brasil", None),
        ({"brasil": {"language": "pt-BR"}}, "pt", "brasil", None),
        ({"any": {"language": "pt"}, "brasil": {"language": "pt-BR"}}, "pt-BR", "brasil", None),
        ({}, "en-GB", None, None),   # the base config's own language
    ],
)
def test_template_chooses_the_variant_by_language(
    make_project, capsys: pytest.CaptureFixture[str], variants: dict[str, Any], lang: str, variant: str | None, new_variant: str | None
) -> None:
    doc = template_json(capsys, make_project(minimal_config(variants=variants)), "--lang", lang)
    assert (doc["variant"], doc["new_variant"]) == (variant, new_variant)


def test_template_language_of_several_variants(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(minimal_config(variants={"pt": {"language": "pt-BR"}, "tall": {"language": "pt-BR"}, "es": {"language": "fr"}}))
    assert main(["translate-template", str(root), "--lang", "pt-BR"]) == 1
    assert "several variants are in this language: pt (pt-BR), tall (pt-BR); choose one with --variant NAME" in capsys.readouterr().err
    assert main(["translate-template", str(root), "--lang", "es"]) == 1
    assert "a variant or translation file already uses the name 'es'; give a new one with --variant NAME" in capsys.readouterr().err


def test_template_does_not_take_a_file_in_another_language(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project()
    assert template_json(capsys, root, "--lang", "pt-BR")["new_variant"] == "pt"
    assert template_json(capsys, root, "--lang", "pt-PT")["new_variant"] == "pt_PT"
    assert load_doc(root / "translations" / "pt.yaml").language == "pt-BR"


@pytest.mark.parametrize("pasted", [True, False])
def test_template_does_not_take_the_file_of_another_config(make_project, capsys: pytest.CaptureFixture[str], pasted: bool) -> None:
    root = make_project()
    entry = template_json(capsys, root, "--lang", "pt-BR")["variants_entry"]
    if pasted:
        make_project(minimal_config(variants=entry))
    path = root / "translations" / "pt.yaml"
    before = path.read_bytes()
    write_yaml(root / "tea.yaml", minimal_config(title="Tea"))
    tea = root / "tea.yaml"
    assert main(["translate-template", str(tea), "--variant", "pt", "--lang", "pt-BR"]) == 1
    assert "--variant pt: translations/pt.yaml holds the translations of video.yaml; give another name" in capsys.readouterr().err
    for _ in range(2):   # again: its own file, not a third name
        assert template_json(capsys, tea, "--lang", "pt-BR")["new_variant"] == "pt_BR"
    assert path.read_bytes() == before
    assert template_json(capsys, root, "--lang", "pt-BR")["rel"] == "translations/pt.yaml"


def test_template_of_a_base_config_with_translations(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(minimal_config(translations="mine.yaml"))
    (root / "mine.yaml").write_text("entries: {}\n", encoding="utf-8")
    doc = template_json(capsys, root, "--lang", "pt-BR")
    assert (doc["rel"], doc["linked"], doc["new_variant"]) == ("mine.yaml", True, None)


def test_validate_json_reports_translations(make_project, capsys: pytest.CaptureFixture[str]) -> None:
    root, _ = translated_project(make_project, texts={"title": "Título"})
    capsys.readouterr()
    assert main(["validate", str(root), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    (variant,) = doc["variants"]
    assert variant["language"] == "pt-BR"
    assert variant["translations"]["file"] == "translations/pt.yaml" and variant["translations"]["applied"] == 1
    assert any("texts are not translated" in w["message"] for w in doc["warnings"])


def test_project_texts_of_the_example() -> None:
    project = Project.load(ROOT / "examples" / "minimal", variant="pt")
    report = project.translation
    assert report is not None and report.language == "pt-BR"
    assert not report.stale and not report.unknown and not report.broken and len(report.applied) >= 50
    with extensions.project_session(project):
        items, references = project_texts(project)
    assert {i.key for i in items} == set(load_doc(ROOT / "examples" / "minimal" / "translations" / "pt.yaml").entries)
    assert references == report.references
    trend = project.scene("trend")
    assert trend.beats[1].actions[0].targets() == ["point:esparso@8"]
    assert project.audio_dir.name == "pt"


# ----- translations that differ from their source ------------------------------------------------

LEARNING = ("The learning rate is right 93 percent of the time.", "A taxa de aprendizagem acerta 39 por cento das vezes.")
LEARNING_WARNING = (
    'translations (pt.yaml): {}: source has 93, translation has 39; "learning rate" should be "taxa de aprendizado"; '
    "correct it, or add `checked: true` to the entry if it is right"
)


def difference_warnings(root: Path) -> list[str]:
    return [warning for warning in validate_warnings(Project.load(root, variant="pt")) if "checked: true" in warning]


def learning_project(make_project, source: str = LEARNING[0], **entry: Any) -> Path:
    scenes = minimal_config()["scenes"]
    scenes[0]["beats"][0]["text"] = source
    root = pt_project(make_project, {PT_KEYS[0]: translated(*LEARNING, **entry).model_dump(exclude_defaults=True)}, base={"scenes": scenes})
    write_yaml(root / "pt.yaml", {**yaml.safe_load((root / "pt.yaml").read_text(encoding="utf-8")), "glossary": {"learning rate": "taxa de aprendizado"}})
    return root


def test_validate_names_a_wrong_number_and_a_wrong_term(make_project) -> None:
    root = learning_project(make_project)
    assert difference_warnings(root) == [LEARNING_WARNING.format(PT_KEYS[0])]


def test_checked_silences_an_entry_until_its_source_changes(make_project) -> None:
    root = learning_project(make_project, checked=True)
    assert difference_warnings(root) == []
    data = yaml.safe_load((root / "video.yaml").read_text(encoding="utf-8"))
    data["scenes"][0]["beats"][0]["text"] = LEARNING[0].replace("right", "correct")
    write_yaml(root / "video.yaml", data)
    assert difference_warnings(root) == [LEARNING_WARNING.format(PT_KEYS[0])]
    assert main(["translate-template", str(root), "--variant", "pt"]) == 0
    doc = load_doc(root / "pt.yaml")
    assert not doc.entries[PT_KEYS[0]].checked and doc.glossary == {"learning rate": "taxa de aprendizado"}


def test_glossary_and_checked_survive_a_merge() -> None:
    entries = {item_key(n): translated(source, text, checked=True) for n, (source, text) in enumerate(THREE_ITEMS.values())}
    old = TranslationFile(glossary={"network": ["rede", "malha"], "PyTorch": "PyTorch"}, entries=entries)
    doc, _ = merge_texts(old, {item_key(0): "Two", item_key(1): "Three"})   # they moved; the first one is in `removed`
    assert doc.glossary == old.glossary and all(entry.checked for entry in [*doc.entries.values(), *doc.removed])


def test_a_long_list_of_differences_is_cut(make_project) -> None:
    scenes = minimal_config()["scenes"]
    scenes[0]["beats"] = [{"text": f"There are {n} of them."} for n in range(30, 40)]
    entries = {f"scenes.intro.beats.intro_b{n}.text": f"Existem {n + 50} deles." for n in range(1, 11)}
    warnings = translation_warnings(Project.load(pt_project(make_project, entries, base={"scenes": scenes}), variant="pt"))
    assert sum("translation has" in warning for warning in warnings) == 8 and "translations (pt.yaml): and 2 more translations differ from their source in a number or a glossary term" in warnings


@pytest.mark.parametrize("example", ["minimal", "cartoon-music-box"])
def test_the_translations_of_the_examples_do_not_differ(example: str) -> None:
    assert not [warning for warning in translation_warnings(Project.load(ROOT / "examples" / example, variant="pt")) if "checked: true" in warning]


# ----- outputs -----------------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.render
def test_rendered_variant_outputs_are_translated(make_project) -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg / ffprobe not found on PATH")
    from vidgen.render.pipeline import render_project

    scenes = [
        {"id": "a", "type": "text_card", "params": {"text": "Hello"}, "chapter": "Start", "beats": [{"text": "Hello there, how are you?"}]},
        {"id": "b", "type": "text_card", "params": {"text": "Bye"}, "chapter": "End", "duration": 1.0},
    ]
    data = minimal_config(output="out", preview={"width": 160, "height": 90, "fps": 5}, scenes=scenes)
    data["variants"] = {"pt": {"language": "pt-BR", "translations": "pt.yaml"}}
    root = make_project(data)
    write_yaml(root / "pt.yaml", {"entries": {"scenes.a.beats.a_b1.text": "Olá, tudo bem com você?", "scenes.b.chapter": "Fim"}})
    project = Project.load(root, variant="pt")
    result = render_project(project, preview=True, no_audio=True)
    assert "Olá, tudo bem com você?" in result.srt.read_text(encoding="utf-8")
    assert json.loads((project.render_dir(True) / "timings.json").read_text(encoding="utf-8"))["language"] == "pt-BR"
    assert "Fim" in project.chapters_path(True).read_text(encoding="utf-8")
    probe = subprocess.run(
        [shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(result.output)],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    audio = [s for s in json.loads(probe.stdout)["streams"] if s["codec_type"] == "audio"]
    assert audio and audio[0]["tags"]["language"] == "por"


def test_tts_voices_translated_beats_into_the_variant_folder(make_project, api: FakeAPI) -> None:  # noqa: F811
    root, project = translated_project(make_project, texts={"scenes.bars.beats.bars_b1.text": "Veja a barra rápida."})
    assert run(root) == 0   # the base: 3 beats into audio/
    assert main(["tts", str(root), "--variant", "pt"]) == 0
    assert api.texts()[-1] == "Veja a barra rápida."
    assert len(api.requests) == 4   # the two untranslated beats are copied from audio/
    pt = root / "audio" / "pt"
    assert sorted(p.name for p in pt.glob("*.mp3")) == ["bars_b1.mp3", "flow_b1.mp3", "trend_b1.mp3"]
    assert tts.format_audio_summary(tts.audio_status(project)) == "3 ok, 0 stale, 0 missing"
    video = root / "video.yaml"   # an edit of the source: the translation and its recording stay
    video.write_text(video.read_text(encoding="utf-8").replace("Look at the fast bar.", "Look at the fastest bar."), encoding="utf-8")
    project = Project.load(root, variant="pt")
    assert project.config.scenes[0].beats[0].text == "Veja a barra rápida."
    assert tts.format_audio_summary(tts.audio_status(project)) == "3 ok, 0 stale, 0 missing"


# ----- a variant in another language that still speaks the source text ----------------------------

PT_KEYS = ("scenes.intro.beats.intro_b1.text", "scenes.intro.beats.intro_b2.text", "scenes.main.beats.custom.text")


def source_text_warning(*beats: str, total: int = 3) -> str:
    return (
        f"{len(beats)} of {total} beats still have the source text (en) although this variant is in pt-BR: {', '.join(beats)}; translate them "
        "(`vidgen translate-template --variant pt`), or set the base config's `language:` if the texts are already in pt"
    )


def pt_project(make_project, entries: dict[str, Any] | None = None, base: dict[str, Any] | None = None, **variant: Any) -> Path:
    """The minimal project (3 beats) with a ``pt`` variant; ``entries``: its translation file's."""
    if entries is not None:
        variant["translations"] = "pt.yaml"
    root = make_project(minimal_config(**(base or {}), variants={"pt": {"language": "pt-BR", **variant}}))
    if entries is not None:
        write_yaml(root / "pt.yaml", {"version": 1, "language": "pt-BR", "entries": entries})
    return root


def test_validate_counts_source_text_beats_only_without_an_own_translation_file(make_project) -> None:
    def warnings(root: Path) -> tuple[list[str], list[str]]:
        project = Project.load(root, variant="pt")
        return untranslated_warnings(project), [w for w in validate_warnings(project) if "source text" in w]

    assert warnings(pt_project(make_project)) == ([source_text_warning("intro_b1", "intro_b2", "custom")], [source_text_warning("intro_b1", "intro_b2", "custom")])
    stale = {"source": "Old.", "hash": source_hash("Old."), "text": "Velho."}
    counted, shown = warnings(pt_project(make_project, {PT_KEYS[0]: "Olá.", PT_KEYS[1]: stale}))
    assert counted == [source_text_warning("intro_b2", "custom")] and shown and source_text_warning("intro_b2", "custom") not in shown


def test_validate_shows_only_the_file_warning_of_an_own_translation_file(make_project) -> None:
    missing = Project.load(pt_project(make_project, translations="none.yaml"), variant="pt")
    assert untranslated_warnings(missing) == [source_text_warning("intro_b1", "intro_b2", "custom")]
    [shown] = [w for w in validate_warnings(missing) if "source text" in w]
    assert "the file does not exist" in shown
    partly = Project.load(pt_project(make_project, {PT_KEYS[0]: "Olá."}), variant="pt")
    assert untranslated_warnings(partly) == [source_text_warning("intro_b2", "custom")]
    assert source_text_warning("intro_b2", "custom") not in validate_warnings(partly)


def test_no_source_text_warning_when_nothing_is_left_to_translate(make_project) -> None:
    scenes = minimal_config()["scenes"]
    for beat in (beat for scene in scenes for beat in scene["beats"]):
        beat["text"] = "Olá."
    variants: list[dict[str, Any]] = [
        {"entries": dict.fromkeys(PT_KEYS, "Olá.")},
        {"scenes": scenes},
        {"language": "en-GB"},
        {"base": {"language": "en"}, "language": "en-GB"},
        {"language": None, "format": {"width": 1280, "height": 720}},
    ]
    for variant in variants:   # each overwrites the project before it
        root = pt_project(make_project, **variant)
        assert untranslated_warnings(Project.load(root, variant="pt")) == [], variant
    assert untranslated_warnings(Project.load(root)) == []


def test_source_text_beats_skip_added_beats_and_texts_without_letters(make_project) -> None:
    scenes = minimal_config()["scenes"]
    scenes[0]["beats"][1]["text"] = "2024."
    longer = [{**scenes[0], "beats": [*scenes[0]["beats"], {"id": "added", "text": "Mais."}]}, scenes[1]]
    project = Project.load(pt_project(make_project, base={"scenes": scenes}, scenes=longer), variant="pt")
    assert untranslated_warnings(project) == [source_text_warning("intro_b1", "custom", total=4)]


def test_tts_warns_before_the_first_request(make_project, api: FakeAPI, capsys, monkeypatch) -> None:  # noqa: F811
    root = pt_project(make_project, {PT_KEYS[0]: "Olá."})
    assert run(root, "--variant", "pt", "--dry-run", "--json", "--beat", "intro_b1") == 0
    doc = json.loads(capsys.readouterr().out)
    assert source_text_warning("intro_b2", "custom") in [w["message"] for w in doc["warnings"]] and not api.requests

    requests_at_warning: list[int] = []

    def warned(project: Project) -> list[str]:
        requests_at_warning.append(len(api.requests))
        return untranslated_warnings(project)

    monkeypatch.setattr("vidgen.translation.untranslated_warnings", warned)
    assert run(root, "--variant", "pt", "--beat", "intro_b1") == 0
    assert capsys.readouterr().err.count(source_text_warning("intro_b2", "custom")) == 1
    assert requests_at_warning == [0] and len(api.requests) == 1


@pytest.mark.parametrize(("option", "target"), [([], "vidgen.render.pipeline.render_project"), (["--audio-only"], "vidgen.audio_only.render_audio")])
def test_render_warns_before_it_starts(make_project, monkeypatch, capsys, option: list[str], target: str) -> None:
    def stop(*args: Any, **kwargs: Any) -> None:
        raise VidgenError("render reached")

    monkeypatch.setattr(target, stop)
    root = pt_project(make_project)
    assert main(["render", str(root), "--variant", "pt", *option]) == 1
    err = capsys.readouterr().err
    assert err.count(source_text_warning("intro_b1", "intro_b2", "custom")) == 1 and err.index("source text") < err.index("render reached")
    assert main(["render", str(root), *option]) == 1
    assert "source text" not in capsys.readouterr().err
