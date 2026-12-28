"""Saved terminal sessions for ``terminal_compare``. Commands are data and are never run."""

from dataclasses import dataclass
from io import StringIO
from itertools import zip_longest
from pathlib import PureWindowsPath
from typing import Any

from pydantic import StrictInt, ValidationError

from vidgen.api import *


class TranscriptStep(SceneParams):
    """One submitted command, including an intentional blank command."""

    command: str
    """Exact input without its prompt."""
    stdout: str = ""
    """Standard output, including any final newline."""
    stderr: str = ""
    """Standard error, separate from standard output."""
    exit_code: StrictInt | None = None
    """Recorded integer exit code. Leave out when unknown."""


class Transcript(SceneParams):
    """A JSON object with steps and optional preamble, or just an array of steps."""

    steps: list[TranscriptStep] = Field(min_length=1)
    preamble: str = ""

    @model_validator(mode="before")
    @classmethod
    def _from_array(cls, value: Any) -> Any:
        return {"steps": value} if isinstance(value, list) else value

    @model_validator(mode="after")
    def _check_content(self) -> "Transcript":
        if not any(s.command.strip() or s.stdout.strip() or s.stderr.strip() or s.exit_code is not None for s in self.steps):
            raise ValueError("the session contains only blank steps without a recorded exit code")
        return self


def _text_transcript(text: str, prompt: str, continuation: str | None) -> Transcript:
    """Parse literal line prefixes. Only CRLF becomes LF. Output retains its line endings."""
    preamble: list[str] = []
    steps: list[TranscriptStep] = []
    command: list[str] = []
    output: list[str] = []

    def finish_step() -> None:
        steps.append(TranscriptStep(command="\n".join(command), stdout="".join(output)))
        command.clear()
        output.clear()

    for line in StringIO(text.replace("\r\n", "\n")):
        if line.startswith(prompt):
            if command:
                finish_step()
            command.append(line[len(prompt):].removesuffix("\n"))
        elif not command:
            preamble.append(line)
        elif continuation and not output and line.startswith(continuation):
            command.append(line[len(continuation):].removesuffix("\n"))
        else:
            output.append(line)
    # A final bare prompt is waiting for input. A blank command before another prompt is a step.
    if command and (command != [""] or output):
        finish_step()
    if not steps:
        raise ValueError(f"no submitted commands found with prompt {prompt!r} (include any space after the prompt)")
    return Transcript(steps=steps, preamble="".join(preamble))


class TranscriptSource(SceneParams):
    """One labelled session, supplied inline or read from a project file."""

    label: TranslatableStr
    """Name above this terminal."""
    steps: list[TranscriptStep] | None = None
    """Inline steps with command, stdout, stderr and optional exit_code. Give steps or path."""
    preamble: str = ""
    """Inline text printed before the first prompt."""
    path: str | None = None
    """Project-relative UTF-8 file. Use .json for structured steps or a text log with literal prompts."""
    prompt: str = "$ "
    """Literal command prefix, including any space. A final bare prompt waits for input."""
    continuation: str | None = None
    """Optional literal prefix of further input lines immediately after a prompt, before output."""

    @model_validator(mode="after")
    def _check_source(self) -> "TranscriptSource":
        if not self.label.strip():
            raise ValueError("label cannot be blank")
        if (self.steps is None) == (self.path is None):
            raise ValueError("give exactly one of 'steps' or 'path'")
        for name, prefix in (("prompt", self.prompt), ("continuation", self.continuation)):
            if prefix is not None and (not prefix or "\n" in prefix or "\r" in prefix):
                raise ValueError(f"{name} must be a nonempty single-line prefix")
        if self.continuation and (self.prompt.startswith(self.continuation) or self.continuation.startswith(self.prompt)):
            raise ValueError("prompt and continuation must not start with one another")
        if self.path is None:
            self.resolve()
        else:
            path = PureWindowsPath(self.path)  # Covers both slash styles and drive letters on every host.
            if not self.path.strip() or path.anchor or ".." in path.parts:
                raise ValueError("path must be a relative file name inside the project")
            if self.preamble:
                raise ValueError("with path, supply the preamble in the transcript file")
        return self

    def resolve(self, project: Any = None) -> Transcript:
        """Read a saved session from the given or active project. Inline steps need no project."""
        if self.steps is not None:
            return Transcript(steps=self.steps, preamble=self.preamble)
        try:
            path = (project if project is not None else current_project()).asset(self.path)
            if not path.is_file():
                raise VidgenError(f"{self.path}: expected a transcript file")
            with path.open(encoding="utf-8-sig", newline="") as stream:
                text = stream.read()
            if path.suffix.lower() == ".json":
                return Transcript.model_validate_json(text)
            return _text_transcript(text, self.prompt, self.continuation)
        except ValidationError as error:
            issue = error.errors(include_input=False)[0]
            where = ".".join(map(str, issue["loc"])) or "transcript"
            raise VidgenError(f"{self.path}: {where}: {issue['msg']}") from None
        except UnicodeDecodeError:
            raise VidgenError(f"{self.path}: expected a UTF-8 transcript") from None
        except (OSError, ValueError) as error:
            raise VidgenError(f"{self.path}: {error}") from None


