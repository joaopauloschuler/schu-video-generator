"""``vidgen imagegen``: generate the pictures of ``generate:`` params that are missing.

Each distinct request (same prompt, style, size, model...) is generated once and stored as
``assets/generated/<key>.png`` (``.svg`` for ``format: svg``) + ``<key>.json``; pictures that
exist are skipped unless ``force``. A paid reply is kept until its picture is stored
(:mod:`vidgen.imagegen.received`): the next run uses it without a request.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from vidgen.errors import Interrupted, VidgenError
from vidgen.filelock import LOCKS_DIR, folder_lock
from vidgen.fileio import git_ignored_folder, write_bytes_atomic, write_text_atomic
from vidgen.imagegen import (
    GENERATED_DIR,
    REPLACED_DIR,
    ImageProvider,
    ImageRequest,
    PriceQuote,
    SceneImage,
    get_image_provider,
    orphaned_images,
    scene_images,
)
from vidgen.imagegen.received import Reply, check_can_keep, find_kept, request_reply
from vidgen.includes import project_relative
from vidgen.next_command import go_on_text, imagegen_command
from vidgen.project import Project
from vidgen.speech import audio_digest

#: Where the prices in :data:`vidgen.imagegen.PRICES` come from (shown with estimates).
PRICE_NOTE = "OpenAI list prices of 2025; check current pricing"
#: Why a ``format: svg`` picture cannot be made with another provider.
SVG_PROVIDER = "format: svg needs imagegen.provider: openrouter and an SVG model (e.g. svg_model: recraft/recraft-v4.1-vector)"


@dataclass
class ImagegenPlan:
    """What ``vidgen imagegen`` will do: ``todo`` (distinct requests to generate, in video
    order), ``kept`` (key -> the paid reply an earlier run kept for one of them), ``scenes``
    (key -> the scenes using it), ``up_to_date`` (keys already stored) and ``orphans`` (stored
    pictures no config of the project uses; never deleted)."""

    todo: list[ImageRequest] = field(default_factory=list)
    scenes: dict[str, list[str]] = field(default_factory=dict)
    up_to_date: list[str] = field(default_factory=list)
    orphans: list[Path] = field(default_factory=list)
    kept: dict[str, Reply] = field(default_factory=dict)
    #: Key -> the copy a run kept of the different picture the new one replaced.
    kept_copies: dict[str, Path] = field(default_factory=dict)
    #: Prices looked up by :func:`price_plan` (key -> quote); else OpenAI's :data:`PRICES`.
    quotes: dict[str, PriceQuote] = field(default_factory=dict)
    #: Per key: options the model ignores or changes (OpenRouter), and what a real run refuses.
    notes: dict[str, list[str]] = field(default_factory=dict)
    problems: dict[str, list[str]] = field(default_factory=dict)
    #: What the prices are based on (shown with the total).
    price_notes: list[str] = field(default_factory=list)
    #: US dollars the provider reported charging in a real run (``None``: it did not say).
    charged: float | None = None

    def add(self, request: ImageRequest, kept: Reply | None) -> None:
        """Add ``request`` to ``todo``, with the reply kept for it; a refused one is its problem."""
        self.todo.append(request)
        if kept is not None:
            self.kept[request.key] = kept
            if kept.picture is None:
                self.problems[request.key] = [kept.refused_text()]

    def quote(self, request: ImageRequest) -> PriceQuote:
        """The price of ``request``: looked up, or OpenAI's list price."""
        if request.key in self.quotes:
            return self.quotes[request.key]
        cost = request.estimated_cost
        return PriceQuote(cost, PRICE_NOTE if cost is not None else f"no list price for {request.model}")

    @property
    def to_pay(self) -> list[ImageRequest]:
        """The requests of ``todo`` without a kept reply."""
        return [r for r in self.todo if r.key not in self.kept]

    @property
    def cost(self) -> tuple[float, int]:
        """Estimated US dollars of ``to_pay`` and how many of its requests have no known price."""
        prices = [self.quote(r).cost for r in self.to_pay]
        return sum(p for p in prices if p is not None), sum(1 for p in prices if p is None)

    @property
    def price_note(self) -> str:
        """What the estimate is based on: OpenAI's 2025 list, OpenRouter's prices of today..."""
        return "; ".join(self.price_notes) if self.price_notes else PRICE_NOTE


