"""``vidgen plan``: a draft video from an outline or script, with no AI involved.

:func:`make_plan` turns the blocks of :func:`vidgen.outline.parse_outline` (or of a slide deck,
:func:`vidgen.pptx_outline.read_deck`) into scenes:

- **Structure.** A single H1 at the top is the title (a short first paragraph its subtitle, the
  rest of the opening prose the hook). The highest remaining heading level makes *sections*, the
  next one *units* inside them; each unit (heading + blocks) becomes one or more scenes. When the
  narration runs over :data:`CHAPTER_SECONDS` and there are at least three sections, every section
  starts with a silent ``chapter`` card and the video gets a ``progress_bar`` (the author guide's
  rule for videos over 2 minutes). A last section called Summary / Conclusion / Recap ... ends
  with an ``end_card``.
- **Cues → scene types.** A bullet list → ``bullets``, or ``icon_grid`` when every item is a
  short noun with a matching icon (:func:`vidgen.icons.match_icon`); numbered steps →
  ``process``; dated items → ``timeline``; a table → ``table`` (a numeric two-column table →
  ``bar_chart``); a chart of a deck → ``bar_chart``, ``line_chart`` or ``pie``; code → ``code``
  (``code_walkthrough`` over :data:`CODE_LINES` lines); display
  maths → ``equation`` (``equation_derivation`` from three steps); an image → ``image``; a
  blockquote → ``quote``; ``A -> B -> C`` → ``diagram``; "A vs B" headings and pros / cons lists →
  ``comparison``; prose with a prominent number → ``stat``; other prose → ``bullets`` of its
  compressed sentences or a ``text_card``.
- **Narration.** Prose is cut into beats of 6-15 words (:func:`vidgen.prose.narration_beats`),
  matched to the scene's reveal steps (one beat per item, by shared words when the counts
  differ); a step without prose gets a placeholder beat marked TODO. On-screen texts are
  compressed (:func:`vidgen.prose.compress`): headings ≤ 5 words, items ≤ 6, labels ≤ 3.

Every scene carries the reason for its type and TODOs for the agent who refines the draft;
:mod:`vidgen.plan_yaml` writes them as ``# plan:`` / ``# TODO:`` comments. Deterministic: the
same input and options give the same plan. Manim is imported only to plan a table.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from vidgen.amounts import Headline, common_measure, find_amounts, headline_amount, plain_number, read_measure, tidy, unit_suffix
from vidgen.icons import IconInfo, builtin_icons, match_icon
from vidgen.languages import language_rules, primary_language
from vidgen.outline import Block, Chart, Code, Heading, Image, ListBlock, Math, Paragraph, Quote, Table, plain
from vidgen.prose import compress, merge_short, narration_beats, sentence, sentence_spans, split_long, split_sentences, words
from vidgen.text_units import estimated_words

#: Words per second used for the estimate (schu-video-generator's ``narration.words_per_second`` default).
WORDS_PER_SECOND = 2.6
#: Seconds of silence after each beat (the init template's ``narration.pad``).
PAD = 0.35
#: Narration longer than this (seconds) with at least three sections gets chapter cards.
CHAPTER_SECONDS = 120.0
#: Length of a chapter card (silent).
CHAPTER_CARD_SECONDS = 2.5
#: Longest listing shown whole by ``code``; longer code becomes a ``code_walkthrough``.
CODE_LINES = 15
#: Most steps of a walkthrough the planner makes.
WALK_STEPS = 6
#: On-screen word limits of the author guide.
HEADING_WORDS = 5
TITLE_WORDS = 7
ITEM_WORDS = 6
LABEL_WORDS = 3
#: A list item of at most this many words is a short noun (a candidate for ``icon_grid``).
NOUN_WORDS = 3
#: Most items per ``bullets`` scene made from prose; most points per comparison column.
MAX_ITEMS = 5
MAX_POINTS = 4
#: A beat with more words than this gets a TODO (the guide: "a beat over ~20 words is two beats").
LONG_BEAT = 20

_SUMMARY = re.compile(
    r"^(?:\d+[.)]\s*)?(summary|conclusions?|recap|wrap[- ]?up|takeaways?|key takeaways|in summary|in short|next steps|"
    r"resumo|conclus(?:ão|ões|ao|oes)|recapitulando|próximos passos|resumen|conclusión|zusammenfassung|fazit|"
    r"riassunto|conclusione|résumé)\b",
    re.IGNORECASE,
)
_VS = re.compile(r"^(.+?)\s+(?:vs\.?|versus|x|contra)\s+(.+?)[?!.]?$", re.IGNORECASE)
_CHOICE = re.compile(r"^(.+?)\s+(?:or|ou|o|oder)\s+(.+?)\?$", re.IGNORECASE)
_PROS = re.compile(r"^(pros?|advantages?|benefits?|strengths?|good|prós|vantagens|benefícios|pontos fortes)\b", re.IGNORECASE)
_CONS = re.compile(r"^(cons?|disadvantages?|drawbacks?|weaknesses?|bad|risks?|contras|desvantagens|riscos|pontos fracos)\b", re.IGNORECASE)
_ARROW = re.compile(r"\s*(?:->|→|=>|⟶|-->)\s*")
_LEAD = re.compile(r"^(.{1,48}?)\s*(?::|—|–|\s-)\s+(.+)$")
#: A bold lead and the ``:``, ``.`` or dash after it; a ``**`` inside one of its code spans does not end it.
_BOLD_LEAD = re.compile(r"^\*\*(?P<lead>(?:(?P<ticks>`+)(?!`)(?:(?!(?P=ticks)).)+(?P=ticks)|[^`\n])+?)\*\*(?:[:.]|\s*(?:—|[-–](?=\s)))?\s*(?P<description>.*)$")
_MONTHS = (
    "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|july|august|september|"
    "october|november|december|janeiro|fevereiro|março|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro"
)
#: A separator must follow what may also be a count ("500 AD campaigns", "2019 - 1500 users joined").
_THEN_SEPARATOR = r"(?=\s*[:,—–]|\s+-\s)"
_DATE = re.compile(
    rf"""^(
        \d{{1,4}}\s?(?-i:BCE?\s?[-–—]\s?(?:AD\s)?\d{{1,4}}(?:\s?(?:BCE?|AD|CE))?){_THEN_SEPARATOR}
      | \d{{1,4}}(?:\s?[-–—]\s?\d{{1,4}})?\s?(?-i:BCE?|(?:AD|CE){_THEN_SEPARATOR})
      | (?-i:AD)\s\d{{1,4}}{_THEN_SEPARATOR}
      | \d{{4}}(?:-\d{{4}}|[–—]\d{{2}}(?:\d{{2}})?)(?![-–—]\d)
      | \d{{4}}\s+[-–—]\s+\d{{2}}(?:\d{{2}})?{_THEN_SEPARATOR}
      | (?:(?:{_MONTHS})\.?\s+)?\d{{4}}s?(?:-\d{{2}}(?:-\d{{2}})?)?
      | q[1-4]\s+\d{{4}}
    )(?![A-Za-z0-9_]|[.,]\d)\s*(?::|—|–|-|,)?\s*(.*)$""",
    re.IGNORECASE | re.VERBOSE,
)
_SLUG = re.compile(r"[^a-z0-9]+")


@dataclass
class PlannedScene:
    """One scene of the draft: its config (``id``, ``type``, ``params``, beat texts or a silent
    ``duration``), why the planner chose the type (``reason``) and what the agent should check
    (``todos``)."""

    id: str
    type: str
    params: dict[str, Any]
    beats: list[str] = field(default_factory=list)
    duration: float | None = None
    reason: str = ""
    todos: list[str] = field(default_factory=list)

    def config(self) -> dict[str, Any]:
        """The scene as a ``video.yaml`` entry."""
        entry: dict[str, Any] = {"id": self.id, "type": self.type, "params": self.params}
        if self.beats:
            entry["beats"] = [{"text": text} for text in self.beats]
        else:
            entry["duration"] = self.duration
        return entry

    @property
    def words(self) -> int:
        """Words of narration."""
        return sum(words(b) for b in self.beats)

    @property
    def estimated_duration(self) -> float:
        """Seconds, estimated from the word count like an unvoiced preview."""
        if not self.beats:
            return float(self.duration or 0.0)
        return sum(estimated_words(b) / WORDS_PER_SECOND + PAD for b in self.beats)


@dataclass
class Plan:
    """The draft: ``title``, ``scenes``, the video's ``language``, whether it has chapter cards,
    the ``assets`` to copy into the project (``{project path: source file}``) and ``notes``
    (TODOs about the whole video)."""

    title: str
    scenes: list[PlannedScene]
    language: str | None = None
    chapters: bool = False
    assets: dict[str, Path] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def estimated_duration(self) -> float:
        """Seconds, estimated from the narration's word count."""
        return sum(s.estimated_duration for s in self.scenes)

    @property
    def todo_count(self) -> int:
        """TODOs in the plan (scenes' and the video's)."""
        return len(self.notes) + sum(len(s.todos) for s in self.scenes)


@dataclass(frozen=True)
class PlanOptions:
    """What the planner needs besides the blocks: a ``title`` overriding the document's (and the
    ``default_title`` when it has none), the ``language`` (BCP-47; ``None``: English rules), the
    folder images are relative to (``base``), the icons to choose from (default: the built-in
    set) and whether a long video gets ``chapters`` (cards and a progress bar)."""

    title: str | None = None
    default_title: str = "Untitled"
    language: str | None = None
    base: Path | None = None
    icons: dict[str, IconInfo] | None = None
    chapters: bool = True


@dataclass
class _Unit:
    """A heading and its blocks: one or more scenes; ``section`` is the top-level section it
    belongs to (-1: the opening), ``summary`` marks the closing unit."""

    heading: str
    blocks: list[Block]
    section: int
    summary: bool = False


