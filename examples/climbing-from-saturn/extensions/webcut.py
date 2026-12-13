"""``web_cut``: the ``web`` scene without its 0.5 s fade-out, so beat-locked scenes cut straight
into each other on the bar line (the film's scenes are back to back on the score's section lines, 100 frames a
bar)."""
from vidgen.api import scene
from vidgen.scenes.web import Web


@scene("web_cut")
class WebCut(Web):
    outro = 0.0