def price_plan(plan: ImagegenPlan, *, lookup: Callable[[list[str]], dict[str, Any]] | None = None) -> ImagegenPlan:
    """Fill ``plan``'s quotes, notes, problems and price notes. OpenRouter requests are priced
    from OpenRouter's public model records (a free lookup with a short timeout; offline: "price
    unknown"); OpenAI requests from :data:`PRICES`. ``lookup`` replaces the OpenRouter lookup."""
    from vidgen.imagegen import openrouter

    for request in plan.to_pay:
        if request.format == "svg" and request.provider != "openrouter":
            plan.problems[request.key] = [SVG_PROVIDER]
    routed = [r for r in plan.to_pay if r.provider == "openrouter"]
    notes: list[str] = []
    if any(r.provider == "openai" for r in plan.to_pay):
        notes.append(PRICE_NOTE)
    if routed:
        found = (lookup or openrouter.lookup_models)(list(dict.fromkeys(r.model for r in routed)))
        for request in routed:
            result = found[request.model]
            plan.quotes[request.key] = openrouter.quote(request, result)
            if isinstance(result, openrouter.ModelInfo):
                check = openrouter.check_request(request, result)
                plan.notes[request.key], plan.problems[request.key] = check.notes, check.problems
            elif result.missing:
                plan.problems[request.key] = [result.reason]
        reached = any(isinstance(v, openrouter.ModelInfo) or v.missing for v in found.values())
        today = datetime.now(timezone.utc).date().isoformat()
        notes.append(f"OpenRouter prices of {today}" if reached else "OpenRouter prices unknown (its model list could not be reached)")
    if plan.kept and not plan.to_pay:
        notes.append("paid already")
    plan.price_notes = notes
    return plan


def used_keys(project: Project) -> set[str]:
    """Keys of the pictures the base config and every variant use (variants that do not load
    are skipped: `vidgen validate` reports them)."""
    base = project.base_project
    keys = {i.request.key for i in scene_images(base)}
    for name in base.config.variants:
        try:
            variant = Project.load(project.config_file, variant=name)
        except VidgenError:
            continue
        keys |= {i.request.key for i in scene_images(variant)}
    return keys


def plan_imagegen(
    project: Project, scene_ids: Sequence[str] = (), force: bool = False, images: list[SceneImage] | None = None, provider: ImageProvider | None = None,
) -> ImagegenPlan:
    """Decide which pictures to generate. ``scene_ids`` restricts it to those scenes (an unknown
    id or a scene without ``generate:`` is an error). ``provider`` (default: the configured one)
    reads the kept replies."""
    provider = get_image_provider(project) if provider is None else provider
    images = scene_images(project) if images is None else images
    known = [s.id for s in project.config.scenes]
    unknown = [s for s in scene_ids if s not in known]
    if unknown:
        raise VidgenError(f"unknown scene(s): {', '.join(unknown)}; scenes: {', '.join(known)}")
    with_images = list(dict.fromkeys(i.scene_id for i in images))
    without = [s for s in scene_ids if s not in with_images]
    if without:
        raise VidgenError(f"scene(s) without a generate: param: {', '.join(without)}; scenes with one: {', '.join(with_images) or 'none'}")
    plan = ImagegenPlan()
    seen: set[str] = set()
    for image in images:
        if scene_ids and image.scene_id not in scene_ids:
            continue
        request = image.request
        plan.scenes.setdefault(request.key, []).append(image.scene_id)
        if request.key in seen:
            continue
        seen.add(request.key)
        if request.exists and not force:
            plan.up_to_date.append(request.key)
        else:
            plan.add(request, find_kept(provider, request, image.other_format_key, force))
    plan.orphans = orphaned_images(project, used_keys(project))
    return plan


def _money(value: float) -> str:
    return f"${value:.2f}" if value >= 0.1 or value == 0 else f"${value:.3f}"


