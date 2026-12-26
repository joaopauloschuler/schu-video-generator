"""``vidgen tts``: generate the narration MP3s that are missing or stale. The author's own
recordings stay, also those not imported yet, unless ``--beat`` names their beat or ``--force`` is given.

The caller activates the project's extensions first (so ``pre_tts``/``post_tts`` hooks are
registered); :func:`run_tts` then plans, dispatches the hooks and generates. Each beat is voiced
by its own voice (``voices:``).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar

from vidgen import hooks
from vidgen.config import BeatConfig, VoiceConfig
from vidgen.errors import Interrupted, VidgenError
from vidgen.fileio import remove_file
from vidgen.filelock import LOCKS_DIR, folder_lock
from vidgen.imagegen import PriceQuote
from vidgen.narration_text import narration_text_warnings
from vidgen.project import Project
from vidgen.speech import read_alignment, write_alignment
from vidgen.tts import NOTHING_TO_SAY_FIX, TTSProvider, beat_providers, ignored_key_warnings
from vidgen.tts.cache import (
    REPLACED_DIR,
    TAKES_DIR,
    VOICING_REASONS,
    BeatAudioStatus,
    apply_own_moves,
    atomic_write,
    audio_owner,
    audio_status,
    carry_written,
    clear_staging,
    copy_own_recording,
    drop_takes,
    drop_written,
    find_recordings,
    finish_own_moves,
    foreign_warnings,
    hash_path,
    import_sources,
    is_foreign,
    is_own_recording,
    is_up_to_date,
    keep_dropped_takes,
    keep_rejected_take,
    keep_take,
    keep_unknown_recording,
    lines_in_folder,
    mark_own_recording,
    move_to_own_folder,
    moved_name,
    mp3_path,
    orphaned_audio,
    own_folders,
    own_marker_path,
    own_moves,
    own_recording_text,
    own_sources,
    own_text_warnings,
    prune_takes,
    read_hash,
    read_own_marker,
    read_written,
    received_path,
    record_spoken,
    record_written,
    recording_folders,
    stage_recording,
    unimported_recordings,
    unimported_warnings,
    voicing_reason,
    write_own_marker,
    write_received,
    write_take,
)
from vidgen.next_command import commands_after_failed_force, go_on_text, tts_command
from vidgen.voices import DEFAULT_VOICE, unknown_voice_message, voice_names
from vidgen.yaml_comments import yaml_comment_warnings

log = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass
class TTSPlan:
    """What ``vidgen tts`` will do.

    ``todo``: beats to generate, in video order. ``reuse``: beat id -> stored MP3 to copy
    instead of calling the API (the same text in the same voice, recorded under another beat id
    or in the folder of the base config, another variant or another config). ``up_to_date``: ids skipped because their audio is current. ``spoken``: beat id
    -> the text sent to the TTS (the beat's text with its pronunciation applied).
    ``voices``: beat id -> the name of the voice that says it (``None``: the base voice).
    ``builtin``: beat id -> the built-in pronunciation entries that changed its spoken text
    (only such beats).
    """

    audio_dir: Path
    todo: list[BeatConfig] = field(default_factory=list)
    #: Beat id -> why it gets new audio (a key of :data:`~vidgen.tts.cache.VOICING_REASONS`), for ``todo``.
    reasons: dict[str, str] = field(default_factory=dict)
    reuse: dict[str, Path] = field(default_factory=dict)
    #: Beat id -> the stored dry speech its effect or emotion is applied to, without a request.
    dry: dict[str, Path] = field(default_factory=dict)
    #: Beat id -> the received speech whose conversion to MP3 failed, converted without a request
    #: (also with ``force``).
    received: dict[str, Path] = field(default_factory=dict)
    #: Beat id -> its stored recording, for every beat of the project without current audio:
    #: also those this run does not voice, or voices again (``force``).
    recordings: dict[str, Path] = field(default_factory=dict)
    #: Cold-open copy -> the beat of this folder it is copied from once that one is current.
    cold_open: dict[str, str] = field(default_factory=dict)
    #: Beat id -> the copy kept of the MP3 that the new audio replaces: one without a valid hash or
    #: not written by vidgen, or with ``force`` a take of vidgen's.
    keeps: dict[str, Path] = field(default_factory=dict)
    #: Beats this run leaves alone because the author recorded them.
    own: list[str] = field(default_factory=list)
    #: Beat id -> the author's recording this run renames to the beat's (a dry run: would rename), as
    #: its line is that beat's now (:func:`~vidgen.tts.cache.own_moves`).
    moves: dict[str, Path] = field(default_factory=dict)
    #: Beat id -> the author's recording that waits for its import (:func:`import_sources`), for the
    #: beats this run leaves alone because of it.
    unimported: dict[str, Path] = field(default_factory=dict)
    #: The beats whose ``reuse`` source is the author's recording of the same line.
    own_copies: set[str] = field(default_factory=set)
    up_to_date: list[str] = field(default_factory=list)
    spoken: dict[str, str] = field(default_factory=dict)
    voices: dict[str, str | None] = field(default_factory=dict)
    builtin: dict[str, tuple[str, ...]] = field(default_factory=dict)
    #: Beat id -> its effective voice (provider, model, voice...).
    beat_voices: dict[str, VoiceConfig] = field(default_factory=dict)
    #: OpenRouter model -> its price per character (:func:`price_tts`).
    rates: dict[str, PriceQuote] = field(default_factory=dict)
    #: What OpenRouter's live list says about the voices (``notes``) and what a real run refuses
    #: before paying (``problems``: a model it does not have, beats with nothing to say).
    notes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    #: What the estimate is based on (shown with the total).
    price_notes: list[str] = field(default_factory=list)
    #: US dollars the provider reported charging in a real run (``None``: it did not say).
    charged: float | None = None
    #: The audio folder the config shared before it got its own (equal to ``audio_dir`` when it has none).
    shared_dir: Path | None = None

    def say(self, beat: BeatConfig) -> str:
        """What the TTS gets for ``beat``."""
        return self.spoken.get(beat.id, beat.text)

    def voice_of(self, beat: BeatConfig) -> str:
        """The name of ``beat``'s voice (``default`` for the base voice)."""
        return self.voices.get(beat.id) or DEFAULT_VOICE

    def engine(self, beat: BeatConfig) -> VoiceConfig:
        """``beat``'s effective voice (the default voice config when not planned)."""
        return self.beat_voices.get(beat.id) or VoiceConfig()

    def is_stored(self, beat: BeatConfig) -> bool:
        """Whether ``beat`` is made from a stored recording or stored speech, without a request."""
        return beat.id in self.reuse or beat.id in self.dry or beat.id in self.received

    def synthesised(self) -> list[BeatConfig]:
        """The beats a real run sends to the provider (:meth:`is_stored` ones excluded)."""
        return [beat for beat in self.todo if not self.is_stored(beat)]

    def beat_cost(self, beat: BeatConfig) -> float | None:
        """Estimated US dollars of ``beat``: 0 for a copy, stored speech and Kokoro (local), OpenRouter's
        price per character x its characters, ``None`` when unknown (ElevenLabs bills a plan's
        quota)."""
        if self.is_stored(beat):
            return 0.0
        voice = self.engine(beat)
        if voice.provider == "kokoro":
            return 0.0
        quote = self.rates.get(voice.model or "") if voice.provider == "openrouter" else None
        return None if quote is None or quote.cost is None else quote.cost * len(self.say(beat))

    @property
    def cost(self) -> tuple[float, int]:
        """Estimated US dollars of the beats to synthesise and how many have no known price."""
        prices = [self.beat_cost(beat) for beat in self.synthesised()]
        return sum(p for p in prices if p is not None), sum(1 for p in prices if p is None)

    @property
    def price_note(self) -> str | None:
        """What the estimate is based on (``None`` before :func:`price_tts`)."""
        return "; ".join(self.price_notes) if self.price_notes else None

    @property
    def characters(self) -> int:
        """Characters that will be sent for synthesis (what ElevenLabs bills; context excluded)."""
        return sum(len(self.say(beat)) for beat in self.synthesised())

    @property
    def paid_characters(self) -> int:
        """:attr:`characters` without those of Kokoro voices, which are free: what a limit counts."""
        return sum(len(self.say(beat)) for beat in self.synthesised() if self.engine(beat).provider != "kokoro")

    def characters_by_voice(self) -> dict[str, tuple[int, int]]:
        """Voice name -> (beats to synthesise, their characters), in order of first use."""
        out: dict[str, tuple[int, int]] = {}
        for beat in self.synthesised():
            beats, chars = out.get(self.voice_of(beat), (0, 0))
            out[self.voice_of(beat)] = (beats + 1, chars + len(self.say(beat)))
        return out


@dataclass(frozen=True)
class PaidLimit:
    """The most characters a run may bill, and where that is set."""

    characters: int
    source: str

    def problem(self, paid: int, who: str = "this run") -> str | None:
        """What is wrong when ``who`` would bill ``paid`` characters; ``None`` within the limit."""
        if paid <= self.characters:
            return None
        return f"{who} would bill {paid} characters, more than the limit of {self.characters} ({self.source})"


def paid_limit(project: Project, max_chars: int | None, source: str = "--max-chars") -> PaidLimit | None:
    """The limit of a run: ``max_chars`` (set by ``source``), else the config's ``narration.max_paid_chars``."""
    if max_chars is not None:
        return PaidLimit(max_chars, source)
    configured = project.config.narration.max_paid_chars
    return None if configured is None else PaidLimit(configured, f"narration.max_paid_chars in {project.config_file.name}")


def over_limit_error(problem: str, dry_run_command: str) -> VidgenError:
    """The refusal of a run with the ``problem`` of a :class:`PaidLimit`."""
    return VidgenError(f"{problem}; none of them was sent. `{dry_run_command}` lists the beats and why each is billed")


def _check_voices(project: Project, voices: Sequence[str]) -> None:
    known = voice_names(project.config)
    unknown = [name for name in voices if name not in known]
    if unknown:
        raise VidgenError("; ".join(unknown_voice_message(name, known) for name in unknown))


def plan_tts(
    project: Project,
    provider: TTSProvider | None = None,
    beat_ids: Sequence[str] = (),
    force: bool = False,
    voices: Sequence[str] = (),
) -> TTSPlan:
    """Decide which beats need audio. ``beat_ids`` and ``voices`` (voice names, ``default`` for
    the base voice) restrict the selection (unknown id or name: error). ``provider`` replaces
    every beat's own voice provider (tests). ``force`` alone keeps the current audio (stored or the
    author's) of a beat with nothing to say: no request can replace it."""
    known = [beat for _, beat in project.beats()]
    by_id = {beat.id: beat for beat in known}
    unknown = [b for b in beat_ids if b not in by_id]
    if unknown:
        raise VidgenError(f"unknown beat id(s): {', '.join(unknown)}; beats: {', '.join(by_id) or 'none'}")
    _check_voices(project, voices)
    wanted = set(beat_ids) if beat_ids else set(by_id)
    plan = TTSPlan(project.audio_dir, spoken=project.spoken_texts(), voices=project.voice_names(), builtin=project.builtin_changes())
    plan.shared_dir = project.shared_audio_dir
    plan.beat_voices = {beat.id: project.beat_voice(beat.id) for beat in known}
    providers = beat_providers(project) if provider is None else dict.fromkeys(by_id, provider)
    plan.recordings = _find_recordings(project, plan, providers)
    statuses = audio_status(project, provider)
    own = {status.beat_id for status in statuses if status.state == "own" or status.moved_from is not None}
    plan.moves = {status.beat_id: status.moved_from for status in statuses if status.moved_from is not None}
    if project.separate_audio and not plan.audio_dir.is_dir():   # a dry run: the new folder will start with the author's recordings
        shared = project.shared_audio_dir
        shared_moves = own_moves(project, provider, shared)
        own |= {b for b in beat_ids if b in shared_moves.sources or (b not in shared_moves.left and is_own_recording(shared, b))}
    waiting, waiting_here = import_sources(project, statuses), unimported_recordings(project)
    for beat in known:
        if beat.id not in wanted or (voices and plan.voice_of(beat) not in voices):
            continue
        beat_provider = providers[beat.id]
        voice_again = force and (beat.id in beat_ids or not project.says_nothing(beat))
        is_kept = not voice_again and beat.id not in beat_ids
        if is_kept and beat.id in waiting_here:
            plan.unimported[beat.id] = waiting_here[beat.id]
            continue
        if not voice_again and is_up_to_date(beat_provider, plan.audio_dir, beat.id, plan.say(beat)):
            plan.up_to_date.append(beat.id)
            continue
        if is_kept and beat.id in own:
            if beat.id not in plan.moves:
                plan.own.append(beat.id)
            continue
        if is_kept and beat.id in waiting:   # a line it shares with its source beat or the base config, whose file waits
            plan.unimported[beat.id] = waiting[beat.id]
            continue
        plan.todo.append(beat)
        if not force and beat.id in plan.recordings:
            plan.reuse[beat.id] = plan.recordings[beat.id]
    if not force:
        dry = _find_dry_speech(project, plan, providers, [beat.id for beat in plan.todo])
        folders = own_folders(plan.audio_dir)
        # A kept take with an effect or emotion may come from dry speech --force replaced: apply it
        # again. So may another folder's recording when this folder has dry speech.
        plan.reuse = {
            k: v for k, v in plan.reuse.items()
            if k not in dry or not (v.parent.name == TAKES_DIR or (v.parent not in folders and dry[k].parent in folders))
        }
        overwritten = {mp3_path(plan.audio_dir, beat.id) for beat in plan.todo} - set(plan.moves.values())
        copies = {k: v for k, v in own_sources(project).items() if v not in overwritten}
        plan.own_copies = {beat.id for beat in plan.todo if beat.id in copies and beat.id not in own}
        plan.reuse.update((beat_id, copies[beat_id]) for beat_id in plan.own_copies)
    _reuse_cold_open(project, plan, providers)
    if not force:
        plan.dry = {k: v for k, v in dry.items() if k not in plan.reuse}
    plan.received = _find_received(plan, providers)
    return plan


def _received_file(plan: TTSPlan, key: str) -> Path:
    """:func:`~vidgen.tts.cache.received_path` for ``key``: the shared folder's file when only
    that one exists (received before the config got its own folder)."""
    own = received_path(plan.audio_dir, key)
    shared = received_path(plan.shared_dir or plan.audio_dir, key)
    return shared if shared.is_file() and not own.is_file() else own


def _find_received(plan: TTSPlan, providers: Mapping[str, TTSProvider]) -> dict[str, Path]:
    """Beat id -> its received speech not converted yet, for the beats of ``plan.todo`` that
    would need a request. Beats with the same text and voice: only the first gets it."""
    found: dict[Path, str] = {}
    for beat in plan.todo:
        if beat.id not in plan.reuse and beat.id not in plan.dry:
            wav = _received_file(plan, _layers(providers[beat.id])[-1].cache_key(plan.say(beat)))
            if wav.is_file():
                found.setdefault(wav, beat.id)
    return {beat_id: wav for wav, beat_id in found.items()}


def _layers(provider: TTSProvider) -> list[TTSProvider]:
    """``provider``, then the dry speech under its effect and under its emotion, where kept; the
    last one makes the request."""
    layers = [provider]
    while getattr(layers[-1], "keeps_dry_speech", False):
        layers.append(layers[-1].inner)   # type: ignore[attr-defined]
    return layers


def _layers_to_apply(provider: TTSProvider, text: str, source: Path) -> list[TTSProvider]:
    """The layers of ``provider`` that the dry speech ``source`` lacks, in the order to apply."""
    layers = _layers(provider)
    stored_hash = read_hash(hash_path(source.parent, source.stem)) or ""
    missing = next(i for i, layer in enumerate(layers) if layer.matches(text, stored_hash))
    return layers[:missing][::-1]


def _names(layers: Iterable[TTSProvider]) -> str:
    """``emotion``, ``effect`` or ``emotion and effect``."""
    return " and ".join(layer.applies for layer in layers)   # type: ignore[attr-defined]


def _find_dry_speech(project: Project, plan: TTSPlan, providers: Mapping[str, TTSProvider], beat_ids: Iterable[str]) -> dict[str, Path]:
    """Beat id -> a stored recording of its text in its voice without the effect, or without the
    effect and the emotion, for the beats of ``beat_ids`` whose provider keeps dry speech. The
    beat's own audio goes first, then a take kept in this folder, then any other recording of this
    folder, then one of another folder (the emotional speech first), then another folder's take.
    Of the takes, the plain speech goes before the emotional: ``--force`` may have replaced what
    that was made from."""
    folders = recording_folders(plan.audio_dir, project.root / "audio")
    found: dict[str, list[tuple[tuple[bool, bool, bool, bool, int], Path]]] = {}
    layers = {beat_id: _layers(providers[beat_id]) for beat_id in beat_ids}
    for depth in range(1, max(map(len, layers.values()), default=0)):
        inner = {beat_id: chain[depth] for beat_id, chain in layers.items() if depth < len(chain)}
        texts = {beat_id: plan.spoken[beat_id] for beat_id in inner}
        own = {b: mp3_path(plan.audio_dir, b) for b, text in texts.items() if is_up_to_date(inner[b], plan.audio_dir, b, text)}
        for beat_id, mp3 in (own | find_recordings(inner, texts, plan.audio_dir, folders)).items():
            is_take = mp3.parent.name == TAKES_DIR
            in_this_folder = mp3.parent in own_folders(plan.audio_dir)
            rank = (beat_id not in own, not (is_take and in_this_folder), not in_this_folder, is_take, -depth if is_take else depth)
            found.setdefault(beat_id, []).append((rank, mp3))
    return {beat_id: min(ranked)[1] for beat_id, ranked in found.items()}


def _cold_open_copies(project: Project, plan: TTSPlan, providers: Mapping[str, TTSProvider]) -> dict[str, str]:
    """Cold-open copy (``cold_open_<id>``) -> its source beat, when both say the same text in the
    same voice (equal hashes)."""
    from vidgen.delivery import cold_open_sources

    def key(beat_id: str) -> str:
        return providers[beat_id].cache_key(plan.spoken[beat_id])

    return {copy_id: source_id for copy_id, source_id in cold_open_sources(project).items() if key(copy_id) == key(source_id)}


def _find_recordings(project: Project, plan: TTSPlan, providers: Mapping[str, TTSProvider]) -> dict[str, Path]:
    """:func:`~vidgen.tts.cache.find_recordings` for the project; a cold-open copy gets the
    recording of its source beat."""
    copies = _cold_open_copies(project, plan, providers)
    texts = {beat_id: text for beat_id, text in plan.spoken.items() if beat_id not in copies}
    found = find_recordings(providers, texts, plan.audio_dir, recording_folders(plan.audio_dir, project.root / "audio"))
    return found | {copy_id: found[source_id] for copy_id, source_id in copies.items() if source_id in found}


def _reuse_cold_open(project: Project, plan: TTSPlan, providers: Mapping[str, TTSProvider]) -> None:
    """A cold open's copied line without a recording of its own is copied from its source beat in
    the same folder: its current audio, or what this run voices for it (:func:`_sources_first`)."""
    todo = {beat.id for beat in plan.todo}
    for copy_id, source_id in _cold_open_copies(project, plan, providers).items():
        if copy_id not in todo or copy_id in plan.reuse:
            continue
        if source_id in todo or is_up_to_date(providers[source_id], plan.audio_dir, source_id, plan.spoken[source_id]):
            plan.reuse[copy_id] = mp3_path(plan.audio_dir, source_id)
            plan.cold_open[copy_id] = source_id


def _sources_first(plan: TTSPlan) -> None:
    """Order ``plan.todo`` so a cold-open copy comes after the beat it is copied from."""
    position = {beat.id: i for i, beat in enumerate(plan.todo)}

    def key(item: tuple[int, BeatConfig]) -> tuple[int, int]:
        i, beat = item
        after = position.get(plan.cold_open.get(beat.id, ""), -1)
        return (max(i, after), 1 if after > i else 0)

    plan.todo = [beat for _, beat in sorted(enumerate(plan.todo), key=key)]


def _stage_moves(plan: TTSPlan) -> dict[str, Path]:
    """Copy every recording a beat needs (also a beat this run does not voice) and this run
    overwrites to the staging folder, before the first write; returns beat id -> that copy."""
    overwritten = {f"{beat.id}.mp3".casefold() for beat in plan.todo}   # ids differing in case share a file on Windows
    return {
        beat_id: stage_recording(source)
        for beat_id, source in plan.recordings.items()
        if source.parent == plan.audio_dir and source.name.casefold() in overwritten
    }


def _copy_source(plan: TTSPlan, beat: BeatConfig, provider: TTSProvider, staged: Mapping[str, Path]) -> Path | None:
    """The MP3 to copy for ``beat``: its planned source (the staged copy of a recording), or
    ``None`` (voice it) when that does not say the beat's text in its voice now (a hook skipped
    the source of a cold-open copy)."""
    source = plan.reuse.get(beat.id)
    if source is not None and beat.id not in plan.cold_open:
        source = staged.get(beat.id, source)
    if source is None or not is_up_to_date(provider, source.parent, source.stem, plan.say(beat)):
        return None
    return source


def _apply_pre_tts(project: Project, plan: TTSPlan, force: bool, dry_run: bool) -> None:
    """Dispatch ``pre_tts``; hooks may remove ids from ``data["beats"]`` (or add known ones)."""
    ctx = hooks.dispatch(
        "pre_tts",
        project,
        beats=[beat.id for beat in plan.todo],
        audio_dir=plan.audio_dir,
        force=force,
        dry_run=dry_run,
    )
    chosen = ctx.data.get("beats")
    if not isinstance(chosen, list) or not all(isinstance(b, str) for b in chosen):
        raise VidgenError("a pre_tts hook set data['beats'] to something other than a list of beat ids")
    by_id = {beat.id: beat for _, beat in project.beats()}
    unknown = [b for b in chosen if b not in by_id]
    if unknown:
        raise VidgenError(f"a pre_tts hook added unknown beat id(s): {', '.join(unknown)}")
    selected = set(chosen)
    plan.todo = [beat for beat in by_id.values() if beat.id in selected]
    plan.reuse = {k: v for k, v in plan.reuse.items() if k in selected}
    plan.dry = {k: v for k, v in plan.dry.items() if k in selected}
    plan.up_to_date = [b for b in plan.up_to_date if b not in selected]
    plan.own = [b for b in plan.own if b not in selected]
    plan.unimported = {k: v for k, v in plan.unimported.items() if k not in selected}


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def context_texts(project: Project, spoken: dict[str, str]) -> dict[str, tuple[str | None, str | None]]:
    """Beat id -> (previous_text, next_text) sent for continuity: the neighbouring beats in video
    order (across scenes), but only when they have the same voice — another speaker's line would
    be taken as this voice's own surrounding speech."""
    order = list(project.voice_names().items())
    out: dict[str, tuple[str | None, str | None]] = {}
    for i, (beat_id, name) in enumerate(order):
        previous = spoken[order[i - 1][0]] if i > 0 and order[i - 1][1] == name else None
        following = spoken[order[i + 1][0]] if i + 1 < len(order) and order[i + 1][1] == name else None
        out[beat_id] = (previous, following)
    return out


#: What an ElevenLabs estimate would need (its price depends on the account's plan).
ELEVENLABS_PRICE_NOTE = "ElevenLabs bills the characters against your plan's quota (no price estimate)"
#: The cost of Kokoro beats.
KOKORO_PRICE_NOTE = "free (local): Kokoro-82M runs on this computer"


def price_tts(plan: TTSPlan, *, lookup: Callable[[list[str]], dict[str, Any]] | None = None) -> TTSPlan:
    """Fill ``plan``'s OpenRouter prices, notes, problems and price notes from OpenRouter's live
    TTS model list (a free lookup with a short timeout; offline: "price unknown", nothing
    refused). ``lookup`` replaces :func:`vidgen.tts.openrouter.lookup_speech_models` (tests).
    Kokoro beats cost nothing; their notes say what the first run downloads (no network)."""
    from vidgen.tts import openrouter

    beats = plan.synthesised()
    routed = [plan.engine(b) for b in beats if plan.engine(b).provider == "openrouter"]
    local = [plan.engine(b) for b in beats if plan.engine(b).provider == "kokoro"]
    notes: list[str] = []
    if any(plan.engine(b).provider == "elevenlabs" for b in beats):
        notes.append(ELEVENLABS_PRICE_NOTE)
    if local:
        from vidgen.tts.kokoro import run_notes

        notes.append(KOKORO_PRICE_NOTE)
        plan.notes.extend(n for n in run_notes(local) if n not in plan.notes)
    if routed:
        found = (lookup or openrouter.lookup_speech_models)(list(dict.fromkeys(str(v.model) for v in routed)))
        for model, result in found.items():
            plan.rates[model] = openrouter.character_rate(result)
            if isinstance(result, openrouter.LookupFailure) and result.missing:
                plan.problems.append(result.reason)
        for voice in {(v.model, v.voice, v.instructions, v.speed): v for v in routed}.values():
            for note in openrouter.voice_notes(voice, found[str(voice.model)]):
                if note not in plan.notes:
                    plan.notes.append(note)
        reached = any(not isinstance(v, openrouter.LookupFailure) or v.missing for v in found.values())
        today = datetime.now(timezone.utc).date().isoformat()
        notes.append(f"OpenRouter prices of {today}" if reached else "OpenRouter prices unknown (its model list could not be reached)")
    plan.price_notes = notes
    return plan


def describe_voice(voice: VoiceConfig, *, voice_id_given: bool = True) -> str:
    """``openrouter mistralai/voxtral-mini-tts-2603, voice en_paul_neutral`` / ``kokoro af_heart
    (lang a, American English), speed 1, cpu`` / ``elevenlabs eleven_multilingual_v2, voice ID``
    (as the dry run names it; ``voice_id_given=False``: the config names no base voice, so
    vidgen's default id is marked as such), with ``, effect deep+chorus+hall (pitch -3)`` when the
    voice has an effect."""
    from vidgen.voice_effects import voice_effect

    effect = voice_effect(voice.effect)
    text = _describe_engine(voice)
    if not voice_id_given and voice.provider == "elevenlabs" and voice.voice_id == VoiceConfig().voice_id:
        text += " (vidgen's default voice)"
    if effect is None:
        return text
    named = "+".join(effect.names)
    if effect.pitch:
        named = f"{named} (pitch {effect.pitch:+g})" if named else f"pitch {effect.pitch:+g}"
    return f"{text}, effect {named}"


def _describe_engine(voice: VoiceConfig) -> str:
    if voice.provider == "kokoro":
        from vidgen.kokoro_voices import lang_name

        speed = 1.0 if voice.speed is None else voice.speed
        return f"kokoro {voice.voice} (lang {voice.lang}, {lang_name(voice.lang)}), speed {speed:g}, {voice.device}"
    if voice.provider != "openrouter":
        return f"elevenlabs {voice.model_id}, voice {voice.voice_id}"
    parts = [f"openrouter {voice.model}", f"voice {voice.voice or '(model default)'}"]
    if voice.instructions:
        parts.append(f"instructions {voice.instructions!r}")
    if voice.speed is not None:
        parts.append(f"speed {voice.speed:g}")
    return ", ".join(parts)


def _money(value: float) -> str:
    from vidgen.tts.openrouter import money

    return money(value)


def estimate_text(plan: TTSPlan) -> str:
    """``estimated $0.0007 (OpenRouter prices of 2026-10-08)`` (+ beats of unknown price);
    ``free (local): ...`` when only Kokoro voices."""
    total, unknown = plan.cost
    beats = plan.synthesised()
    if beats and all(plan.engine(b).provider == "kokoro" for b in beats):
        return KOKORO_PRICE_NOTE
    known = len(beats) - unknown
    text = f"estimated {_money(total)}" if known or not beats else "price unknown"
    if unknown and known:
        text += f" + {unknown} beat(s) of unknown price"
    return text + (f" ({plan.price_note})" if plan.price_note else "")


def _reported_cost(plan: TTSPlan, providers: Iterable[TTSProvider]) -> str:
    """Ask each provider that can tell (OpenRouter) what its requests cost; sets
    ``plan.charged`` and returns the ``, $X charged by openrouter`` part of the summary (``, cost
    not reported by openrouter yet (why; see the activity page)`` when it could not be read;
    empty for other providers). Waits at most ``openrouter.COST_WAITS`` for the records."""
    from vidgen.tts.openrouter import ACTIVITY_PAGE

    asked = [p for p in {id(p): p for p in providers}.values() if callable(getattr(p, "reported_cost", None))]
    asked = [p for p in asked if getattr(p, "requests", 0)]
    if not asked:
        return ""
    total, found = 0.0, 0
    problems: list[str] = []
    for p in asked:
        cost, count = p.reported_cost()  # type: ignore[attr-defined]
        total, found = total + cost, found + count
        if getattr(p, "cost_problem", None):
            problems.append(p.cost_problem)  # type: ignore[attr-defined]
    requests = sum(p.requests for p in asked)  # type: ignore[attr-defined]
    why = f"{problems[0]}; " if problems else ""
    if not found:
        return f", cost not reported by openrouter yet ({why}see {ACTIVITY_PAGE})"
    plan.charged = total
    part = f" for {found} of {requests} requests ({why}see {ACTIVITY_PAGE})" if found < requests else ""
    return f", {_money(total)} charged by openrouter{part}"


def _builtin_note(plan: TTSPlan, beat_id: str, template: str) -> str:
    """``template`` filled with the built-in entries that changed the beat (empty: none)."""
    terms = plan.builtin.get(beat_id)
    return template.format(", ".join(terms)) if terms else ""


def _kept_text(project: Project, beat_id: str, kept: Path) -> str:
    """What is kept and why; call it before the beat's MP3 is replaced."""
    why = "not the audio vidgen wrote" if is_foreign(project.audio_dir, beat_id) else "no valid .hash"
    return f"the old {beat_id}.mp3 ({why}: it may be your own recording) as {_relative(kept, project.root)}"


def _say_own_recordings(plan: TTSPlan, out: Callable[[str], None]) -> None:
    if plan.own:
        out(f"own recording kept: {', '.join(plan.own)} (vidgen tts --beat ID voices one)")


def _mark_own_recordings(project: Project, plan: TTSPlan, providers: Mapping[str, TTSProvider]) -> None:
    """Record the beat text of each own recording this run keeps that has no marker yet, so that a
    later edit of the text is noticed, and remove what vidgen's MP3 left beside it."""
    for beat_id in plan.own:
        text = own_recording_text(providers[beat_id], plan.audio_dir, beat_id, project.beat(beat_id).text, plan.spoken[beat_id])
        mark_own_recording(plan.audio_dir, beat_id, text)


def _nothing_to_say(project: Project, plan: TTSPlan) -> list[str]:
    """The problem of the beats ``plan`` would request that give their voice nothing to say; none
    without any."""
    beat_ids = [beat.id for beat in plan.synthesised() if project.says_nothing(beat)]
    if not beat_ids:
        return []
    return [f"nothing to say in {', '.join(beat_ids)} (no letter, number or spoken sign): {NOTHING_TO_SAY_FIX}"]


def _dry_run(project: Project, plan: TTSPlan, providers: Mapping[str, TTSProvider], force: bool, out: Callable[[str], None]) -> None:
    plan.problems += _nothing_to_say(project, plan)
    named = bool(project.config.voices)
    routed = any(plan.engine(b).provider == "openrouter" for b in plan.todo)
    local = any(plan.engine(b).provider == "kokoro" for b in plan.todo)
    moving = {source.stem for source in plan.moves.values()}
    for beat in plan.todo:
        source = plan.reuse.get(beat.id)
        note = f"copy from {_relative(source, project.root)}" if source else f"{len(plan.say(beat))} chars"
        if beat.id in plan.dry:
            applied = _names(_layers_to_apply(providers[beat.id], plan.say(beat), plan.dry[beat.id]))
            note = f"{applied} on {_relative(plan.dry[beat.id], project.root)}, no request"
        elif beat.id in plan.received:
            note = "stored speech, no request"
        cost = plan.beat_cost(beat)
        if routed and not plan.is_stored(beat):
            note += f", ~{_money(cost)}" if cost is not None else ", price unknown"
        if named:
            note += f", voice {plan.voice_of(beat)}"
        emotion = project.beat_emotion(beat.id)
        if emotion is not None:
            note += f", {emotion.name}"
        reason = "" if plan.is_stored(beat) else f": {VOICING_REASONS[plan.reasons[beat.id]]}"
        out(f"would generate {beat.id}.mp3 ({note}){reason}")
        if beat.id not in moving and (kept := keep_unknown_recording(plan.audio_dir, beat.id, dry_run=True)) is not None:
            plan.keeps[beat.id] = kept
            out(f"    would keep {_kept_text(project, beat.id, kept)}")
        elif beat.id not in moving and force and (kept := keep_rejected_take(plan.audio_dir, beat.id, dry_run=True)) is not None:
            plan.keeps[beat.id] = kept
            out(f"    would keep a copy of {beat.id}.mp3: {_relative(kept, project.root)}")
        for copy in keep_dropped_takes(providers[beat.id], plan.audio_dir, beat.id, plan.say(beat), dry_run=True) if force else ():
            out(f"    would keep a copy of an earlier take of {beat.id}: {_relative(copy, project.root)}")
        if plan.say(beat) != beat.text:
            out(f"    says: {plan.say(beat)}{_builtin_note(plan, beat.id, '  (built-in: {})')}")
    _say_own_recordings(plan, out)
    out(
        f"dry run: {len(plan.todo)} beat(s) to generate, {plan.characters} characters; "
        f"{len(plan.up_to_date)} up to date"
    )
    voice_id_given = "voice_id" in project.config.voice.model_fields_set
    for name, (beats, chars) in plan.characters_by_voice().items():
        out(f"  voice {name} ({describe_voice(project.voice(name), voice_id_given=voice_id_given)}): {beats} beat(s), {chars} characters")
    if routed or local:
        for model, quote in plan.rates.items():
            out(f"  price of {model}: {quote.basis}")
        for note in plan.notes:
            out(f"  note: {note}")
    for problem in plan.problems:
        out(f"  problem: {problem} (a real run refuses)")
    if routed or local:
        out(f"  cost: {estimate_text(plan)}")


def _store_visemes(project: Project, audio_dir: Path, beat_id: str, text: str, audio: bytes, source: Path | None, provider: TTSProvider) -> None:
    """Store the viseme track of a beat just written to ``audio_dir``: the stored track of the
    recording it was made from (``source``) when it has one, else built from Kokoro's phonemes of this synthesis or the text."""
    from vidgen.cartoon.visemes import read_visemes, write_beat_visemes, write_visemes

    if source is not None:
        stored = read_visemes(source.parent, source.stem, text)
        if stored is not None:
            write_visemes(audio_dir, beat_id, text, audio, stored)
            return
    phonemes = getattr(provider, "last_phonemes", None) if source is None else None
    write_beat_visemes(audio_dir, beat_id, text, audio, project.config.language, phonemes)


def _store_missing_visemes(project: Project, plan: TTSPlan, out: Callable[[str], None]) -> None:
    """Store a viseme track for each up-to-date beat without a current one (audio voiced before
    the video had characters, or by an older schu-video-generator)."""
    from vidgen.cartoon.visemes import read_visemes, write_beat_visemes

    written = 0
    for beat_id in plan.up_to_date:
        text = plan.spoken.get(beat_id, "")
        mp3 = mp3_path(plan.audio_dir, beat_id)
        if read_visemes(plan.audio_dir, beat_id, text) is not None:
            continue
        try:
            write_beat_visemes(plan.audio_dir, beat_id, text, mp3.read_bytes(), project.config.language)
        except (VidgenError, OSError) as exc:
            out(f"note: no viseme track for {beat_id}: {exc}")
            continue
        written += 1
    if written:
        out(f"wrote viseme tracks (lip sync) for {written} beat(s) already voiced")


def _stored_alignment(source: Path, text: str) -> dict[str, Any] | None:
    """The timings stored with the recording ``source``, as a provider returns them."""
    stored = read_alignment(source.parent, source.stem, text)
    if stored is None:
        return None
    keys = ("characters", "character_start_times_seconds", "character_end_times_seconds")
    return dict(zip(keys, (stored["characters"], stored["starts"], stored["ends"])))


def _speak(provider: TTSProvider, timestamps: bool, text: str, context: tuple[str | None, str | None]) -> tuple[bytes, dict[str, Any] | None]:
    """Synthesise ``text``: the audio, and its timings when wanted or free."""
    wanted = timestamps or getattr(provider, "timings_included", False)
    timed = getattr(provider, "synthesize_timed", None) if wanted else None
    return timed(text, *context) if timed is not None else (provider.synthesize(text, *context), None)


def _request_or_convert(
    project: Project, plan: TTSPlan, beat: BeatConfig, speaker: TTSProvider, context: tuple[str | None, str | None], force: bool
) -> tuple[bytes, dict[str, Any] | None]:
    """``beat``'s speech by ``speaker`` and its timings: from the received speech an earlier run
    could not convert, else from a request, whose speech is kept until it is converted. With
    ``force`` the error points to the command :func:`run_tts` prints."""
    text = plan.say(beat)
    key = speaker.cache_key(text)
    wav = _received_file(plan, key)

    def keep(speech: bytes) -> None:
        try:
            write_received(plan.audio_dir, key, speech)
        except (VidgenError, OSError) as exc:   # the conversion may still succeed
            log.warning("cannot keep the received speech as %s: %s", wav, exc)

    try:
        if wav.is_file():
            from vidgen.tts.openrouter import convert_to_mp3

            return convert_to_mp3(wav.read_bytes(), []), None
        request = getattr(speaker, "request_speech", None)
        if request is not None:
            return request(text, keep), None
        return _speak(speaker, project.beat_voice(beat.id).timestamps, text, context)
    except (VidgenError, OSError) as exc:
        if not wav.is_file():
            raise
        how = "the command below converts it" if force else "run the same command again to convert it"
        raise VidgenError(
            f"{exc}\nThe received speech is kept in {_relative(wav, project.root)}: {how} "
            "without a request, or delete the file to request the speech again"
        ) from None


def _check_before_paying(project: Project, plan: TTSPlan, providers: Mapping[str, TTSProvider]) -> None:
    """Fail before the first request if a beat to request says nothing, a key, or the ffmpeg a beat
    needs afterwards, is missing, or the record of written MP3s cannot be read."""
    if problems := _nothing_to_say(project, plan):
        raise VidgenError("\n".join(problems))
    read_written(plan.audio_dir)
    for provider in {id(p): p for p in (providers[beat.id] for beat in plan.synthesised())}.values():
        provider.check_credentials()
    for beat in plan.todo:
        check_ffmpeg = getattr(providers[beat.id], "check_ffmpeg", None)
        if check_ffmpeg is not None and beat.id not in plan.reuse:
            check_ffmpeg()


def run_tts(
    project: Project,
    *,
    beat_ids: Sequence[str] = (),
    force: bool = False,
    dry_run: bool = False,
    provider: TTSProvider | None = None,
    voices: Sequence[str] = (),
    out: Callable[[str], None] = print,
    lookup: Callable[[list[str]], dict[str, Any]] | None = None,
    max_chars: int | None = None,
    limit_source: str = "--max-chars",
) -> TTSPlan:
    """Generate missing/stale narration audio for ``project``; returns the executed plan.

    ``dry_run`` only prints what would be generated (no API key needed; OpenRouter prices are
    looked up online, see :func:`price_tts`). The API key (Kokoro: the installed extra) is
    needed only when at least one beat must be synthesised. A failure or Ctrl+C after the first request raises with
    ``details`` ``{generated, remaining}`` (beat ids; with ``force`` also the ``commands`` that voice ``remaining``).
    ``voices`` restricts it to the beats of those voices; ``provider`` replaces every beat's own
    voice provider (tests); ``lookup`` the OpenRouter model lookup. Unless ``dry_run``, a run in
    another process that writes the same audio folder is refused (:class:`VidgenError`).
    When that folder has the lines of another config, ``project`` gets its own (:func:`_leave_shared_folder`).
    The author's recordings first move to the beats that say their lines (:func:`_move_own_recordings`).
    A run that would bill more characters than ``max_chars`` (named by ``limit_source`` in the error;
    default: ``narration.max_paid_chars``) is refused before it sends or writes anything; a dry run
    adds that to ``problems``. With a limit, the ``pre_tts`` hooks first run once more, with ``dry_run``.
    """
    limit = paid_limit(project, max_chars, limit_source)

    def check_limit(plan: TTSPlan) -> None:
        problem = None if limit is None else limit.problem(plan.paid_characters)
        if problem is not None and dry_run:
            plan.problems.append(problem)
        elif problem is not None:
            command = tts_command(project.config_file, force=force, variant=project.variant, beat_ids=beat_ids, voices=voices, dry_run=True)
            raise over_limit_error(problem, command)

    if limit is not None and not dry_run:
        check_limit(plan_without_writing(project, beat_ids=beat_ids, force=force, provider=provider, voices=voices))
    with locked_audio_folder(project, dry_run, out, provider) as moves:   # before the plan: it says what to pay for
        plan = _plan_and_voice(project, beat_ids, force, dry_run, provider, voices, out, lookup, check_limit)
        plan.moves = moves
        return plan


def plan_without_writing(
    project: Project, *, beat_ids: Sequence[str] = (), force: bool = False, provider: TTSProvider | None = None, voices: Sequence[str] = ()
) -> TTSPlan:
    """The plan of a :func:`run_tts` dry run with these arguments, without its messages and prices.
    ``project`` stays as it is."""
    separate_audio = project.separate_audio
    try:
        if audio_owner(project, provider, warn=False) is not None:   # as _leave_shared_folder in a dry run
            project.separate_audio = True
        return _make_plan(project, beat_ids, force, True, provider, voices)[0]
    finally:
        project.separate_audio = separate_audio


@contextmanager
def locked_audio_folder(
    project: Project, dry_run: bool, out: Callable[[str], None], provider: TTSProvider | None = None
) -> Iterator[dict[str, Path]]:
    """Hold the lock of the audio folder ``project`` writes, after moving it out of a folder with
    another config's lines (:func:`_leave_shared_folder`) and the author's recordings to the beats
    that say their lines; yields the latter (:func:`_move_own_recordings`)."""
    with _audio_lock(project, dry_run):
        finished = {} if dry_run else _or_go_on(lambda: finish_own_moves(project.audio_dir, out))
        has_left = _leave_shared_folder(project, provider, dry_run, out)
        if not has_left:
            yield finished | _move_own_recordings(project, provider, dry_run, out)
    if has_left:
        with _audio_lock(project, dry_run):
            yield finished | _move_own_recordings(project, provider, dry_run, out)


def _move_own_recordings(project: Project, provider: TTSProvider | None, dry_run: bool, out: Callable[[str], None]) -> dict[str, Path]:
    """Rename the author's recordings whose lines are other beats' now (:func:`~vidgen.tts.cache.own_moves`);
    returns beat id -> the MP3 that became its own. A dry run only says so."""
    audio_dir, moves = project.audio_dir, own_moves(project, provider)
    moving = {source.stem for source in moves.sources.values()}
    replaced = [beat_id for beat_id in moves.sources if beat_id not in moving and is_own_recording(audio_dir, beat_id)]
    if dry_run:
        for beat_id, source in moves.sources.items():
            out(f"would move your recording {moved_name(beat_id, source)} to {beat_id}.mp3")
    elif moves.sources:
        _or_go_on(lambda: apply_own_moves(audio_dir, moves, out))
    for beat_id in replaced:
        out(f"{'would keep' if dry_run else 'kept'} the old {beat_id}.mp3 in {_relative(audio_dir / REPLACED_DIR, project.root)}/")
    return moves.sources


def _or_go_on(move: Callable[[], T]) -> T:
    """What ``move`` returns; an error in it says how to go on."""
    try:
        return move()
    except (VidgenError, OSError) as exc:
        raise VidgenError(f"cannot move your recordings to the beats that say their lines: {exc}\n(none is lost; run the same command again to go on)") from None


def mark_new_recordings(project: Project) -> None:
    """Record the beat text of each MP3 the author has put in the audio folder since the last
    ``vidgen tts``, so that it can follow its line; ``vidgen render`` calls it. An MP3 whose line is not
    certain (saved over vidgen's, or another config has another text there) gets no marker, nor does
    one in a folder that cannot be written."""
    audio_dir = project.audio_dir

    def new_recordings() -> list[BeatAudioStatus]:
        return [
            status for status in audio_status(project)
            if status.state == "own" and not status.replaced and read_own_marker(audio_dir, status.beat_id, status.mp3.read_bytes()) is None
        ]

    with suppress(VidgenError, OSError):
        if not new_recordings():
            return
        users = lines_in_folder(project, audio_dir)
        with _audio_lock(project, dry_run=False):
            for status in new_recordings():   # again: a `vidgen tts` that has just ended may have replaced them
                if len({lines[status.beat_id] for lines in users if status.beat_id in lines}) == 1:
                    write_own_marker(audio_dir, status.beat_id, status.mp3.read_bytes(), status.text)


def _audio_lock(project: Project, dry_run: bool) -> AbstractContextManager[Any]:
    """The lock of the audio folder ``project`` uses now (none in a dry run)."""
    if dry_run:
        return nullcontext()
    folder = _relative(project.audio_dir, project.root)
    return folder_lock(project.build_dir / LOCKS_DIR / f"{folder.replace('/', '_')}.lock", f"the narration in {folder}/")


def _leave_shared_folder(project: Project, provider: TTSProvider | None, dry_run: bool, out: Callable[[str], None]) -> bool:
    """Give the config its own audio folder when the shared one, locked by the caller, has another
    config's recording of a beat of ``project``; returns whether it did. A dry run copies nothing."""
    owner = audio_owner(project, provider)
    if owner is None:
        return False
    name, beat_ids = owner
    recording, own_name = _relative(mp3_path(project.audio_dir, beat_ids[0]), project.root), project.config_file.name
    own_folder = _relative(project.audio_dir / own_name, project.root)
    out(f"{recording} is {name}'s narration; {own_name}'s goes to {own_folder}/ (lines already recorded are copied, free)")
    if dry_run:
        project.separate_audio = True
        return True
    try:
        move_to_own_folder(project, provider)
    except (VidgenError, OSError) as exc:
        raise VidgenError(f"cannot copy the recordings of {own_name} to {own_folder}/: {exc} (nothing was changed; run the same command again)") from None
    return True


def _make_plan(
    project: Project, beat_ids: Sequence[str], force: bool, dry_run: bool, provider: TTSProvider | None, voices: Sequence[str]
) -> tuple[TTSPlan, dict[str, TTSProvider]]:
    """:func:`plan_tts` after the ``pre_tts`` hooks, with the reasons, and each beat's provider."""
    plan = plan_tts(project, provider, beat_ids, force, voices)
    _apply_pre_tts(project, plan, force, dry_run)
    _sources_first(plan)
    providers = beat_providers(project) if provider is None else {beat.id: provider for _, beat in project.beats()}
    _voice_copies_of_skipped_beats(plan, providers)
    plan.received = _find_received(plan, providers)   # again: a hook may have changed the beats
    plan.reasons = _voicing_reasons(plan, providers, set(beat_ids), force)
    return plan, providers


def _voice_copies_of_skipped_beats(plan: TTSPlan, providers: Mapping[str, TTSProvider]) -> None:
    """Take a cold-open copy out of ``plan.reuse`` when a hook skipped the source beat it would be
    copied from: the run requests it, so it must count as billed."""
    todo = {beat.id for beat in plan.todo}
    for copy_id, source_id in plan.cold_open.items():
        if source_id not in todo and not is_up_to_date(providers[source_id], plan.audio_dir, source_id, plan.spoken[source_id]):
            plan.reuse.pop(copy_id, None)


def _voicing_reasons(plan: TTSPlan, providers: Mapping[str, TTSProvider], beat_ids: set[str], force: bool) -> dict[str, str]:
    """:attr:`TTSPlan.reasons`. In a dry run also for the author's recordings that have yet to move,
    and for the folder the config has yet to get: it starts with copies of what is current."""
    shared = plan.shared_dir or plan.audio_dir
    is_made = plan.audio_dir == shared or plan.audio_dir.is_dir()
    folder = plan.audio_dir if is_made else shared
    moving = {source.stem for source in plan.moves.values() if source.parent == folder}
    reasons = {}
    for beat in plan.todo:
        if beat.id in plan.moves:
            reasons[beat.id] = "voiced_again"
        elif beat.id in moving:
            reasons[beat.id] = "no_recording"
        else:
            reason = voicing_reason(providers[beat.id], folder, beat.id, beat.text, plan.say(beat), force or beat.id in beat_ids)
            is_there = is_made or (reason == "voiced_again" and beat.id not in plan.reuse)
            reasons[beat.id] = reason if is_there else "no_recording"
    return reasons


def _plan_and_voice(
    project: Project, beat_ids: Sequence[str], force: bool, dry_run: bool, provider: TTSProvider | None, voices: Sequence[str],
    out: Callable[[str], None], lookup: Callable[[list[str]], dict[str, Any]] | None, check_limit: Callable[[TTSPlan], None],
) -> TTSPlan:
    """:func:`run_tts` with the audio folder locked."""
    plan, providers = _make_plan(project, beat_ids, force, dry_run, provider, voices)
    texts = narration_text_warnings(project, {beat.id for beat in plan.synthesised()})
    for message in yaml_comment_warnings(project) + ignored_key_warnings(project) + texts:
        log.warning(message)   # before anything is paid for
    own = [status for status in audio_status(project, provider) if status.beat_id in plan.own]
    for message in unimported_warnings(project, plan.unimported.values()) + foreign_warnings(project, own) + own_text_warnings(project, own):
        log.warning(message)
    where = _relative(plan.audio_dir, project.root)

    orphans = orphaned_audio(project)
    if orphans:
        names = ", ".join(p.name for p in orphans)
        out(f"orphaned audio in {where}/ (no beat with that id; not deleted): {names}")

    if dry_run:
        price_tts(plan, lookup=lookup)
        check_limit(plan)
        _dry_run(project, plan, providers, force, out)
        return plan

    _say_own_recordings(plan, out)
    check_limit(plan)   # again: a hook may choose other beats than in its dry run
    _check_before_paying(project, plan, providers)
    _mark_own_recordings(project, plan, providers)
    if provider is None and any(plan.engine(b).provider == "openrouter" for b in plan.synthesised()):
        price_tts(plan, lookup=lookup)  # a model OpenRouter does not have: refused before paying
        if plan.problems:
            raise VidgenError("cannot generate with these settings:\n  " + "\n  ".join(plan.problems))
        for note in plan.notes:
            out(f"note: {note}")
    local = [plan.engine(b) for b in plan.synthesised() if plan.engine(b).provider == "kokoro"]
    if provider is None and local:
        from vidgen.tts.kokoro import run_notes

        for note in run_notes(local):
            out(f"note: {note}")

    context = context_texts(project, {beat.id: plan.say(beat) for _, beat in project.beats()})
    lip_sync = bool(project.config.characters)  # viseme tracks only for a video with characters
    try:
        staged = _stage_moves(plan)
    except OSError as exc:
        raise VidgenError(f"cannot keep the recordings that move to other beats: {exc} (nothing was changed)") from None
    generated: list[str] = []
    try:
        _voice_beats(project, plan, providers, context, staged, lip_sync, force, generated, out)
    except KeyboardInterrupt:
        raise _stopped(project, plan, generated, Interrupted(), force) from None
    return plan


def _stopped(
    project: Project, plan: TTSPlan, generated: list[str], cause: VidgenError | OSError, force: bool, speech_kept: bool = False, note: str = ""
) -> VidgenError:
    """The error of a run that ``cause`` stopped at the first beat not ``generated``: how much is
    done, and how to go on without paying for it again (``speech_kept``: that beat's new speech is
    stored, and a run without ``--force`` uses it). ``note`` goes after ``cause``."""
    error_type = Interrupted if isinstance(cause, Interrupted) else VidgenError
    remaining = [beat.id for beat in plan.todo if beat.id not in generated]
    details: dict[str, Any] = {"generated": generated, "remaining": remaining}
    if not remaining:
        return error_type(f"{cause} (all {len(generated)} beat(s) were voiced)" if generated else str(cause), details=details)
    message = f"beat '{remaining[0]}': {cause}{note}"
    done = f"{len(generated)} of {len(plan.todo)} done before the error"
    if not force:
        return error_type(f"{message}\n({done}; run again to continue)", details=details)
    commands = commands_after_failed_force(project.config_file, project.variant, remaining, speech_kept)
    return error_type(f"{message}\n{done}; {go_on_text(commands)}", details=details | {"commands": commands})


def _record_as_vidgens(audio_dir: Path, beat_id: str, key: str) -> None:
    """Record the beat's MP3 as written by vidgen for the hash ``key`` when it is."""
    mp3 = mp3_path(audio_dir, beat_id)
    if mp3.is_file() and not is_own_recording(audio_dir, beat_id) and not is_foreign(audio_dir, beat_id):
        record_written(audio_dir, key, mp3.read_bytes())


def _run_post_tts(project: Project, plan: TTSPlan, generated: Sequence[str]) -> None:
    """Run the ``post_tts`` hooks and record what they make of vidgen's MP3s as vidgen's: processed
    speech is no recording of the author's. An MP3 the author saved during the run stays the author's."""
    audio_dir, vidgens = plan.audio_dir, []
    if hooks.registered("post_tts"):
        vidgens = [beat_id for beat_id in (*plan.up_to_date, *generated) if not is_foreign(audio_dir, beat_id)]
    try:
        hooks.dispatch("post_tts", project, generated=list(generated), audio_dir=audio_dir)
    finally:
        with suppress(VidgenError, OSError):   # a locked file: the MP3 then counts as the author's and stays
            for beat_id in vidgens:
                if is_foreign(audio_dir, beat_id):
                    record_written(audio_dir, read_hash(hash_path(audio_dir, beat_id)) or "", mp3_path(audio_dir, beat_id).read_bytes())


def _keep_unwritten_speech(
    project: Project, plan: TTSPlan, providers: Mapping[str, TTSProvider], beat: BeatConfig, audio: bytes, alignment: dict[str, Any] | None, force: bool
) -> tuple[str, bool]:
    """Keep the paid speech of ``beat``, whose files could not all be written, as a take. Returns
    the note for the error (empty: it could not be kept) and whether a run without ``--force``
    uses the take."""
    text = plan.say(beat)
    speaker = _layers(providers[beat.id])[-1]
    key = speaker.cache_key(text)
    take, wav = mp3_path(plan.audio_dir / TAKES_DIR, key), _received_file(plan, key)
    try:
        if force:   # the new take can replace the only sign that the old MP3, soon without a hash, is not the author's
            _record_as_vidgens(plan.audio_dir, beat.id, key)
        write_take(plan.audio_dir, key, text, audio, alignment)
    except (VidgenError, OSError):
        return "", False
    is_used = not force
    if force:
        with suppress(VidgenError, OSError):
            remove_file(hash_path(plan.audio_dir, beat.id))   # else the old MP3 counts as up to date
            drop_takes(speaker, plan.audio_dir, text, keep=key)
            is_used = _find_recordings(project, plan, providers).get(beat.id) == take
    kept = f"\nThe paid speech is kept in {_relative(take, project.root)}"
    if is_used:
        with suppress(VidgenError, OSError):
            remove_file(wav)
        return f"{kept}: the {'command below' if force else 'next run'} uses it without a request", True
    if wav.is_file():   # --force converts it again
        return f"\nThe paid speech is kept in {_relative(wav, project.root)}: the command below converts it without a request", False
    return f"{kept}, but the command below requests the speech again", False


def _voice_beats(
    project: Project, plan: TTSPlan, providers: Mapping[str, TTSProvider], context: Mapping[str, tuple[str | None, str | None]],
    staged: Mapping[str, Path], lip_sync: bool, force: bool, generated: list[str], out: Callable[[str], None],
) -> None:
    """Voice ``plan.todo``, adding the id of each finished beat to ``generated``, then tidy the
    audio folder and run the ``post_tts`` hooks."""
    total = len(plan.todo)
    for n, beat in enumerate(plan.todo, start=1):
        text = plan.say(beat)
        beat_provider = providers[beat.id]
        to_apply: list[TTSProvider] = []
        received: Path | None = None
        new_speech_kept = False   # by --force: a run without it uses this speech
        unwritten: tuple[bytes, dict[str, Any] | None] | None = None   # a paid reply that no file has yet
        try:
            keep_take(plan.audio_dir, beat.id)
            if (kept := keep_unknown_recording(plan.audio_dir, beat.id)) is not None:
                plan.keeps[beat.id] = kept
                out(f"kept {_kept_text(project, beat.id, kept)}")
            elif force and (kept := keep_rejected_take(plan.audio_dir, beat.id)) is not None:
                plan.keeps[beat.id] = kept
                out(f"kept a copy of {beat.id}.mp3: {_relative(kept, project.root)}")
            for copy in keep_dropped_takes(beat_provider, plan.audio_dir, beat.id, text) if force else ():
                out(f"kept a copy of an earlier take of {beat.id}: {_relative(copy, project.root)}")
            if beat.id in plan.own_copies and is_own_recording(plan.reuse[beat.id].parent, plan.reuse[beat.id].stem):
                recording = plan.reuse[beat.id]
                said = own_recording_text(beat_provider, recording.parent, recording.stem, beat.text, text)
                copy_own_recording(recording, plan.audio_dir, beat.id, said)
                generated.append(beat.id)
                out(f"[{n}/{total}] copied your recording to {beat.id}.mp3 from {_relative(plan.reuse[beat.id], project.root)}")
                continue
            source = _copy_source(plan, beat, beat_provider, staged)
            if source is not None:
                audio, alignment = source.read_bytes(), _stored_alignment(source, text)
                action = f"copied {beat.id}.mp3 from {_relative(plan.reuse[beat.id], project.root)}"
            elif beat.id in plan.dry:
                source = plan.dry[beat.id]
                if source.parent in own_folders(plan.audio_dir):
                    # Looked up again: this run may have replaced the planned file (and kept its take).
                    source = _find_dry_speech(project, plan, providers, [beat.id])[beat.id]
                audio, alignment = source.read_bytes(), _stored_alignment(source, text)
                to_apply = _layers_to_apply(beat_provider, text, source)
                action = f"generated {beat.id}.mp3 ({_names(to_apply)} on stored speech, no request)"
            else:
                *outer, speaker = _layers(beat_provider)
                key = speaker.cache_key(text)
                received = _received_file(plan, key)
                is_received = received.is_file()
                audio, alignment = _request_or_convert(project, plan, beat, speaker, context[beat.id], force)
                if outer:
                    write_take(plan.audio_dir, key, text, audio, alignment)   # paid: kept before ffmpeg can fail
                    remove_file(received)
                    remove_file(hash_path(plan.audio_dir, beat.id))   # --force: if it fails, the next run uses this speech
                    if force:   # the beat's own take goes last: until then it shows that the old MP3 is no recording of the user's
                        for layer in (*outer[1:], speaker):
                            drop_takes(layer, plan.audio_dir, text, keep=key)
                        new_speech_kept = True
                    to_apply = outer[::-1]
                elif speaker.name != "kokoro":   # free, and its lip sync needs the phonemes of the synthesis
                    unwritten = audio, alignment
                said = "stored speech, no request" if is_received else f"{len(text)} chars"
                action = f"generated {beat.id}.mp3 ({said}{', with timings' if alignment else ''}{_builtin_note(plan, beat.id, ', built-in pronunciation: {}')})"
            for layer in to_apply:
                audio = layer.apply(audio)   # type: ignore[attr-defined]
            remove_file(hash_path(plan.audio_dir, beat.id))  # an interruption leaves the new MP3 stale, not "ok" for the old text
            key = beat_provider.cache_key(text)
            if source is not None and not to_apply:
                carry_written(source, plan.audio_dir, key)
            record_written(plan.audio_dir, key, audio)   # also a copy: its folder may have no record of it
            atomic_write(mp3_path(plan.audio_dir, beat.id), audio)
            # The alignment's text and the hash are the spoken text (what the audio says).
            write_alignment(plan.audio_dir, beat.id, text, audio, alignment)
            atomic_write(hash_path(plan.audio_dir, beat.id), key.encode("utf-8"))
            unwritten = None
            new_speech_kept = force
            record_spoken(plan.audio_dir, key, text)
            remove_file(own_marker_path(plan.audio_dir, beat.id))   # until here a failure leaves the author's recording with its marker
            if received is not None:
                remove_file(received)
            if force:
                drop_takes(beat_provider, plan.audio_dir, text)
            if lip_sync:   # after the hash: when this fails, the next run keeps the paid speech and only adds the visemes
                retimed = any(layer.applies == "emotion" for layer in to_apply)   # type: ignore[attr-defined]
                _store_visemes(project, plan.audio_dir, beat.id, text, audio, None if retimed else source, beat_provider)
            generated.append(beat.id)
        except (VidgenError, OSError, KeyboardInterrupt) as exc:
            note = ""
            if unwritten is not None:
                note, new_speech_kept = _keep_unwritten_speech(project, plan, providers, beat, *unwritten, force)
            cause = Interrupted() if isinstance(exc, KeyboardInterrupt) else exc
            raise _stopped(project, plan, generated, cause, force, new_speech_kept and beat.id not in generated, note) from None
        out(f"[{n}/{total}] {action}")

    with suppress(VidgenError, OSError):   # a locked file: a later run clears it
        clear_staging(providers, plan.spoken, plan.audio_dir, _find_recordings(project, plan, providers).values())
    with suppress(VidgenError, OSError):
        prune_takes(plan.audio_dir)
        drop_written(plan.audio_dir)
    try:
        if lip_sync:
            _store_missing_visemes(project, plan, out)
        _run_post_tts(project, plan, generated)
    except VidgenError as exc:
        note = f"\n(all {total} beat(s) were voiced before the error)" if generated else ""
        raise VidgenError(f"{exc}{note}", details={"generated": generated, "remaining": []}) from exc
    spent = _reported_cost(plan, providers.values())
    where = _relative(plan.audio_dir, project.root)
    if generated:
        out(
            f"done: {len(generated)} beat(s) generated ({plan.characters} characters{spent}), "
            f"{len(plan.up_to_date)} up to date, audio in {where}/"
        )
    else:
        out(f"nothing to do: {len(plan.up_to_date)} beat(s) up to date in {where}/")