@dataclass
class _Cue:
    """A visual cue of a unit with its ``label`` (a ``Pros:`` line, a deeper heading) and the
    prose beats written ``before`` it and, for the last cue, ``after`` it. ``narrated``: they are
    the speaker notes of a slide, its whole narration, so the items of a list are only shown."""

    block: Block
    label: str = ""
    before: list[str] = field(default_factory=list)
    after: list[str] = field(default_factory=list)
    narrated: bool = False

    @property
    def raw(self) -> list[str]:
        """Every prose sentence of the cue, in order (tiny ones not merged)."""
        return [*self.before, *self.after]

    @property
    def prose(self) -> list[str]:
        """The cue's narration beats: its sentences with tiny ones merged."""
        return merge_short(self.raw)


class _Planner:
    """State of one planning run: options, used scene ids, assets."""

    def __init__(self, options: PlanOptions) -> None:
        self.options = options
        self.language = options.language
        self.icons = options.icons if options.icons is not None else builtin_icons()
        self.ids: set[str] = set()
        self.assets: dict[str, Path] = {}
        #: Links of the closing unit (shown on the end card).
        self.links: list[str] = []
        rules = language_rules(options.language)
        self.leaning = rules.clinging | rules.conjunctions | rules.prepositions

    # ----- helpers ---------------------------------------------------------------------------

    def scene_id(self, *hints: str) -> str:
        """A new scene id from the first usable hint (a heading, a label, the type)."""
        base = ""
        for hint in hints:
            words_ = [w for w in _SLUG.split(_ascii(hint).lower()) if w and w not in self.leaning]
            base = "_".join(words_[:3])[:24].strip("_")
            if base:
                break
        base = base or "scene"
        if base[0].isdigit():
            base = f"s{base}"
        candidate, n = base, 2
        while candidate in self.ids:
            candidate = f"{base}_{n}"
            n += 1
        self.ids.add(candidate)
        return candidate

    def beats(self, texts: Sequence[str]) -> list[str]:
        """Narration beats of prose paragraphs (inline Markdown removed)."""
        return [b for t in texts for b in narration_beats(plain(t).text, self.language)]

    def sentences(self, texts: Sequence[str]) -> list[str]:
        """The sentences of prose paragraphs, long ones cut, tiny ones not merged yet (so that
        one sentence per list item can still be matched)."""
        return [p for t in texts for s in split_sentences(plain(t).text, self.language) for p in split_long(s, self.language)]

    def short(self, text: str, limit: int) -> str:
        """``text`` (already without inline Markdown) compressed to ``limit`` words (never empty)."""
        return compress(text, limit, self.language) or " ".join(text.split()[:limit]) or "TODO"

    def short_labels(self, texts: Sequence[str], limit: int) -> list[str]:
        """:meth:`short` for each of ``texts``; labels of different texts that come out equal
        get more words, up to their full text, until they differ."""
        labels = [self.short(text, limit) for text in texts]
        full = [" ".join(text.split()).rstrip(" .,;:") for text in texts]
        for more in range(limit + 1, max([limit, *map(words, full)]) + 2):
            equal = [i for i, label in enumerate(labels) if len({f for f, other in zip(full, labels) if other == label}) > 1]
            for i in equal:
                labels[i] = self.short(texts[i], more) if more <= words(full[i]) else full[i] or labels[i]
        return labels

    def short_markdown(self, markdown: str, limit: int) -> str:
        """:meth:`short` for text as the outline writes it (its inline Markdown removed)."""
        return self.short(plain(markdown).text, limit)

    def keywords(self, text: str) -> set[str]:
        """Content-word stems of plain ``text`` (first 5 letters of words of 3+ letters, not leaning
        words): what a beat and a label share when the beat talks about the label."""
        out = set()
        for raw in re.findall(r"[\wÀ-ÿ]+", text.lower()):
            if len(raw) >= 3 and raw not in self.leaning:
                out.add(raw[:5])
        return out

    # ----- beats for reveal steps ---------------------------------------------------------------

    def fit(
        self,
        labels: list[str],
        step_texts: list[str | None],
        sentences: list[str],
        after: Sequence[str] = (),
        filler: list[str] | None = None,
        spoken: list[str] | None = None,
        items: bool = False,
        narrated: bool = False,
    ) -> tuple[list[str], list[str], list[str], list[str]]:
        """Beats for ``labels`` (one reveal step each) from the scene's prose ``sentences`` (the
        last ones, ``after``, written after the cue) and the steps' own sentences
        (``step_texts``); returns ``(intro beats, step beats, outro beats, todos)``. In order, with the
        sentences as they are, then with tiny ones merged (:func:`merge_short`): one per step;
        the ones after the cue for the steps and the ones before as an intro. Then sentences
        matched to the steps by the words they share; the steps' own sentences; the merged beats
        as they are (extra ones hold the last step); placeholders for steps without a beat (the
        step's ``filler`` sentence, else its ``spoken`` text, the item before it was cut into a
        label, else its label, as a sentence). The steps' own sentences keep the prose before and
        after the cue around them. ``items``: the steps are list items, so when one has its own
        sentence, prose replaces them only when the sentences on one side of the list name each
        item, and no placeholder is filled from ``after``. ``narrated``: the sentences are the whole
        narration (:class:`_Cue`), without an intro or beats for the steps they leave out."""
        k = len(labels)
        own_sentences = not narrated and bool(step_texts) and all(step_texts)
        ahead = sentences[: len(sentences) - len(after)]
        before, outro = merge_short(ahead), merge_short(list(after))
        told = items and not narrated and any(step_texts)
        if told and all(self._match(labels, side) is None for side in (ahead, list(after))):
            beats, todos = self._step_beats(labels, step_texts, spoken=spoken)
            return before, beats, outro, todos
        for prose, tail in ((sentences, list(after)), (merge_short(sentences), merge_short(list(after)))):
            if len(prose) == k and not (told and self._match(labels, prose) is None):
                return [], list(prose), [], []
            if len(tail) == k and len(prose) > k and not ((told or own_sentences) and self._match(labels, tail) is None):
                return merge_short(prose[: len(prose) - k]), tail, [], []
        starts = None if filler else self._match(labels, sentences)  # made-up labels share no words
        if starts is not None and not (narrated and starts[0]):
            bounds = [*starts, len(sentences)]
            joined = [" ".join(sentences[a:b]) for a, b in zip(bounds, bounds[1:])]
            return merge_short(sentences[: starts[0]]), joined, [], []
        if own_sentences:
            beats, todos = self._step_beats(labels, step_texts)
            return before, beats, outro, todos
        prose = merge_short(sentences)
        if len(prose) > k:
            todos = []
            if len(prose) > k + 1:
                todos.append(f"{len(prose)} beats for {k} reveal step(s): the last beats hold the finished picture (split the scene or add actions)")
            return [], list(prose), [], todos
        if narrated:
            return [], prose, [], [f"{k} items over {len(prose)} beat(s) of speaker notes: give each item a beat to reveal them one by one"]
        if items:
            prose = before
        else:
            outro = []
        beats, todos = self._step_beats(labels, step_texts, len(prose), filler, spoken)
        return [], prose + beats, outro, todos

    def _step_beats(
        self,
        labels: list[str],
        step_texts: list[str | None],
        start: int = 0,
        filler: list[str] | None = None,
        spoken: list[str] | None = None,
    ) -> tuple[list[str], list[str]]:
        """``(beats, todos)`` for the steps from ``start`` on: each one's own sentence, else a
        placeholder (see :meth:`fit`)."""
        beats: list[str] = []
        placeholders: list[int] = []
        for i in range(start, len(labels)):
            own = step_texts[i] if i < len(step_texts) else None
            if own:
                beats.append(own)
            else:
                beats.append(filler[i] if filler else sentence(spoken[i] if spoken else labels[i]))
                placeholders.append(i + 1)
        todos: list[str] = []
        if placeholders:
            which = f"beat {placeholders[0]} is a placeholder" if len(placeholders) == 1 else f"beats {_ranges(placeholders)} are placeholders"
            todos.append(f"{which} ({'generic' if filler else 'repeating the label'}): write what the viewer should hear")
        if start == 0 and beats and not placeholders:
            todos.append("the narration repeats the items on screen: say why each one matters instead")
        elif len(placeholders) < len(beats):
            todos.append("some beats read their item aloud: say why it matters instead")
        return beats, todos

    def _match(self, labels: list[str], prose: list[str]) -> list[int] | None:
        """For each label in order, the first later beat sharing a content word with it; ``None``
        unless every label finds one."""
        if not prose or len(prose) < len(labels):
            return None
        stems = [self.keywords(b) for b in prose]
        starts: list[int] = []
        position = 0
        for label in labels:
            want = self.keywords(label)
            found = next((j for j in range(position, len(prose)) if want & stems[j]), None)
            if found is None:
                return None
            starts.append(found)
            position = found + 1
        return starts

    def with_intro(self, intro: list[str], scene: PlannedScene, heading: str) -> list[PlannedScene]:
        """``scene`` preceded by its intro beats: merged into its first beat when short, else as
        scenes of their own (:meth:`prose_scenes`)."""
        if not intro:
            return [scene]
        if len(intro) == 1 and scene.beats and words(intro[0]) + words(scene.beats[0]) <= 18:
            scene.beats[0] = f"{intro[0]} {scene.beats[0]}"
            return [scene]
        return [*self.prose_scenes(heading, intro), scene]

    # ----- prose ---------------------------------------------------------------------------------

    def prose_scenes(self, heading: str, beats: list[str], *, closing: bool = False) -> list[PlannedScene]:
        """Scenes for narration without a visual cue: a ``stat`` where a beat has a prominent
        number, else ``bullets`` of the compressed beats (a ``text_card`` for a single beat)."""
        scenes: list[PlannedScene] = []
        rest = list(beats)
        while rest:
            spot = next((i for i, b in enumerate(rest[:2]) if _stat_params(b, self.language) is not None), None)
            if spot is not None:
                params = _stat_params(rest[spot], self.language)
                assert params is not None
                if spot:
                    scenes.extend(self.prose_scenes(heading, rest[:spot]))
                # beat 2 of a stat shows its comparison; without one, a second beat is dead air
                take = rest[spot : spot + (2 if "comparison" in params else 1)]
                rest = rest[spot + len(take) :]
                todos = ["check the stat's value and label; add a `context` line (source, period)"]
                if "comparison" in params:
                    todos.append("check `comparison.better` (is the higher or the lower value the good one?)")
                scene = PlannedScene(
                    self.scene_id(heading, "stat"), "stat", params, take,
                    reason=f"a sentence with a prominent number ({_number_text(params)}) -> stat", todos=todos,
                )
                scenes.append(scene)
                continue
            if len(rest) == 1:
                text = self.short(heading, TITLE_WORDS) if heading else self.short(rest[0], TITLE_WORDS)
                scenes.append(
                    PlannedScene(
                        self.scene_id(heading, text), "text_card", {"text": text}, rest[:1],
                        reason="one short thought without a visual cue -> text_card",
                        todos=["one statement shown big: keep it if it is worth it, else merge it into a neighbouring scene"],
                    )
                )
                break
            take, rest = rest[:MAX_ITEMS], rest[MAX_ITEMS:]
            if len(rest) == 1:  # never leave a lone beat for a scene of its own
                take, rest = take + rest, []
            items = self.short_labels(take, ITEM_WORDS)
            params: dict[str, Any] = {"heading": self.short(heading, HEADING_WORDS)} if heading else {}
            params["items"] = items
            if len(items) > MAX_ITEMS:
                params["dim_previous"] = True
            todo = "items are compressed from the narration: make them keywords, or pick a visual type (vidgen guide scenes)"
            scenes.append(
                PlannedScene(
                    self.scene_id(heading, items[0]), "bullets", params, take,
                    reason=f"{len(take)} beats of prose without a visual cue -> bullets (one compressed item per beat)",
                    todos=[todo],
                )
            )
        if closing and scenes:
            scenes[-1].todos.append("closing prose: a recap of the takeaways reads best as one item per beat")
        return scenes

    # ----- cues ----------------------------------------------------------------------------------

    def list_scenes(self, cue: _Cue, heading: str) -> list[PlannedScene]:
        """A list: ``timeline`` (dated items), ``process`` (numbered steps), ``icon_grid`` (short
        nouns with icons) or ``bullets``."""
        block = cue.block
        assert isinstance(block, ListBlock)
        raw = [item.text for item in block.items]
        leads = [_lead(text) for text in raw]
        prose = cue.raw
        title = self.short(cue.label or heading, HEADING_WORDS) if (cue.label or heading) else ""
        todos: list[str] = []
        if any(item.children for item in block.items):
            todos.append("nested list items were left out: fold them into the narration or a scene of their own")
        step_texts = [_step_sentence(lead, desc, text) for (lead, desc), text in zip(leads, raw)]
        names = [lead or whole for lead, whole in leads]
        spoken = [name.rstrip(".:;!") or name for name in names]   # a placeholder's words
        dates = [_DATE.match(plain(t).text) for t in raw]
        if 2 <= len(raw) <= 10 and all(d is not None and d[2] for d in dates):
            events = []
            for d in dates:
                assert d is not None
                events.append({"date": _date_value(d[1]), "title": self.short(d[2], 4)})
            labels = [str(e["title"]) for e in events]
            for i, ((lead, _), d) in enumerate(zip(leads, dates)):
                if d is not None and 0 < len(lead) < len(d[1]):  # "1914 - 1918: war" has no lead "1914"
                    step_texts[i] = _step_sentence(d[1], d[2], raw[i])
            params: dict[str, Any] = ({"heading": title} if title else {}) | {"events": events}
            reason = f"{len(raw)} dated items -> timeline"
            # a title of at most 4 words shows the whole text
            described = [(plain(text).text, d[2]) for text, d in zip(raw, dates) if d is not None and words(d[2]) > 4]
            return self.stepped("timeline", params, labels, step_texts, prose, heading, reason, todos, cue.after, items=True, described=described, narrated=cue.narrated)
        described = [(plain(text).text, desc) for (lead, desc), text in zip(leads, raw) if lead or cue.narrated]
        # a description too short for a sentence is said with its label (a date is on screen)
        step_texts = [own or (sentence(plain(text).text) if lead else None) for own, (lead, _), text in zip(step_texts, leads, raw)]
        if block.ordered and 2 <= len(raw) <= 8:
            labels = self.short_labels(names, LABEL_WORDS)
            params = ({"heading": title} if title else {}) | {"stages": labels}
            reason = f"{len(raw)} numbered steps -> process"
            todos.append("process: consider `input` / `output` labels and stage icons")
            return self.stepped("process", params, labels, step_texts, prose, heading, reason, todos, cue.after, spoken=spoken, items=True, described=described, narrated=cue.narrated)
        if not block.ordered and 2 <= len(raw) <= 12 and all(0 < words(n) <= NOUN_WORDS for n in spoken):
            icons = self.icons_for(spoken)
            if icons is not None:
                items = [{"icon": icon, "label": noun} for icon, noun in zip(icons, spoken)]
                params = ({"heading": title} if title else {}) | {"items": items}
                choices = ", ".join(f"{icon} for '{noun}'" for icon, noun in zip(icons, spoken))
                todos.append(f"check the icon choice: {choices} (vidgen list-icons --search WORD)")
                reason = f"{len(raw)} short items, every one with a matching icon -> icon_grid"
                return self.stepped("icon_grid", params, spoken, step_texts, prose, heading, reason, todos, cue.after, items=True, described=described, narrated=cue.narrated)
        labels = self.short_labels(names, ITEM_WORDS)
        params = ({"heading": title} if title else {}) | {"items": labels}
        if block.ordered:
            params["numbered"] = True
        if len(labels) > MAX_ITEMS:
            params["dim_previous"] = True
            todos.append(f"{len(labels)} items: the guide's limit is {MAX_ITEMS} per scene; split the list or cut items")
        kind = "numbered list" if block.ordered else "bullet list"
        reason = f"{kind} of {len(raw)} items -> bullets" + ("" if block.ordered else " (no icon for every item)")
        return self.stepped("bullets", params, labels, step_texts, prose, heading, reason, todos, cue.after, spoken=spoken, items=True, described=described, narrated=cue.narrated)

    def icons_for(self, nouns: list[str]) -> list[str] | None:
        """A different matching icon for every noun (whole label, then its words, longest
        first), or ``None`` when one has none."""
        chosen: list[str] = []
        for noun in nouns:
            terms = ["-".join(noun.lower().split())]
            content = sorted((w for w in re.findall(r"[a-z]+", noun.lower()) if len(w) >= 3 and w not in self.leaning), key=lambda w: -len(w))
            for word in content:
                terms.append(word)
                if word.endswith("s") and len(word) > 3:
                    terms.append(word[:-1])
            found = None
            for term in terms:
                found = match_icon(self.icons, term, exclude=chosen)
                if found is not None:
                    break
            if found is None:
                return None
            chosen.append(found.name)
        return chosen

    def stepped(
        self,
        kind: str,
        params: dict[str, Any],
        labels: list[str],
        step_texts: list[str | None],
        prose: list[str],
        heading: str,
        reason: str,
        todos: list[str],
        after: Sequence[str] = (),
        filler: list[str] | None = None,
        spoken: list[str] | None = None,
        items: bool = False,
        described: Sequence[tuple[str, str]] = (),
        narrated: bool = False,
    ) -> list[PlannedScene]:
        """A scene revealing one step per label, its beats fitted (:meth:`fit`), intro first; one
        outro beat holds the finished picture, more get scenes of their own. ``described``: the
        list items the screen shows without their description, as ``(item, description)``; a TODO
        names those whose description no beat says (and, when ``narrated``, no label shows)."""
        intro, beats, outro, fit_todos = self.fit(labels, step_texts, prose, after, filler, spoken, items, narrated)
        told = [*intro, *beats, *outro, *(labels if narrated else ())]
        unsaid = [f'"{item}"' for item, description in described if not _says(told, description)]
        if unsaid:
            them = "it" if len(unsaid) == 1 else "them"
            fit_todos = [*fit_todos, f"left out of the narration: {', '.join(unsaid)}; say {them} or delete {them}"]
        if len(outro) == 1:
            beats, outro = beats + outro, []
        scene = PlannedScene(self.scene_id(heading, labels[0] if labels else kind), kind, params, beats, reason=reason, todos=todos + fit_todos)
        return [*self.with_intro(intro, scene, heading), *self.prose_scenes(heading, outro)]

    def table_scenes(self, cue: _Cue, heading: str) -> list[PlannedScene]:
        """A table: ``bar_chart`` when it is labels + one numeric column, else ``table``."""
        block = cue.block
        assert isinstance(block, Table)
        title = self.short(cue.label or heading, HEADING_WORDS) if (cue.label or heading) else ""
        rows = [[plain(c).text for c in row] for row in block.rows if any(c.strip() for c in row)]
        header = [plain(c).text for c in block.header]
        width = len(header)
        rows = [(row + [""] * width)[:width] for row in rows]
        todos: list[str] = []
        measured = [read_measure(row[1], self.language) for row in rows] if width == 2 else []
        measures = [m for m in measured if m is not None]
        columns = [_column([row[c] for row in rows], self.language) for c in range(width)]
        numeric = 2 <= len(rows) <= 12 and len(measures) == len(rows) and columns[1] is not None
        column = common_measure(measures) if numeric else None
        if column is not None:
            currency, values, unit = column
            labels = self.short_labels([row[0] for row in rows], LABEL_WORDS)
            params: dict[str, Any] = {"title": title or self.short(header[1], HEADING_WORDS), "labels": labels, "values": values}
            if unit:
                params["unit"] = unit_suffix(unit)
            if currency:
                decimals = next((d for d in range(6) if all(round(v, d) == v for v in values)), 6)
                if not any(m.scaled for m in measures):  # "$1.50" stays "$1.50"
                    decimals = min(6, max(decimals, *(m.decimals for m in measures)))
                params["value_format"] = f"{currency}{{:,.{decimals}f}}"
            return [self._chart_scene("bar_chart", params, cue, heading, title, f"a table of labels and numbers ({len(rows)} rows)")]
        cells = [[row[c] if column is None else column[r] for c, column in enumerate(columns)] for r, row in enumerate(rows)]
        params = ({"title": title} if title else {}) | ({"header": header} if any(header) else {}) | {"rows": cells}
        if None in columns:
            params["align"] = ["right" if column is None else "auto" for column in columns]
        labels = [str(row[0]) or f"row {i + 1}" for i, row in enumerate(rows)]
        if numeric:
            todos.append("the values have units that do not convert: write them in one unit for a bar_chart")
        if width > 4:
            todos.append(f"{width} columns: tables over 4 columns get small, especially in 9:16")
        if len(cue.raw) < len(rows):
            params["reveal"] = "all"
            scene_beats = list(cue.prose) or [sentence(title or header[0] or "The table")]
            todos.append("reveal: all (fewer beats than rows); give each row a beat to reveal them one by one")
            if not cue.prose:
                todos.append("beat 1 is a placeholder: say what the table shows")
            reason = f"a table of {len(rows)} rows x {width} columns -> table"
            return [PlannedScene(self.scene_id(heading, title, "table"), "table", params, scene_beats, reason=reason, todos=todos)]
        reason = f"a table of {len(rows)} rows x {width} columns -> table (one row per beat)"
        return self.stepped("table", params, labels, [None] * len(labels), cue.raw, heading, reason, todos, cue.after)

    def chart_scenes(self, cue: _Cue, heading: str) -> list[PlannedScene]:
        """A chart of a slide deck: the scene type and params it comes with, under its own title,
        else the heading."""
        block = cue.block
        assert isinstance(block, Chart)
        params = dict(block.params)
        own = params.pop("title", "")
        title = own or cue.label or heading
        if title:
            title = self.short(title, HEADING_WORDS)
            params = {"title": title} | params
        categories = len(params["labels"] if "labels" in params else params["x"])
        series = len(params["series"]) if "series" in params else 1
        scene = self._chart_scene(block.kind, params, cue, heading, title, f"a chart of the deck ({categories} categories, {series} series)")
        if params.get("stack") != "percent":  # its labels are shares
            scene.todos.insert(0, f"{block.kind}: check the `unit` of the numbers")
        if own and words(title) < words(own):  # it may say what the numbers are
            scene.todos.insert(0, f'{block.kind}: the `title` is cut short from "{own}"')
        return [scene]

    def _chart_scene(self, kind: str, params: dict[str, Any], cue: _Cue, heading: str, title: str, found: str) -> PlannedScene:
        """The chart ``kind`` for ``found`` (what the document has), narrated by the prose of ``cue``
        and named after ``heading`` or ``title``; ``params`` gets the ``highlight`` or ``reveal`` that fits the beats."""
        series = len(params["series"]) if kind == "line_chart" else 1
        prose = cue.raw if 2 <= len(cue.raw) <= max(3, series) else cue.prose  # a beat per change of the chart
        beats = list(prose) or [sentence(params.get("title") or "The chart")]
        todos = [f"{kind}: add a `caption` with the source of the numbers"]
        steps = 1
        if len(beats) < series:
            params["reveal"] = "all"
            todos.append("reveal: all (fewer beats than series); give each series a beat to draw them one by one")
        elif kind == "line_chart":
            steps = series
        elif "values" in params and len(prose) >= 2:
            mentioned = _mentioned(params["labels"], prose[-1])
            if mentioned is not None:
                params["highlight"] = mentioned
                steps = 2
            else:
                todos.append(f"{kind}: a `highlight` (the {'slice' if kind == 'pie' else 'bar'} the narration is about) gives the last beat a change")
        if not prose:
            todos.append("beat 1 is a placeholder: say what the chart shows")
        elif len(prose) > steps + 1:
            todos.append(f"{len(prose)} beats over a chart that changes {steps} time(s): add actions (highlight, callout) or split")
        return PlannedScene(self.scene_id(heading, title, "chart"), kind, params, beats, reason=f"{found} -> {kind}", todos=todos)

    def code_scenes(self, cue: _Cue, heading: str) -> list[PlannedScene]:
        """Code: ``code`` (short; a highlight per beat by blank-line blocks) or
        ``code_walkthrough`` (long; a step per block)."""
        block = cue.block
        assert isinstance(block, Code)
        lines = block.code.split("\n")
        chunks = _chunks(lines)
        title = self.short(cue.label or heading, HEADING_WORDS) if (cue.label or heading) else ""
        params: dict[str, Any] = ({"title": title} if title else {}) | {"code": block.code}
        if block.language:
            params["language"] = _lexer(block.language)
        prose = cue.raw if 2 <= len(cue.raw) <= len(chunks) else cue.prose  # a beat per highlighted block
        todos: list[str] = []
        if len(lines) <= CODE_LINES:
            beats = list(prose) or [sentence(f"Here is {title.lower() or 'the code'}")]
            if not prose:
                todos.append("beat 1 is a placeholder: say what the code does")
            if len(beats) >= 2 and len(chunks) >= 2:
                params["highlight"] = [_span(a, b) for a, b in chunks[: len(beats)]]
                todos.append("check the highlighted lines per beat (`highlight`)")
            reason = f"a code block of {len(lines)} lines -> code"
            return [PlannedScene(self.scene_id(heading, title, "code"), "code", params, beats, reason=reason, todos=todos)]
        sentences = cue.raw
        count = max(2, min(WALK_STEPS, len(sentences) if len(sentences) >= 2 else len(chunks)))
        groups = _group(chunks, count)
        params["steps"] = [{"lines": _span(a, b)} for a, b in groups]
        labels = [f"lines {_span(a, b)}" for a, b in groups]
        todos.append("add a short `note` to the steps ({lines, note}) and check their line ranges")
        reason = f"a code block of {len(lines)} lines (over {CODE_LINES}) -> code_walkthrough"
        filler = [f"Look at lines {a} to {b}." if a != b else f"Look at line {a}." for a, b in groups]
        return self.stepped("code_walkthrough", params, labels, [None] * len(labels), sentences, heading, reason, todos, cue.after, filler)

    def math_scenes(self, cue: _Cue, heading: str) -> list[PlannedScene]:
        """Display maths: ``equation`` (one or two formulas) or ``equation_derivation``."""
        block = cue.block
        assert isinstance(block, Math)
        formulas = list(block.formulas)
        title = self.short(cue.label or heading, HEADING_WORDS) if (cue.label or heading) else ""
        todos = ["check that the LaTeX compiles and say the formula in words in the narration"]
        if len(formulas) >= 3:
            params: dict[str, Any] = ({"title": title} if title else {}) | {"steps": formulas}
            reason = f"{len(formulas)} formulas in a row -> equation_derivation"
            labels = [f"step {i + 1}" for i in range(len(formulas))]
            todos.append("add a `note` to the steps that need a reason ({tex, note})")
            return self.stepped("equation_derivation", params, labels, [None] * len(labels), cue.raw, heading, reason, todos, cue.after, _math_filler(len(labels)))
        params = {"latex": formulas[0] if len(formulas) == 1 else formulas}
        if title:
            params["caption"] = title
        labels = [f"formula {i + 1}" for i in range(len(formulas))]
        reason = "display maths -> equation" + (" (two steps)" if len(formulas) == 2 else "")
        return self.stepped("equation", params, labels, [None] * len(labels), cue.raw, heading, reason, todos, cue.after, _math_filler(len(labels)))

    def image_scenes(self, cue: _Cue, heading: str) -> list[PlannedScene]:
        """An image: copied into ``assets/`` when the file exists, else a ``generate:`` prompt."""
        block = cue.block
        assert isinstance(block, Image)
        caption = self.short_markdown(block.title or block.alt, ITEM_WORDS) if (block.title or block.alt) else ""
        params: dict[str, Any] = {}
        todos: list[str] = []
        source = self._image_source(block.path)
        if source is not None:
            params["path"] = self._asset(source)
            reason = "an image -> image (its file is in assets/)"
        else:
            prompt = plain(block.alt or block.title).text or cue.label or heading or "an illustration"
            params["generate"] = prompt
            todos.append(f"picture '{block.path}' not found: put the file in assets/ and set `path`, or refine the prompt and run `vidgen imagegen`")
            reason = "an image whose file is missing -> image with a generate: prompt"
        if caption:
            params["caption"] = caption
        beats = list(cue.prose) or [sentence(caption or "Look at this picture")]
        if not cue.prose:
            todos.append("beat 1 is a placeholder: say what the picture shows")
        if len(beats) >= 2:
            params["ken_burns"] = True
        if len(beats) > 3:
            todos.append(f"{len(beats)} beats over one picture: split them, or add callouts")
        return [PlannedScene(self.scene_id(heading, caption, "image"), "image", params, beats, reason=reason, todos=todos)]

    def _image_source(self, path: str) -> Path | None:
        if re.match(r"^[a-z]+://", path) or self.options.base is None:
            return None
        candidate = (self.options.base / path).resolve()
        return candidate if candidate.is_file() else None

    def _asset(self, source: Path) -> str:
        """The project path ``assets/<name>`` for ``source`` (a new name when another file has it)."""
        name, n = source.name, 2
        while f"assets/{name}" in self.assets and self.assets[f"assets/{name}"] != source:
            name = f"{source.stem}_{n}{source.suffix}"
            n += 1
        self.assets[f"assets/{name}"] = source
        return f"assets/{name}"

    def quote_scenes(self, cue: _Cue, heading: str) -> list[PlannedScene]:
        """A blockquote -> ``quote``."""
        block = cue.block
        assert isinstance(block, Quote)
        text = plain(block.text).text
        params: dict[str, Any] = {"text": text}
        if block.author:
            params["author"] = plain(block.author).text
        if block.source:
            params["source"] = plain(block.source).text
        todos = []
        if words(text) > 25:
            todos.append(f"the quote has {words(text)} words: shorten it to its key sentence")
        beats = list(cue.prose)
        if not beats:
            who = params.get("author", "")
            beats = [sentence(f"As {who} put it: {text}" if who else text)]
            todos.append("narration reads the quote on screen: introduce it or say why it matters instead")
        beats, rest = beats[:2], beats[2:]  # a quote never changes: more beats would be dead air
        scene = PlannedScene(self.scene_id(heading, params.get("author", ""), "quote"), "quote", params, beats, reason="a blockquote -> quote", todos=todos)
        return [scene, *self.prose_scenes(heading, rest)]

    def diagram_scenes(self, cue: _Cue, heading: str) -> list[PlannedScene]:
        """``A -> B -> C`` lines -> ``diagram``: a node per distinct label, an edge per arrow."""
        block = cue.block
        assert isinstance(block, Paragraph)
        nodes: dict[str, tuple[str, str]] = {}  # lower-case label -> (id, label)
        edges: list[str] = []
        for line in _arrow_lines(block.text):
            ids = []
            for name in _ARROW.split(line.strip(" .;")):
                label = self.short(name.strip(" .;,"), LABEL_WORDS)
                if label.lower() not in nodes:
                    nodes[label.lower()] = (_node_id(label, {n for n, _ in nodes.values()}), label)
                ids.append(nodes[label.lower()][0])
            edges.extend(f"{a} -> {b}" for a, b in zip(ids, ids[1:]) if a != b)
        node_list = [{"id": node, "label": label} for node, label in nodes.values()]
        labels = [label for _, label in nodes.values()]
        title = self.short(cue.label or heading, HEADING_WORDS) if (cue.label or heading) else ""
        params: dict[str, Any] = ({"heading": title} if title else {}) | {"nodes": node_list, "edges": list(dict.fromkeys(edges))}
        reason = f"an arrow chain of {len(node_list)} nodes -> diagram"
        todos = ["check the diagram: node shapes / icons, and whether a `process` tells it better"]
        return self.stepped("diagram", params, labels, [None] * len(labels), cue.raw, heading, reason, todos, cue.after)

    def comparison_scenes(
        self, heading: str, sides: tuple[str, str] | None, lists: list[_Cue], prose: list[str], after: Sequence[str] = ()
    ) -> list[PlannedScene]:
        """Two lists (pros / cons, or the two sides of an "A vs B" heading) -> ``comparison``;
        ``after`` is the end of ``prose``, written after the lists."""
        columns = []
        tones = []
        for i, cue in enumerate(lists[:2]):
            block = cue.block
            assert isinstance(block, ListBlock)
            name = cue.label or (sides[i] if sides else ("Pros" if i == 0 else "Cons"))
            column: dict[str, Any] = {"heading": self.short(name, LABEL_WORDS)}
            tone = "positive" if _PROS.match(name) else "negative" if _CONS.match(name) else ""
            if tone:
                column["tone"] = tone
            tones.append(tone)
            leads = [_lead(item.text) for item in block.items[:MAX_POINTS]]
            column["points"] = [self.short(lead or whole, 4) for lead, whole in leads]
            columns.append(column)
        params: dict[str, Any] = {"heading": self.short(heading, HEADING_WORDS)} if heading else {}
        params["columns"] = columns
        if sides is not None and not any(tones):  # "A vs B" columns, not pros / cons
            params["vs"] = "vs"
        todos = []
        if any(len(c.block.items) > MAX_POINTS for c in lists[:2] if isinstance(c.block, ListBlock)):
            todos.append(f"points were cut to {MAX_POINTS} per column")
        labels = [str(c["heading"]) for c in columns]
        reason = ("pros / cons lists" if any(tones) else f"'{heading}' with two lists") + " -> comparison"
        steps = [_items_sentence(c["heading"], c["points"]) for c in columns]
        return self.stepped("comparison", params, labels, list(steps), prose, heading, reason, todos, after, narrated=lists[0].narrated)

    def prose_comparison(self, heading: str, sides: tuple[str, str], beats: list[str]) -> list[PlannedScene] | None:
        """An "A vs B" heading over prose: each side's points from the beats that name it."""
        keys = [self.keywords(side) for side in sides]
        points: list[list[str]] = [[], []]
        for beat in beats:
            stems = self.keywords(beat)
            hits = [bool(k & stems) for k in keys]
            if hits[0] != hits[1]:
                side = 0 if hits[0] else 1
                if len(points[side]) < MAX_POINTS:
                    points[side].append(self.short(_after_side(beat, sides[side]), 4))
        if not all(points):
            return None
        columns = [{"heading": self.short(side, LABEL_WORDS), "points": pts} for side, pts in zip(sides, points)]
        params = {"heading": self.short(heading, HEADING_WORDS), "vs": "vs", "columns": columns}
        labels = [str(c["heading"]) for c in columns]
        reason = f"'{heading}' over prose naming both sides -> comparison (points from the sentences)"
        todos = ["the points are compressed from the narration: make them keywords"]
        return self.stepped("comparison", params, labels, [None, None], beats, heading, reason, todos)

    # ----- units ----------------------------------------------------------------------------------

    def unit_scenes(self, unit: _Unit) -> list[PlannedScene]:
        """The scenes of one unit: its cues with their prose, comparisons, prose scenes, and for a
        summary unit the end card."""
        heading = plain(unit.heading).text
        cues, trailing = self._cues(unit.blocks)
        scenes: list[PlannedScene] = []
        sides = _sides(heading)
        lists = [c for c in cues if isinstance(c.block, ListBlock)]
        pros_cons = len(lists) >= 2 and any(_PROS.match(c.label) for c in lists) and any(_CONS.match(c.label) for c in lists)
        if len(lists) >= 2 and (sides is not None or pros_cons):
            pair = lists[:2]
            prose = [b for c in pair for b in c.raw]
            after: list[str] = []
            if not [c for c in cues if c not in pair]:
                prose, after, trailing = prose + trailing, trailing, []
            cues = [c for c in cues if c not in pair]
            scenes.extend(self.comparison_scenes(heading, sides, pair, prose, after))
        if unit.summary:
            self.links = [link for block in unit.blocks for link in _block_links(block)]
            return scenes + self.summary_scenes(heading, cues, trailing)
        if not cues:
            if trailing and sides is not None and not scenes:
                compared = self.prose_comparison(heading, sides, trailing)
                if compared is not None:
                    return compared
            return scenes + (self.prose_scenes(heading, merge_short(trailing)) if trailing else [])
        cues[-1].after = trailing
        for cue in _narrated_together(cues):
            scenes.extend(self.cue_scenes(cue, heading))
        return scenes

    def _cues(self, blocks: list[Block]) -> tuple[list[_Cue], list[str]]:
        """The unit's cues, each with the prose sentences before it, and the sentences after the
        last cue (all of them when the unit has no cue)."""
        cues: list[_Cue] = []
        pending: list[str] = []
        label = ""
        for block in blocks:
            if isinstance(block, Heading):
                label = plain(block.text).text
                continue
            if isinstance(block, Paragraph):
                text = plain(block.text).text
                if block.spoken:
                    pending.append(block.text)
                elif _arrow_lines(block.text):
                    cues.append(_Cue(block, label, self.sentences(pending)))
                    pending, label = [], ""
                elif _is_label(text):
                    label = text.rstrip(":").strip()
                else:
                    pending.append(block.text)
                continue
            if isinstance(block, Math) and cues and isinstance(cues[-1].block, Math) and not pending:
                previous = cues[-1].block
                cues[-1].block = Math(previous.formulas + block.formulas)
                continue
            cues.append(_Cue(block, label, self.sentences(pending)))
            pending, label = [], ""
        if cues:  # a slide's notes stand before its other blocks
            cues[0].narrated = any(isinstance(b, Paragraph) and b.spoken for b in blocks)
        return cues, self.sentences(pending)

    def cue_scenes(self, cue: _Cue, heading: str) -> list[PlannedScene]:
        """The scene(s) of one cue."""
        block = cue.block
        if isinstance(block, ListBlock):
            return self.list_scenes(cue, heading)
        if isinstance(block, Table):
            return self.table_scenes(cue, heading)
        if isinstance(block, Chart):
            return self.chart_scenes(cue, heading)
        if isinstance(block, Code):
            return self.code_scenes(cue, heading)
        if isinstance(block, Math):
            return self.math_scenes(cue, heading)
        if isinstance(block, Image):
            return self.image_scenes(cue, heading)
        if isinstance(block, Quote):
            return self.quote_scenes(cue, heading)
        return self.diagram_scenes(cue, heading)

    def summary_scenes(self, heading: str, cues: list[_Cue], prose: list[str]) -> list[PlannedScene]:
        """The closing unit: its cues (a recap list), then an ``end_card`` narrated by the last
        beat of the prose after them (the call to action) and showing the section's links."""
        scenes: list[PlannedScene] = []
        for cue in _narrated_together(cues):
            scenes.extend(self.cue_scenes(cue, heading))
        prose = merge_short(prose)
        closing = prose[-1:] if prose else []
        recap = prose[:-1]
        if recap:
            scenes.extend(self.prose_scenes(heading, recap, closing=True))
        links = self.links
        lines = [re.sub(r"^(?:https?://|mailto:)(?:www\.)?", "", u).rstrip("/") for u in links][:3]
        todos = []
        if closing:
            title = self.short(closing[0], 5)
            beats = closing
        else:
            title = self.short(heading, 5) if heading else "Thanks for watching"
            beats = [sentence(title)]
            todos.append("beat 1 is a placeholder: end with one call to action")
        params: dict[str, Any] = {"title": title}
        if lines:
            params["lines"] = lines
        else:
            todos.append("add `lines` with a link or the next step for the viewer")
        reason = f"the closing section ('{heading}')" if heading else "the closing prose"
        scenes.append(PlannedScene(self.scene_id("outro"), "end_card", params, beats, reason=f"{reason} -> end_card", todos=todos))
        return scenes

    def opening_scenes(self, title: str, doc_title: str, intro: list[Block]) -> list[PlannedScene]:
        """The ``title`` scene (a short first paragraph is its subtitle; the first beat of the
        opening prose its narration) and scenes for the rest of the opening blocks."""
        paragraphs = [b for b in intro if isinstance(b, Paragraph) and (b.spoken or not _arrow_lines(b.text))]
        others = [b for b in intro if b not in paragraphs]
        params: dict[str, Any] = {"title": title}
        todos: list[str] = []
        if words(title) > TITLE_WORDS:
            todos.append(f"the title has {words(title)} words: titles read best with at most {TITLE_WORDS}")
        shown = next((b for b in paragraphs if not b.spoken), None)
        if shown is not None:
            first = plain(shown.text).text
            if words(first) <= 14 and len(split_sentences(first, self.language)) == 1 and _stat_params(first, self.language) is None:
                params["subtitle"] = first.rstrip(".")
                paragraphs.remove(shown)
        beats = self.beats([b.text for b in paragraphs])
        hook: list[PlannedScene] = []
        opening = _stat_params(beats[0], self.language) if beats else None
        if opening is not None:  # open on the number: the guide's hook
            count = 2 if "comparison" in opening else 1
            hook = self.prose_scenes("", beats[:count])
            hook[0].reason += " (the opening number is the hook, before the title)"
            beats = beats[count:]
        if beats:
            title_beats, rest = beats[:1], beats[1:]
        else:
            title_beats, rest = [sentence(title)], []
            if hook:
                todos.append("beat 1 is a placeholder reading the title: say what the video promises")
            else:
                todos.append("beat 1 is a placeholder: open with a hook (a question, a surprising number, a promise)")
        reason = "the document's title" + (" and its first short paragraph" if "subtitle" in params else "") + " -> title"
        if not doc_title:
            reason = "the video's title -> title"
        scenes = [*hook, PlannedScene(self.scene_id("opening"), "title", params, title_beats, reason=reason, todos=todos)]
        if rest:
            scenes.extend(self.prose_scenes("", rest))
        if others:
            scenes.extend(self.unit_scenes(_Unit("", others, -1)))
        return scenes


