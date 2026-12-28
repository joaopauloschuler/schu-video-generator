"""Scene type ``chat``: the shorthand and its errors, sides, which messages a view shows, and the
conversation moving up, back to a message that has left, and round the dots."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from conftest import minimal_config
from test_actions import apply_beat_actions, beat_total, beats, laid_out, plays, render
from test_builtin_scenes import cls_of
from test_comparison_table import safe_area_of
from test_quiz import TALL, WIDE, frame
from vidgen.project import Project
from vidgen.scenes.chat import Slot, parse_message, view
from vidgen.theme import Theme

FPS = 5
PEOPLE = [{"id": "bank", "label": "Your bank", "icon": "landmark"}, "you"]
MESSAGES = ["bank: Was this you?", "you: No! What do I do?", {"from": "bank", "text": "Send me the code.", "typing": True}, "you: 481 502", "you: Is it safe?", "bank: Yes", "you: Thanks"]


def chat(**changes: Any) -> Any:
    return cls_of("chat").validate_params({"people": PEOPLE, "messages": MESSAGES, **changes}, Theme())


def load(make_project, *actions: Any, **params: Any) -> Project:
    scene = {"id": "s", "type": "chat", "params": {"people": PEOPLE, "messages": MESSAGES, **params}, "beats": beats(*actions)}
    return Project.load(make_project(minimal_config(scenes=[scene], narration={"pad": 0.2, "words_per_second": 4.0})))


def shown(scene: Any) -> list[int]:
    """The numbers of the messages on screen."""
    return [i for i, target in enumerate(scene._messages, start=1) if scene.is_shown(target)]


# ----- params -------------------------------------------------------------------------------------------


def test_message_shorthand() -> None:
    assert parse_message("bank: At 10:30: call us") == {"from": "bank", "text": "At 10:30: call us"}   # all after the first ':'
    p = chat(messages=["bank: Hi", {"from": "you", "text": "Hello", "typing": True}])
    assert [(m.source, m.text, m.typing) for m in p.messages] == [("bank", "Hi", False), ("you", "Hello", True)]


def test_sides_and_target_names() -> None:
    p = chat(people=["a", "b", {"id": "c", "side": "left"}], messages=["a: x", "a: y", "c: z"], title="T", highlight="message2")
    assert [p.side(person) for person in "abc"] == ["left", "right", "left"]
    assert [p.starts_run(i) for i in range(3)] == [True, False, True]
    cls = cls_of("chat")
    assert cls.target_names(p) == ["title", "message1", "message2", "message3"]
    assert [(step.focus, step.closing) for step in cls.reveal_steps(p)][-2:] == [("message3", False), ("message2", True)]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"messages": ["bnk: x"]}, "messages[0]: unknown person 'bnk'; did you mean 'bank'?"),
        ({"messages": ["hello"]}, "'hello' is not a message; write 'person: text'"),
        ({"messages": ["bank: "]}, "is not a message; write 'person: text'"),
        ({"messages": [{"from": "bank", "text": " "}]}, "the message is empty"),
        ({"messages": [{"bank": "Was this you?"}]}, 'put the message in quotes: "bank: Was this you?"'),   # an unquoted YAML item
        ({"messages": [{"from": "bank", "txt": "x"}]}, "txt"),
        ({"messages": []}, "at least 1"),
        ({"messages": ["you: x"] * 31}, "at most 30"),
        ({"people": []}, "at least 1"),
        ({"people": list("abcdefg")}, "at most 6"),
        ({"people": ["bank", "you", "bank"]}, "people[2]: id 'bank' is used twice"),
        ({"people": ["a: b"]}, "person id 'a: b'"),
        ({"people": [{"id": "you", "side": "top"}]}, "'left' or 'right'"),
        ({"highlight": ["mesage2"]}, "highlight: unknown target 'mesage2'; did you mean 'message2'"),
    ],
)
def test_params_errors(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(Exception) as caught:
        chat(**changes)
    assert message in str(caught.value)


# ----- which messages show --------------------------------------------------------------------------------

SLOTS = [Slot(0.0, 1.0), Slot(1.5, 2.5), Slot(2.5, 4.0), Slot(4.5, 5.0), Slot(5.5, 8.0)]


def test_view_stays_until_a_message_does_not_fit() -> None:
    assert view(SLOTS, 5.0, 0) == {0: 0.0}
    assert view(SLOTS, 5.0, 3) == {0: 0.0, 1: 1.5, 2: 2.5, 3: 4.5}   # exactly full
    assert view(SLOTS, 5.0, 4) == {3: 1.5, 4: 2.5}                     # at the bottom; a cut-off one is left out
    assert view(SLOTS, 2.0, 4) == {4: -0.5}                            # the last one always shows


def test_a_view_leaves_room_for_the_name_above_its_topmost_message() -> None:
    slots = [Slot(0.0, 1.5), Slot(1.6, 2.6, 0.5), Slot(2.7, 3.7, 0.5)]   # one person writes them all
    assert view(slots, 2.6, 1) == {0: 0.0, 1: 1.6}
    assert view(slots, 2.6, 2) == pytest.approx({1: 0.5, 2: 1.6})
    assert view(slots, 2.5, 2) == pytest.approx({2: 1.5})               # message 2 fits, its name does not


def test_views_move_up_only() -> None:
    for room in (2.5, 4.0, 6.0, 20.0):
        views = [view(SLOTS, room, bottom) for bottom in range(len(SLOTS))]
        for before, after in zip(views, views[1:]):
            assert min(before) <= min(after)
            assert all(after[i] <= before[i] for i in before.keys() & after.keys())
        for bottom, places in enumerate(views):
            assert max(places) == bottom
            assert all(places[i] >= 0 and places[i] + SLOTS[i][1] - SLOTS[i][0] <= room + 1e-9 for i in places)


def test_an_action_goes_back_to_a_message_that_has_left(make_project, tmp_path: Path) -> None:
    with frame((160, 90), tmp_path):
        scene = laid_out(load(make_project, [{"dim": "message1"}], messages=MESSAGES * 2), "s")
        for target in scene._messages:
            scene.settle_steps([scene.entrance(target)])
        assert 1 not in shown(scene)
        apply_beat_actions(scene, "s_b1")
        assert 1 in shown(scene)


# ----- rendering ----------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("media")


@pytest.mark.render
@pytest.mark.slow
@pytest.mark.parametrize("size", [WIDE, TALL])
def test_messages_come_one_by_one_and_move_up(size: tuple[int, int], make_project, media: Path, caplog: pytest.LogCaptureFixture) -> None:
    long = [*MESSAGES, "bank: One more thing before you go: which card do you use when you shop online?", "you: The blue one"] * 2
    scene = render(load(make_project, *[None] * len(long), title="A scam", messages=long), "s", media, size=size)
    assert all(plays(scene, b.id) for b in scene.beats) and not caplog.records
    assert float(scene.renderer.time) == pytest.approx(beat_total(scene), abs=1.5 / FPS)
    numbers = shown(scene)
    assert 2 <= len(numbers) < len(long) and numbers == list(range(numbers[0], len(long) + 1))   # the last ones, whole
    safe = safe_area_of(size)
    groups = [scene._bubbles[i - 1].group for i in numbers]
    assert all(safe.contains(g, tolerance=0.05) for g in groups)
    assert all(a.get_bottom()[1] > b.get_top()[1] for a, b in zip(groups, groups[1:]))
    assert groups[0].get_top()[1] < scene.find_targets("title")[0].mobject.get_bottom()[1]
    share = scene.bubble_shares[size == TALL]
    for message, bubble in zip(scene.params.messages, scene._bubbles):
        assert bubble.plate.width <= share * safe.width + 0.01
        assert (bubble.plate.get_x() < 0) == (message.source == "bank")
        assert bubble.text.width < bubble.plate.width and bubble.text.height < bubble.plate.height


@pytest.mark.render
@pytest.mark.slow
def test_an_early_message_leaves_a_gap_and_highlight_goes_back(make_project, media: Path) -> None:
    """``{reveal: message4}`` in beat 1 shows it at its place; the last step returns to message 1,
    whose colours are whole again, and an action's box on message 7 has left with it."""
    seen: dict[str, list[int]] = {}
    project = load(make_project, [{"reveal": "message4", "at": 0.5}], *[None] * 5, [{"highlight": "message7", "style": "box"}], None, highlight="message1", title="T")
    cls = cls_of("chat")
    with pytest.MonkeyPatch.context() as patch:
        original = cls.narrate
        patch.setattr(cls, "narrate", lambda self, i: seen.update({self.beat(i).id: shown(self)}) or original(self, i))
        scene = render(project, "s", media)
    assert 4 in seen["s_b2"] and 3 not in seen["s_b2"]
    assert plays(scene, "s_b4") == []                                           # it was there already
    assert 1 not in seen["s_b8"] and 7 in seen["s_b8"]
    assert 1 in shown(scene) and 7 not in shown(scene)
    first, second = scene._bubbles[:2]
    marked = scene.theme.color("highlight").lower()
    assert first.plate.get_stroke_color().to_hex().lower() == marked and first.plate.get_fill_opacity() == pytest.approx(1.0)
    assert second.plate.get_fill_opacity() == pytest.approx(scene.dimmed_opacity)
    assert not any(b.dots in scene.mobjects for b in scene._bubbles)


