"""Morning Drive: Twin Dawn: writes the score, ../assets/music/morning_G.yaml (the score's working name
is draft G). 52 bars at 69.2307692 BPM (half time of 138.46) = 180.27 s, G minor.
Usage: python compose.py [OUT]  (from any folder; it overwrites the score, or writes OUT if given)

A choir meditation: the choir carries harmony and melody: a basses' hum drone on G2, a mixed choir holding the
chords (mm -> ooh), call-and-response between men and women, a one-bar canon of overlapping sighs, and an 'aah'
opening to G major. Support is a quiet sub only. Helpers are imported from compose_helpers.py. Needs only
PyYAML (it comes with vidgen)."""
from pathlib import Path

from compose_helpers import E, SLOW, hold_chords, motif, out_path, roots, write_score

OUT = Path(__file__).resolve().parent.parent / "assets" / "music" / "morning_G.yaml"

GG = dict(hum="Gm Gm Gm Gm F F Eb Eb Gm Gm Gm Gm",
          call="Eb Eb Eb Eb Bb Bb F F Cm Cm Cm Cm Dsus4 Dsus4 D D",
          canon="Gm Gm Eb Eb Bb Bb F F Cm Cm D D",
          light="Eb Eb Cm Cm Gm Gm Dsus4 D G G G G")
HALL = dict(size=6.0, mix=0.55, tone=2300, predelay=0.06)
C = dict(singers=16, brightness=0.15, breath=1.0, vibrato=5, detune=12, ring=2.5, attack=3.0)
A, B = SLOW                                            # sigh 5-3-2 over one bar, root the next


def sing(prog, pat, drop):
    """pat: one token per bar, a = sigh, b = resolve, . = rest"""
    return [motif(c, {"a": A, "b": B}[t], drop=drop) if t != "." else E for c, t in zip(prog, pat.split())]


def drone(n):
    return ["G2" + " -" * 15] + ["-"] * (n - 1)


def make_G():
    P = {k: v.split() for k, v in GG.items()}
    S = list(P)
    T = {}
    T["basses"] = dict(instrument="choir", settings=dict(C, voices="basses", singers=12, vowel="mm", morph="ooh", attack=4.0),
                       volume=-6, width=1.2, reverb=HALL, steps=E, sections={s: dict(steps=drone(len(P[s]))) for s in S})
    T["basses"]["sections"]["hum"]["volume"] = [[0, -9], [4, -6]]
    T["basses"]["sections"]["light"]["volume"] = [[0, -6], [8, -6], [12, -14]]
    T["choir"] = dict(instrument="choir", octave=3, settings=dict(C, voices="mixed", vowel="mm", morph="ooh"), volume=-4, width=1.5,
                      reverb=HALL, steps=E, sections={s: dict(steps=hold_chords(P[s])) for s in S})
    T["choir"]["sections"]["hum"]["volume"] = [[0, -7], [8, -4]]
    T["choir"]["sections"]["light"]["volume"] = [[0, -4], [8, -3], [12, -10]]
    T["choir_aah"] = dict(instrument="choir", octave=3, settings=dict(C, vowel="aah", brightness=0.22, attack=2.5), volume=-9,
                          width=1.5, reverb=HALL, only=["light"], steps=E,
                          sections=dict(light=dict(steps=hold_chords(P["light"]), volume=[[0, -16], [8, -6], [12, -12]])))
    W = dict(call=". . a b . . a b . . a b . . a b", canon="a b . . a b . . a b . .", light="a b . . a b . . . . . .")
    M = dict(hum=". . . . . . . . a b . .", call="a b . . a b . . a b . . a b . .", canon=". a b . . a b . . a b .",
             light=". . a b . . a b . . . .")
    T["women"] = dict(instrument="choir", settings=dict(C, voices="women", singers=10, vowel="ooh", morph="aah", attack=1.5, brightness=0.12),
                      volume=-7, width=1.3, reverb=HALL, steps=E, sections={s: dict(steps=sing(P[s], p, 0)) for s, p in W.items()})
    T["men"] = dict(instrument="choir", settings=dict(C, voices="men", singers=10, vowel="oh", attack=1.5, brightness=0.12),
                    volume=-6, width=1.3, reverb=HALL, steps=E, sections={s: dict(steps=sing(P[s], p, 12)) for s, p in M.items()})
    T["sub"] = dict(instrument="sub", volume=-12, steps=E, sections={s: dict(steps=roots(P[s], 31)) for s in S})
    desc = ("Draft G: a choir meditation. Basses hum a G drone, a mixed choir holds the chords (mm to ooh), men call and women answer, "
            "a one-bar canon of sighs, then the choir opens to aah on a G-major close. Only a quiet sub supports it.")
    return P, T, desc


if __name__ == "__main__":
    P, T, desc = make_G()
    write_score(out_path(OUT), P, T, title="Morning Drive v2 First Light, draft G (slow choir)", description=desc, seed=67)