def make_plan(blocks: Sequence[Block], options: PlanOptions | None = None) -> Plan:
    """The draft video for the outline ``blocks`` (see the module doc)."""
    options = options or PlanOptions()
    planner = _Planner(options)
    rest = list(blocks)
    h1s = [b for b in rest if isinstance(b, Heading) and b.level == 1]
    doc_title = ""
    if rest and isinstance(rest[0], Heading) and rest[0].level == 1 and len(h1s) == 1:
        doc_title = plain(rest.pop(0).text).text
    title = options.title or doc_title or options.default_title
    levels = sorted({b.level for b in rest if isinstance(b, Heading)})
    top = levels[0] if levels else 0
    sub = levels[1] if len(levels) > 1 else None
    intro: list[Block] = []
    units: list[_Unit] = []
    section = -1
    for block in rest:
        if isinstance(block, Heading) and block.level == top:
            section += 1
            units.append(_Unit(block.text, [], section))
        elif isinstance(block, Heading) and block.level == sub:
            units.append(_Unit(block.text, [], section))
        elif units:
            units[-1].blocks.append(block)
        else:
            intro.append(block)
    if units and (_SUMMARY.match(plain(units[-1].heading).text) or _SUMMARY.match(plain(_section_heading(units, section)).text)):
        units[-1].summary = True
    scenes = planner.opening_scenes(title, doc_title, intro)
    starts: dict[int, int] = {}  # section -> index of its first scene
    for unit in units:
        made = planner.unit_scenes(unit)
        if made and unit.section not in starts and not unit.summary:
            starts[unit.section] = len(scenes)
        scenes.extend(made)
    notes: list[str] = []
    if not any(s.type == "end_card" for s in scenes):
        notes.append("no closing section (Summary / Conclusion): end with a recap scene and an `end_card` with a call to action")
    plan = Plan(title, scenes, options.language, False, planner.assets, notes)
    if options.chapters and plan.estimated_duration > CHAPTER_SECONDS and len(starts) >= 3:
        plan.chapters = True
        cards = []
        for number, (index, position) in enumerate(sorted(starts.items(), key=lambda kv: kv[1]), start=1):
            heading = plain(_section_heading(units, index)).text
            card = PlannedScene(
                planner.scene_id(f"chapter{number} {heading}"), "chapter",
                {"number": number, "title": planner.short(heading, HEADING_WORDS)}, [], CHAPTER_CARD_SECONDS,
                reason=f"narration over {CHAPTER_SECONDS / 60:.0f} minutes: section '{heading}' starts chapter {number}",
            )
            cards.append((position, card))
        for position, card in reversed(cards):
            scenes.insert(position, card)
    _beat_todos(plan)
    return plan


