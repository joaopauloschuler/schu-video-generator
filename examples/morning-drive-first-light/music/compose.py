"""Morning Drive: First Light: writes the score, ../assets/music/morning_E.yaml (the score's working name
is draft E). 52 bars at 69.2307692 BPM (half time of 138.46) = 180.27 s.
Usage: python compose.py [OUT]  (from any folder; it overwrites the score, or writes OUT if given)

An earlier, faster draft's (B's) opening slowed to half time, with a meditation choir (mm / ooh / aah) as the
main voice: a 16-voice mixed choir holding the chords, women singing a slow 5-3-2-1 sigh, over a sub and a warm
pad. Helpers are imported from compose_helpers.py. Needs only PyYAML (it comes with vidgen)."""
from pathlib import Path

from compose_helpers import E, HOLD, hold_chords, line, motif, out_path, roots, write_score

OUT = Path(__file__).resolve().parent.parent / "assets" / "music" / "morning_E.yaml"
SLOW = ["5 - - - - - 3 - - - - - 2 - - -", "R - - - - - - - - - - - - - - -"]   # this film's sigh over two bars (held to the bar's end)

DE = dict(night="Gm Gm Gm Gm Eb Eb D D", theme="Gm Gm Eb Eb Cm Cm D D Gm Gm Eb Eb Cm Cm D D",
          middle="Eb Eb Bb Bb Cm Cm D D Cm Cm Eb Eb Bb Bb D D", home="Gm Gm Eb Eb Cm Cm D D Gm Gm Gm Gm")


def sigh(prog, drop=0, rest_pairs=()):
    """the 5-3-2-1 sigh at half speed on every chord pair; pairs listed in rest_pairs stay silent"""
    out = []
    for p in range(0, len(prog), 2):
        out += [E, E] if p // 2 in rest_pairs else [motif(prog[p], SLOW[0], drop=drop), motif(prog[p], SLOW[1], drop=drop)]
    return out


def base_tracks(P):
    """sub + warm pad + low saw pad: B's night bed, slowed"""
    S = list(P)
    T = {}
    T["sub"] = dict(instrument="sub", volume=-2, steps=E, sections={s: dict(steps=roots(P[s], 31)) for s in S})
    T["sub"]["sections"][S[0]]["steps"] = [line("G", HOLD, 31)] * 6 + roots(P[S[0]][6:], 31)   # Eb/G: G pedal, as in B
    T["pad"] = dict(instrument="pad", play="chords", settings=dict(tone=1600, air=0.05, sub=0.2, attack=1.5, release=2.5, fade=1.5),
                    volume=-5, width=1.3, sections={S[0]: dict(volume=[[0, -16], [8, -5]]), S[-1]: dict(volume=[[0, -5], [12, -14]])})
    T["brass"] = dict(instrument="saw_pad", octave=2, settings=dict(tone=1100, attack=1.6, release=2.5, detune=14), volume=-9,
                      width=1.1, reverb=dict(size=3.4, mix=0.3, tone=2200), steps=E,
                      sections={s: dict(steps=["1+5+8" if t == "*" else "-" for t in hold_chords(P[s])]) for s in S})
    return T


def make_E():
    P = {k: v.split() for k, v in DE.items()}
    T = base_tracks(P)
    T["brass"]["volume"] = -13
    C = dict(voices="mixed", singers=16, brightness=0.2, breath=0.8, vibrato=6, detune=10, ring=2.0)
    T["choir_mm"] = dict(instrument="choir", octave=3, settings=dict(C, vowel="mm", morph="ooh", attack=2.5), volume=-6, width=1.4,
                         reverb=dict(size=5.0, mix=0.5, tone=2400, predelay=0.05), steps=E,
                         sections=dict(night=dict(steps=hold_chords(P["night"]), volume=[[0, -14], [8, -6]]),
                                       home=dict(steps=hold_chords(P["home"]), volume=[[0, -6], [12, -12]])))
    T["choir"] = dict(instrument="choir", octave=3, settings=dict(C, vowel="ooh", morph="aah", attack=2.0), volume=-5, width=1.4,
                      reverb=dict(size=5.0, mix=0.5, tone=2400, predelay=0.05), steps=E,
                      sections=dict(theme=dict(steps=hold_chords(P["theme"])), middle=dict(steps=hold_chords(P["middle"]), volume=-4)))
    T["voice"] = dict(instrument="choir", settings=dict(C, voices="women", singers=10, vowel="ooh", attack=0.6, brightness=0.15),
                      volume=-5, reverb=dict(size=5.0, mix=0.45, tone=2400, predelay=0.05), steps=E, sections=dict(
        theme=dict(steps=sigh(P["theme"], rest_pairs=(1, 3))),
        middle=dict(steps=sigh(P["middle"], rest_pairs=(2, 6))),
        home=dict(steps=sigh(P["home"], rest_pairs=(1, 3, 4, 5)))))
    T["pad"].update(volume=-9, sections=dict(night=dict(volume=[[0, -20], [8, -9]]), home=dict(volume=[[0, -9], [12, -18]])))
    for k, dv in (("choir_mm", 4), ("choir", 4), ("voice", 3)):   # the choir leads: pad -4 dB, choirs +3..4 dB
        T[k]["volume"] += dv
        for sd in T[k]["sections"].values():
            if "volume" in sd:
                sd["volume"] = sd["volume"] + dv if isinstance(sd["volume"], (int, float)) else [[b, x + dv] for b, x in sd["volume"]]
    return P, T, "B's night and rise, slowed to half time, sung: a 16-voice mixed choir (mm, ooh to aah) holding the chords, women's ooh on the sigh, over sub and warm pad."


if __name__ == "__main__":
    P, T, desc = make_E()
    write_score(out_path(OUT), P, T, title="Morning Drive v2 First Light, draft E (slow)", description=desc, seed=63)