def _describe(request: ImageRequest, quote: PriceQuote) -> str:
    quality = f" {request.quality}" if request.quality else ""
    if request.provider == "openai":
        cost = quote.cost
        return f"{request.size}, {request.model}{quality}" + (f", ~{_money(cost)}" if cost is not None else ", cost unknown")
    price = f"~{_money(quote.cost)}" if quote.cost is not None else "price unknown"
    return f"{request.shape}, {request.provider} {request.model}{quality}, {price}"


def sidecar_document(
    request: ImageRequest, revised_prompt: str | None, scenes: list[str], cost: float | None = None,
    *, estimate: float | None = None, usage: dict[str, float] | None = None,
) -> dict[str, object]:
    """The ``<key>.json`` next to a generated picture: how it was made (OpenRouter pictures also
    record the aspect ratio and resolution asked for). ``cost_usd`` is the ``cost`` the provider
    reported (``cost_source: reported``, with its ``usage`` numbers), else the ``estimate``
    (``cost_source: estimate``); neither known: no cost."""
    doc: dict[str, object] = {
        "vidgen_imagegen": 1,
        "key": request.key,
        "prompt": request.prompt,
        "negative": request.negative or None,
        "style": request.style or None,
        "sent_prompt": request.text,
        "revised_prompt": revised_prompt,
        "provider": request.provider,
        "model": request.model,
        "size": request.size,
        "quality": request.quality,
        "seed": request.seed,
        "created": datetime.now(timezone.utc).date().isoformat(),
        "scenes": scenes,
    }
    if request.provider != "openai":
        doc["size"] = request.size if request.explicit_size else None
        doc["aspect_ratio"] = request.aspect_ratio
        doc["resolution"] = request.resolution
    if request.format != "png":
        doc["format"] = request.format
    if cost is not None:
        doc["cost_usd"], doc["cost_source"] = cost, "reported"
    elif estimate is not None:
        doc["cost_usd"], doc["cost_source"] = estimate, "estimate"
    if usage:
        doc["usage"] = usage
    return doc


def cost_words(cost: float | None, estimate: float | None, provider: str) -> str:
    """How a picture's cost is shown: ``$0.023 reported by openrouter``, ``estimated $0.040 (not
    reported by openrouter)`` or ``cost not reported by openrouter``."""
    if cost is not None:
        return f"{_money(cost)} reported by {provider}"
    if estimate is not None:
        return f"estimated {_money(estimate)} (not reported by {provider})"
    return f"cost not reported by {provider}"


def run_imagegen(
    project: Project,
    *,
    scene_ids: Sequence[str] = (),
    force: bool = False,
    dry_run: bool = False,
    provider: ImageProvider | None = None,
    out: Callable[[str], None] = print,
    lookup: Callable[[list[str]], dict[str, Any]] | None = None,
) -> ImagegenPlan:
    """Generate the missing pictures of ``project`` (``force``: all selected ones again);
    ``dry_run`` only lists them with an estimated cost (no API key needed; OpenRouter prices are
    looked up online, see :func:`price_plan`). A failure or Ctrl+C after the first request raises
    with ``details`` ``{remaining}`` (scene ids; with ``force`` also the ``commands`` that make
    their pictures). ``provider`` replaces the configured one (tests); ``lookup`` the OpenRouter
    price lookup (tests). Unless ``dry_run``, refused while another process runs it on the project."""
    where = GENERATED_DIR.as_posix()
    lock = nullcontext() if dry_run else folder_lock(project.build_dir / LOCKS_DIR / f"{where.replace('/', '_')}.lock", f"the pictures in {where}/")
    with lock:   # before the plan: it says what to pay for
        return _plan_and_make(project, scene_ids, force, dry_run, get_image_provider(project) if provider is None else provider, out, lookup)