def _narrated_together(cues: list[_Cue]) -> list[_Cue]:
    """``cues`` with the lists that follow a narrated one, all without a label, joined to it: the
    speaker notes of a slide are about both of its text columns."""
    joined: list[_Cue] = []
    for cue in cues:
        first = joined[-1] if joined else cue
        if first is not cue and first.narrated and not first.label and not cue.label and isinstance(first.block, ListBlock) and isinstance(cue.block, ListBlock):
            first.block = ListBlock(first.block.items + cue.block.items, first.block.ordered and cue.block.ordered)
        else:
            joined.append(cue)
    return joined


def _section_heading(units: list[_Unit], section: int) -> str:
    """The heading of section ``section`` (its first unit's)."""
    return next((u.heading for u in units if u.section == section), "")


def _beat_todos(plan: Plan) -> None:
    """TODOs about beat texts written for the eye rather than the ear."""
    for scene in plan.scenes:
        for i, beat in enumerate(scene.beats, start=1):
            if words(beat) > LONG_BEAT:
                scene.todos.append(f"beat {i} has {words(beat)} words: split it (6-15 words per beat)")
            if "(" in beat or re.search(r"\b(e\.g|i\.e|etc)\.", beat):
                scene.todos.append(f"beat {i} has parentheses or abbreviations: write it for the ear")
            if "$" in beat and re.search(r"\$[^$]+\$", beat):
                scene.todos.append(f"beat {i} has inline maths: say it in words")
            if re.search(r"https?://|www\.", beat):
                scene.todos.append(f"beat {i} reads a link aloud: show it on screen instead")


