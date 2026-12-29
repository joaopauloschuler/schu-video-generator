"""``vidgen lint``: run the rules over a video's beat-end stills and its scenes'
activity over time."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from vidgen.config import FormatConfig, LintIgnore
from vidgen.errors import VidgenError
from vidgen.lint.findings import Finding
from vidgen.lint.rules import RULES, Issue, SceneContext, StillContext, severity_rank
from vidgen.project import Project
from vidgen.render.worker import scene_activity_path, scene_layout_path

if TYPE_CHECKING:
    from vidgen.speech_flags import WordFlag

#: ``fail_on`` values: the lowest severity that fails the command (``never``: none).
FAIL_ON: tuple[str, ...] = ("error", "warning", "info", "never")
#: The rule that runs only when asked (``--readback``): it transcribes the narration.
UNCLEAR_SPEECH = "unclear_speech"
#: Stills per beat lint renders for a Short (``shorts:``): the rules with ``mid_beat`` (what the
#: app covers, captions over faces) also see the beat while the camera and captions change.
SHORTS_STILLS = 3


def _stills_current(project: Project, preview: bool, scene_id: str, per_beat: int) -> bool:
    """Whether the scene's stills can be reused: any count per beat (e.g. from ``vidgen
    storyboard``), but more than one when lint wants mid-beat stills (``per_beat`` > 1)."""
    from vidgen.storyboard import stills_current

    if not stills_current(project, preview, scene_id, None):
        return False
    return per_beat == 1 or not stills_current(project, preview, scene_id, 1)


@dataclass
class LintResult:
    """What :func:`lint_project` found. ``findings`` are in config order of the scenes, then by
    time and severity; ``stills`` counts the beat-end stills checked."""

    format: FormatConfig
    preview: bool
    fail_on: str
    rules: list[str]
    scenes: list[str]
    stills: int = 0
    findings: list[Finding] = field(default_factory=list)
    rendered: list[str] = field(default_factory=list)
    reused: list[str] = field(default_factory=list)
    ignored: int = 0
    warnings: list[tuple[str, str]] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        """``{"error": n, "warning": n, "info": n}``."""
        return {sev: sum(1 for f in self.findings if f.severity == sev) for sev in ("error", "warning", "info")}

    @property
    def failed(self) -> bool:
        """True if a finding is at least as severe as ``fail_on``."""
        if self.fail_on == "never":
            return False
        return any(severity_rank(f.severity) <= severity_rank(self.fail_on) for f in self.findings)


def _matches(entry: LintIgnore, finding: Finding) -> bool:
    if entry.rule not in ("all", finding.rule):
        return False
    if entry.beat is not None and entry.beat != finding.beat:
        return False
    if entry.object is None:
        return True
    pattern = _pattern(entry.object)
    for obj in finding.objects:
        candidates = [obj.get("name"), obj.get("path"), obj.get("text"), obj.get("icon"), obj.get("bubble"), obj.get("effect_of")]
        if any(isinstance(c, str) and pattern.fullmatch(c) for c in candidates):
            return True
    return False


def _pattern(text: str) -> re.Pattern[str]:
    """``*`` (any text) and ``?`` (one character) wildcards; everything else literal, so paths
    such as ``VGroup[2]/Text[0]`` can be written as they are."""
    return re.compile(re.escape(text).replace(r"\*", ".*").replace(r"\?", "."), re.DOTALL)


def rule_objects(objects: list[dict[str, Any]], rule_name: str, skips: dict[str, set[str]]) -> list[dict[str, Any]]:
    """The objects rule ``rule_name`` checks: not those of an overlay type that exempts its
    objects from it (``skips``: overlay id -> rules; a faint watermark: ``contrast``), nor a web
    page's element opted out of it (``lint_off``: ``data-vidgen-lint="off"`` / ``"off:<rule>"``)."""
    return [o for o in objects
            if rule_name not in skips.get(o.get("overlay"), ()) and not {rule_name, "all"} & set(o.get("lint_off", ()))]