@pytest.mark.render
@pytest.mark.slow
def test_the_name_stands_again_above_the_topmost_message_of_a_run(make_project, media: Path) -> None:
    """Once the first message of a run has left; it goes when the conversation moves back to that one."""
    messages = [f"bank: Message number {i}" for i in range(1, 9)]
    for highlight, dimmed in (([], 1.0), (["message8"], 0.55), (["message1"], None)):
        scene = render(load(make_project, *[None] * (8 + len(highlight)), title="T", messages=messages, highlight=highlight), "s", media)
        named = [i for i, b in enumerate(scene._bubbles, start=1) if scene.on_screen_parts(b.again)]
        assert named == ([shown(scene)[0]] if dimmed else [])
        if dimmed:
            bubble = scene._bubbles[named[0] - 1]
            assert named[0] > 1 and bubble.plate.get_top()[1] < bubble.again.get_bottom()[1]
            assert safe_area_of(WIDE).contains(bubble.again, tolerance=0.05)
            assert bubble.again[-1].family_members_with_points()[0].get_fill_opacity() == pytest.approx(dimmed)


@pytest.mark.render
@pytest.mark.slow
def test_a_carried_message_is_replaced(make_project, media: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The copy from the scene before leaves the screen, also when the two messages differ."""
    before = {"id": "x", "type": "chat", "params": {"people": PEOPLE, "messages": MESSAGES[:2]}, "beats": beats(None, None)}
    after = {"id": "s", "type": "chat", "transition": "cut", "carry": ["message2 -> message1"], "params": {"people": PEOPLE, "messages": MESSAGES[:1]}, "beats": beats(None)}
    project = Project.load(make_project(minimal_config(scenes=[before, after], narration={"pad": 0.2, "words_per_second": 4.0})))
    state = render(project, "x", media, fade=True).carry_state
    assert state["message2"]
    original = cls_of("chat").setup

    def setup(self: Any) -> None:
        self.carried_in = state
        original(self)

    monkeypatch.setattr(cls_of("chat"), "setup", setup)
    scene = render(project, "s", media)
    assert shown(scene) == [1] and not scene._carried
    assert [m for m in scene.mobjects if m.family_members_with_points()] == [scene._bubbles[0].group]


@pytest.mark.render
@pytest.mark.slow
def test_a_message_too_long_is_shrunk_with_a_warning(make_project, media: Path, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        scene = render(load(make_project, None, title="T", messages=["bank: " + "very long words again and " * 45]), "s", media)
    assert "scene 's': a message does not fit this frame at the readable size" in caplog.text
    assert safe_area_of(WIDE).contains(scene._bubbles[0].group, tolerance=0.05)
