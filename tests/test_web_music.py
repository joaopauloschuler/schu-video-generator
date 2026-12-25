"""Built-in music data for ``web`` scenes (Step 347): the analysis, the score's
events, the song time of a scene, the cache and the keys, and ``ctx.music`` on a page.

No music is synthesised here: a project's piece is given its render in the music cache (as the
join would leave it), and music files are short WAVs written by the test."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from vidgen import extensions
from vidgen.errors import VidgenError
from vidgen.project import Project
from vidgen.sfx import RATE, write_wav
from vidgen.studio import parse_music_score
from vidgen.studio.events import score_events, score_facts
from vidgen.web import music as wm

FPS = 10
#: A loop of two bars at 120 BPM (4 s): a kick on every beat, an accented clap, notes with marks, chords.
SCORE = {
    "title": "Test loop", "key": "C major", "tempo": 120, "progression": "I IV", "loop": True,
    "sections": [{"name": "a", "bars": 1}, {"name": "b", "bars": 1}],
    "tracks": {
        "kick": {"instrument": "kick", "steps": "x . x . x . x ."},
        "clap": {"instrument": "clap", "steps": ". . X . . . X ."},
        "cello": {"instrument": "cellos", "steps": "[pizzicato] D3 . [spiccato f] E3 . [sustain p <] (F3 - G3 -) [ff]"},
        "pad": {"instrument": "pad", "play": "chords"},
    },
}


def _click(seconds: float, at: list[float], hz: float = 80.0) -> np.ndarray:
    """Stereo audio of ``seconds`` with a decaying ``hz`` burst at each time of ``at``."""
    x = np.zeros(int(seconds * RATE))
    t = np.arange(int(0.25 * RATE)) / RATE
    burst = 0.5 * np.sin(2 * np.pi * hz * t) * np.exp(-t / 0.05) * np.sin(0.5 * np.pi * np.clip(t / 0.01, 0, 1)) ** 2
    for s in at:
        a = int(s * RATE)
        x[a:a + len(burst)] += burst[: len(x) - a]
    return np.stack([x, x], axis=1).astype(np.float32)


def _project(make_project: Any, music: Any, scenes: list[dict[str, Any]] | None = None, score: dict[str, Any] | None = None,
             seed_piece: bool = True) -> Project:
    """Three silent ``web`` scenes of 2 s (the last with ``music_data``) and ``music``; with a
    score, its render seeded into the music cache (clicks on its kick)."""
    scenes = scenes or [
        {"id": "s1", "type": "web", "duration": 2, "params": {"script": "x.js"}},
        {"id": "s2", "type": "web", "duration": 2, "params": {"script": "x.js"}},
        {"id": "s3", "type": "web", "duration": 2, "params": {"script": "x.js", "music_data": True}},
    ]
    config = {"title": "M", "format": {"width": 160, "height": 90, "fps": FPS}, "preview": {"width": 80, "height": 46, "fps": FPS},
              "transition": "cut", "scenes": scenes}
    if music is not None:
        config["music"] = music
    root = make_project(config)
    (root / "x.js").write_text("export function frame() {}\n", encoding="utf-8")
    if score is not None:
        path = root / "assets" / "music" / "tune.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(score, sort_keys=False), encoding="utf-8")
        if seed_piece:
            from vidgen.music_pieces import piece_key

            cache = root / "build" / "music" / f"piece-{piece_key(path)}.npy"
            cache.parent.mkdir(parents=True, exist_ok=True)
            np.save(cache, _click(4.0, [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5]), allow_pickle=False)
    return Project.load(root)


def _series(data: dict[str, Any], name: str) -> np.ndarray:
    return np.frombuffer(base64.b64decode(data["series"][name]), np.uint8) / 255


def _analysed(audio: np.ndarray, fps: int, frames: int, bands: int = wm.DEFAULT_BANDS) -> dict[str, np.ndarray]:
    """The series of mono ``audio`` from its start, on its own scale."""
    def read(a: int, b: int) -> np.ndarray:
        at = np.arange(a, b)
        return np.where((at >= 0) & (at < len(audio)), audio[np.clip(at, 0, len(audio) - 1)], 0.0)

    measured = wm.measure(read, RATE, fps, 0, frames, bands)
    return wm.scaled(measured, wm.music_scale(measured))


def _times(column: dict[str, Any]) -> np.ndarray:
    return np.frombuffer(base64.b64decode(column["t"]), "<u4") / RATE


# ----- the analysis -------------------------------------------------------------------------------


def test_the_analysis_follows_the_bursts_and_is_deterministic() -> None:
    audio = _click(4.0, [1.0, 2.5]).mean(axis=1)
    series = _analysed(audio, 30, 120, bands=8)
    again = _analysed(audio, 30, 120, bands=8)
    assert all(np.array_equal(series[k], again[k]) for k in series)
    assert series["bands"].shape == (120, 8)
    edges = wm.band_edges(8)
    burst_band = int(np.searchsorted(edges, 80.0)) - 1
    hit = 30   # the frame of the first burst
    assert series["low"][hit] > 0.8 and series["low"][hit - 5] == 0.0
    assert series["level"][hit] > 0.9
    two = (_click(4.0, [1.0]) + _click(4.0, [2.5], hz=3000.0)).mean(axis=1)
    bands = _analysed(two, 30, 120, bands=8)["bands"]
    high_band = int(np.searchsorted(edges, 3000.0)) - 1
    assert bands[hit + 1, burst_band] > 0.9 and bands[hit + 1, high_band] < 0.3
    assert bands[75 + 1, high_band] > 0.9 and bands[75 + 1, burst_band] < 0.5
    onset = series["onset"]
    assert onset[hit - 2:hit + 2].max() > 0.6 and onset[73:78].max() > 0.6 and onset[hit - 10] == 0.0 and onset.max() == pytest.approx(1.0)
    # the release: after the burst the low end falls by at most 20 % of itself per frame
    low = series["low"]
    assert np.all(low[hit + 1:hit + 20] >= 0.8 * low[hit:hit + 19] - 1e-12)


def test_silence_gives_zeros_and_silent_frames_do_not_set_the_scale() -> None:
    silent = _analysed(np.zeros(RATE), 10, 10)
    assert all(not np.any(v) for v in silent.values())
    tone = 0.1 * np.sin(2 * np.pi * 200 * np.arange(2 * RATE) / RATE)
    alone = _analysed(tone, 10, 18)
    padded = _analysed(np.concatenate([tone, np.zeros(8 * RATE)]), 10, 100)
    assert padded["level"][10] == pytest.approx(alone["level"][10], abs=0.01) and padded["level"][10] > 0.95


def test_a_band_narrower_than_a_bin_reads_the_nearest_bin() -> None:
    series = _analysed(_click(2.0, [0.5]).mean(axis=1), 10, 20, bands=64)
    assert series["bands"].shape == (20, 64) and np.all(np.isfinite(series["bands"]))


def test_pcm16_rounds_as_the_wav_writer() -> None:
    x = np.array([[0.5, -1.2], [1e-6, 0.25]])
    assert np.array_equal(wm.pcm16(x) * 32768, np.clip(np.round(x * 32767), -32768, 32767))


def test_the_settings_and_their_errors() -> None:
    assert wm.music_settings(True) == wm.MusicDataSettings() and wm.music_settings(False) is None
    assert wm.music_settings({"bands": 32}).bands == 32
    with pytest.raises(ValueError, match="less than or equal to 64"):
        wm.music_settings({"bands": 65})
    with pytest.raises(ValueError, match="Extra inputs"):
        wm.music_settings({"band": 8})


# ----- the score's events -------------------------------------------------------------------------


def test_score_events_name_hits_notes_dynamics_strokes_slurs_and_chords() -> None:
    score = parse_music_score(SCORE)
    events = score_events(score)
    kicks = events["kick"]
    assert [e.time for e in kicks] == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5]
    assert all(e.pitches == () and e.instrument == "kick" for e in kicks)
    assert [e.gain for e in events["clap"]][:2] == [1.5, 1.5]
    cello = events["cello"]
    assert [(e.time, e.pitches, e.stroke) for e in cello[:2]] == [(0.0, (50,), "pizzicato"), (0.5, (52,), "spiccato")]
    assert cello[1].dynamic == pytest.approx(4.0)   # f
    held, slurred = cello[2], cello[3]
    assert (held.time, held.duration, held.pitches, held.slur, held.stroke) == (1.0, 0.5, (53,), False, "sustain")
    assert (slurred.time, slurred.duration, slurred.pitches, slurred.slur) == (1.5, 0.5, (55,), True)
    assert held.dynamic < slurred.dynamic < slurred.dynamic_end   # p < ... ff
    pad = events["pad"]
    assert [(e.time, e.duration) for e in pad] == [(0.0, 2.0), (2.0, 2.0)] and len(pad[0].pitches) >= 3
    facts = score_facts(score)
    assert facts["bar"] == 2.0 and facts["loop"] and [s["name"] for s in facts["sections"]] == ["a", "b"]


def test_the_film_layout_of_holds_across_sections_is_kept() -> None:
    data = {**SCORE, "loop": False, "tracks": {"lead": {"instrument": "soft_lead", "steps": "C4 - - -", "sections": {"b": {"steps": "- - E4 ."}}}}}
    lead = score_events(parse_music_score(data))["lead"]
    assert [(e.time, e.duration) for e in lead] == [(0.0, 3.0), (3.0, 0.5)]


# ----- a project's music data ----------------------------------------------------------------------


def test_a_music_file_gives_analysis_no_events_and_the_scenes_song_time(make_project: Any) -> None:
    project = _project(make_project, {"source": "assets/song.wav", "start": 1.5, "loop": False, "fade_in": 0, "fade_out": 0})
    write_wav(project.root / "assets" / "song.wav", _click(10.0, [2.0, 3.0, 5.5]))
    with extensions.project_session(project):
        data = wm.scene_music(project, "s3", FPS, wm.MusicDataSettings())
    assert data["first"] == 40 and data["start"] == 4.0 and data["t0"] == pytest.approx(5.5)   # 1.5 s into the file + 4 s
    assert data["source"]["kind"] == "file" and data["score"] is None
    level = _series(data, "level")
    assert data["from"] == 0 and len(level) == data["to"] - data["from"]
    # the burst at 5.5 s into the file is heard at video 4.0 s = frame 40, the start of s3
    assert level[40] > 0.9 and level[35] < 0.5
    with pytest.raises(VidgenError, match="only a score file has tracks"):
        with extensions.project_session(project):
            wm.scene_music(project, "s3", FPS, wm.MusicDataSettings(tracks=["kick"]))


def test_a_fade_and_a_scene_level_are_heard_but_the_volume_is_not(make_project: Any) -> None:
    levels = {}
    quiet = [{"id": sid, "type": "web", "duration": 2, "music": {"volume": -12}, "params": {"script": "x.js", "music_data": True}} for sid in ("s1", "s2", "s3")]
    for name, cue, scenes in (("plain", {"fade_out": 0}, None), ("faded", {"fade_out": 3}, None), ("volume", {"fade_out": 0, "volume": -9}, None),
                              ("quiet", {"fade_out": 0}, quiet)):
        project = _project(make_project, {"source": "assets/song.wav", "loop": False, "fade_in": 0, **cue}, scenes)
        write_wav(project.root / "assets" / "song.wav", _click(6.0, [0.5 + k for k in range(6)]))
        with extensions.project_session(project):
            levels[name] = _series(wm.scene_music_data(project, "s3", FPS), "level")
        (project.root / "video.yaml").unlink()
    assert levels["plain"][55] > levels["faded"][55] + 0.1   # the last burst, inside the fade
    assert np.array_equal(levels["plain"], levels["volume"])
    assert levels["plain"][55] == pytest.approx(levels["quiet"][55] + 12 / wm.LEVEL_RANGE_DB, abs=0.02)


def test_a_looping_score_repeats_its_events_in_song_time(make_project: Any) -> None:
    project = _project(make_project, {"source": "tune", "start": 1.0, "fade_in": 0, "fade_out": 0}, score=SCORE)
    with extensions.project_session(project):
        data = wm.scene_music(project, "s3", FPS, wm.MusicDataSettings(tracks=["kick", "cello"]))
    assert data["t0"] == pytest.approx(5.0)   # 1 s into the loop + 4 s of video: song time goes on counting
    assert data["source"] == {"kind": "score", "label": "tune", "loop": True}
    score = data["score"]
    assert list(score["tracks"]) == ["kick", "cello"] and score["seconds"] == 4.0 and score["file"] == "tune.yaml"
    kicks = _times(score["tracks"]["kick"])
    assert np.allclose(np.diff(kicks), 0.5) and kicks[0] <= 1.0 and kicks[-1] == 15.5   # 5 s past the scene's end is song 12 s: to the end of that pass
    cello = score["tracks"]["cello"]
    assert cello["strokes"] == ["pizzicato", "spiccato", "sustain"] and "l" in cello and "v" in cello
    with pytest.raises(VidgenError, match="did you mean 'kick'"):
        with extensions.project_session(project):
            wm.scene_music(project, "s3", FPS, wm.MusicDataSettings(tracks=["kik"]))


def test_t0_can_be_given_and_a_scene_outside_the_music_counts_video_time(make_project: Any) -> None:
    project = _project(make_project, {"source": "tune", "from": "s1", "to": "s2", "fade_in": 0, "fade_out": 0}, score=SCORE)
    with extensions.project_session(project):
        outside = wm.scene_music(project, "s3", FPS, wm.MusicDataSettings())
        given = wm.scene_music(project, "s3", FPS, wm.MusicDataSettings(t0=12.5))
    assert outside["source"] is None and outside["score"] is None and outside["t0"] == 4.0
    assert given["t0"] == 12.5 and given["first"] == outside["first"]


def test_the_data_is_cached_and_its_key_follows_the_score(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(make_project, {"source": "tune", "fade_in": 0, "fade_out": 0}, score=SCORE)
    made: list[int] = []
    real = wm._measure_scene
    monkeypatch.setattr(wm, "_measure_scene", lambda *a: made.append(1) or real(*a))
    with extensions.project_session(project):
        key = wm.music_data_key(project, FPS)
        first = wm.scene_music_data(project, "s3", FPS)
        assert wm.scene_music_data(project, "s3", FPS) == first and made == [1]
        assert len(list((project.build_dir / "music").glob("music-data-*.json"))) == 1
        assert wm.scene_music_data(project, "s2", FPS) != first and made == [1, 1]
        assert wm.music_data_key(project, FPS, 8) != key and wm.music_data_key(project, 30) != key
        path = project.root / "assets" / "music" / "tune.yaml"
        path.write_text(path.read_text(encoding="utf-8").replace("x . x . x . x .", "x x x . x . x ."), encoding="utf-8")
        assert wm.music_data_key(project, FPS) != key


def test_the_music_is_taken_from_the_music_cache_not_synthesised(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    import vidgen.studio

    project = _project(make_project, {"source": "tune", "fade_in": 0, "fade_out": 0}, score=SCORE)
    monkeypatch.setattr(vidgen.studio, "render_music_score", lambda *a, **k: pytest.fail("the music was synthesised"))
    with extensions.project_session(project):
        data = wm.scene_music_data(project, "s3", FPS)
    assert (data["from"], data["to"]) == (0, 11 * FPS) and data["cue"]["score"] == "assets/music/tune.yaml"


def test_a_video_without_music_is_refused(make_project: Any) -> None:
    from vidgen.cli import check_project

    project = _project(make_project, None)
    with extensions.project_session(project):
        assert any("scenes[2].params.music_data: the video plays no music" in line for line in check_project(project))
        with pytest.raises(VidgenError, match="the video plays no music"):
            wm.scene_music_data(project, "s3", FPS)


# ----- keys ----------------------------------------------------------------------------------------


def test_only_scenes_with_music_data_get_a_music_key(make_project: Any) -> None:
    from vidgen.render.fingerprint import fingerprint_inputs
    from vidgen.web.clip import clip_inputs
    from vidgen.web.entry import entry_of

    project = _project(make_project, {"source": "tune", "fade_in": 0, "fade_out": 0}, score=SCORE)
    with extensions.project_session(project):
        assert "music" not in fingerprint_inputs(project, "s1")["web"]
        key = fingerprint_inputs(project, "s3")["web"]["music"]
        assert key == wm.music_data_key(project, FPS)
        entry = entry_of({"script": "x.js"})
        plain = clip_inputs(project.root, entry, scene_id="s1", size=(160, 90), fps=FPS, frames=20)
        assert "music" not in plain
        data = wm.scene_music(project, "s3", FPS, wm.MusicDataSettings())
        with_music = clip_inputs(project.root, entry, scene_id="s3", size=(160, 90), fps=FPS, frames=20, music=data)
        assert with_music["music"] == {"data": wm.payload_digest(data), "helper": wm.helper_digest()}


def test_preparing_makes_only_the_scenes_with_music_data(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(make_project, {"source": "tune", "fade_in": 0, "fade_out": 0}, score=SCORE)
    asked: list[tuple[str, int]] = []
    monkeypatch.setattr(wm, "scene_music_data", lambda p, scene_id, fps, bands, placed: asked.append((scene_id, bands)))
    with extensions.project_session(project):
        wm.prepare_music_data(project, False, ["s1", "s2"])
        assert asked == []
        wm.prepare_music_data(project, True, ["s1", "s3"])
        assert asked == [("s3", wm.DEFAULT_BANDS)]


# ----- edits elsewhere in the video --------------------------------------------------------------------


def _scene(scene_id: str, seconds: float, **extra: Any) -> dict[str, Any]:
    return {"id": scene_id, "type": "web", "duration": seconds, "params": {"script": "x.js", "music_data": True}, **extra}


def _digests(make_project: Any, cue: dict[str, Any] | None = None, lengths: tuple[float, float, float] = (2, 2, 4),
             score: dict[str, Any] = SCORE, middle: dict[str, Any] | None = None) -> dict[str, str]:
    """The payload digest of each scene of a video playing the looping test score."""
    scenes = [_scene("s1", lengths[0]), _scene("s2", lengths[1], **(middle or {})), _scene("s3", lengths[2])]
    project = _project(make_project, {"source": "tune", "volume": -5, "fade_in": 0, "fade_out": 3, **(cue or {})}, scenes, score)
    try:
        with extensions.project_session(project):
            return {sid: wm.payload_digest(wm.scene_music(project, sid, FPS, wm.MusicDataSettings())) for sid in ("s1", "s2", "s3")}
    finally:
        (project.root / "video.yaml").unlink()


def _changed(before: dict[str, str], after: dict[str, str]) -> set[str]:
    return {sid for sid in before if before[sid] != after[sid]}


def test_an_edit_changes_only_the_payloads_of_the_scenes_that_hear_it(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wm, "PAGE_MARGIN_SECONDS", 1.0)   # less to measure
    before = _digests(make_project)
    assert _changed(before, _digests(make_project, {"volume": -7})) == set()
    assert _changed(before, _digests(make_project, {"fade_out": 1})) == {"s3"}
    assert _changed(before, _digests(make_project, {"fade_out": 5})) == {"s2", "s3"}   # the fade starts in s2
    assert _changed(before, _digests(make_project, lengths=(2, 2, 5))) == {"s3"}
    assert _changed(before, _digests(make_project, middle={"music": {"volume": 6}})) == {"s2"}


def test_an_edit_every_scene_hears_changes_every_payload(make_project: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wm, "PAGE_MARGIN_SECONDS", 1.0)
    before = _digests(make_project)
    everywhere = {"s1", "s2", "s3"}
    assert _changed(before, _digests(make_project, lengths=(3, 2, 4))) == everywhere
    assert _changed(before, _digests(make_project, middle={"music": {"volume": -6}})) == everywhere   # its ramps are in s1 and s3
    assert _changed(before, _digests(make_project, {"start": 0.5})) == everywhere
    assert _changed(before, _digests(make_project, {"loop": False})) == everywhere
    louder = {**SCORE, "tracks": {**SCORE["tracks"], "kick": {"instrument": "kick", "steps": "x . x . X . x ."}}}
    assert _changed(before, _digests(make_project, score=louder)) == everywhere


def test_narration_changes_the_payloads_it_ducks(make_project: Any) -> None:
    said = {"duration": None, "beats": [{"id": "b", "text": "Two words"}]}
    level = _digests(make_project, {"duck": False}, middle=said)
    assert _changed(level, _digests(make_project, {"duck": {"attack": 0, "release": 0}}, middle=said)) == {"s2"}
    assert {"s1", "s2"} <= _changed(level, _digests(make_project, {"duck": {"attack": 0.4}}, middle=said))   # it goes down before the speech


def test_a_given_t0_past_the_scene_still_has_the_loops_events(make_project: Any) -> None:
    project = _project(make_project, {"source": "tune", "fade_in": 0, "fade_out": 0}, score=SCORE)
    with extensions.project_session(project):
        data = wm.scene_music(project, "s3", FPS, wm.MusicDataSettings(tracks=["kick"], t0=41.0))
    assert _times(data["score"]["tracks"]["kick"])[-1] == 51.5   # song 41 s + the 2 s scene + 5 s is in the pass ending at 52 s


def test_the_song_plays_on_after_the_scene_at_its_last_gain(make_project: Any) -> None:
    """The margin after the scene reads neither the cue's end nor the video's."""
    scenes = [_scene("s1", 2), _scene("s2", 2)]
    project = _project(make_project, {"source": "tune", "fade_in": 0, "fade_out": 0, "to": "s1"}, scenes, SCORE)
    with extensions.project_session(project):
        ended = _series(wm.scene_music(project, "s1", FPS, wm.MusicDataSettings()), "level")
        silent = _series(wm.scene_music(project, "s2", FPS, wm.MusicDataSettings()), "level")
    assert len(ended) == 7 * FPS and ended[45] > 0.9 and not silent.any()


def test_the_key_follows_what_ducks_and_places_the_music(make_project: Any) -> None:
    clip = {"id": "c", "type": "video_clip", "params": {"path": "assets/clip.mp4"}}
    keys = set()
    for params, data in (({}, b"a"), ({"mute": True}, b"a"), ({}, b"longer")):
        project = _project(make_project, {"source": "tune"}, [_scene("s1", 2), {**clip, "params": {**clip["params"], **params}, "duration": 2}], SCORE)
        (project.root / "assets" / "clip.mp4").write_bytes(data)
        with extensions.project_session(project):
            keys.add(json.dumps(wm._planning_inputs(project)))
        (project.root / "video.yaml").unlink()
    assert len(keys) == 3


def _tone(seconds: float, hz: float) -> np.ndarray:
    x = 0.3 * np.sin(2 * np.pi * hz * np.arange(int(seconds * RATE)) / RATE) * np.linspace(0.05, 1, int(seconds * RATE))
    return np.stack([x, x], axis=1).astype(np.float32)


@pytest.mark.parametrize("themes", [False, True])
def test_a_scene_reads_its_own_music_while_the_one_before_still_sounds(make_project: Any, themes: bool) -> None:
    """Two cues overlap in a crossfade transition, two themes in their own cross-fade: the quiet one before sets no scale."""
    names = ("a", "b")
    songs = [{"source": f"assets/{n}.wav", "volume": v} for n, v in zip(names, (-20, 0))]
    if themes:
        extra: dict[str, Any] = {"score": {"themes": dict(zip(names, songs)), "crossfade": 1}}
    else:
        extra = {"transition": "crossfade", "music": [{**songs[0], "to": "s1", "fade_out": 0}, {**songs[1], "from": "s2", "fade_in": 0}]}
    scenes = [_scene(sid, 2, **({"music": {"theme": n}} if themes else {})) for sid, n in zip(("s1", "s2"), names)]
    root = make_project({"title": "M", "format": {"width": 160, "height": 90, "fps": FPS}, "transition": "cut", "scenes": scenes, **extra})
    for name, hz in zip(names, (200, 900)):
        write_wav(root / "assets" / f"{name}.wav", _tone(8.0, hz))
    project = Project.load(root)
    with extensions.project_session(project):
        data = wm.scene_music_data(project, "s2", FPS)
        begun = data["start"] - data["cue"]["start"]
    assert "b.wav" in data["cue"]["label"] and begun == pytest.approx(0.5 if themes else 0.0)
    assert _series(data, "level")[data["first"] - data["from"] + 10] < 0.9   # the song's start is its quiet part


def test_the_key_follows_a_themes_file_and_the_narration_under_a_swell(make_project: Any) -> None:
    scenes = [_scene("s1", 2, music={"theme": "a"}), {**_scene("s2", 2), "duration": None, "beats": [{"id": "b", "text": "Two words"}]}]
    root = make_project({"title": "M", "transition": "cut", "scenes": scenes,
                         "score": {"themes": {"a": "assets/a.wav"}, "duck": {"depth": 0, "swell": 6}}})
    path = root / "assets" / "a.wav"
    write_wav(path, _click(1.0, [0.5]))
    project = Project.load(root)
    with extensions.project_session(project):
        key = wm.music_data_key(project, FPS)
        assert list(wm.music_inputs(project, FPS)["speech"]) == ["b"]
        write_wav(path, _click(2.0, [0.5]))
        assert wm.music_data_key(project, FPS) != key


# ----- the page --------------------------------------------------------------------------------------


PAGE = """
const out = {};
export function load(ctx) {
  const m = ctx.music;
  out.load = {t0: m.t0, first: m.first, bands: m.bandCount, tracks: Object.keys(m.tracks), kind: m.tracks.kick.kind,
              section: m.section(m.t0).name, score: m.score.file, kicks: m.hits('kick', 0, 4).length, all: m.hits().length,
              notes: m.notes('cello', 0, 4).map((e) => [e.time, e.pitch, e.stroke, e.slur]), now: m.now(),
              last: m.last('kick', 5.2).time, sounding: m.sounding('cello', 1.7).map((e) => e.pitch),
              pulse: [m.pulse('kick', 0.1, 5.0), m.pulse('kick', 0.1, 5.1)], level: m.level(), band: m.band(0)};
  try { m.hits('nope'); } catch (e) { out.error = e.message; }
  window.__out = out;
}
export function frame(t, ctx) {
  (out.frames = out.frames || []).push([t, ctx.music.now(), ctx.music.time(t), ctx.music.level()]);
  const g = ctx.canvas.getContext('2d');
  const v = Math.round(ctx.music.low() * 255);
  g.fillStyle = `rgb(${v}, 0, 0)`; g.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);
}
"""


@pytest.mark.slow
@pytest.mark.render
def test_the_page_reads_ctx_music(make_project: Any) -> None:
    from vidgen.browser import chromium
    from vidgen.web.entry import entry_of
    from vidgen.web.page import WebPage

    pytest.importorskip("playwright.sync_api")
    if chromium.missing_dependency() is not None:
        pytest.skip("Chromium for Playwright is not available")
    project = _project(make_project, {"source": "tune", "start": 1.0, "fade_in": 0, "fade_out": 0}, score=SCORE)
    (project.root / "x.js").write_text(PAGE, encoding="utf-8")
    with extensions.project_session(project):
        data = wm.scene_music(project, "s3", FPS, wm.MusicDataSettings())
    low = _series(data, "low")
    with WebPage(project.root, entry_of({"script": "x.js"}), scene_id="s3", size=(32, 18), fps=FPS, frames=20, music=data) as page:
        pixels = [page.frame(n) for n in (0, 5)]
        out = page._page.evaluate("window.__out")
    loaded = out["load"]
    assert loaded["t0"] == pytest.approx(5.0) and loaded["first"] == 40 and loaded["bands"] == 16
    assert loaded["tracks"] == ["kick", "clap", "cello", "pad"] and loaded["kind"] == "drum" and loaded["score"] == "tune.yaml"
    assert loaded["section"] == "a" and loaded["kicks"] == 8 and loaded["now"] == pytest.approx(5.0)
    assert loaded["notes"][:2] == [[0, 50, "pizzicato", False], [0.5, 52, "spiccato", False]] and loaded["notes"][3][3] is True
    assert loaded["last"] == 5.0 and loaded["sounding"] == [55]
    assert loaded["pulse"][0] == pytest.approx(1.0) and loaded["pulse"][1] == pytest.approx(np.exp(-1.0), rel=1e-3)
    assert "no track 'nope'" in out["error"] and loaded["all"] > loaded["kicks"]
    assert loaded["level"] == pytest.approx(_series(data, "level")[40 - data["from"]], abs=1e-6)
    t, now, at, _ = out["frames"][1]
    assert t == 0.5 and now == pytest.approx(5.5) and at == pytest.approx(5.5)
    for n, picture in zip((0, 5), pixels):
        assert abs(int(picture[0, 0, 0]) - round(low[40 + n - data["from"]] * 255)) <= 1