def _ascii(text: str) -> str:
    """``text`` with accents removed (for ids)."""
    import unicodedata

    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def _node_id(label: str, used: set[str]) -> str:
    """A diagram node id for ``label``, unique among ``used``."""
    base = "_".join(w for w in _SLUG.split(_ascii(label).lower()) if w)[:20].strip("_") or "node"
    if base[0].isdigit():
        base = f"n{base}"
    candidate, n = base, 2
    while candidate in used:
        candidate = f"{base}{n}"
        n += 1
    return candidate


def _arrow_lines(text: str) -> list[str]:
    """The lines of a paragraph (Markdown, one chain per line or per ``;``) that are arrow chains
    (``A -> B``), when the whole paragraph is made of them, each part a short label (at most 5
    words); ``[]`` otherwise. The lines come back without inline Markdown."""
    if not _ARROW.search(text):
        return []
    lines = [plain(line).text for line in re.split(r"(?<=[.;])\s+|\n", text) if line.strip()]
    chains = []
    for line in lines:
        parts = _ARROW.split(line.strip(" .;"))
        if len(parts) < 2 or any(not p.strip() or words(p) > 5 for p in parts):
            return []
        chains.append(line)
    return chains


def _is_label(text: str) -> bool:
    """A paragraph that only labels what follows: ``Pros:``, ``**Before**``."""
    return text.endswith(":") and words(text) <= 4