@dataclass(frozen=True)
class ComparisonRow:
    """One 1-based line within a field. None is absent. Output and preamble keep their LF."""

    field: str
    number: int
    left: str | None
    right: str | None

    @property
    def differs(self) -> bool:
        """Whether the line differs, including whitespace or its absence on one side."""
        return self.left != self.right


@dataclass(frozen=True)
class StepComparison:
    """Two steps at the same 1-based position. A missing step is None."""

    number: int
    left: TranscriptStep | None
    right: TranscriptStep | None
    rows: tuple[ComparisonRow, ...]
    expected_exit_code: int | None

    @property
    def differences(self) -> tuple[str, ...]:
        """Fields that differ, or the side missing this step. Equality makes no correctness claim."""
        if self.left is None:
            return ("missing_left",)
        if self.right is None:
            return ("missing_right",)
        fields = tuple(dict.fromkeys(row.field for row in self.rows if row.differs))
        if self.left.exit_code != self.right.exit_code:
            fields += ("exit_code",)
        return fields

    @property
    def exit_status(self) -> str:
        """Classify recorded codes independently of text differences and unrecorded codes."""
        if self.left is None or self.right is None:
            return "missing"
        code = self.left.exit_code
        if code != self.right.exit_code:
            return "different"
        if code is None:
            return "unknown"
        if self.expected_exit_code is not None:
            return "expected" if code == self.expected_exit_code else "unexpected"
        return "zero" if code == 0 else "nonzero"


def _rows(left: TranscriptStep | None, right: TranscriptStep | None, preambles: tuple[str, str]) -> tuple[ComparisonRow, ...]:
    def lines(step: TranscriptStep | None, field: str, preamble: str) -> list[str]:
        if step is None:
            return []
        if field == "command":
            return step.command.split("\n")
        return list(StringIO(preamble if field == "preamble" else getattr(step, field)))

    rows = []
    for field in ("preamble", "command", "stdout", "stderr"):
        pairs = zip_longest(lines(left, field, preambles[0]), lines(right, field, preambles[1]))
        rows.extend(ComparisonRow(field, n, a, b) for n, (a, b) in enumerate(pairs, 1))
    return tuple(rows)


class ComparisonParams(SceneParams):
    """The two independent sources and the exit codes expected on both sides."""

    left: TranscriptSource
    """Left terminal session."""
    right: TranscriptSource
    """Right terminal session."""
    expected_exit_codes: dict[int, StrictInt] = Field(default_factory=dict)
    """Shared expected exit code by 1-based step, e.g. {2: 1}. Omitted codes are unclassified."""

    @field_validator("expected_exit_codes", mode="before")
    @classmethod
    def _step_numbers(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        codes = {}
        for step, code in value.items():
            if isinstance(step, str) and step.isdecimal():
                step = int(step)
            if not isinstance(step, int) or isinstance(step, bool) or step < 1:
                raise ValueError("step numbers must be positive integers starting at 1")
            if step in codes:
                raise ValueError(f"duplicate step number {step}")
            codes[step] = code
        return codes

    def compare(self, project: Any = None) -> list[StepComparison]:
        """Compare in order, reading project files as needed. Raise VidgenError for invalid files or step numbers."""
        def load(source: TranscriptSource, side: str) -> Transcript:
            try:
                return source.resolve(project)
            except VidgenError as error:
                raise VidgenError(f"{side}.path: {error}") from None

        left, right = load(self.left, "left"), load(self.right, "right")
        count = max(len(left.steps), len(right.steps))
        for step in self.expected_exit_codes:
            if step > count:
                raise VidgenError(f"expected_exit_codes: step {step} is past the last step ({count})")
        result = []
        for n, (a, b) in enumerate(zip_longest(left.steps, right.steps), 1):
            preambles = (left.preamble, right.preamble) if n == 1 else ("", "")
            result.append(StepComparison(n, a, b, _rows(a, b, preambles), self.expected_exit_codes.get(n)))
        return result
