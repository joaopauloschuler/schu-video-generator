"""Saved terminal sessions, ordinal comparison and exact row differences, without rendering."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.runtime import use_context
from vidgen.scenes.terminal_transcript import ComparisonParams, TranscriptSource, TranscriptStep
from vidgen.yamlload import load_yaml


@pytest.fixture
def project(make_project: Callable[..., Path]) -> Project:
    return Project.load(make_project())


def inline(*steps: dict[str, Any], label: str = "A") -> TranscriptSource:
    return TranscriptSource(label=label, steps=list(steps))


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ({}, "exactly one"),
        ({"path": "a.log", "steps": [{"command": "ls"}]}, "exactly one"),
        ({"steps": []}, "at least 1 item"),
        ({"steps": [{"command": " "}, {"command": ""}]}, "only blank steps"),
        ({"steps": [{"stdout": "a"}]}, "command"),
        ({"steps": [{"command": "ls", "output": "a"}]}, "Extra inputs"),
        ({"steps": [{"command": "ls", "stdout": 4}]}, "valid string"),
        ({"steps": [{"command": "ls", "exit_code": False}]}, "valid integer"),
        ({"steps": [{"command": "ls", "exit_code": "1"}]}, "valid integer"),
        ({"path": ""}, "relative file name"),
        ({"path": "/tmp/log.txt"}, "relative file name"),
        ({"path": r"C:\logs\a.txt"}, "relative file name"),
        ({"path": "logs/../a.txt"}, "relative file name"),
        ({"path": "a.log", "preamble": "extra"}, "in the transcript file"),
        ({"path": "a.log", "prompt": ""}, "prompt must be"),
        ({"path": "a.log", "prompt": "$\n"}, "prompt must be"),
        ({"path": "a.log", "continuation": "\r"}, "continuation must be"),
        ({"path": "a.log", "prompt": ">", "continuation": ">> "}, "must not start"),
    ],
)
def test_invalid_source(source: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        TranscriptSource(label="A", **source)


def test_label_is_required_and_visible() -> None:
    for source in ({"path": "a.log"}, {"path": "a.log", "label": "  "}):
        with pytest.raises(ValidationError, match="label"):
            TranscriptSource.model_validate(source)


@pytest.mark.parametrize("final_prompt", ["", "[%] ", "[%] \n"])
def test_prompt_log_preserves_blank_steps_whitespace_preamble_and_continuations(project: Project, final_prompt: str) -> None:
    text = (
        "  Welcome!  \n\n"
        "[%] \n"
        "[%]  print \n...   café  \n... \n"
        "  café\t \n\n... after output\n"
        "[%] \n"
        "[%] done\n" + final_prompt
    )
    (project.root / "log.txt").write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    source = TranscriptSource(label="Log", path="log.txt", prompt="[%] ", continuation="... ")
    session = source.resolve(project)
    assert session.preamble == "  Welcome!  \n\n"
    assert session.steps == [
        TranscriptStep(command=""),
        TranscriptStep(command=" print \n  café  \n", stdout="  café\t \n\n... after output\n"),
        TranscriptStep(command=""),
        TranscriptStep(command="done"),
    ]


def test_prompt_log_never_infers_status_or_strips_timestamps(project: Project) -> None:
    text = "12:04 $ not a prompt\n$ run\n12:05 error\nexit 2  "
    (project.root / "tool.log").write_text(text, encoding="utf-8")
    source = TranscriptSource(label="A", path="tool.log")
    with use_context(project):
        session = source.resolve()
    assert session.preamble == "12:04 $ not a prompt\n"
    assert session.steps == [TranscriptStep(command="run", stdout="12:05 error\nexit 2  ")]


@pytest.mark.parametrize("name", ["session.log", "session.json"])
def test_utf8_bom_is_removed_only_at_the_start_of_a_file(project: Project, name: str) -> None:
    steps = [{"command": "first", "stdout": "  \ufeffcafé \n"}, {"command": "second"}]
    log = "$ first\r\n  \ufeffcafé \r\n$ second\r\n"
    text = json.dumps(steps, ensure_ascii=False) if name.endswith(".json") else log
    (project.root / name).write_bytes(text.encode("utf-8-sig"))
    params = ComparisonParams(left={"label": "Log", "path": name}, right=inline(*steps))
    assert [step.differences for step in params.compare(project)] == [(), ()]


@pytest.mark.parametrize("wrapped", [False, True])
def test_json_and_inline_steps_are_identical_including_crlf(project: Project, wrapped: bool) -> None:
    steps = [{"command": "  cat\n", "stdout": "\tø \r\n\n", "stderr": "warning\r", "exit_code": 2}, {"command": "end"}]
    preamble = " tool v1\n" if wrapped else ""
    payload = {"steps": steps, "preamble": preamble} if wrapped else steps
    folder = project.root / "logs"
    folder.mkdir()
    (folder / "a.JSON").write_text(json.dumps(payload), encoding="utf-8")
    params = ComparisonParams(left={"label": "A", "path": "logs/a.JSON"}, right={"label": "B", "steps": steps, "preamble": preamble})
    a, b = params.compare(project)
    assert a.left == a.right == TranscriptStep(**steps[0])
    assert a.exit_status == "nonzero" and b.exit_status == "unknown"
    assert a.differences == b.differences == ()
    assert [row.left for row in a.rows if row.field == "preamble"] == ([preamble] if wrapped else [])
    assert [row.left for row in b.rows] == ["end"]


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("missing.log", None, "asset not found"),
        ("bad.log", b"\xff", "UTF-8"),
        ("empty.log", b"", "no submitted commands"),
        ("banner.txt", b"hello\n$ ", "no submitted commands"),
        ("other.txt", b"> echo hi\nhi\n", "prompt"),
        ("bad.json", b"[", "Invalid JSON"),
        ("empty.json", b'{"steps":[]}', "at least 1 item"),
        ("blank.json", b'[{"command":""}]', "only blank steps"),
        ("wrong.json", b'[{"command":"ok"},{"command":"a","exit_code":1.5}]', "steps.1.exit_code"),
        ("typo.json", b'[{"command":"ls","stder":"a"}]', "steps.0.stder"),
    ],
)
def test_file_errors_include_the_side_and_file(project: Project, name: str, content: bytes | None, message: str) -> None:
    if content is not None:
        (project.root / name).write_bytes(content)
    params = ComparisonParams(left=inline({"command": "ls"}), right={"label": "B", "path": name})
    with pytest.raises(VidgenError, match=message) as error:
        params.compare(project)
    assert str(error.value).startswith("right.path: ") and name in str(error.value)


def test_directory_is_not_a_transcript(project: Project) -> None:
    (project.root / "logs").mkdir()
    with pytest.raises(VidgenError, match="logs: expected a transcript file"):
        TranscriptSource(label="B", path="logs").resolve(project)


def test_row_differences_include_missing_lines_blank_input_and_line_endings() -> None:
    left = TranscriptSource(label="A", preamble="A\n", steps=[{"command": "x\n", "stdout": "a\n \nend\n", "stderr": "b", "exit_code": 0}])
    right = inline({"command": "x", "stdout": "a\n\nend", "stderr": "b ", "exit_code": 1}, label="B")
    step, = ComparisonParams(left=left, right=right).compare()
    assert step.differences == ("preamble", "command", "stdout", "stderr", "exit_code")
    assert [(r.field, r.number, r.left, r.right) for r in step.rows if r.differs] == [
        ("preamble", 1, "A\n", None),
        ("command", 2, "", None),
        ("stdout", 2, " \n", "\n"),
        ("stdout", 3, "end\n", "end"),
        ("stderr", 1, "b", "b "),
    ]


def test_steps_compare_in_order_without_realigning_commands() -> None:
    short = inline({"command": "end"})
    long = inline({"command": "first"}, {"command": "end"}, label="B")
    first, second = ComparisonParams(left=short, right=long).compare()
    assert first.number == 1 and first.differences == ("command",)
    assert second.number == 2 and second.differences == ("missing_left",)
    assert second.left is None and second.right == TranscriptStep(command="end")
    assert second.exit_status == "missing" and second.rows[0].differs
    assert ComparisonParams(left=long, right=short).compare()[1].differences == ("missing_right",)


@pytest.mark.parametrize(
    ("left", "right", "expected", "status"),
    [
        (None, None, 2, "unknown"),
        (None, 0, None, "different"),
        (1, 2, 1, "different"),
        (0, 0, None, "zero"),
        (2, 2, None, "nonzero"),
        (2, 2, 2, "expected"),
        (2, 2, 1, "unexpected"),
        (0, 0, 2, "unexpected"),
    ],
)
def test_exit_status_and_differences_are_independent(left: int | None, right: int | None, expected: int | None, status: str) -> None:
    a = inline({"command": "run", "exit_code": left})
    b = inline({"command": "run", "exit_code": right}, label="B")
    codes = {} if expected is None else {"1": expected}
    step, = ComparisonParams(left=a, right=b, expected_exit_codes=codes).compare()
    assert step.exit_status == status and step.expected_exit_code == expected
    assert step.differences == (() if left == right else ("exit_code",))


@pytest.mark.parametrize("codes", [{0: 1}, {False: 1}, {1.5: 1}, {1: 1, "1": 2}, {1: True}, {1: "2"}])
def test_invalid_expectations(codes: dict[Any, Any]) -> None:
    side = inline({"command": "run"})
    with pytest.raises(ValidationError, match="expected_exit_codes"):
        ComparisonParams(left=side, right=side, expected_exit_codes=codes)


def test_step_number_with_a_leading_zero_is_the_number_yaml_reads() -> None:
    side = inline({"command": "run"})
    assert ComparisonParams(left=side, right=side, expected_exit_codes=load_yaml("{010: 1}")).expected_exit_codes == {8: 1}


def test_expectation_after_last_recorded_step(project: Project) -> None:
    (project.root / "a.log").write_text("$ go\n$ ", encoding="utf-8")
    params = ComparisonParams(left={"label": "A", "path": "a.log"}, right=inline({"command": "go"}), expected_exit_codes={2: 1})
    with pytest.raises(VidgenError, match="expected_exit_codes: step 2"):
        params.compare(project)