def _plan_and_make(
    project: Project, scene_ids: Sequence[str], force: bool, dry_run: bool, provider: ImageProvider, out: Callable[[str], None],
    lookup: Callable[[list[str]], dict[str, Any]] | None,
) -> ImagegenPlan:
    """:func:`run_imagegen` with the picture folder locked."""
    plan = plan_imagegen(project, scene_ids, force, provider=provider)
    where = GENERATED_DIR.as_posix()
    if plan.orphans:
        out(f"pictures in {where}/ no scene uses (not deleted): {', '.join(p.name for p in plan.orphans)}")
    if dry_run:
        price_plan(plan, lookup=lookup)
        for request in plan.todo:
            scenes = ", ".join(plan.scenes[request.key])
            if request.key in plan.kept:
                out(f"would store {request.path.name} for {scenes} from the kept reply, no request (paid already)")
            else:
                quote = plan.quote(request)
                out(f"would generate {request.path.name} for {scenes} ({_describe(request, quote)})")
                if request.provider != "openai":
                    out(f"    price: {quote.basis}")
            for note in plan.notes.get(request.key, []):
                out(f"    note: {note}")
            for problem in plan.problems.get(request.key, []):
                out(f"    problem: {problem}")
            out(f"    prompt: {request.text}")
        refused = sum(1 for r in plan.todo if plan.problems.get(r.key))
        stop = f"; {refused} would be refused (see problem:)" if refused else ""
        kept = f"; {len(plan.kept)} paid already" if plan.kept else ""
        out(f"dry run: {len(plan.to_pay)} picture(s) to generate, {_estimate(plan)}{kept}; {len(plan.up_to_date)} up to date{stop}")
        return plan
    if not plan.todo:
        out(f"nothing to do: {len(plan.up_to_date)} picture(s) up to date in {where}/")
        return plan

    if any(r.format == "svg" and r.provider != "openrouter" for r in plan.to_pay):
        raise VidgenError(f"cannot generate with these settings:\n  {SVG_PROVIDER}")
    if plan.to_pay:
        check_before_paying(provider, plan.to_pay)
    stored: set[str] = set()
    try:
        _make_pictures(project, plan, provider, force, stored, out)
    except KeyboardInterrupt:
        raise _stopped(project, plan, stored, Interrupted(), force) from None
    return plan


def check_before_paying(provider: ImageProvider, requests: Sequence[ImageRequest]) -> None:
    """Fail before the first of ``requests`` if the key is missing, the model does not take their
    options, or the paid replies could not be kept."""
    provider.check_credentials()
    check_requests = getattr(provider, "check_requests", None)
    if callable(check_requests):
        check_requests(requests)
    check_can_keep(requests[0])


def _make_pictures(
    project: Project, plan: ImagegenPlan, provider: ImageProvider, force: bool, stored: set[str], out: Callable[[str], None]
) -> None:
    """Generate and store ``plan.todo``; ``stored`` gets the key of each picture once its file is written."""
    charged: list[float] = []
    for n, request in enumerate(plan.todo, start=1):
        scenes = plan.scenes[request.key]
        started = time.monotonic()
        estimate = plan.quote(request).cost
        kept = plan.kept.get(request.key)
        try:
            reply = kept or request_reply(provider, request)
            copy = store_picture(request, reply, scenes, estimate, force)
        except (VidgenError, OSError) as exc:
            raise _stopped(project, plan, stored, exc, force, scenes[0]) from None
        stored.add(request.key)
        reply.discard()   # last: until the picture counts as stored, a run needs the kept reply
        if copy is not None:
            plan.kept_copies[request.key] = copy
            out(kept_copy_text(request, copy, project.root))
        name = f"{request.path.name} for {', '.join(scenes)}"
        if kept is not None:
            out(f"[{n}/{len(plan.todo)}] stored {name} from the kept reply, no request")
            continue
        if reply.cost is not None:
            charged.append(reply.cost)
        out(f"[{n}/{len(plan.todo)}] generated {name} ({time.monotonic() - started:.1f} s, {cost_words(reply.cost, estimate, provider.name)})")
    made = len(plan.to_pay)
    if charged:
        plan.charged = sum(charged)
        spent = f"{_money(plan.charged)} charged by {provider.name}" + (f" for {len(charged)} of them" if len(charged) < made else "")
    elif not made:
        spent = "nothing charged"
    elif any(r.provider != "openai" for r in plan.to_pay):
        spent = f"cost not reported by {provider.name}"
    else:
        spent = _estimate(plan)
    from_kept = f", {len(plan.kept)} stored from kept replies" if plan.kept else ""
    out(f"done: {made} picture(s) generated ({spent}){from_kept}, {len(plan.up_to_date)} up to date, in {GENERATED_DIR.as_posix()}/")


