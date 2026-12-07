"""Shared helpers of the Morning Drive composing scripts (compose_EF.py, compose_G.py): chord symbols to
note names, a bass line on a chord, and the 5-3-2-1 sigh motif on a chord. Not run on its own."""

PC = {'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'Eb': 3, 'E': 4, 'F': 5, 'F#': 6, 'G': 7, 'Ab': 8, 'A': 9, 'Bb': 10, 'B': 11}
NAMES = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
QUAL = {'m': [0, 3, 7], '': [0, 4, 7], 'm(add9)': [0, 3, 7, 14], 'sus4': [0, 5, 7]}
LEAD_TOP = 74                                          # D5: hard ceiling for every melodic voice


def nn(m: int) -> str:
    """MIDI note number -> note name (60 -> C4)."""
    return f"{NAMES[m % 12]}{m // 12 - 1}"


def parse(sym: str) -> tuple[int, list[int], int]:
    """chord symbol ('Gm', 'Eb/G', 'Dsus4') -> (root pitch class, intervals, bass pitch class)"""
    s, _, b = sym.partition('/')
    r = s[:2] if len(s) > 1 and s[1] in 'b#' else s[:1]
    return PC[r], QUAL[s[len(r):]], PC[b] if b else PC[r]


def near(pc: int, lo: int) -> int:
    """the lowest note of pitch class `pc` at or above MIDI note `lo`"""
    return lo + (pc - lo) % 12


def line(sym: str, pat: str, lo: int) -> str:
    """bass tokens: R root (written bass), 5 fifth, O octave, . rest, - hold"""
    r, iv, b = parse(sym)
    root = near(b, lo)
    tok = {'R': root, '5': near((r + 7) % 12, root + 1), 'O': root + 12}
    return " ".join(nn(tok[t]) if t in tok else t for t in pat.split())


def motif(sym: str, pat: str, top: int = LEAD_TOP, drop: int = 0) -> str:
    """melody tokens on the chord root: R root, 2 step above, 3 third, 5 fifth; the fifth never exceeds `top`"""
    r, iv, _ = parse(sym)
    root = near(r, top - 7 - 11) - drop
    tok = {'R': root, '2': root + 2, '3': root + iv[1], '5': root + 7}
    return " ".join(nn(tok[t]) if t in tok else t for t in pat.split())


SLOW = ["5 - - - - - 3 - - - - - 2 - - -", "R - - - - - - - - - - - - - . ."]   # the sigh at half speed, over two bars