def _lead(text: str) -> tuple[str, str]:
    """``("Label", "description")`` of an item written ``**Label** description``, ``**Label** -
    description`` or ``Label: description`` (a lead of at most 5 words); ``("", text)`` otherwise. Both parts come back
    without inline Markdown."""
    bold = _BOLD_LEAD.match(text.strip())
    if bold is not None and bold["description"]:
        return plain(bold["lead"]).text.rstrip(":."), plain(bold["description"]).text
    clean = plain(text).text
    match = _LEAD.match(clean)
    if match is not None and words(match[1]) <= 5 and words(match[2]) >= 2:
        return match[1].strip(), match[2].strip()
    return "", clean


def _says(beats: Sequence[str], description: str) -> bool:
    """Whether one of ``beats`` has every word of ``description``, in any order."""
    wanted = set(re.findall(r"\w+", description.lower()))
    return any(wanted <= set(re.findall(r"\w+", beat.lower())) for beat in beats)


def _step_sentence(lead: str, desc: str, raw: str) -> str | None:
    """The narration a list item gives its own step: its description (or the whole item) when it
    is a sentence of at least 4 words; ``None`` for a short label."""
    if lead and words(desc) >= 4:
        return sentence(desc[0].upper() + desc[1:])
    text = plain(raw).text
    if not lead and words(text) >= 5:
        return sentence(text)
    return None


