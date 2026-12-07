"""Morning Drive: the scores of drafts E and F. 52 bars at 69.2307692 BPM (half-time of 138.46) = 180.27 s.
Usage: python compose_EF.py  -> writes ../first-light/assets/music/morning_E.yaml and
../the-long-dawn/assets/music/morning_F.yaml
E: an earlier draft's (B's) opening slowed to half time, with a meditation choir (mm / ooh / aah) as the main voice.
F: a distinct meditation piece: G drone, choir, flute organ, pads, cellos; opens into G major at the end.
Helpers are imported from compose_helpers.py."""
from pathlib import Path

import yaml
from compose_helpers import line, motif

HERE = Path(__file__).resolve().parent
OUT = {"E": HERE.parent / "first-light" / "assets" / "music" / "morning_E.yaml",
       "F": HERE.parent / "the-long-dawn" / "assets" / "music" / "morning_F.yaml"}

TEMPO = 69.2307692
SLOW = ["5 - - - - - 3 - - - - - 2 - - -", "R - - - - - - - - - - - - - - -"]   # the sigh over two bars
HOLD = "R" + " -" * 15
E = "."


def hold_chords(prog):
    """one token per bar: '*' sounds the chord on a chord change, '-' holds it"""
    return ["*" if i == 0 or c != prog[i - 1] else "-" for i, c in enumerate(prog)]


def roots(prog, lo):
    return [line(c, HOLD, lo) for c in prog]


def sigh(prog, drop=0, rest_pairs=()):
    """the 5-3-2-1 sigh at half speed on every chord pair; pairs listed in rest_pairs stay silent"""
    out = []
    for p in range(0, len(prog), 2):
        out += [E, E] if p // 2 in rest_pairs else [motif(prog[p], SLOW[0], drop=drop), motif(prog[p], SLOW[1], drop=drop)]
    return out


DE = dict(night="Gm Gm Gm Gm Eb Eb D D", theme="Gm Gm Eb Eb Cm Cm D D Gm Gm Eb Eb Cm Cm D D",
          middle="Eb Eb Bb Bb Cm Cm D D Cm Cm Eb Eb Bb Bb D D", home="Gm Gm Eb Eb Cm Cm D D Gm Gm Gm Gm")
FF = dict(dawn="Gm Gm Gm Gm Cm Cm Cm Cm Gm Gm Gm Gm", chant="Eb Eb Eb Eb Bb Bb Bb Bb Cm Cm Cm Cm D D D D",
          deep="Gm Gm Gm Gm Eb Eb Eb Eb Cm Cm D D", light="Eb Eb Eb Eb Cm Cm D D G G G G")
REV = dict(size=4.0, mix=0.4, tone=2600, predelay=0.04)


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


def make_F():
    P = {k: v.split() for k, v in FF.items()}
    S = list(P)
    allp = sum(P.values(), [])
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
    for v, fn, seed in (("E", make_E, 63), ("F", make_F, 65)):
        P, T, desc = fn()
        d = dict(version=1, title=f"Morning Drive v2 First Light, draft {v} (slow)", description=desc, key="G minor", tempo=TEMPO,
                 seed=seed, loop=False, progression=" ".join(list(P.values())[1][:8]), chord_bars=1,
                 master=dict(lowpass=9000, highpass=28),
                 sections=[dict(name=n, bars=len(p), progression=" ".join(p)) for n, p in P.items()], tracks=T)
        for name, t in T.items():
            for s, sd in t.get("sections", {}).items():
                if "steps" in sd and len(sd["steps"]) != len(P[s]):
                    print("BAR MISMATCH", v, name, s, len(sd["steps"]), len(P[s]))
        print(v, sum(len(p) for p in P.values()), "bars")
        head = f"# Morning Drive v2 First Light, draft {v} (slow). 52 bars at {TEMPO} BPM. Generated by ../../../music/compose_EF.py, edit there.\n"
        OUT[v].write_text(head + yaml.safe_dump(d, sort_keys=False, width=200, default_flow_style=None), encoding="utf-8", newline="\n")
        print("wrote", OUT[v].relative_to(HERE.parent).as_posix())
