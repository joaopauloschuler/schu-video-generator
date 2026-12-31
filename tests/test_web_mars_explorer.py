"""The Mars Explorer film must seek directly into a moving rover shot."""

from pathlib import Path

import numpy as np
import pytest
import yaml

from vidgen.web.entry import entry_of
from vidgen.web.page import WebPage

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "mars-explorer"


@pytest.mark.render
@pytest.mark.slow
def test_mars_explorer_seeks(needs_chromium: None) -> None:
    config = yaml.safe_load((EXAMPLE / "video.yaml").read_text(encoding="utf-8"))
    scene, = config["scenes"]
    frames = round(5 * scene["duration"])
    with WebPage(EXAMPLE, entry_of(scene["params"]), scene_id=scene["id"],
                 size=(192, 108), fps=5, frames=frames, baked=False) as page:
        close = page.frame(frames - 1)
        wide = page.frame(frames - 14)
        assert np.array_equal(close, page.frame(frames - 1))
        assert not page.missing and not page.refused
        for module in ("planet-engine", "planet-surface", "planet-flight", "planet-rover"):
            assert f"__vidgen__/modules/{module}.js" in page.loaded
    assert not np.array_equal(close, wide)
    assert close[:, :, 0].mean() > close[:, :, 2].mean()
