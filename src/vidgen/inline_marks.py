"""Marks inside a text on screen: ``$formula$``, `` `code` `` and ``**bold**``.

:func:`parse` cuts a text into its pieces and :func:`plain_text` leaves the marks off (a formula as
readable characters); :func:`marked_text` gives the characters to draw and where the marked ones are,
which :mod:`vidgen.inline_text` draws. A mark without its partner stays as written, and so do prices
(``$5 to $10``), shell variables and ``2**3**4``; ``\\$``, `` \\` `` and ``\\*`` are the characters
themselves. No manim import.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, NamedTuple

from vidgen.drawable import drawable_text, drawn_texts, prose_text
from vidgen.text_units import WORD_END, WORD_START, normalize_text

if TYPE_CHECKING:
    from vidgen.project import Project

Kind = Literal["plain", "bold", "code", "math"]


class Piece(NamedTuple):
    """A piece of a text: its characters without the marks (of a formula, its TeX)."""

    kind: Kind
    text: str


_TOKEN = re.compile(
    r"(?P<path>(?<!\w)(?:[A-Za-z]:(?=\\)|\\(?=\\\w))(?:\\[$*]?|[^\s\\$`*])*)"   # C:\*.txt, \\host\$share: no escapes
    r"|\\(?P<escaped>[$`*])"
    # WORD_START, WORD_END: no letter or digit beside it ("don`t")
    rf"|{WORD_START}(?<!`)`(?P<code>[^`\n]*[^`\s][^`\n]*)`(?!`)"
    # not the start of a price ("$5 to 10$"), a shell variable, "$(pwd)-$(date)", "($)" or "'$'"; "10$\times$" is a formula
    rf"|(?:{WORD_START}(?<!\$)|(?<=\d)(?=\$[\\^]))\$(?![\s{{$'\"),;:]|[\d.,]+\s+[^\W\d_]{{2}}|\([^$\n]*\$\()"
    rf"(?P<math>(?:\\.|[^$`\\\n])+)(?<!\s)\$(?![{{$]){WORD_END}"
    r"|(?<!\*)(?P<stars>\*\*)(?!\*)"
)
#: Not beside the slash of a path: "src/**/test/**".
_BOLD_OPENS = re.compile(WORD_START + r"\*\*(?=[^\s/])")
#: At the end of a word, or in it: "**S**tochastic".
_BOLD_CLOSES = re.compile(rf"(?<!\s)\*\*{WORD_END}|(?<=[^\W\d_])\*\*(?=[^\W\d_])")


def parse(text: str) -> list[Piece]:
    """``text`` cut into its pieces, in order. Inside ``**bold**`` a formula and code keep their kind."""
    tokens = [(match.start(), match.end(), match.lastgroup, match[match.lastgroup]) for match in _TOKEN.finditer(text)]
    opens: dict[int, bool] = {}   # place of each ** that is a mark: whether it opens
    opened: int | None = None
    for start, _, kind, _ in tokens:
        if kind == "stars":
            if opened is not None and _BOLD_CLOSES.match(text, start):
                opens |= {opened: True, start: False}
                opened = None
            elif _BOLD_OPENS.match(text, start):
                opened = start
    pieces: list[Piece] = []
    prose: Kind = "plain"

    def add(kind: Kind, piece: str) -> None:
        if piece and pieces and pieces[-1].kind == kind and kind in ("plain", "bold"):
            pieces[-1] = Piece(kind, pieces[-1].text + piece)
        elif piece:
            pieces.append(Piece(kind, piece))

    position = 0
    for start, end, kind, content in tokens:
        add(prose, text[position:start])
        position = end
        if kind == "stars" and start in opens:
            prose = "bold" if opens[start] else "plain"
        else:
            add(kind if kind in ("code", "math") else prose, content)
    add(prose, text[position:])
    return pieces


#: A letter that is neither small nor capital: before and after it a sentence may end.
_MASK = "\u01c0"


class Run(NamedTuple):
    """Marked characters of a :class:`MarkedText`: ``text[start:end]``, of a formula its readable form."""

    start: int
    end: int
    kind: Kind
    tex: str = ""


@dataclass(frozen=True)
class MarkedText:
    """The characters of a text without its marks, and its marked ``runs`` in order."""

    text: str
    runs: tuple[Run, ...]

    def whole(self, start: int, end: int) -> tuple[int, int]:
        """The place ``start:end`` of :attr:`text`, with all of a formula that it has a part of."""
        for run in self.runs:
            if run.kind == "math":
                start = run.start if run.start < start < run.end else start
                end = run.end if run.start < end < run.end else end
        return start, end

    def whole_slice(self, place: str) -> str:
        """:meth:`whole` of a ``"[start:end]"`` slice."""
        start, end = self.whole(*(int(index) for index in place[1:-1].split(":")))
        return f"[{start}:{end}]"

    def masked(self, *kinds: Kind) -> str:
        """:attr:`text` with a letter for each character of the runs of ``kinds``: no line or sentence
        ends inside them."""
        text = self.text
        for run in self.runs:
            if run.kind in kinds:
                text = text[: run.start] + _MASK * (run.end - run.start) + text[run.end :]
        return text


#: Private-use characters that stand for a piece while emoji and spaces are tidied.
_ATOM, _BOLD, _END_BOLD = 0x10F000, "\U0010fffc", "\U0010fffd"


def marked_text(text: str) -> MarkedText | None:
    """``text`` as it is drawn, emoji and spaces tidied outside its code and formulas; ``None`` for a
    text without marks and escapes."""
    pieces = parse(text)
    if [piece.text for piece in pieces if piece.kind == "plain"] == [text] or not pieces:
        return None
    atoms = [piece for piece in pieces if piece.kind in ("code", "math")]
    numbers = iter(range(_ATOM, _ATOM + len(atoms)))
    coded = "".join(
        piece.text if piece.kind == "plain" else f"{_BOLD}{piece.text}{_END_BOLD}" if piece.kind == "bold" else chr(next(numbers))
        for piece in pieces
    )
    drawn, runs, bold_from = "", [], 0
    for char in normalize_text(prose_text(coded)):
        if char == _BOLD:
            bold_from = len(drawn)
        elif char == _END_BOLD:
            runs.append(Run(bold_from, len(drawn), "bold"))
        elif 0 <= ord(char) - _ATOM < len(atoms):
            kind, source = atoms[ord(char) - _ATOM]
            shown = _tex_text(source) if kind == "math" else _code_text(source)
            runs.append(Run(len(drawn), len(drawn) + len(shown), kind, source if kind == "math" else ""))
            drawn += shown
        elif char != " " or drawn[-1:] not in ("", " ", "\n"):   # an emoji left out beside a mark
            drawn += char
    if not drawn.strip():   # only emoji in marks
        return MarkedText(prose_text("".join(piece.text for piece in pieces)), ())
    return MarkedText(drawn, tuple(run for run in runs if run.start < run.end))


def plain_text(text: str, *, masked: bool = False) -> str:
    """``text`` without its marks, a formula as readable characters (``$x \\le \\pi$``: ``x ≤ π``),
    as it is drawn; a text without marks as it is. With ``masked``, code and formulas are as long but
    of letters only: where their periods and spaces must not count."""
    marked = marked_text(text)
    return text if marked is None else marked.masked("code", "math") if masked else marked.text


#: The characters around a piece of each kind.
_SIGNS: dict[Kind, str] = {"math": "$", "code": "`", "bold": "**"}


def mark_warnings(project: Project) -> list[str]:
    """``vidgen validate`` warnings: the on-screen texts with marks in a place that draws them as
    written (not in the scene type's :attr:`~vidgen.scene.NarratedScene.inline_marks`), by config path."""
    out = []
    for key, text, where, draws_marks in drawn_texts(project, lambda written: any(sign in written for sign in _SIGNS.values())):
        marked = [] if draws_marks else list(dict.fromkeys(piece for piece in parse(text) if piece.kind != "plain" and piece.text.strip()))
        if not marked:
            continue
        signs = ", ".join(f"{_SIGNS[kind]}{content.strip()}{_SIGNS[kind]}" for kind, content in marked)
        plain = ", ".join(_tex_text(content) if kind == "math" else content.strip() for kind, content in marked)
        instead = " or use `type: equation`" if any(piece.kind == "math" for piece in marked) else ""
        out.append(f"{key}: {signs} {'is' if len(marked) == 1 else 'are'} drawn as written{where}; write {plain}{instead}")
    return out


def _code_text(code: str) -> str:
    """``code`` as drawn: one glyph per emoji, its spaces kept (all but the first of a run do not break)."""
    drawn = drawable_text(code.strip().replace("\t", " "))[0]
    return re.sub(r"(?<= ) ", "\u00a0", drawn)


# ----- formulas as characters --------------------------------------------------------------------

#: Commands drawn as a letter: the space after one only ends its name.
_LETTERS = dict(zip(
    "alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi rho sigma tau upsilon phi varphi chi psi omega "
    "Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega hbar ell nabla partial sum prod int infty forall exists degree circ prime emptyset".split(),
    "αβγδϵεζηθϑικλμνξπρστυϕφχψωΓΔΘΛΞΠΣΥΦΨΩħℓ∇∂∑∏∫∞∀∃°∘′∅", strict=True,
))
_OPERATORS = dict(zip(
    "le leq ge geq ne neq approx equiv sim propto pm mp times cdot div in notin subset subseteq cup cap to rightarrow leftarrow Rightarrow "
    "Leftrightarrow iff implies mapsto ll gg cdots ldots dots mid langle rangle".split(),
    "≤≤≥≥≠≠≈≡∼∝±∓×·÷∈∉⊂⊆∪∩→→←⇒⇔⇔⇒↦≪≫⋯……|⟨⟩", strict=True,
))
#: Commands that only style their argument, or set the space or size around it.
_STYLES = frozenset("text textbf textit textrm mathrm mathbf mathit mathsf mathbb mathcal operatorname boldsymbol vec hat bar tilde dot ddot overline".split())
_NOTHING = frozenset("left right big Big bigl bigr Bigl Bigr displaystyle textstyle limits nolimits".split())
_RAISED = str.maketrans("0123456789+-=()nixTab", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱˣᵀᵃᵇ")
_LOWERED = str.maketrans("0123456789+-=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ")
#: The space after a letter's command (marked ``\0``) that only ends its name: "\\pi r", not "\\pi = 3".
_LETTER_END = re.compile(r"\0\s+(?=[^\W_]|[∂∇∑∏∫√])")
#: The end of a command drawn as its name (``\1``) with a letter or digit after it: "\\log{n}" is "log n".
_NAME_END = re.compile(r"\x01(?=\w)")
_TEX_TOKEN = re.compile(r"\\[A-Za-z]+\*?|\\.|\s+|.", re.DOTALL)


def _tex_text(tex: str) -> str:
    """``tex`` as readable characters; a command without a character of its own by its name."""
    return " ".join(_read_tex(iter(_TEX_TOKEN.findall(tex))).split()) or tex.replace("\\", "")


def _read_tex(tokens: Iterator[str], closing: str = "") -> str:
    """The text of ``tokens`` up to the token ``closing`` (or their end)."""
    out = ""
    for token in tokens:
        if token == closing:
            break
        out += _read_token(token, tokens)
    return _closed(out)


def _closed(text: str) -> str:
    """``text`` with the ends of commands (``\\0``, ``\\1``) settled."""
    return _NAME_END.sub(" ", _LETTER_END.sub("", text)).replace("\0", "").replace("\1", "")


def _read_token(token: str, tokens: Iterator[str]) -> str:
    """The text of ``token`` and of the arguments it takes from ``tokens``; a letter's command
    gives the letter and ``\\0``, one without a character its name and ``\\1``."""
    name = token[1:].rstrip("*") if token[0] == "\\" else ""
    if token == "{":
        return _read_tex(tokens, "}")
    if token in ("^", "_"):
        argument = _argument(tokens)
        table = _RAISED if token == "^" else _LOWERED
        small = argument.translate(table)
        return "°" if argument == "∘" else argument if argument == "′" else small if all(ord(c) in table for c in argument) else token + _grouped(argument)
    if name in ("frac", "dfrac", "tfrac"):
        above = _grouped(_argument(tokens))
        return f"{above}/{_grouped(_argument(tokens))}"
    if name == "sqrt":
        return "√" + _grouped(_argument(tokens))
    if name in _STYLES:
        return _argument(tokens)
    if name in _NOTHING or token in ("}", "&", "\\!"):
        return ""
    if name in _LETTERS:
        return _LETTERS[name] + "\0"
    if name in _OPERATORS:
        return _OPERATORS[name]
    if name.isalpha():
        return " " if name in ("quad", "qquad") else name + "\1"
    if token in ("\\,", "\\;", "\\:", "\\ ", "\\\\", "~"):
        return " "
    return name or {"'": "′", "-": "−"}.get(token, token)


def _argument(tokens: Iterator[str]) -> str:
    """The text of the next token that is no space, with its own arguments."""
    token = next((token for token in tokens if not token.isspace()), None)
    return "" if token is None else _closed(_read_token(token, tokens))


def _grouped(text: str) -> str:
    """``text``, in parentheses if more than a word or a number."""
    return text if re.fullmatch(r"[\w.]*|\S", text) else f"({text})"