def seen_objects(frame: dict[str, Any]) -> list[dict[str, Any]]:
    """The still's objects without those behind an overlay that covers the whole frame (its entry
    has ``covers``: a cutaway) and without its picture, whose place is no mistake: a hidden text
    has no contrast to measure. The overlay's own texts and the overlays over it stay."""
    overlays = frame.get("overlays", [])   # in drawing order
    top = max((k for k, o in enumerate(overlays) if o.get("covers")), default=None)
    if top is None:
        return frame["objects"]
    above = {o["id"] for o in overlays[top + 1:]}
    return [o for o in frame["objects"] if o.get("overlay") in above or (o.get("overlay") == overlays[top]["id"] and o["kind"] != "image")]


def _group(issue: Issue) -> tuple[Any, ...] | None:
    """What makes an issue \"like\" others (see :func:`_group_similar`): the rule's ``group``, or
    the parent of its one object; ``None`` (never grouped) for pairs and top-level objects."""
    if issue.group is not None:
        return issue.group
    if len(issue.objects) != 1 or "/" not in issue.objects[0]["path"]:
        return None
    return ("parent", issue.objects[0]["path"].rsplit("/", 1)[0])


def _severity(issue: Issue, rule_default: str, configured: str | None) -> str:
    return configured or issue.severity or rule_default


def _read(path: Path, scene_id: str, what: str) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise VidgenError(f"scene '{scene_id}': cannot read its {what} {path}: {exc}") from None


def _scene_findings(
    project: Project, preview: bool, scene_id: str, start: float | None, rules: list[str], speech_flags: dict[str, list[Any]]
) -> tuple[list[Finding], int, int]:
    """Findings of one scene (merged across beats), stills checked, findings ignored."""
    path = scene_layout_path(project, preview, scene_id)
    layout = _read(path, scene_id, "layout dump")
    lint = project.config.lint
    ignores = project.scene(scene_id).lint_ignores()
    merged: dict[tuple[Any, ...], Finding] = {}
    stills = ignored = 0
    beat_stills: dict[str | None, Path] = {}
    still_rules = [name for name in rules if RULES[name].scope == "still"]
    for frame in layout["frames"]:
        end = frame["k"] == frame["n"]
        # mid-beat stills show animations in progress: only rules that ask for them
        frame_rules = still_rules if end else [name for name in still_rules if RULES[name].mid_beat]
        if not end and not frame_rules:
            continue
        stills += 1 if end else 0
        moving = {o["id"] for o in frame.get("overlays", []) if not o.get("settled", True)}  # sliding in or out
        objects = [o for o in seen_objects(frame) if o["opacity"] >= lint.min_opacity and o.get("overlay") not in moving]
        still = Path(os.path.normpath(path.parent / frame["still"]))
        if end:
            beat_stills.setdefault(frame["beat"], still)
        skips = {o["id"]: set(o.get("skip", ())) for o in frame.get("overlays", [])}
        for name in frame_rules:
            entry = RULES[name]
            settings = entry.settings(lint.rules)
            if settings.severity == "off":
                continue
            kept = rule_objects(objects, name, skips)
            ctx = StillContext(layout, frame, kept, still=still)
            for issue in entry.check(ctx, settings):
                finding = Finding(
                    scene=scene_id,
                    beat=frame["beat"],
                    time=None if start is None else round(start + frame["time"], 6),
                    scene_time=frame["time"],
                    rule=name,
                    severity=_severity(issue, entry.default, settings.severity),
                    message=issue.message,
                    bbox=issue.bbox,
                    still=still,
                    objects=issue.objects,
                    value=issue.value,
                    limit=issue.limit,
                    beats=[frame["beat"]],
                    group=_group(issue),
                )
                if any(_matches(e, finding) for e in ignores):
                    ignored += 1
                    continue
                first = merged.get(finding.key)
                if first is None:
                    merged[finding.key] = finding
                elif finding.beat not in first.beats:
                    first.beats.append(finding.beat)
    findings = _group_similar(list(merged.values()))
    timing, skipped = _timing_findings(project, preview, scene_id, start, rules, beat_stills, speech_flags, layout)
    return findings + timing, stills, ignored + skipped


