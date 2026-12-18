"""Deep Space Flight: writes the score, ../assets/music/deep_space_flight_score.yaml.
Usage: python compose.py  (from any folder; it overwrites the score)

A dark, hypnotic trance piece in G minor at 138.4615385 BPM (one bar = 52 frames at 30 fps), with no
drums or percussion: 104 bars = 13 sections of 8 bars, one per scene. make_draft() writes the first
seven sections (intro, rise, breakdown, build, drop1, drop2, outro); make_score() extends them with
breakdown2, build2, a two-part drop3 climax and outro1 before the final outro. Pitched lines (bass,
ostinato, arpeggio cell, riff) are written as note names computed from the chords; chord instruments
(strings, brass, pad) follow each section's progression. Needs only PyYAML (it comes with vidgen)."""
import copy
import re
from pathlib import Path

import yaml

OUT = Path(__file__).resolve().parent.parent / "assets" / "music" / "deep_space_flight_score.yaml"
TEMPO = 138.4615385
SECS = [("intro", 8), ("rise", 16), ("breakdown", 8), ("build", 8), ("drop1", 8), ("drop2", 8), ("outro", 8)]
PC = {'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'Eb': 3, 'E': 4, 'F': 5, 'F#': 6, 'G': 7, 'Ab': 8, 'A': 9, 'Bb': 10, 'B': 11}
NAMES = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
QUAL = {'m': [0, 3, 7], '': [0, 4, 7]}
E = "."
OST = "R R 5 R O R 5 R R R 5 R 7 R 5 O"
CELL = "a - - c b - c - a - - c d - c -"
R1 = "G4 - - D4 Bb4 - A4 - G4 - - D4 C5 - Bb4 -"
R2 = "G4 - - D4 Bb4 - A4 - F#4 - - D4 A4 - - -"


def nn(m: int) -> str:
    """MIDI note number -> note name (60 -> C4)."""
    return f"{NAMES[m % 12]}{m // 12 - 1}"


def parse(sym: str) -> tuple[int, list[int], int]:
    """chord symbol ('Gm/D') -> (root pitch class, intervals, bass pitch class)"""
    s, _, b = sym.partition('/')
    r = s[:2] if len(s) > 1 and s[1] in 'b#' else s[:1]
    return PC[r], QUAL[s[len(r):]], PC[b] if b else PC[r]


def near(pc: int, lo: int) -> int:
    """the lowest note of pitch class `pc` at or above MIDI note `lo`"""
    return lo + (pc - lo) % 12


def line(sym: str, pat: str, lo: int) -> str:
    """16-token pattern over a chord: R root (written bass), 5 fifth, O octave, T third (upper), 7 minor seventh,
    L fifth below, . rest, - hold"""
    r, iv, b = parse(sym)
    root = near(b, lo)
    third = near((r + iv[1]) % 12, root + 1) + 12
    fifth = near((r + 7) % 12, root + 1)
    sev = near((r + 10) % 12, root + 1)
    tok = {'R': root, '5': fifth, 'O': root + 12, 'T': third, '7': sev, 'L': fifth - 12}
    return " ".join(nn(tok[t]) if t in tok else t for t in pat.split())


def cell(sym: str, pat: str, lo: int = 62) -> str:
    """arpeggio cell from chord tones inside D4..D5: a, b, c, d = 1st..4th chord tone from the bottom of the range"""
    r, iv, _ = parse(sym)
    tones = sorted({near((r + i) % 12, lo) for i in iv} | {near((r + i) % 12, lo) + 12 for i in iv})
    tones = [t for t in tones if t <= lo + 12]
    tok = dict(zip("abcde", tones + tones[-1:] * 3))
    return " ".join(nn(tok[t]) if t in tok else t for t in pat.split())


def bars(prog: list[str], fn, *a) -> list[str]:
    """one bar of fn(chord, *a) per chord of prog"""
    return [fn(c, *a) for c in prog]


def rep(p: str, n: int) -> list[str]:
    return [p] * n


def down(s: str) -> str:
    """the same notes an octave lower"""
    return re.sub(r"([A-G][#b]?)(\d)", lambda m: m.group(1) + str(int(m.group(2)) - 1), s)


def make_draft() -> dict:
    """the first seven sections (56 bars): intro, rise, breakdown, build, drop1, drop2, outro"""
    P = {"intro": "Gm Gm Gm Gm Eb/G Eb/G D D".split(),
         "rise": "Gm Gm Eb/G Eb/G Cm/G Cm/G D D Gm Gm Eb/G Eb/G Cm/G Cm/G D D".split(),
         "breakdown": "Eb Eb Cm Cm Gm/D Gm/D D D".split(),
         "build": "Gm/D Gm/D Eb/D Eb/D Gm/D Gm/D D D".split(),
         "drop1": "Gm Gm Eb/G Eb/G Cm/G Cm/G D D".split(),
         "drop2": "Gm Gm Eb/G Eb/G Cm/G Cm/G D D".split(),
         "outro": "Gm Gm Eb/G Eb/G Gm Gm Gm Gm".split()}
    GATE = "X.xX .xX. X.xX .xXx"
    T = {}
    T["riser"] = dict(instrument="riser", settings=dict(low=200, high=3200), steps=E, volume=4, only=["rise", "build"],
                      sections=dict(rise=dict(steps=". | . | . | . | . | . | . | . | . | . | . | . | x | - | - | -", volume=-2),
                                    build=dict(steps=". | . | . | x | - | - | - | .", volume=5)))

    # ---------------- bass ----------------
    roll_sub = ". . R - . . R - . . R - . . R -"
    roll_mid = ". R R R . R R R . R R R . R O R"

    def pedal(prog: list[str], pat: str, lo: int = 28) -> list[str]:
        return bars(prog, line, pat, lo)
    pend_build = ["R - - - - - - - R - - - - - - -"] * 4 + ["R - - - R - - - R - - - R - - -"] * 2 + \
                 ["R - R - R - R - R - R - R - R -", ". . . . . . . . . . . . . . . ."]
    # the sub is 2 dB louder than in the drummed draft, to hold the low end without a kick
    T["sub"] = dict(instrument="sub", octave=1, settings=dict(decay=0.9, tone=400, second=0.25, ring=0.4), steps=E, volume=3.0,
                    sections=dict(intro=dict(steps=pedal(P["intro"], "R - - - - - - - - - - - - - - -"), volume=[[0, -6], [8, -1]]),
                                  rise=dict(steps=pedal(P["rise"], roll_sub)),
                                  breakdown=dict(steps=pedal(P["breakdown"], "R - - - - - - - - - - - - - . ."), volume=-4),
                                  build=dict(steps=[line(c, p, 28) for c, p in zip(P["build"], pend_build)], volume=[[0, -1], [7, 2]]),
                                  drop1=dict(steps=pedal(P["drop1"], roll_sub)), drop2=dict(steps=pedal(P["drop2"], roll_sub), volume=1.5),
                                  outro=dict(steps=pedal(P["outro"][:6], roll_sub) + [E, E], volume=[[0, 1], [6, -3]])))
    T["growl"] = dict(instrument="analog_bass", octave=2, settings=dict(decay=0.14, tone=1400, closed=260, snap=0.08, detune=10),
                      steps=E, volume=-2, width=0.4,
                      only=["rise", "build", "drop1", "drop2", "outro"],
                      sections=dict(rise=dict(steps=rep(E, 4) + pedal(P["rise"][4:], roll_mid, 40), volume=[[4, -8], [16, -2]]),
                                    build=dict(steps=[line(c, p, 40) for c, p in zip(P["build"], pend_build)],
                                               settings=dict(decay=0.6, tone=2000, closed=300, snap=0.25, detune=10), volume=[[0, -5], [7, 1]]),
                                    drop1=dict(steps=pedal(P["drop1"], roll_mid, 40), volume=-1),
                                    drop2=dict(steps=pedal(P["drop2"], roll_mid, 40), volume=0,
                                               settings=dict(decay=0.14, tone=1700, closed=300, snap=0.08, detune=12)),
                                    outro=dict(steps=pedal(P["outro"][:6], roll_mid, 40) + [E, E], volume=[[0, -2], [6, -8]])))
    T["ost"] = dict(instrument="synth_bass", octave=3, settings=dict(decay=0.1, tone=1200, ring=0.03), steps=E, spread=0.2,
                    reverb=dict(size=1.4, mix=0.18), volume=0,
                    sections=dict(intro=dict(steps=rep(E, 4) + pedal(P["intro"][4:], OST, 52), lowpass=[[4, 500], [8, 1100]], volume=[[4, -8], [8, -4]]),
                                  rise=dict(steps=pedal(P["rise"], OST, 52), lowpass=[[0, 900], [8, 1800], [16, 2600]]),
                                  breakdown=dict(steps=pedal(P["breakdown"], OST, 52), lowpass=[[0, 500], [8, 900]], volume=-6),
                                  build=dict(steps=pedal(P["build"][:7], OST, 50) + [E], lowpass=[[0, 1100], [7, 4200]], volume=[[0, -6], [7, 1]]),
                                  drop1=dict(steps=pedal(P["drop1"], OST, 52), lowpass=2400, volume=0),
                                  drop2=dict(steps=pedal(P["drop2"], OST, 52), lowpass=[[0, 2600], [8, 3200]], volume=1),
                                  outro=dict(steps=pedal(P["outro"], OST, 52), lowpass=[[0, 2000], [8, 400]], volume=[[0, -4], [8, -14]])))

    # ---------------- harmony ----------------
    T["strings"] = dict(instrument="supersaw", play="chords", settings=dict(tone=4200, fade=0.25, detune=30),
                        width=1.3, only=["rise", "breakdown", "build", "drop1", "drop2", "outro"],
                        sections=dict(rise=dict(volume=[[0, -6], [16, 0]], lowpass=[[0, 900], [16, 3000]],
                                                gate=dict(steps=GATE, duty=0.55, floor=0.15)),
                                      breakdown=dict(volume=-6, lowpass=1600),
                                      build=dict(lowpass=[[0, 900], [7, 5000]], volume=[[0, -3], [7, 3], [7.05, -60], [8, -60]],
                                                 gate=dict(steps=GATE, duty=0.6, floor=0.12)),
                                      drop1=dict(lowpass=4000, volume=2), drop2=dict(lowpass=[[0, 4500], [8, 5200]], volume=3, width=1.5),
                                      outro=dict(lowpass=[[0, 3500], [8, 600]], volume=[[0, 1], [8, -14]])))
    T["brass"] = dict(instrument="saw_pad", octave=2, settings=dict(tone=1600, attack=0.6, release=0.8, detune=18), steps="1+5+8 | -",
                      reverb=dict(size=2.8, mix=0.25), width=0.4, volume=-2,
                      sections=dict(intro=dict(volume=[[0, -10], [8, -3]], lowpass=[[0, 500], [8, 1400]]),
                                    breakdown=dict(volume=-4, lowpass=1200),
                                    build=dict(steps=["1+5+8", "-", "1+5+8", "-", "1+5+8", "-", "1+5+8", "."],
                                               volume=[[0, -5], [7, 3]], lowpass=[[0, 700], [7, 2800]]),
                                    drop1=dict(volume=0, lowpass=2400), drop2=dict(volume=1, lowpass=2800),
                                    outro=dict(volume=[[0, -1], [8, -14]], lowpass=[[0, 2000], [8, 500]])))
    T["pad"] = dict(instrument="pad", play="chords", settings=dict(tone=2400, air=0.2, sub=0.3), volume=-5,
                    width=1.3,
                    sections=dict(intro=dict(volume=[[0, -14], [3, -4], [8, -4]]), breakdown=dict(volume=-1),
                                  build=dict(volume=[[0, -8], [7, -5], [7.05, -60], [8, -60]]),
                                  drop1=dict(volume=-5), drop2=dict(volume=-4), outro=dict(volume=[[0, -4], [8, -16]])))

    # ---------------- theme: cell (arpeggio) and riff ----------------
    T["cell"] = dict(instrument="pizzicato", octave=4, settings=dict(decay=0.2, tone=2200, ring=0.3), steps=E, spread=0.3,
                     reverb=dict(size=2.2, mix=0.28), echo=dict(delay=0.75, feedback=0.25, repeats=2, pingpong=True), volume=-3,
                     sections=dict(intro=dict(steps=bars(P["intro"], cell, CELL), volume=[[0, -8], [8, -3]]),
                                   rise=dict(steps=bars(P["rise"], cell, CELL), volume=-3),
                                   breakdown=dict(steps=bars(P["breakdown"], cell, CELL), volume=-4),
                                   build=dict(steps=bars(P["build"][:7], cell, CELL) + [E], volume=[[0, -6], [7, 0]]),
                                   drop1=dict(steps=bars(P["drop1"], cell, CELL), volume=-4),
                                   drop2=dict(steps=bars(P["drop2"], cell, CELL), volume=-3),
                                   outro=dict(steps=bars(P["outro"], cell, CELL), volume=[[0, -3], [8, -12]])))
    riff = [R1, R1, R1, R1, R1, R1, R2, R2]
    low = [down(r) for r in riff]
    T["riff"] = dict(instrument="saw_pad", octave=3, settings=dict(tone=1500, attack=0.03, release=0.35, detune=16), steps=E,
                     reverb=dict(size=2.8, mix=0.3, tone=3000), echo=dict(delay=0.75, feedback=0.3, repeats=3, pingpong=True),
                     width=0.8,
                     only=["rise", "breakdown", "drop1", "drop2", "outro"],
                     sections=dict(rise=dict(steps=rep(E, 8) + low, volume=[[8, -10], [16, -4]], lowpass=[[8, 600], [16, 1500]]),
                                   breakdown=dict(steps=["Bb4 - - - - - - - G4 - - - - - - -", "-", "C5 - - - - - - - G4 - - - - - - -", "-",
                                                         "Bb4 - - - - - - - D5 - - - - - - -", "C5 - - - Bb4 - - - A4 - - - - - - -",
                                                         "F#4 - - - - - - - - - - - - - - -", "A4 - - - - - - - - - - - . . . ."],
                                                  volume=-4, lowpass=1400),
                                   drop1=dict(steps=low, volume=-1, lowpass=2000), drop2=dict(steps=riff, volume=-1, lowpass=2600),
                                   outro=dict(steps=low[:4] + rep(E, 4), volume=[[0, -3], [4, -12]], lowpass=1500)))
    T["riff_lo"] = dict(instrument="analog_bass", octave=3, settings=dict(decay=0.25, tone=1200, closed=400, snap=0.1, detune=12),
                        steps=E, volume=-6, only=["drop2"],
                        sections=dict(drop2=dict(steps=low)))

    sections = [dict(name=n, bars=b, progression=" ".join(P[n])) for n, b in SECS]
    return dict(version=1, title="Deep Space Flight",
                description="Driving, dark, hypnotic trance in G minor on a G/D pedal, with no drums or percussion.",
                key="G minor", tempo=TEMPO, seed=43, loop=False, progression=" ".join(P["drop1"]), chord_bars=1,
                master=dict(lowpass=12000, highpass=28), sections=sections, tracks=T)


def make_score() -> dict:
    """the film's score: the draft extended to 104 bars = 13 x 8-bar sections (about 180.3 s)"""
    d = make_draft()
    T = d["tracks"]
    OST5 = OST.replace("7", "5")                      # no b7 over the Neapolitan Ab
    SUS = "R - - - - - - - - - - - - - . ."
    DROP = "Gm Gm Eb/G Eb/G Cm/G Cm/G D D"
    P = dict(breakdown2="Cm Cm Eb Eb Ab Ab D D", build2="Gm/D Gm/D Cm/D Cm/D Eb/D Eb/D D D",
             drop3a=DROP, drop3b=DROP, outro1=DROP)
    src = dict(breakdown2="breakdown", build2="build", drop3a="drop2", drop3b="drop2", outro1="drop1")
    pr = {k: v.split() for k, v in P.items()}
    for t in T.values():                              # start each new section from its model in the draft
        S = t.setdefault("sections", {})
        for s, m in src.items():
            if m in S:
                S[s] = copy.deepcopy(S[m])
            if t.get("only") and m in t["only"]:
                t["only"].append(s)

    def put(track: str, sec: str, **kw) -> None:
        t = T[track]
        t["sections"].setdefault(sec, {}).update(kw)
        if t.get("only") is not None and sec not in t["only"]:
            t["only"].append(sec)

    def vol(track: str, sec: str):
        return T[track]["sections"].get(sec, {}).get("volume", T[track].get("volume", 0))
    # 7 breakdown2: a deeper breath on a new colour (Cm -> Eb -> Neapolitan Ab -> D)
    b = pr["breakdown2"]
    put("sub", "breakdown2", steps=[line(c, SUS, 28) for c in b])
    put("ost", "breakdown2", steps=[line(c, OST5 if c == "Ab" else OST, 52) for c in b])
    put("cell", "breakdown2", steps=bars(b, cell, CELL))
    bd = T["riff"]["sections"]["breakdown"]["steps"]
    put("riff", "breakdown2", steps=["Eb5 - - - - - - - C5 - - - - - - -", "-", "Bb4 - - - - - - - G4 - - - - - - -", "-",
                                     "C5 - - - - - - - Eb5 - - - - - - -", "C5 - - - Bb4 - - - Ab4 - - - - - - -"] + bd[6:8],
        volume=-4, lowpass=1300)
    put("strings", "breakdown2", volume=[[0, -8], [8, -4]], lowpass=[[0, 1300], [8, 2100]])
    # 8 build2: the build, varied (Cm/D on bars 3-4, Eb/D on 5-6, a longer riser, taller filters)
    g = pr["build2"]
    ob = T["ost"]["sections"]["build2"]["steps"]
    put("ost", "build2", steps=[line(c, OST, 52) for c in g[:7]] + ob[7:], lowpass=[[0, 1100], [7, 5200]])
    put("cell", "build2", steps=bars(g[:7], cell, CELL) + [E])
    put("riser", "build2", steps=". | . | x | - | - | - | - | .", volume=5)
    put("strings", "build2", lowpass=[[0, 900], [7, 6500]])
    put("brass", "build2", lowpass=[[0, 700], [7, 3400]])
    # 9-10 drop3: the climax, the riff up and its analog-bass double all 16 bars, a varied second half
    R3 = "G4 - - Eb4 C5 - Bb4 - G4 - - Eb4 C5 - D5 -"
    ra, rb = [R1] * 4 + [R3] * 2 + [R2] * 2, [R1, R1, R3, R3, R1, R3, R2, R2]
    for s, r in (("drop3a", ra), ("drop3b", rb)):
        put("riff", s, steps=r)
        put("riff_lo", s, steps=[down(x) for x in r])
    put("strings", "drop3a", lowpass=[[0, 4800], [8, 5400]])
    put("strings", "drop3b", lowpass=[[0, 5400], [8, 6000]], width=1.6)
    put("brass", "drop3b", lowpass=3200)
    # 11 outro1: the riff fades and sinks to the low octave, the filters start closing
    put("riff", "outro1", steps=[down(x) for x in [R1] * 6 + [R2] * 2], volume=[[0, -1], [8, -7]], lowpass=[[0, 2000], [8, 1100]])
    for tr, a, z in (("strings", 4000, 2600), ("brass", 2400, 1500)):
        put(tr, "outro1", lowpass=[[0, a], [8, z]])
    for tr in ("growl", "cell", "ost"):
        v = vol(tr, "outro1")
        v = v if isinstance(v, (int, float)) else 0
        put(tr, "outro1", volume=[[0, v], [8, v - 3]])
    # section order: the draft's first six, the five new sections, the draft's outro as the final fade
    secs = d["sections"]
    i = [s["name"] for s in secs].index("outro")
    d["sections"] = secs[:i] + [dict(name=s, bars=8, progression=P[s]) for s in P] + secs[i:]
    d["description"] = ("Driving, dark, hypnotic trance in G minor on a G/D pedal, with no drums or percussion: 104 bars "
                        "(13 x 8), with breakdown2, build2, a two-part drop3 climax and a two-part outro.")
    return d


if __name__ == "__main__":
    score = make_score()
    head = ("# Deep Space Flight: G minor, 138.4615385 BPM, no drums; 104 bars (13 x 8), one 8-bar section per scene.\n"
            "# Generated by ../../music/compose.py, edit there.\n")
    OUT.write_text(head + yaml.safe_dump(score, sort_keys=False, width=200, default_flow_style=None), encoding="utf-8", newline="\n")
    print("wrote", OUT.relative_to(OUT.parent.parent.parent).as_posix())
    print("sections:", " ".join(f"{s['name']}:{s['bars']}" for s in score["sections"]),
          "=", sum(s["bars"] for s in score["sections"]), "bars")