def _keep_replaced(request: ImageRequest, new: bytes) -> Path | None:
    """Copy the picture and sidecar of ``request``, about to be replaced by the picture ``new``, to
    :data:`~vidgen.imagegen.REPLACED_DIR` beside them; returns the copy, ``None`` without a different picture."""
    if not request.path.is_file() or (old := request.path.read_bytes()) == new:
        return None
    name = f"{request.path.stem}-{audio_digest(old)[:12]}"
    copy = request.path.parent / REPLACED_DIR / f"{name}{request.path.suffix}"
    if not (copy.is_file() and copy.read_bytes() == old):   # else a run failed after the copy: the sidecar may be the new picture's
        folder = git_ignored_folder(request.path.parent, REPLACED_DIR)
        if request.sidecar.is_file():
            write_bytes_atomic(folder / f"{name}{request.sidecar.suffix}", request.sidecar.read_bytes())
        write_bytes_atomic(copy, old)
    return copy


def kept_copy_text(request: ImageRequest, copy: Path, root: Path) -> str:
    """The line that names the ``copy`` :func:`store_picture` kept."""
    return f"kept a copy of the old {request.path.name}: {project_relative(copy, root)}"


def store_picture(request: ImageRequest, reply: Reply, scenes: list[str], estimate: float | None, force: bool = False) -> Path | None:
    """Write the sidecar and then the picture of ``reply``; returns the copy kept of a different
    picture it replaced. Raises :class:`VidgenError`, naming the kept reply, when it was refused or
    cannot be written."""
    picture = reply.picture
    if picture is None:
        raise VidgenError(reply.refused_text(force))
    doc = sidecar_document(request, picture.revised_prompt, scenes, reply.cost, estimate=estimate, usage=picture.usage)
    try:
        copy = _keep_replaced(request, picture.data)
        write_text_atomic(request.sidecar, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        write_bytes_atomic(request.path, picture.data)
    except (VidgenError, OSError) as exc:
        raise VidgenError(reply.not_stored_text(exc, force)) from None
    return copy


def _stopped(
    project: Project, plan: ImagegenPlan, stored: set[str], cause: VidgenError | OSError, force: bool, scene_id: str | None = None
) -> VidgenError:
    """The error of a run that ``cause`` stopped at the picture of ``scene_id`` (default: the first
    one not ``stored``): how much is done, and how to go on without paying for it again."""
    error_type = Interrupted if isinstance(cause, Interrupted) else VidgenError
    left = [plan.scenes[request.key] for request in plan.todo if request.key not in stored]
    remaining = list(dict.fromkeys(scene for scenes in left for scene in scenes))
    details: dict[str, Any] = {"remaining": remaining}
    total = len(plan.todo)
    if scene_id is None and not remaining:
        return error_type(f"{cause} (all {total} picture(s) were generated)", details=details)
    message = f"picture for scene '{scene_id or remaining[0]}': {cause}"
    done = f"{total - len(left)} of {total} done before the error"
    if not force:
        return error_type(f"{message}\n({done}; run again to continue)", details=details)
    if not remaining:
        return error_type(f"{message}\n({done})", details=details)
    commands = [imagegen_command(project.config_file, force=True, variant=project.variant, scene_ids=remaining)]
    again = sum(1 for key in stored if set(plan.scenes[key]) & set(remaining))   # --scene cannot leave these out
    note = f"\n(this pays again for {again} finished picture(s) of the same scenes)" if again else ""
    return error_type(f"{message}\n{done}; {go_on_text(commands)}{note}", details=details | {"commands": commands})


def _estimate(plan: ImagegenPlan) -> str:
    total, unknown = plan.cost
    return f"estimated {_money(total)}" + (f" + {unknown} of unknown price" if unknown else "") + f" ({plan.price_note})"