def _items_sentence(heading: str, points: list[str]) -> str:
    """A placeholder sentence naming a comparison column's points."""
    return sentence(f"{heading}: {', '.join(p.lower() for p in points)}")


def _sides(heading: str) -> tuple[str, str] | None:
    """The two sides of an "A vs B" (or "A or B?") heading (without inline Markdown)."""
    match = _VS.match(heading) or _CHOICE.match(heading)
    if match is None:
        return None
    a, b = match[1].strip(), match[2].strip()
    if words(a) > 4 or words(b) > 4:
        return None
    return a, b


def _after_side(beat: str, side: str) -> str:
    """The part of ``beat`` after the side's name (what it says about it), or the whole beat."""
    found = re.search(re.escape(side), beat, re.IGNORECASE)
    if found is None:
        return beat
    rest = beat[found.end() :].strip(" ,:")
    return rest if words(rest) >= 2 else beat


def _date_value(text: str) -> int | str:
    """A timeline date: a year as a number, anything else (also ``0800``) as written."""
    text = text.strip()
    return int(text) if re.fullmatch(r"[1-9]\d{3}", text) else text


def _mentioned(labels: list[str], beat: str) -> str | None:
    """The label ``beat`` names (as a whole word), if exactly one."""
    hits = [label for label in labels if re.search(rf"(?<!\w){re.escape(label)}(?!\w)", beat, re.IGNORECASE)]
    return hits[0] if len(hits) == 1 else None


def _chunks(lines: list[str]) -> list[tuple[int, int]]:
    """1-based line ranges of the code's blocks (separated by blank lines)."""
    chunks: list[tuple[int, int]] = []
    start: int | None = None
    for n, line in enumerate(lines, start=1):
        if line.strip():
            if start is None:
                start = n
        elif start is not None:
            chunks.append((start, n - 1))
            start = None
    if start is not None:
        chunks.append((start, len(lines)))
    return chunks or [(1, max(1, len(lines)))]


