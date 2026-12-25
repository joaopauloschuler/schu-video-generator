"""``vidgen generate run | status | takes | pick``.

:func:`run_shots` goes through the plan (:func:`vidgen.videogen.shots.plan_shots`) in video
order. Without ``pay`` it is a dry run (nothing sent, paid or written). With ``pay``:

- takes made for other shots refuse the whole run when ``vidgen generate move-takes`` (free) would move them
  from or to a selected shot or the one it starts from (:mod:`vidgen.videogen.take_moves`);
- a budget is required (``videogen.budget_usd`` or ``budget_usd``; with both, the lower);
- a selected shot with problems refuses the whole run, and so does a selected shot whose cut
  inputs changed since they were cut (:mod:`vidgen.videogen.freshness`; a free re-cut fixes it, a
  cached clip or earlier job does not count), a selected shot with an unresolved submit (an
  earlier submit whose outcome is unknown: ``vidgen generate resolve``) and an estimate of the
  ready shots over what the budget has left, before anything is paid or a tunnel opened;
- each ready shot then goes through :func:`vidgen.videogen.run.generate_clip` (``pay=True``,
  ``duration=shot.priced_seconds``; the ledger keeps the running budget); blocked shots are
  skipped and named; on the comfyui provider one provider serves the whole run, so the models
  are unloaded once, before its first job;
- a ``first_frame: last_of:`` shot is skipped as blocked when the take its source shows changed
  during this run (it was planned against the old picture);
- every clip returned (paid now, cached, or an earlier job downloaded) becomes a take
  (:func:`vidgen.videogen.takes.add_take`: QA and contact sheet);
- the first failure stops the run (no automatic retry of a paid job; what was done is kept);
- ``seeds`` (``generate run --seed N [--seed M ...]``, only with chosen shots) replace the shots'
  ``seed:``: one request per seed, each another take beside the earlier ones, made one after the
  other in this run (on comfyui one provider: the models are unloaded once, and a take after a take
  of the same prompt reuses its text encoding); ``generate pick`` chooses the one shown, and a
  ``last_of:`` shot starts from that one.

With ``videogen.host: quick_tunnel`` a shot with audio / video inputs gets its own quick tunnel
(one per shot, never one for the whole run: each tunnel shares only that shot's files and closes
when its job ends, so no file stays reachable while other shots are made); its progress lines go
to ``out``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.videogen import COMFYUI_PROVIDER
from vidgen.videogen.ledger import paid_run_lock
from vidgen.videogen.models import Catalog, load_catalog, money
from vidgen.videogen.openrouter import OpenRouterVideoProvider
from vidgen.videogen.takes import Take, add_take, chosen_take, load_picks, takes_of

if TYPE_CHECKING:
    from vidgen.videogen.host import ShareOptions
    from vidgen.videogen.shots import Shot

#: The reminder printed wherever the film shows generated footage.
DISCLOSURE = (
    "publishing: this video shows AI-generated footage; mark it as altered or synthetic content where the platform asks "
    "(YouTube: 'Altered or synthetic content' when uploading; TikTok: the AI-generated content label)"
)


@dataclass
class ShotRun:
    """What happened to one shot: ``status`` is ``would_generate``, ``cached``, ``paid``,
    ``downloaded`` (an earlier job), ``blocked``, ``problems`` or ``failed``."""

    shot: str
    status: str
    model: str
    estimate_usd: float | None = None
    cost_usd: float | None = None
    take: Take | None = None
    new_take: bool = False
    message: str = ""

    def to_json(self, root: Path) -> dict[str, Any]:
        """The outcome as JSON."""
        take = self.take
        return {
            "shot": self.shot, "status": self.status, "model": self.model, "estimate_usd": self.estimate_usd, "cost_usd": self.cost_usd,
            "take": take.number if take else None, "take_path": take.path.relative_to(root).as_posix() if take else None,
            "new_take": self.new_take, "qa": take.qa if take else None, "contact_sheet": take.contact.relative_to(root).as_posix() if take else None,
            "message": self.message,
        }


@dataclass
class RunReport:
    """The outcome of :func:`run_shots`."""

    paid: bool
    shots: list[ShotRun] = field(default_factory=list)
    stopped: str | None = None

    @property
    def cost_usd(self) -> float:
        """What this run's jobs reported (US dollars)."""
        return sum(s.cost_usd or 0.0 for s in self.shots if s.status == "paid")