def _timing_findings(
    project: Project,
    preview: bool,
    scene_id: str,
    start: float | None,
    rules: list[str],
    beat_stills: dict[str | None, Path],
    speech_flags: dict[str, list[Any]] | None = None,
    layout: dict[str, Any] | None = None,
) -> tuple[list[Finding], int]:
    """Findings of the ``scene`` (timing) rules for one scene, findings ignored. Issues sharing
    a ``group`` become one finding listing their beats. ``speech_flags``: the word flags of
    ``unclear_speech`` by beat; ``layout`` the scene's layout dump (the narration rules)."""
    names = [name for name in rules if RULES[name].scope == "scene"]
    if not names:
        return [], 0
    lint = project.config.lint
    activity = _read(scene_activity_path(project, preview, scene_id), scene_id, "activity file")
    ctx = SceneContext(scene_id, activity, project.narration_dir, project.spoken_texts(), project.config.language)
    ctx.said = {beat.id: project.spoken(beat) for beat in project.scene(scene_id).beats}
    flags = speech_flags or {}
    ctx.speech_flags = {beat.id: flags[beat.id] for beat in project.scene(scene_id).beats if beat.id in flags}
    if "readback" in names and lint.rules.readback.severity != "off":
        from vidgen.readback import cached_readback

        ctx.readback = cached_readback(project, [beat.id for beat in project.scene(scene_id).beats])
    if "look_alike" in names and lint.rules.look_alike.severity != "off":
        from vidgen.cartoon.contrast import character_pairs
        from vidgen.theme import Theme

        theme = Theme.for_format(project.config.theme, project.config.format)
        ctx.character_pairs = [pair for where, pair in character_pairs(project.config, theme) if where == scene_id]
    if "concept_colors" in names and lint.rules.concept_colors.severity != "off" and project.config.terms:
        from vidgen.lint.term_rule import term_issues
        from vidgen.theme import Theme

        theme = Theme.for_format(project.config.theme, project.config.format)
        ctx.term_issues = term_issues(project.config, theme, scene_id, lint.rules.concept_colors)
    if "music_check" in names and lint.rules.music_check.severity != "off":
        from vidgen.lint.music_rule import music_issues

        ctx.music_issues = music_issues(project, scene_id, lint.rules.music_check, preview)
    from vidgen.lint.science_rule import SCIENCE_RULES, science_issues

    if any(n in names and getattr(lint.rules, n).severity != "off" for n in SCIENCE_RULES):
        ctx.science = science_issues(project, scene_id, lint.rules)
    from vidgen.lint.genetics_rule import GENETICS_RULES, genetics_issues

    if any(n in names and getattr(lint.rules, n).severity != "off" for n in GENETICS_RULES):
        ctx.science = ctx.science + genetics_issues(project, scene_id, lint.rules)
    from vidgen.lint.calc_rule import CALC_RULES, calc_issues
    from vidgen.lint.plot_rule import PLOT_RULES, plot_issues

    if any(n in names and getattr(lint.rules, n).severity != "off" for n in CALC_RULES):
        ctx.science = ctx.science + calc_issues(project, scene_id, lint.rules)
    if any(n in names and getattr(lint.rules, n).severity != "off" for n in PLOT_RULES):
        ctx.science = ctx.science + plot_issues(project, scene_id, lint.rules)
    from vidgen.lint.orbit_rule import ORBIT_RULES, orbit_issues

    if any(n in names and getattr(lint.rules, n).severity != "off" for n in ORBIT_RULES):
        ctx.science = ctx.science + orbit_issues(project, scene_id, lint.rules)
    if "space_scene" in names and lint.rules.space_scene.severity != "off":
        from vidgen.lint.space_rule import space_issues

        ctx.science = ctx.science + space_issues(project, scene_id, lint.rules)
    if "quiz_answer" in names and lint.rules.quiz_answer.severity != "off":
        from vidgen.lint.quiz_rule import quiz_issues

        ctx.science = ctx.science + quiz_issues(project, scene_id)
    from vidgen.lint.particle_rule import PARTICLE_RULES, particle_issues

    if any(n in names and getattr(lint.rules, n).severity != "off" for n in PARTICLE_RULES):
        ctx.science = ctx.science + particle_issues(project, scene_id, lint.rules)
    zones = project.config.shorts_zones
    if "shorts_length" in names and zones is not None and scene_id == project.config.scenes[-1].id:
        from vidgen.videoplan import VideoPlan

        ctx.video_seconds = VideoPlan(project, project.render_format(preview).fps).duration
        ctx.shorts_max = zones.max_seconds
    if "generated_footage" in names and lint.rules.generated_footage.severity != "off":
        from vidgen.videogen.compose import shown_takes

        shown = shown_takes(project, scene_id)
        ctx.generated = [(t.shot, t.number, t.model) for t in shown if not t.is_mock]
        ctx.mock_takes = [t for t in shown if t.is_mock]
    narration_rules = [n for n in ("said_before_shown", "unsaid_reveal") if n in names and getattr(lint.rules, n).severity != "off"]
    if narration_rules and layout is not None and activity["beats"]:
        from vidgen.lint.narration_rule import narration_picture

        max_words = max(getattr(lint.rules, n).max_words for n in narration_rules)
        ctx.narration = narration_picture(project, layout, activity, max_words, scene_id)
    ignores = project.scene(scene_id).lint_ignores()
    findings: list[Finding] = []
    groups: dict[tuple[Any, ...], Finding] = {}
    ignored = 0
    for name in names:
        entry = RULES[name]
        settings = entry.settings(lint.rules)
        if settings.severity == "off":
            continue
        for issue in entry.check(ctx, settings):
            finding = Finding(
                scene=scene_id,
                beat=issue.beat,
                time=None if start is None else round(start + issue.time, 6),
                scene_time=round(issue.time, 6),
                rule=name,
                severity=_severity(issue, entry.default, settings.severity),
                message=issue.message,
                bbox=issue.bbox,
                still=beat_stills.get(issue.beat),
                objects=issue.objects,
                value=issue.value,
                limit=issue.limit,
                beats=[issue.beat],
            )
            if any(_matches(e, finding) for e in ignores):
                ignored += 1
                continue
            key = (name, finding.severity, issue.group)
            first = groups.get(key) if issue.group is not None else None
            if first is None:
                findings.append(finding)
                if issue.group is not None:
                    groups[key] = finding
            elif finding.beat not in first.beats:
                first.beats.append(finding.beat)
    return findings, ignored


