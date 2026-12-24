"""``vidgen imagegen``: generate the pictures of ``generate:`` params that are missing.

Each distinct request (same prompt, style, size, model...) is generated once and stored as
``assets/generated/<key>.png`` (``.svg`` for ``format: svg``) + ``<key>.json``; pictures that
exist are skipped unless ``force``.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from vidgen.errors import Interrupted, VidgenError
from vidgen.fileio import write_bytes_atomic, write_text_atomic
from vidgen.imagegen import (
    GENERATED_DIR,
    ImageProvider,
    ImageRequest,
    PriceQuote,
    SceneImage,
    get_image_provider,
    orphaned_images,
    scene_images,
)
from vidgen.next_command import go_on_text, imagegen_command
from vidgen.project import Project

#: Where the prices in :data:`vidgen.imagegen.PRICES` come from (shown with estimates).
PRICE_NOTE = "OpenAI list prices of 2025; check current pricing"
#: Why a ``format: svg`` picture cannot be made with another provider.
SVG_PROVIDER = "format: svg needs imagegen.provider: openrouter and an SVG model (e.g. svg_model: recraft/recraft-v4.1-vector)"


@dataclass
class ImagegenPlan:
    """What ``vidgen imagegen`` will do: ``todo`` (distinct requests to generate, in video
    order), ``scenes`` (key -> the scenes using it), ``up_to_date`` (keys already stored) and
    ``orphans`` (stored pictures no config of the project uses; never deleted)."""

    todo: list[ImageRequest] = field(default_factory=list)
    scenes: dict[str, list[str]] = field(default_factory=dict)
    up_to_date: list[str] = field(default_factory=list)
    orphans: list[Path] = field(default_factory=list)
    #: Prices looked up by :func:`price_plan` (key -> quote); else OpenAI's :data:`PRICES`.
    quotes: dict[str, PriceQuote] = field(default_factory=dict)
    #: Per key: options the model ignores or changes (OpenRouter), and what a real run refuses.
    notes: dict[str, list[str]] = field(default_factory=dict)
    problems: dict[str, list[str]] = field(default_factory=dict)
    #: What the prices are based on (shown with the total).
    price_notes: list[str] = field(default_factory=list)
    #: US dollars the provider reported charging in a real run (``None``: it did not say).
    charged: float | None = None

    def quote(self, request: ImageRequest) -> PriceQuote:
        """The price of ``request``: looked up, or OpenAI's list price."""
        if request.key in self.quotes:
            return self.quotes[request.key]
        cost = request.estimated_cost
        return PriceQuote(cost, PRICE_NOTE if cost is not None else f"no list price for {request.model}")

    @property
    def cost(self) -> tuple[float, int]:
        """Estimated US dollars of ``todo`` and how many requests have no known price."""
        prices = [self.quote(r).cost for r in self.todo]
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

    for request in plan.todo:
        if request.format == "svg" and request.provider != "openrouter":
            plan.problems[request.key] = [SVG_PROVIDER]
    routed = [r for r in plan.todo if r.provider == "openrouter"]
    notes: list[str] = []
    if any(r.provider == "openai" for r in plan.todo):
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


def plan_imagegen(project: Project, scene_ids: Sequence[str] = (), force: bool = False, images: list[SceneImage] | None = None) -> ImagegenPlan:
    """Decide which pictures to generate. ``scene_ids`` restricts it to those scenes (an unknown
    id or a scene without ``generate:`` is an error)."""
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
            plan.todo.append(request)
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
    price lookup (tests)."""
    plan = plan_imagegen(project, scene_ids, force)
    where = GENERATED_DIR.as_posix()
    if plan.orphans:
        out(f"pictures in {where}/ no scene uses (not deleted): {', '.join(p.name for p in plan.orphans)}")
    if dry_run:
        price_plan(plan, lookup=lookup)
        for request in plan.todo:
            quote = plan.quote(request)
            out(f"would generate {request.path.name} for {', '.join(plan.scenes[request.key])} ({_describe(request, quote)})")
            if request.provider != "openai":
                out(f"    price: {quote.basis}")
            for note in plan.notes.get(request.key, []):
                out(f"    note: {note}")
            for problem in plan.problems.get(request.key, []):
                out(f"    problem: {problem}")
            out(f"    prompt: {request.text}")
        refused = sum(1 for r in plan.todo if plan.problems.get(r.key))
        stop = f"; {refused} would be refused (see problem:)" if refused else ""
        out(f"dry run: {len(plan.todo)} picture(s) to generate, {_estimate(plan)}; {len(plan.up_to_date)} up to date{stop}")
        return plan
    if not plan.todo:
        out(f"nothing to do: {len(plan.up_to_date)} picture(s) up to date in {where}/")
        return plan

    if any(r.format == "svg" and r.provider != "openrouter" for r in plan.todo):
        raise VidgenError(f"cannot generate with these settings:\n  {SVG_PROVIDER}")
    provider = get_image_provider(project) if provider is None else provider
    provider.check_credentials()  # fail before the first request if the key is missing
    check_requests = getattr(provider, "check_requests", None)
    if callable(check_requests):
        check_requests(plan.todo)  # options the model does not take: refused before paying
    stored: set[str] = set()
    try:
        _make_pictures(project, plan, provider, force, stored, out)
    except KeyboardInterrupt:
        raise _stopped(project, plan, stored, Interrupted(), force) from None
    return plan


def _make_pictures(
    project: Project, plan: ImagegenPlan, provider: ImageProvider, force: bool, stored: set[str], out: Callable[[str], None]
) -> None:
    """Generate and store ``plan.todo``; ``stored`` gets the key of each picture once its file is written."""
    charged: list[float] = []
    for n, request in enumerate(plan.todo, start=1):
        scenes = plan.scenes[request.key]
        started = time.monotonic()
        try:
            picture = provider.generate(request)
            estimate = plan.quote(request).cost
            doc = sidecar_document(request, picture.revised_prompt, scenes, picture.cost, estimate=estimate, usage=picture.usage)
            try:
                _store_picture(request, picture.data, doc, stored)
            except KeyboardInterrupt:   # the picture is paid for: store it before stopping
                _store_picture(request, picture.data, doc, stored)
                raise
        except (VidgenError, OSError) as exc:
            raise _stopped(project, plan, stored, exc, force, scenes[0]) from None
        if picture.cost is not None:
            charged.append(picture.cost)
        cost = cost_words(picture.cost, estimate, provider.name)
        out(f"[{n}/{len(plan.todo)}] generated {request.path.name} for {', '.join(scenes)} ({time.monotonic() - started:.1f} s, {cost})")
    if charged:
        plan.charged = sum(charged)
        spent = f"{_money(plan.charged)} charged by {provider.name}" + (f" for {len(charged)} of them" if len(charged) < len(plan.todo) else "")
    elif any(r.provider != "openai" for r in plan.todo):
        spent = f"cost not reported by {provider.name}"
    else:
        spent = _estimate(plan)
    out(f"done: {len(plan.todo)} picture(s) generated ({spent}), {len(plan.up_to_date)} up to date, in {GENERATED_DIR.as_posix()}/")


def _store_picture(request: ImageRequest, data: bytes, doc: dict[str, object], stored: set[str]) -> None:
    write_bytes_atomic(request.path, data)
    stored.add(request.key)
    write_text_atomic(request.sidecar, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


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