def continued_take(shot: Shot) -> dict[str, Any] | None:
    """The take a ``last_of:`` shot continues, as its take records it: ``{shot, take, frames}``
    (``frames``: 1, or its ``continue_frames:``); ``None`` for another shot."""
    if shot.last_of is None or shot.last_of_take is None:
        return None
    return {"shot": shot.last_of, "take": shot.last_of_take.number, "frames": shot.spec.continue_frames or 1}


def take_speed_lines(project: Project, take: Take) -> list[str]:
    """``generate takes``' speed lines of ``take`` (:mod:`vidgen.videogen.speed`, measured once and kept
    in its record): its own numbers and, for a ``last_of:`` shot, how far its first second is from the
    last second of the take it continues (the one its record names, else the one that shot shows now)."""
    from vidgen.videogen.speed import join_text, speed_text
    from vidgen.videogen.takes import take_speed

    speed = take_speed(take)
    if "error" in speed:
        return [f"speed: not measured ({speed['error']})"]
    lines = [f"speed: {speed_text(speed)}"]
    recorded = take.info.get("continues") or {}
    source = recorded.get("shot") or _last_of_of(project, take.shot)
    if source is None:
        return lines
    before = next((t for t in takes_of(project.root, source) if t.number == recorded.get("take")), None) if recorded else chosen_take(project.root, source)
    if before is None:
        return lines
    shown = "" if recorded else " (shown now)"
    before_speed = take_speed(before)
    if "error" not in before_speed:
        lines.append(f"join: {join_text(speed, before_speed, f'shot {source} take {before.number}{shown}')}")
    return lines


def _last_of_of(project: Project, shot_id: str) -> str | None:
    """The shot the beat ``shot_id``'s ``first_frame: last_of:`` names (``None``: none, or no such beat)."""
    for scene in project.config.scenes:
        for beat in scene.beats:
            if beat.id == shot_id and beat.generated_shot is not None:
                return beat.generated_shot.last_of_shot
    return None


def run_shots(
    project: Project, *, pay: bool = False, budget_usd: float | None = None, shot_ids: Sequence[str] = (),
    out: Callable[[str], None] = print, provider: OpenRouterVideoProvider | None = None, catalog: Catalog | None = None,
    share: ShareOptions | None = None, seeds: Sequence[int] = (),
) -> RunReport:
    """Generate the project's shots (see the module docstring). ``share`` replaces how audio / video
    inputs are hosted (default: ``videogen.host``). Raises :class:`VidgenError` when a paid run is
    refused (nothing paid; also while another paid run of the project goes on) or stopped by a
    failure (``details``: the outcomes)."""
    with paid_run_lock(project) if pay else nullcontext():   # before the plan: it says what to pay for
        return _plan_and_generate(project, pay, budget_usd, shot_ids, out, provider, catalog, share, seeds)


