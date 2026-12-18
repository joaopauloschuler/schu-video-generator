"""Morning Drive: The Long Dawn: writes the score, ../assets/music/morning_F.yaml (the score's working name
is draft F). 52 bars at 69.2307692 BPM (half time of 138.46) = 180.27 s.
Usage: python compose.py [OUT]  (from any folder; it overwrites the score, or writes OUT if given)

A meditation piece: a G drone on a flute organ, sub and slow pad, a 16-voice choir breathing mm to ooh, a
women's chant, cellos and very quiet strings; it opens into G major at the end. Helpers are imported from
compose_helpers.py. Needs only PyYAML (it comes with vidgen). After changing the score, measure the
pictures' music sync again with ../tools/sync_make.py (see the README)."""
from pathlib import Path

from compose_helpers import E, HOLD, hold_chords, line, motif, out_path, roots, write_score

OUT = Path(__file__).resolve().parent.parent / "assets" / "music" / "morning_F.yaml"

FF = dict(dawn="Gm Gm Gm Gm Cm Cm Cm Cm Gm Gm Gm Gm", chant="Eb Eb Eb Eb Bb Bb Bb Bb Cm Cm Cm Cm D D D D",
          deep="Gm Gm Gm Gm Eb Eb Eb Eb Cm Cm D D", light="Eb Eb Eb Eb Cm Cm D D G G G G")
REV = dict(size=4.0, mix=0.4, tone=2600, predelay=0.04)


def make_F():
    P = {k: v.split() for k, v in FF.items()}
    S = list(P)
    T = {}
    T["drone"] = dict(instrument="organ", octave=2, settings=dict(registration="flute", tone=1200, attack=4, ring=2.0, chorus=0.3),
                      volume=-12, reverb=REV, steps=E, sections={s: dict(steps=[line("G", "R - - - - - - - - - - - - - - -", 43)] * len(P[s]))
                                                               for s in S if s != "chant"})
    T["sub"] = dict(instrument="sub", volume=-4, steps=E, sections={s: dict(steps=roots(P[s], 31)) for s in S})
    T["pad"] = dict(instrument="pad", play="chords", settings=dict(tone=1300, air=0.06, sub=0.15, attack=2, release=3, fade=3, swell=2),
                    volume=-9, width=1.4, sections=dict(dawn=dict(volume=[[0, -13], [12, -9]]), light=dict(volume=[[0, -9], [12, -16]])))
    C = dict(voices="mixed", singers=16, brightness=0.18, breath=1.0, vibrato=5, detune=12, ring=2.5, attack=3.0)
    T["choir"] = dict(instrument="choir", octave=3, settings=dict(C, vowel="mm", morph="ooh"), volume=-3, width=1.5,
                      reverb=dict(size=6.0, mix=0.55, tone=2300, predelay=0.06), steps=E,
                      sections={s: dict(steps=hold_chords(P[s])) for s in S})
    T["choir"]["sections"]["dawn"]["volume"] = [[0, -10], [12, -4]]
    T["choir"]["sections"]["light"]["volume"] = [[0, -3], [8, -1], [12, -8]]
    T["choir_aah"] = dict(instrument="choir", octave=3, settings=dict(C, vowel="aah", brightness=0.28, attack=2.5), volume=-9, width=1.5,
                          reverb=dict(size=6.0, mix=0.55, tone=2600, predelay=0.06), only=["light"], steps=E,
                          sections=dict(light=dict(steps=hold_chords(P["light"]), volume=[[0, -14], [8, -7], [12, -14]])))
    chant = {s: [motif(c, HOLD.replace("R", t), drop=12) if t != "." else E for c, t in zip(P[s], pat.split())]
             for s, pat in dict(chant="5 3 2 R . . . . 5 3 2 R 2 . R .", light=". . . . 5 . 3 . 5 3 R .").items()}
    T["chant"] = dict(instrument="choir", settings=dict(C, voices="women", singers=10, vowel="ooh", attack=1.2, brightness=0.15),
                      volume=-7, reverb=dict(size=6.0, mix=0.5, tone=2300, predelay=0.06), steps=E,
                      sections={s: dict(steps=v) for s, v in chant.items()})
    T["cello"] = dict(instrument="cellos", settings=dict(stroke="sustain", attack=1.5), volume=-10, reverb=REV, steps=E,
                      sections=dict(deep=dict(steps=roots(P["deep"], 43)), light=dict(steps=roots(P["light"], 43), volume=[[0, -10], [12, -18]])))
    T["strings"] = dict(instrument="supersaw", play="chords", settings=dict(tone=1800, fade=2.5, detune=18, attack=2, release=3),
                        volume=-17, width=1.4, lowpass=1300, only=["deep", "light"])
    return P, T, "A distinct meditation piece: a G drone on a flute organ, sub and slow pad, a 16-voice choir breathing mm to ooh, a women's chant, cellos; it opens into G major at the end."


if __name__ == "__main__":
    P, T, desc = make_F()
    write_score(out_path(OUT), P, T, title="Morning Drive v2 First Light, draft F (slow)", description=desc, seed=65)