def _group_similar(findings: list[Finding]) -> list[Finding]:
    """Merge findings of the same rule and severity, first seen at the same still, that share a
    group (:attr:`Finding.group`: by default the object's parent, e.g. an axis' tick labels) or
    are about the same text (a label repeated in several copies of a component): one finding,
    the other objects listed in ``similar``."""
    from vidgen.lint.layout_rules import describe

    groups: dict[tuple[Any, ...], Finding] = {}
    out: list[Finding] = []
    for finding in findings:
        keys = []
        if finding.group is not None:
            keys.append((finding.rule, finding.severity, finding.beat, "group", finding.group))
        if len(finding.objects) == 1 and finding.objects[0].get("text"):
            keys.append((finding.rule, finding.severity, finding.beat, "text", finding.objects[0]["text"]))
        first = next((groups[k] for k in keys if k in groups), None)
        if first is None:
            groups.update((k, finding) for k in keys)
            out.append(finding)
            continue
        first.similar.append(finding.objects[0])
        first.beats.extend(b for b in finding.beats if b not in first.beats)
        if first.bbox is not None and finding.bbox is not None:
            a, b = first.bbox, finding.bbox
            first.bbox = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
    for finding in {id(f): f for f in groups.values()}.values():
        if finding.similar:
            names = ", ".join(describe(o).split(" ", 1)[1] for o in finding.similar[:3])
            more = "…" if len(finding.similar) > 3 else ""
            finding.message += f"; also {len(finding.similar)} more like it ({names}{more})"
    return out


