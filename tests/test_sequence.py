"""Scene type ``sequence``: messages between participants with lifelines: the shorthand, its
errors, targets, translation keys, layouts per frame, early reveals and the last step."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config
from test_actions import beat_total, beats, plays, render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_schema import errors
from vidgen import extensions, registry, schema
from vidgen.cli import project_problems
from vidgen.project import Project
from vidgen.scenes.sequence import parse_message
from vidgen.theme import Theme
from vidgen.translation import project_texts

FPS = 5
WIDE, TALL = (160, 90), (90, 160)
PEOPLE = [{"id": "app", "label": "App", "icon": "smartphone"}, {"id": "auth", "label": "Auth server"}, "db"]
MESSAGES = ["app -> auth: Password", "auth -> db: Find the user", "db --> auth: Hash", "db -> db: Log the lookup", "auth --> app: Token"]
FIVE = [{"id": "browser", "label": "Web browser"}, {"id": "gate", "label": "API gateway"}, {"id": "auth", "label": "Auth service"},
        {"id": "db", "label": "User database"}, {"id": "mail", "label": "Mail worker"}]


def sequence(**changes: Any) -> Any:
    return cls_of("sequence").validate_params({"participants": PEOPLE, "messages": MESSAGES, **changes}, Theme())


def load(make_project, params: dict[str, Any], **extra: Any) -> Project:
    scene = {"id": "s", "type": "sequence", "params": {"participants": PEOPLE, "messages": MESSAGES, **params}, **(extra or {"duration": 1.0})}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


# ----- params -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a -> b: hello", ("a", "b", "solid", "hello")),
        ("a --> b: ok", ("a", "b", "dashed", "ok")),
        ("a->a:think", ("a", "a", "solid", "think")),
        ("web app -> db: GET a -> b: 10:30", ("web app", "db", "solid", "GET a -> b: 10:30")),   # all after the first ':'
        ("a -> b", ("a", "b", "solid", "")),
    ],
)
def test_message_shorthand(text: str, expected: tuple[str, str, str, str]) -> None:
    m = parse_message(text)
    assert (m["from"], m["to"], m["style"], m["label"]) == expected


def test_params_and_target_names() -> None:
    p = sequence(messages=["app -> auth: x", "app -> auth: x", {"from": "auth", "to": "app", "label": "y", "style": "dashed"}], heading="H")
    assert [q.text() for q in p.participants] == ["App", "Auth server", "db"]
    assert [(m.source, m.to, m.label, m.style) for m in p.messages][2] == ("auth", "app", "y", "dashed")
    assert cls_of("sequence").target_names(p) == ["heading", "participant:app", "participant:auth", "participant:db", "message1", "message2", "message3"]
    assert sequence(highlight="message2").highlight == ["message2"]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"messages": ["app -> aut: x"]}, "messages[0] (app -> aut): unknown participant 'aut'; did you mean 'auth'?"),
        ({"messages": ["app -> auth -> db: x"]}, "is a chain; write one message per arrow"),
        ({"messages": ["app: x -> y"]}, "is not a message; write 'from -> to: text'"),
        ({"messages": [{"app -> auth": "login"}]}, 'put the message in quotes: "app -> auth: login"'),   # an unquoted YAML item
        ({"messages": []}, "at least 1"),
        ({"messages": ["app -> db: x"] * 13}, "at most 12"),
        ({"participants": ["a"]}, "at least 2"),
        ({"participants": ["app", "auth", "db", "app"]}, "participants[3]: id 'app' is used twice"),
        ({"participants": ["a -> b", "c"]}, "participant id 'a -> b'"),
        ({"highlight": ["mesage2"]}, "highlight: unknown target 'mesage2'; did you mean 'message2'"),
        ({"highlight": ["message6"]}, "highlight: unknown target 'message6'"),
    ],
)
def test_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        sequence(**changes)
    assert message in str(caught.value)


def test_translation_keys_are_the_texts_not_the_ids(make_project) -> None:
    texts = {t.key: t.source for t in project_texts(load(make_project, {"heading": "Login"}))[0]}
    assert texts["scenes.s.params.messages[0]$:"] == "Password"
    assert "Auth server" in texts.values() and "db" in texts.values()   # a label, and an id that is the label
    assert "app -> auth: Password" not in texts.values()


@pytest.mark.slow
def test_schema_accepts_shorthands_and_validate_checks_targets(make_project) -> None:
    with registry.isolated():
        extensions.load_builtins()
        doc = schema.config_schema(registry.all(), [Theme()])
    assert errors(doc, minimal_config(scenes=[{"id": "s", "type": "sequence", "params": {"participants": PEOPLE, "messages": MESSAGES}, "duration": 2}])) == []
    problems = project_problems(load(make_project, {}, beats=beats([{"highlight": "participant:auth"}], [{"dim": "message9"}])))
    assert [p.location for p in problems] == ["scenes[0].beats[1].actions[0].target"]


# ----- rendering ----------------------------------------------------------------------------------------


def texts_overlap(scene: Any) -> list[tuple[int, int]]:
    """Pairs of messages whose texts (with their plates) overlap."""
    plates = [m.plate for m in scene._drawing.messages]
    return [(i + 1, j + 1) for i, a in enumerate(plates) for j, b in enumerate(plates) if i < j
            and abs(a.get_x() - b.get_x()) < (a.width + b.width) / 2 and abs(a.get_y() - b.get_y()) < (a.height + b.height) / 2]


@pytest.mark.render
@pytest.mark.slow
@pytest.mark.parametrize("size", [WIDE, TALL])
def test_one_message_per_beat_with_a_loop_at_the_last_participant(size: tuple[int, int], make_project, media: Path) -> None:
    project = load(make_project, {"heading": "Login"}, beats=beats(*[None] * 5))
    scene = render(project, "s", media, size=size)
    assert all(plays(scene, b.id) for b in scene.beats)
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    assert scene.plan.readable and texts_overlap(scene) == []
    safe = safe_area_of(size)
    assert all(safe.contains(t.mobject, tolerance=0.05) for t in scene.targets)
    d = scene._drawing
    lines = [q[1].get_x() for q in d.participants]
    assert lines == sorted(lines)                                              # left to right, in both formats
    assert all(q[1].z_index < m.plate.z_index < 0 for q in d.participants for m in d.messages)   # plates hide lifelines, not a highlight's box
    ys = [m.tip.get_y() for m in d.messages]
    assert ys == sorted(ys, reverse=True)                                      # top to bottom
    loop = d.messages[3].group
    assert loop.get_right()[0] <= lines[-1] + 0.05 and loop.get_left()[0] < lines[-1] - 0.3   # to the left of the last lifeline


@pytest.mark.render
@pytest.mark.slow
def test_five_participants_in_portrait_keep_readable_text(make_project, media: Path, caplog: pytest.LogCaptureFixture) -> None:
    messages = ["browser -> gate: Create my account", "gate -> auth: New user", "auth -> db: Store the user record", "mail -> mail: Render", "mail --> browser: Welcome"]
    with caplog.at_level(logging.WARNING):
        scene = render(load(make_project, {"participants": FIVE, "messages": messages}), "s", media, size=TALL)
    assert scene.plan.readable and "do not fit" not in caplog.text and texts_overlap(scene) == []
    boxes = [q[0] for q in scene._drawing.participants]
    assert len({round(b.get_y(), 3) for b in boxes}) == 2                      # two alternating levels
    for box, content in ((q[0], q[-1]) for q in scene._drawing.participants):
        assert content.width < box.width and content.height < box.height
    first = scene._drawing.messages[0]
    assert first.plate.width > first.line.width                                # a text may be wider than its arrow
    safe = safe_area_of(TALL)
    assert all(safe.contains(t.mobject, tolerance=0.05) for t in scene.targets)


@pytest.mark.render
@pytest.mark.slow
def test_overfull_sequence_is_scaled_into_the_frame_with_a_warning(make_project, media: Path, caplog: pytest.LogCaptureFixture) -> None:
    messages = ["browser -> mail: A long message text that keeps going for the whole width of a frame"] * 12
    with caplog.at_level(logging.WARNING):
        scene = render(load(make_project, {"heading": "Too much", "participants": FIVE, "messages": messages, "reveal": "all"}), "s", media)
    assert any("scene 's': the sequence's 12 messages do not fit this frame at the readable size; split it into two scenes" in r.getMessage()
               for r in caplog.records)
    safe = safe_area_of(WIDE)
    assert not scene.plan.readable and texts_overlap(scene) == [] and all(safe.contains(t.mobject, tolerance=0.05) for t in scene.targets)


@pytest.mark.render
@pytest.mark.slow
def test_early_reveal_brings_the_participants_once(make_project, media: Path) -> None:
    """Two messages revealed in one action, before the scene's first step: the participants come
    with them, once (two fade-ins of one box would leave it invisible)."""
    project = load(make_project, {}, beats=beats([{"reveal": ["message2", "message3"], "at": 0}], None, None, None, None))
    cls = cls_of("sequence")
    seen: list[int] = []
    original = cls._participant_entrance

    def counted(self: Any, parts: Any) -> list[Any]:
        anims = original(self, parts)
        seen.append(len(anims))
        return anims

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(cls, "_participant_entrance", counted)
        scene = render(project, "s", media)
    assert sum(seen) == 3                                                       # one entrance per participant
    assert all(q[0].get_stroke_opacity() == pytest.approx(1.0) for q in scene._drawing.participants)
    assert plays(scene, "s_b2") == [] and plays(scene, "s_b3") == []            # their own steps found them on screen
    assert scene.is_shown("message5")


@pytest.mark.render
@pytest.mark.slow
def test_carried_targets_move_in_once_and_a_carried_message_brings_its_plate(make_project, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``carry:`` moves a copy into its target; nothing else brings that target a second time."""
    params = {"participants": PEOPLE, "messages": MESSAGES}
    project = Project.load(make_project(minimal_config(scenes=[
        {"id": "before", "type": "sequence", "params": params, "duration": 1.0},
        {"id": "s", "type": "sequence", "params": params, "duration": 1.0, "transition": "cut", "carry": ["participant:auth", "message2 -> message1"]},
    ])))
    before = render(project, "before", media, fade=True)
    cls = cls_of("sequence")
    init, grown = cls.__init__, []

    def started_with_copies(self: Any, *args: Any, **kwargs: Any) -> None:
        init(self, *args, **kwargs)
        self.carried_in = before.carry_state

    original = cls._participant_entrance
    monkeypatch.setattr(cls, "__init__", started_with_copies)
    monkeypatch.setattr(cls, "_participant_entrance", lambda self, parts: grown.append(parts) or original(self, parts))
    scene = render(project, "s", media)
    app, auth, db = scene._drawing.participants
    assert grown == [app, db]                                                   # the carried one only moves in
    assert scene.is_shown("participant:auth")
    assert scene.on_screen_parts(scene._drawing.messages[0].plate)


@pytest.mark.render
@pytest.mark.slow
def test_highlight_marks_its_targets_and_dims_the_rest(make_project, media: Path) -> None:
    project = load(make_project, {"highlight": ["message2", "participant:db"]}, beats=beats(*[None] * 6))
    scene = render(project, "s", media)
    d = scene._drawing
    marked = scene.theme.color("highlight").lower()
    assert [m.tip.get_fill_color().to_hex().lower() == marked for m in d.messages] == [False, True, False, False, False]
    assert [q[0].get_stroke_color().to_hex().lower() == marked for q in d.participants] == [False, False, True]
    assert [m.tip.get_fill_opacity() < 0.6 for m in d.messages] == [True, False, True, True, True]
    assert d.participants[0][0].get_stroke_opacity() < 0.6 and d.participants[2][0].get_stroke_opacity() == pytest.approx(1.0)
