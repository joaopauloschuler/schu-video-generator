"""examples/ltx-on-colab-blue-hour (Step 451, joins Step 462): the 59.67 s no-guide LTX film "Blue
Hour" as a vidgen project, text only. The shots project validates and plans (every shot blocked until
its panels, starting picture or earlier take exist); film.yaml loads and lacks only the takes: s3, s6,
s7 and s9 join by 9 frames (continues: true), s1 and s4 from one picture. No GPU, no render."""

from __future__ import annotations

from pathlib import Path

import yaml

from vidgen.cli import validate_all
from vidgen.project import Project
from vidgen.studio import load_music_score
from vidgen.videogen.models import Catalog
from vidgen.videogen.shots import project_shots

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "ltx-on-colab-blue-hour"
FILES = [".gitignore", "README.md", "assets/music/dusk_city.yaml", "film.yaml", "video.yaml"]
#: The clips in film order: (shot, film seconds); the first clip of each scene starts from a drawn picture.
FILM = [("s1_c1", 4.0), ("s1_c2", 4.0), ("s2_c1", 4.0), ("s3_c1", 3.708333), ("s3_c2", 4.333333), ("s4_c1", 4.0), ("s4_c2", 4.0),
        ("s5_c1", 3.5), ("s6_c1", 3.708333), ("s6_c2", 4.333333), ("s7_c1", 3.708333), ("s7_c2", 4.333333), ("s8_c1", 4.0),
        ("s9_c1", 3.708333), ("s9_c2", 4.333333)]
#: The second clips that continue the first clip's last 9 frames; s1_c2 and s4_c2 change the camera move
#: and continue from one picture.
NINE_FRAMES = {"s3_c2", "s6_c2", "s7_c2", "s9_c2"}
#: The film's sheet prompt (city-walk's hand-made sheet), which the four subjects' words rebuild.
SHEET_PROMPT = (
    "Reference sheet: top left, a slim young East Asian woman with straight shoulder-length dark brown hair, wearing a white sleeveless "
    "top, black high-waisted shorts and black high heels, carrying a black handbag, walking across a stone plaza in a futuristic city; "
    "top right, the same woman seen from behind; bottom left, the same woman's face; bottom right, the futuristic city street. Generated video: ")


def test_the_example_is_text_only() -> None:
    files = sorted(p.relative_to(EXAMPLE).as_posix() for p in EXAMPLE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert files == FILES
    ignored = (EXAMPLE / ".gitignore").read_text(encoding="utf-8").split()
    assert {"build/", "output/", "starts/", "sheets/", "takes/", "*.mp4"} <= set(ignored)


def test_the_shots_validate_and_wait_for_their_pictures() -> None:
    project = Project.load(EXAMPLE)
    problems, _ = validate_all(project, keep_going=True)
    assert not problems, problems
    shots = project_shots(project, Catalog((), 0.0, "cache"))
    assert [s.id for s in shots] == [shot for shot, _ in FILM]
    for shot in shots:
        spec = shot.spec
        assert not shot.problems and spec.guide_source is None and spec.place is False and (spec.size, spec.duration) == ("768x448", 4)
        assert spec.subjects == ["woman", "woman_back", "woman_face", "street"] and shot.prompt.startswith(SHEET_PROMPT)
        assert any("sheet panels not ready" in b for b in shot.blocked)
        if shot.id.endswith("_c1"):
            assert spec.first_frame == "drawn" and spec.first_frame_seed is not None and any("is not drawn yet" in b for b in shot.blocked)
        else:
            assert spec.first_frame == f"last_of:{shot.id[:-1]}1" and any("has no take yet" in b for b in shot.blocked)
            assert spec.continue_frames == (9 if shot.id in NINE_FRAMES else None)


def test_the_film_lacks_only_the_takes() -> None:
    project = Project.load(EXAMPLE / "film.yaml")
    problems, _ = validate_all(project, keep_going=True)
    assert [(p.location, p.message.split(" (looked")[0]) for p in problems] == [
        (f"scenes[{k}].params.path", f"file not found: takes/{shot}/1.mp4") for k, (shot, _) in enumerate(FILM)]
    scenes = project.config.scenes
    assert [(s.id, s.duration) for s in scenes] == FILM and round(sum(s.duration for s in scenes), 3) == 59.667
    for scene, previous, following in zip(scenes, [None, *scenes], [*scenes[1:], None]):
        params = scene.params
        if scene.id in NINE_FRAMES or (following is not None and following.id in NINE_FRAMES):
            # vidgen sets the trims and match_previous from the take's record, which no take has yet
            assert "trim" not in params and "match_previous" not in params
            assert params.get("continues", False) == (scene.id in NINE_FRAMES)
            continue
        continues = previous is not None and previous.id[:2] == scene.id[:2]
        assert params.get("match_previous", False) == continues and "continues" not in params
        start = 0.041667 if continues else 0   # a one-picture continuation drops its frame 0, a copy of the clip before's last frame
        assert params["trim"] == [start, round(start + scene.duration, 6)]
    raw = yaml.safe_load((EXAMPLE / "film.yaml").read_text(encoding="utf-8"))
    first, last = raw["scenes"][0]["params"], raw["scenes"][-1]["params"]
    assert first["title"] == "Blue Hour" and first["title_over"] == {"start": 0.6, "end": 3.4, "fade": 0.7}
    assert last["fade_out"] == 1.75 and raw["music"]["source"] == "dusk_city"
    assert load_music_score(EXAMPLE / "assets" / "music" / "dusk_city.yaml").seconds >= 59.667