def _plan_and_generate(
    project: Project, pay: bool, budget_usd: float | None, shot_ids: Sequence[str], out: Callable[[str], None],
    provider: OpenRouterVideoProvider | None, catalog: Catalog | None, share: ShareOptions | None, seeds: Sequence[int],
) -> RunReport:
    """:func:`run_shots`, with :func:`~vidgen.videogen.ledger.paid_run_lock` held when it pays."""
    from vidgen.videogen.ledger import intent_refusal
    from vidgen.videogen.run import _cap, generate_clip, get_provider
    from vidgen.videogen.shots import plan_shots
    from vidgen.videogen.take_moves import check_takes, made_for

    root = project.root
    settings = project.config.videogen
    if seeds and not shot_ids:
        raise VidgenError("--seed is for chosen shots: add --shot ID (one seed for every shot of the film is rarely meant)")
    if any(seed < 0 for seed in seeds):
        raise VidgenError(f"--seed: whole numbers 0 or more, not {', '.join(str(n) for n in seeds if n < 0)}")
    seeds = list(dict.fromkeys(seeds))
    catalog = catalog if catalog is not None else load_catalog()
    if share is None and settings.host == "quick_tunnel" and settings.provider != COMFYUI_PROVIDER:
        from vidgen.videogen.host import ShareOptions

        share = ShareOptions.from_config(settings, out=lambda line: out(f"  {line}"))
    plan = plan_shots(project, catalog=catalog, budget_usd=budget_usd, shot_ids=shot_ids)
    report = RunReport(paid=pay)
    misplaced = check_takes(project).of_shots([name for s in plan.shots for name in (s.shot.id, s.shot.last_of) if name is not None])
    if pay and any(m.will_move for m in misplaced):
        text = "; ".join(f"{m.shot} take {m.take} (made for {m.made_for})" for m in misplaced if m.will_move)
        raise VidgenError(f"not paying: these takes were made for other shots (nothing was sent or paid): {text}; run `vidgen generate move-takes` first (free)")
    for item in misplaced:
        out(f"warning: {item.text()}")
    if pay:
        free = all(s.cost == 0 and s.estimate is not None and s.estimate.cost == 0 for s in plan.shots if not s.shot.blocked)
        if _cap(settings, budget_usd) is None and not free:
            raise VidgenError("--pay needs a budget: set videogen: {budget_usd: 2.0} in video.yaml or pass --budget USD (a hard cap)")
        broken = [s for s in plan.shots if s.shot.problems or s.check.problems]
        if broken:
            text = "\n  ".join(f"{s.shot.id}: {p}" for s in broken for p in [*s.shot.problems, *s.check.problems])
            raise VidgenError(f"not paying: fix these shots first (nothing was paid):\n  {text}")
        changed = [s for s in plan.shots if s.changed_inputs]
        if changed:
            text = "\n  ".join(f"{s.shot.id}: {s.changed_inputs}" for s in changed)
            raise VidgenError(f"not paying: inputs changed since they were cut (nothing was sent or paid):\n  {text}")
        unresolved = [s for s in plan.shots if s.unresolved_intent is not None]
        if unresolved:
            text = "\n  ".join(f"{s.shot.id}: {intent_refusal(s.unresolved_intent)}" for s in unresolved if s.unresolved_intent is not None)
            raise VidgenError(f"not paying: an earlier submit has no known outcome (nothing was sent or paid in this run):\n  {text}")
        ready = [s for s in plan.shots if not s.shot.blocked]
        due = sum(s.cost for s in ready) * max(1, len(seeds))
        left = plan.budget.remaining_usd
        if left is not None and due > left + 1e-9:
            raise VidgenError(f"not paying: the ready shots are estimated at {money(due)}, more than the budget has left ({plan.budget.text()}); nothing was paid")
    if pay and provider is None and settings.provider == COMFYUI_PROVIDER:
        provider = get_provider(settings)
    fmt = project.config.format
    picks = load_picks(root)
    for item in plan.shots:
        shot = item.shot
        model = shot.spec.model
        if shot.problems or item.check.problems or item.request is None:
            report.shots.append(ShotRun(shot.id, "problems", model, message="; ".join([*shot.problems, *item.check.problems])))
            out(f"shot {shot.id}: has problems (see `vidgen generate plan`): skipped")
            continue
        if shot.blocked:
            report.shots.append(ShotRun(shot.id, "blocked", model, item.cost, message="; ".join(shot.blocked)))
            out(f"shot {shot.id}: blocked ({'; '.join(shot.blocked)}): skipped")
            continue
        if pay and shot.last_of is not None:
            shown = chosen_take(root, shot.last_of)
            if shown is None or shot.last_of_take is None or shown.number != shot.last_of_take.number:
                message = f"shot {shot.last_of} now shows another take than this shot was planned against: run `vidgen generate inputs`, look at the take, then plan again"
                report.shots.append(ShotRun(shot.id, "blocked", model, item.cost, message=message))
                out(f"shot {shot.id}: blocked ({message}): skipped")
                continue
        if shot.id in picks and (seeds or not item.cached):
            picked = f"take {picks[shot.id]}" if isinstance(picks[shot.id], int) else "none"
            out(f"shot {shot.id}: {picked} is picked, so a new take shows only after `vidgen generate pick --shot {shot.id} --take N` (or auto)")
        for request in [replace(item.request, seed=n) for n in seeds] or [item.request]:
            try:
                result = generate_clip(
                    root, settings, request, pay=pay, provider=provider, catalog=catalog, budget_usd=budget_usd, duration=shot.priced_seconds,
                    share=share,
                )
            except VidgenError as exc:
                report.shots.append(ShotRun(shot.id, "failed", model, item.cost, message=str(exc)))
                report.stopped = shot.id
                done = [s.to_json(root) for s in report.shots]
                raise VidgenError(f"shot {shot.id} failed, the run stopped (not retried; what was made is kept): {exc}", details={"shots": done}) from None
            if result.path is None:  # a dry run
                report.shots.append(ShotRun(shot.id, "would_generate", model, item.cost))
                out(f"shot {shot.id}: would generate ({model}, estimate {money(item.cost)})")
                continue
            status = "cached" if result.plan.cached else "paid" if result.job is not None and result.plan.previous_job is None else "downloaded"
            run = ShotRun(shot.id, status, model, item.estimate.cost if item.estimate else None, result.cost)
            if pay:
                run.take, run.new_take = add_take(
                    root, shot.id, result.path, key=result.plan.key, model=model, provider=result.plan.clip_provider,
                    job_id=result.job.id if result.job else None, cost=result.cost, length=shot.length, width=fmt.width, height=fmt.height, sound=shot.sound,
                    warnings=result.warnings, opening_picture=shot.starting_picture, usage=result.job.usage if result.job else None,
                    sheet=shot.sheet, seed=request.seed, continues=continued_take(shot), made_for=made_for(project, shot.beat.id),
                )
                what = "new take" if run.new_take else "the same request as take"
                cost = f", {money(result.cost)}" if result.cost is not None else ""
                if result.job is not None and result.job.usage and result.job.usage.get("gpu_seconds") is not None:
                    cost += f", {result.job.usage['gpu_seconds']:.0f} s GPU, {result.job.usage['compute_units']:.3f} compute units"
                out(f"shot {shot.id}: {status}{cost}: {what} {run.take.number} ({run.take.path.relative_to(root).as_posix()}, {run.take.qa.get('summary')})")
                if not run.new_take:
                    out(f"shot {shot.id}: no new take: the request is unchanged; for another take, set or change the shot's seed: (or --seed N)")
                for warning in result.warnings:
                    out(f"shot {shot.id}: warning: {warning}")
                run.message = "; ".join(result.warnings)
            else:
                out(f"shot {shot.id}: cached clip ({result.path.relative_to(root).as_posix()}); --pay keeps it as a take (free)")
            report.shots.append(run)
    if not pay:
        due = sum(s.estimate_usd or 0.0 for s in report.shots if s.status == "would_generate")
        out(f"dry run: nothing was sent or paid; `vidgen generate run --pay` would pay about {money(due)} ({plan.budget.text()})")
    else:
        from vidgen.videogen.ledger import BudgetState, Ledger
        from vidgen.videogen.run import ledger_path

        now = BudgetState(_cap(settings, budget_usd), Ledger(ledger_path(root, settings.provider)).spent())
        out(f"paid this run: {money(report.cost_usd)}; {now.text()} (`vidgen generate ledger` lists the jobs)")
    return report


