"""Writes assets/soundtrack.wav, every sound of the film but the voices: `python assets/make_sound.py`."""
import json
from pathlib import Path

from vidgen.api import SoundTrack, band_noise, film_timings, synthesize
from vidgen.project import Project

project = Path(__file__).resolve().parent.parent
cues = json.loads((project / "extensions" / "cues.json").read_text(encoding="utf-8"))
film = film_timings(Project.load(project))
lines = {beat["id"]: beat for scene in film["scenes"] for beat in scene["beats"]}

track = SoundTrack(film["duration"])
track.put(0, band_noise(film["duration"], 120, 700), gain=0.01)    # quiet air under everything
track.put(cues["land"], synthesize("thud"), db=-6)                 # more sounds: `vidgen list-sfx`
track.put(lines["last"]["speech"][1], synthesize("pop"), db=-6)    # where the line with `id: last` ends
track.save(project / "assets" / "soundtrack.wav", ceiling=-1)
