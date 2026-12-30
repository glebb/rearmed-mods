"""Where to put a chord on the neck, in any tuning: "Am7", or its frets from the thickest string ("x02010")."""
import itertools
import re

NOTES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
QUALITIES = {"": (0, 4, 7), "m": (0, 3, 7), "5": (0, 7), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10), "sus2": (0, 2, 7),
             "sus4": (0, 5, 7), "7sus4": (0, 5, 7, 10), "add9": (0, 4, 7, 2), "madd9": (0, 3, 7, 2), "6": (0, 4, 7, 9), "m6": (0, 3, 7, 9),
             "9": (0, 4, 7, 10, 2), "m9": (0, 3, 7, 10, 2), "dim": (0, 3, 6), "aug": (0, 4, 8), "m7b5": (0, 3, 6, 10), "dim7": (0, 3, 6, 9)}
SAME = {"maj": "", "M": "", "min": "m", "-": "m", "M7": "maj7", "min7": "m7", "sus": "sus4", "2": "sus2", "4": "sus4", "°": "dim", "+": "aug", "ø": "m7b5"}


def parse(name):
    """(root, its notes from the root, bass), or None when it is no chord's name."""
    m = re.match(r"^([A-G])([#b♯♭]?)([^/]*)(?:/([A-G])([#b♯♭]?))?$", name.strip())
    if not m:
        return None
    kind = SAME.get(m.group(3), m.group(3))
    if kind not in QUALITIES:
        return None
    note = lambda l, s: (NOTES[l] + {"#": 1, "♯": 1, "b": -1, "♭": -1}.get(s, 0)) % 12
    root = note(m.group(1), m.group(2))
    return root, QUALITIES[kind], note(m.group(4), m.group(5)) if m.group(4) else root


def fingers(frets):
    """A finger for each string (-1 none, 1 to 4), or None when a hand hasn't enough."""
    down = [(f, s) for s, f in enumerate(frets) if f > 0]
    out = [-1] * 6
    if not down:
        return out
    low = min(f for f, _ in down)
    if len(down) > 4 or (len(down) == 4 and max(f for f, _ in down) - low == 3 and sum(f == low for f, _ in down) > 1):
        first = [s for f, s in down if f == low]
        if any(frets[s] == 0 for s in range(first[0], 6)):  # an open string under the barre
            return None
        for s in first:
            out[s] = 1
        rest = sorted((f, s) for f, s in down if f != low)
        if len(rest) > 3:
            return None
        for k, (f, s) in enumerate(rest):
            out[s] = max(k + 2, min(f - low + 1, 4 - (len(rest) - 1 - k)))
        return out
    for k, (f, s) in enumerate(sorted(down)):
        out[s] = k + 1
    return out


def voicing(name, opened, most=9):
    """The easiest full shape: (frets, fingers) for open strings at these pitches, or None."""
    got = parse(name)
    if not got:
        return None
    root, notes, bass = got
    tones = {(root + n) % 12 for n in notes}
    need = tones - ({(root + 7) % 12} if len(notes) > 3 else set())
    best = None
    for base in range(1, most):
        choice = []
        for o in opened:
            fs = [f for f in [0] + list(range(base, base + 4)) if (o + f) % 12 in tones]
            choice.append(sorted(set(fs)))
        for first in range(4):  # the strings under the bass note aren't played
            if any(not c for c in choice[first:]):
                strings = 6
                while strings > first and not choice[strings - 1]:
                    strings -= 1
                if any(not c for c in choice[first:strings]):
                    continue
            else:
                strings = 6
            for last in ({strings, first + 3} if len(notes) == 2 else {strings}):
                for some in itertools.product(*choice[first:last]):
                    if (opened[first] + some[0]) % 12 != bass:
                        continue
                    heard = {(opened[first + k] + f) % 12 for k, f in enumerate(some)}
                    if not need <= heard:
                        continue
                    frets = [-1] * first + list(some) + [-1] * (6 - last)
                    hand = fingers(frets)
                    if hand is None:
                        continue
                    down = [f for f in some if f]
                    barre = len(down) > len({x for x in hand if x > 0})
                    pitches = [opened[first + k] + f for k, f in enumerate(some)]
                    third = sum((p - root) % 12 in (3, 4) for p in pitches)
                    cost = (max(down, default=0) * 1.0 + (max(down) - min(down) if down else 0) * 0.8 + len(down) * 0.5 + 3 * barre
                            - 2.0 * sum(f >= 0 for f in frets) + 1.0 * max(third - 1, 0) + 3 * sum(b <= a for a, b in zip(pitches, pitches[1:])))
                    if best is None or cost < best[0]:
                        best = (cost, frets, hand)
    return best and best[1:]


USUAL = {"C": "x32010", "G": "320003", "D": "xx0232", "A": "x02220", "E": "022100", "Am": "x02210", "Em": "022000", "Dm": "xx0231", "B7": "x21202", "C7": "x32310",
         "G7": "320001", "Cadd9": "x32030", "Fmaj7": "xx3210"}


def usual(name, opened):
    """The shape everybody learns, where the strings are as far apart as in standard tuning."""
    got = parse(name)
    if not got or got[0] != got[2] or [b - a for a, b in zip(opened, opened[1:])] != [5, 5, 5, 4, 5]:
        return None
    lower = opened[0] - 40
    for known, frets in USUAL.items():
        k = parse(known)
        if k[1] == got[1] and (k[0] + lower) % 12 == got[0]:
            frets = [-1 if c == "x" else int(c) for c in frets]
            return frets, fingers(frets)
    if got[1] not in (QUALITIES[""], QUALITIES["m"]):
        return None
    minor = got[1] == QUALITIES["m"]
    low, high = (got[0] - opened[0]) % 12, (got[0] - opened[1]) % 12
    if low <= high:
        return [low, low + 2, low + 2, low + (not minor), low, low], [1, 3, 4, 2, 1, 1] if not minor else [1, 3, 4, 1, 1, 1]
    return [-1, high, high + 2, high + 2, high + (not minor) + 1, high], [-1, 1, 3, 4, 2, 1] if minor else [-1, 1, 2, 3, 4, 1]


def shape(text, opened):
    """(name, frets, fingers) of a chord by name or by frets, or None."""
    text = text.strip()
    if re.match(r"^[xX0-9]{6}$", text):
        frets = [-1 if c in "xX" else int(c) for c in text]
    elif re.match(r"^([xX]|\d+)([- ,]([xX]|\d+)){5}$", text):
        frets = [-1 if c in "xX" else int(c) for c in re.split(r"[- ,]", text)]
    else:
        got = usual(text, opened) or voicing(text, opened)
        return (text,) + tuple(got) if got else None
    if max(frets) > 24 or max(frets) < 0:
        return None
    return "", frets, fingers(frets) or [-1] * 6


if __name__ == "__main__":
    for n in "C G D A E Am Em Dm F Bm F#m Bb B7 E7 A7 D7 G7 C7 Cadd9 Dsus4 Asus2 Fmaj7 Am7 Em7 E5 A5 D5 G5 C#m G#m Eb D/F# G/B".split():
        got = shape(n, (40, 45, 50, 55, 59, 64))[1:]
        print(n, "".join("x" if f < 0 else str(f) for f in got[0]) if got else got, got and got[1])