def known_shots(project: Project, catalog: Catalog | None) -> list[str]:
    """Shot ids of the project (split parts included when the model list is at hand) and of the
    take folders."""
    from vidgen.videogen.shots import project_shots
    from vidgen.videogen.takes import TAKES_DIR

    ids = [s.id for s in project_shots(project, catalog)]
    folder = project.root / TAKES_DIR
    if folder.is_dir():
        ids += [p.name for p in sorted(folder.iterdir()) if p.is_dir() and p.name not in ids]
    return ids


def catalog_or_none() -> Catalog | None:
    """The video model list (cached; free), or ``None`` when it cannot be had (offline, no cache)."""
    try:
        return load_catalog()
    except VidgenError:
        return None


def status_lines(project: Project, catalog: Catalog | None) -> tuple[list[str], dict[str, Any]]:
    """``vidgen generate status``: per shot its takes and the one shown; the mock takes the
    film shows, takes made for other shots, its credit line and the disclosure reminder. Returns the text and its JSON."""
    from vidgen.videogen.compose import credit_line, mock_takes, mock_takes_text
    from vidgen.videogen.ledger import BudgetState, Ledger, intent_text
    from vidgen.videogen.run import ledger_path
    from vidgen.videogen.shots import project_shots
    from vidgen.videogen.take_moves import check_takes

    root = project.root
    picks = load_picks(root)
    lines: list[str] = []
    shots_json = []
    for shot in project_shots(project, catalog):
        takes = takes_of(root, shot.id)
        shown = chosen_take(root, shot.id) if shot.spec.place else None
        pick = picks.get(shot.id)
        how = "picked" if isinstance(pick, int) else "nothing picked: the newest without QA errors, a mock take last" if pick is None else "picked none"
        if not takes:
            state = "no takes yet" + ("; blocked: " + "; ".join(shot.blocked) if shot.blocked else "")
        elif shown is None:
            state = f"{len(takes)} take(s); vidgen's own picture is shown ({'place: false' if not shot.spec.place else how})"
        else:
            state = f"{len(takes)} take(s); shows take {shown.number} ({how}; {shown.qa.get('summary', 'not checked')})"
        lines.append(f"shot {shot.id} ({shot.spec.kind}, {shot.spec.model}, scene {shot.scene_id}): {state}")
        shots_json.append({"shot": shot.id, "kind": shot.spec.kind, "model": shot.spec.model, "takes": len(takes),
                           "shown": shown.number if shown else None, "picked": pick, "blocked": shot.blocked})
    if not shots_json:
        lines.append("no generated shots (add generated_shot: to a beat)")
    settings = project.config.videogen
    ledger = Ledger(ledger_path(root, settings.provider))
    budget = BudgetState(settings.budget_usd, ledger.spent())
    lines.append(budget.text())
    unresolved = ledger.unresolved_intents()
    lines += [f"unresolved submit: {intent_text(i)}" for i in unresolved]
    mocks = mock_takes(project)
    if mocks:
        lines.append(f"warning: the film {mock_takes_text(mocks)}")
    check = check_takes(project)
    lines += [f"warning: {text}" for text in check.warnings]
    credit = credit_line(project)
    if credit:
        lines += [f"credits: {credit} (added to the description file <output>_chapters.txt)", DISCLOSURE]
    doc = {"shots": shots_json, "budget_usd": budget.cap_usd, "spent_usd": budget.spent_usd, "remaining_usd": budget.remaining_usd,
           "credit": credit or None, "disclosure": DISCLOSURE if credit else None, "unresolved_intents": [i.to_json() for i in unresolved],
           "mock_takes": [{"shot": t.shot, "take": t.number} for t in mocks],
           "misplaced_takes": [m.to_json() for m in check.misplaced]}
    return lines, doc


__all__ = ["DISCLOSURE", "RunReport", "ShotRun", "catalog_or_none", "known_shots", "run_shots", "status_lines"]