def _speech_flags(project: Project, scene_ids: list[str], log: Callable[[str], None]) -> dict[str, list[Any]]:
    """The word flags of the scenes' beats (beat id -> flags), from ``vidgen readback``'s run."""
    from vidgen.readback import run_readback

    beat_ids = [beat.id for sid in scene_ids for beat in project.scene(sid).beats]
    if not beat_ids:
        return {}
    result = run_readback(project, beat_ids=beat_ids, log=log)
    return {b.beat: [_into_beat(flag, project.narration_cut(b.beat)) for flag in b.flags] for b in result.beats}


def _into_beat(flag: WordFlag, cut: float) -> WordFlag:
    """``flag``, timed in the beat's recording, timed in the beat as it plays: ``cut`` seconds before the line are not played."""
    start, end = (None if t is None else max(t - cut, 0.0) for t in (flag.start, flag.end))
    return replace(flag, start=start, end=end)


def lint_project(
    project: Project,
    *,
    preview: bool = True,
    scenes: list[str] | None = None,
    rules: list[str] | None = None,
    fail_on: str | None = None,
    jobs: int = 1,
    force: bool = False,
    readback: bool = False,
    log: Callable[[str], None] = lambda line: None,
) -> LintResult:
    """Check the beat-end stills of ``project`` (loaded with its variant) with the lint rules.

    Stills and layout dumps are reused when current (any number of stills per beat, e.g. from
    ``vidgen storyboard``); otherwise the scene is rendered with one still per beat (a Short:
    :data:`SHORTS_STILLS`, so the ``mid_beat`` rules see the beat as it goes). ``scenes``
    / ``rules`` restrict what is checked; ``fail_on`` overrides the config's ``lint.fail_on``;
    ``force`` renders the selected scenes again. The ``unclear_speech`` rule runs only with
    ``readback`` (or when ``rules`` names it): the selected scenes' beats are then transcribed
    as ``vidgen readback`` does (cached transcripts reused; progress lines to ``log``).
    """
    from vidgen.render.pipeline import add_reused_warnings, render_scenes
    from vidgen.storyboard import scene_starts

    known = [s.id for s in project.config.scenes]
    unknown = [sid for sid in scenes or [] if sid not in known]
    if unknown:
        raise VidgenError(f"unknown scene(s): {', '.join(unknown)}; scenes: {', '.join(known)}")
    unknown = [name for name in rules or [] if name not in RULES]
    if unknown:
        raise VidgenError(f"unknown lint rule(s): {', '.join(unknown)}; rules: {', '.join(RULES)}")
    fail_on = fail_on or project.config.lint.fail_on
    if fail_on not in FAIL_ON:
        raise VidgenError(f"fail_on must be one of {', '.join(FAIL_ON)}")
    if jobs < 1:
        raise VidgenError("--jobs must be at least 1")
    selected = [sid for sid in known if not scenes or sid in scenes]
    names = [name for name in RULES if (name in rules if rules else name != UNCLEAR_SPEECH)]
    if readback and UNCLEAR_SPEECH not in names:
        names.append(UNCLEAR_SPEECH)
    speech_flags: dict[str, list[Any]] = {}
    if UNCLEAR_SPEECH in names and project.config.lint.rules.unclear_speech.severity != "off":
        speech_flags = _speech_flags(project, selected, log)

    per_beat = SHORTS_STILLS if project.config.shorts_zones is not None else 1   # a Short: mid-beat stills too
    to_render = [sid for sid in selected if force or not _stills_current(project, preview, sid, per_beat)]
    runs = render_scenes(project, preview, to_render, jobs=jobs, frames=per_beat)
    add_reused_warnings(project, preview, runs, selected)
    result = LintResult(
        format=project.render_format(preview),
        preview=preview,
        fail_on=fail_on,
        rules=names,
        scenes=selected,
        rendered=runs.rendered,
        reused=[sid for sid in selected if sid not in runs.rendered],
        warnings=runs.warnings,
    )
    starts = scene_starts(project, preview)
    for sid in selected:
        findings, stills, ignored = _scene_findings(project, preview, sid, starts[sid], names, speech_flags)
        findings.sort(key=lambda f: (f.scene_time, severity_rank(f.severity), names.index(f.rule)))
        result.findings.extend(findings)
        result.stills += stills
        result.ignored += ignored
    return result