def _group(chunks: list[tuple[int, int]], count: int) -> list[tuple[int, int]]:
    """``chunks`` merged (or a single long one split) into ``count`` consecutive ranges."""
    if len(chunks) < count:
        first, last = chunks[0][0], chunks[-1][1]
        size = max(1, (last - first + 1) // count)
        edges = [first + i * size for i in range(count)] + [last + 1]
        return [(a, b - 1) for a, b in zip(edges, edges[1:]) if b > a]
    out = []
    for i in range(count):
        part = chunks[i * len(chunks) // count : (i + 1) * len(chunks) // count]
        out.append((part[0][0], part[-1][1]))
    return out


def _span(a: int, b: int) -> str:
    return str(a) if a == b else f"{a}-{b}"


def _ranges(numbers: list[int]) -> str:
    """Consecutive ``numbers`` as ranges: ``[1, 2, 3, 5]`` -> ``1-3, 5``."""
    out: list[tuple[int, int]] = []
    for n in numbers:
        if out and n == out[-1][1] + 1:
            out[-1] = (out[-1][0], n)
        else:
            out.append((n, n))
    return ", ".join(_span(a, b) for a, b in out)


def _math_filler(count: int) -> list[str]:
    """Placeholder narration for formula steps."""
    return ["Here is the formula.", *["Then it becomes this." for _ in range(count - 1)]]


_LEXERS = {"py": "python", "js": "javascript", "ts": "typescript", "sh": "bash", "shell": "bash", "yml": "yaml", "c++": "cpp", "rs": "rust"}


def _lexer(language: str) -> str:
    """A Pygments lexer name for a fence's info string."""
    return _LEXERS.get(language, language)


def _column(texts: Sequence[str], language: str | None) -> list[str | int | float] | None:
    """The cells of a table column, its numbers read; ``None`` when reading them loses something
    written (``02134``, ``3.10`` beside ``3.9``), so the column must stay text."""
    from vidgen.layout import format_value, honest_format  # imports manim
    from vidgen.number_marks import ENGLISH_MARKS

    plain = [plain_number(text, language) for text in texts]
    cells = [text if number is None else tidy(float(number)) for text, number in zip(texts, plain)]
    numbers = {number: cell for number, cell in zip(plain, cells) if number is not None}
    fractions = [number.partition(".")[2] for number in numbers if "." in number]
    if len({len(f) for f in fractions}) > 1 and any(f.endswith("0") for f in fractions):
        return None
    drawn = str(honest_format(list(numbers.values())))  # as decimals: a power of ten is not what was written
    for number, cell in numbers.items():
        same = Decimal(number) == Decimal(format_value(cell, drawn, marks=ENGLISH_MARKS).replace(",", ""))
        if not same or re.match(r"\+|-?0\d", number):
            return None
    return cells


def _stat_params(beat: str, language: str | None) -> dict[str, Any] | None:
    """``stat`` params for a beat with a prominent number (a percentage, a multiple, money, a
    change "from X to Y", millions...); ``None`` when it has none or no label says what it is."""
    found = headline_amount(beat, language)
    label = _stat_label(beat, found, language) if found is not None else None
    if found is None or label is None:
        return None
    amount = found.amount
    params: dict[str, Any] = {"value": amount.value}
    if amount.currency:  # the minus is part of the prefix, the value positive: "−$" and 5
        params = {"prefix": ("−" if amount.value < 0 else "") + amount.currency, "value": abs(amount.value)}
    if amount.limit:
        params = {"prefix": amount.limit + params.get("prefix", ""), "value": params["value"]}
    if amount.scale or amount.unit:
        params["suffix"] = amount.scale + amount.unit
    if found.before is not None:
        params["comparison"] = {"value": found.before.value, "kind": "before"}
    decimals = max(amount.decimals, found.before.decimals if found.before is not None else 0)
    if amount.currency and not amount.scale and 0 < decimals <= 6:  # "$1.50" stays "$1.50"
        params["decimals"] = decimals
    if label:
        params["label"] = label
    return params


#: English words a sentence's subject ends before ("A cache *can* make...").
_SUBJECT_ENDS = frozenset(
    "can could will would may might must should shall makes make made is are was were has have had does do did "
    "gets get got cuts cut brings bring turns turn".split()
)
#: English verbs of a change or a loss; right before a number they say what the number means.
_CHANGE_VERBS = frozenset(
    "fall falls fell fallen falling drop drops dropped dropping decline declines declined decrease decreases decreased "
    "shrink shrinks shrank shrunk plunged slid sank slowed slipped dipped eased cut cuts reduce reduces reduced lowered "
    "rise rises rose risen rising grow grows grew grown growing increase increases increased climb climbs climbed "
    "jump jumps jumped raise raises raised improve improves improved expanded soared surged doubled tripled changed "
    "lose loses lost shed sheds gain gains gained".split()
)
#: Verbs that take the "of" phrase after the number ("lost 25% of its people") -> how it follows that phrase.
_TAKING_VERBS = {"lose": "lost", "loses": "lost", "lost": "lost", "shed": "shed", "sheds": "shed", "cut": "cut", "cuts": "cut",
                 "gain": "gained", "gains": "gained", "gained": "gained"}
_CHANGE_WORDS = "|".join(sorted(_CHANGE_VERBS))
#: What a verb changes ("rates" in "cut rates by"); a preposition after the word makes it a noun ("the rise in rents").
_CHANGED_OBJECT = (
    r"(?!\s+(?:in|of|for|at|to|on|from|with)\b)"
    rf"(?:\s+(?!(?:{_CHANGE_WORDS}|{'|'.join(sorted(_SUBJECT_ENDS))}|and|but|or|by)\b)[\w'’-]+){{1,6}}(?=\s+by\b)"
)
#: A change verb that ends the words before a number: "fell", "fell by", "fell to", "cut rates by".
_CHANGE_END = re.compile(
    rf"""(?<![\w'’-])(?P<verb>(?P<word>{_CHANGE_WORDS})(?:(?P<object>{_CHANGED_OBJECT})|(?:\s+(?:up|down))?)
        |(?:went|go|goes|gone|is|are|was|were)\s+(?:up|down))
    (?:\s+(?:(?P<by>by)|(?P<to>to)|about|around|nearly|almost|just|only|\w+ly))*$""",
    re.IGNORECASE | re.VERBOSE,
)
_CHANGE_WORD = re.compile(rf"(?<!\w)(?:{_CHANGE_WORDS})(?!\w)", re.IGNORECASE)
_STRONG_MARK = re.compile(r"[:;]\s|\s[—–-]\s")
#: Words after the number without which the number means something else ("20% less than...").
_MEASURED_AGAINST = re.compile(r"\bthan\b|^(?:less|more|fewer|short|below|above|under|over|a|an|per|each|every|(?!after)\w+er)\b", re.IGNORECASE)
_EACH = re.compile(r"^(?:an?|per|every)\s+(?=(?:hour|day|week|month|quarter|year|decade)\b)", re.IGNORECASE)
#: Limits that say where a change arrives ("fell below 20%"), unless "by" or "to" stands before them.
_THRESHOLD = re.compile(r"(?:below|under|above)\b", re.IGNORECASE)
_WHEN = re.compile(rf"\s+(?:(?:in|since)\s+(?:\d{{4}}|{_MONTHS})|(?:last|this)\s+\w+)$", re.IGNORECASE)
_DETERMINERS = frozenset("the a an my our his her their its".split())
_VAGUE = frozenset("this that these those".split())


def _stat_label(beat: str, found: Headline, language: str | None) -> str | None:
    """The label of the stat of ``found``: the words around the number in its clause (``""`` when
    the beat has no others); ``None`` when no short label says what the number means."""
    before, after = _around(beat, found.start, found.end, language)
    english = primary_language(language) == "en"
    change = _CHANGE_END.search(before) if english else None
    aside = beat[found.end :].lstrip()[:1] in tuple(",;:—–-(")  # "fell 20%, the company said"
    if change is not None and not _belongs_to_number("" if aside else after, change, found, language):
        if _THRESHOLD.match(beat, found.start) and not (change["by"] or change["to"]):
            return None  # "fell below 20%" is no fall of 20%
        return _change_label(before[: change.start()], change, "" if aside else after, language)
    subject = _subject(before, language)
    if words(after) >= 2 or after and change is not None:
        if change is not None and found.before is None and not change["to"] and not after.lower().startswith("of "):
            return None  # "exports fell 2 million tonnes": "tonnes" alone hides the fall
        label = compress(after, ITEM_WORDS, language)
        return label[:1].lower() + label[1:]  # it follows the number: "73% of developers..."
    if after and subject:  # "A cache can make the same page 40x faster" -> "faster with a cache"
        return f"{after.lower()} with {subject[:1].lower()}{subject[1:]}"
    if english and not _names_something(f"{before} {after}"):
        return None
    return compress(f"{before} {after}", ITEM_WORDS + 1, language)


def _belongs_to_number(after: str, change: re.Match[str], found: Headline, language: str | None) -> bool:
    """Whether the words ``after`` a changed number start with what it counts ("10 people", "$2 a cup",
    "to 120% of GDP"), so the verb cannot stand before them; what a verb takes ("lost 3 million users") can."""
    if not after:
        return False
    first, amount = after.split()[0].lower(), found.amount
    if found.before is not None and first in ("a", "an", "per"):
        return True
    rules = language_rules(language)
    follows = first in rules.prepositions | rules.conjunctions | {"last", "this"}
    if change["to"] or change["object"]:
        return first == "of" or not (follows or change["object"] and _EACH.match(after))
    if amount.unit or amount.currency or (change["word"] or "").lower() in _TAKING_VERBS:
        return False
    return not follows


def _change_label(lead: str, change: re.Match[str], rest: str, language: str | None) -> str | None:
    """The label of a number right after a change verb: subject, verb and the ``rest`` of the clause
    ("Sales fell in 2021"), or "of its people lost by the town"; ``None`` when it would mislead."""
    rules = language_rules(language)
    lead = _STRONG_MARK.split(lead)[-1]
    boundaries = _boundaries(language)
    for mark in reversed(list(boundaries.finditer(lead))):  # "prices rose and sales" -> "sales"
        if _CHANGE_WORD.search(lead, 0, mark.start()):
            lead = lead[mark.end() :]
            break
    subject = lead.strip(" ,").split()
    while subject and subject[0].lower() in rules.conjunctions - {"if", "unless"}:
        subject = subject[1:]
    lower = [t.lower().strip(",") for t in subject]
    if not subject or lower[0] in _SUBJECT_ENDS | {"if", "unless"} or {"who", "which", "that", "whose"} & set(lower[1:]):
        return None  # no subject, a question, a condition, or part of a group ("people who lost 10%")
    pronoun = lower[0] in rules.pronouns | _VAGUE and set(lower[1:]) <= _SUBJECT_ENDS
    if not pronoun and set(lower) <= rules.prepositions | rules.clinging:
        return None  # "after falling 20%"
    rest = _STRONG_MARK.split(rest)[0]
    limit = ITEM_WORDS + 2  # one or two words more than other labels: the subject and the verb
    if rest.lower().startswith("of "):
        head, comma, tail = rest.partition(", ")
        if comma and (tail.split()[0].lower() in rules.conjunctions or not boundaries.search(tail)):
            rest = head  # "of its water, and farmers left", but not the first name of a list
        verb = _TAKING_VERBS.get((change["word"] or "").lower())
        while lower and lower[-1] in ("has", "have", "had"):
            lower, subject = lower[:-1], subject[:-1]
        unsure = {"to", *_SUBJECT_ENDS} & set(lower)  # "could lose", "is set to lose"
        when = _WHEN.search(rest)
        taken, time = (rest[: when.start()], when.group()) if when else (rest, "")
        if verb is None or unsure or boundaries.search(taken) or re.match(r"of (?:the|all) time\b", taken, re.IGNORECASE):
            return None
        named = len(subject) == 1 or lower[0] in _DETERMINERS
        by = "" if pronoun or not named or "," in " ".join(subject) else f" by {_lower_article(' '.join(subject))}"
        return next((label for label in (f"{taken} {verb}{by}{time}", f"{taken} {verb}{by}", f"{taken} {verb}") if words(label) <= limit), None)
    needed = _MEASURED_AGAINST.search(rest) is not None
    verb_words = change["verb"]
    if change["to"]:  # "Profit fell in 2020" would make the new value the size of the fall
        verb_words, rest = f"{verb_words} to", ""
    rest = re.sub(r"^an?\s", "per ", _EACH.sub("each ", rest))
    for mark in boundaries.finditer(rest):
        if _CHANGE_WORD.search(rest, mark.end()):  # "while wages rose"
            rest = rest[: mark.start()].rstrip(" ,")
            break
    head, comma, tail = rest.partition(", ")
    if comma:  # "in May, the company said", but not the first name of a list
        rest = "" if boundaries.search(tail) else head
    if needed and not _MEASURED_AGAINST.search(rest):
        return None
    for tail in (rest,) if needed else (rest, ""):
        clause = f"{' '.join(subject)} {verb_words} {tail}".strip()
        label = compress(clause, limit, language)
        whole = label.split()[-1] == clause.split()[-1].strip(".,)")  # nothing cut at its end
        if whole and (tail or not pronoun or change["object"]):
            return label
    return None


def _lower_article(subject: str) -> str:
    """``subject`` inside a sentence: "the town", but "Google"."""
    return subject[:1].lower() + subject[1:] if subject.split()[0].lower() in _DETERMINERS else subject


def _names_something(text: str) -> bool:
    """Whether an English label says more than a pronoun and a verb ("it saves"); true for no words."""
    tokens = [t.lower() for t in text.split()]
    return not tokens or tokens[0] not in language_rules("en").pronouns | _VAGUE or len(set(tokens[1:]) - _SUBJECT_ENDS) > 1


def _boundaries(language: str | None) -> re.Pattern[str]:
    """Where a clause may end: a mark (not one inside a number) or a conjunction."""
    conjunctions = "|".join(sorted(map(re.escape, language_rules(language).conjunctions), key=len, reverse=True))
    joined = rf"|(?<!\w)(?:{conjunctions})(?!\w)" if conjunctions else ""
    return re.compile(rf"[,;:.!?](?!\S)|\s[—–-]\s{joined}", re.IGNORECASE)


def _around(beat: str, start: int, end: int, language: str | None) -> tuple[str, str]:
    """The text before and after ``beat[start:end]`` in its own sentence; in the whole beat when
    that sentence says nothing else ("It is 73%. That is the share of developers..."). A clause
    with another amount is left out: it is about that amount."""
    from vidgen.lint.narration_rule import content_stems, words_of

    spans = sentence_spans(beat, language)
    first = max(a for a, _ in spans if a <= start)
    last = min(b for _, b in spans if b >= end)
    if not content_stems(words_of(f"{beat[first:start]} {beat[end:last]}"), language):
        first, last = 0, len(beat)
    others = [a for a in find_amounts(beat, language) if not a.year]
    earlier = max((a.end for a in others if first <= a.start and a.end <= start), default=None)
    later = min((a.start for a in others if end <= a.start and a.end <= last), default=None)
    boundaries = _boundaries(language)
    if earlier is not None:
        first = max((mark.end() for mark in boundaries.finditer(beat, earlier, start)), default=first)
    if later is not None:
        last = min((mark.start() for mark in boundaries.finditer(beat, end, later)), default=last)
    before, after = beat[first:start], beat[end:last]
    return before.strip(" ,.;:!?"), after.strip(" ,.;:!?")


def _subject(before: str, language: str | None) -> str:
    """The short subject (2–4 words) opening an English clause before a stat's number, ``""``
    when there is none ("A cache can make the same page" -> "A cache")."""
    if primary_language(language) != "en":
        return ""
    tokens = before.split()
    end = next((k for k, t in enumerate(tokens) if t.lower().strip(",") in _SUBJECT_ENDS), None)
    if end is None or not 1 <= end <= 4 or any(t.endswith(",") for t in tokens[:end]):
        return ""
    if end == 1 and tokens[0].lower() in language_rules(language).pronouns | _VAGUE:
        return ""  # "faster with it" says nothing
    return " ".join(tokens[:end])


def _number_text(params: dict[str, Any]) -> str:
    """How the stat's number reads (``46%``, ``>$1.50``)."""
    value = params["value"]
    if "decimals" in params:
        value = f"{value:.{params['decimals']}f}"
    return f"{params.get('prefix', '')}{value}{params.get('suffix', '')}"


def _block_links(block: Block) -> list[str]:
    """Link targets named in a block's text."""
    texts: list[str] = []
    if isinstance(block, (Paragraph, Heading)):
        texts = [block.text]
    elif isinstance(block, ListBlock):
        texts = [i.text for i in block.items] + [c for i in block.items for c in i.children]
    elif isinstance(block, Quote):
        texts = [block.text]
    return [link for t in texts for link in plain(t).links if re.match(r"^(?:https?://|mailto:|www\.|[\w-]+\.)", link)]
