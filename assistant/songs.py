"""What the Song Assistant knows: a chart, a passage of it, changes to it, and how it was played. No game and no MCP here:
the mod (../src/assistant.c) writes the files this reads, and reads the edit files this writes."""
import bisect
import glob
import json
import math
import os
import re
import socket
import statistics
import sys
import time
from collections import defaultdict

import chords

NAMES = "C C# D Eb E F F# G Ab A Bb B".split()
GUITAR, BASS = (40, 45, 50, 55, 59, 64), (28, 33, 38, 43, 47, 52)
HARMONIC, PALM, SLAP, PLUCK, HAMMER, PULL, SLIDE, BEND, SUSTAIN, TAP = 0x20, 0x40, 0x80, 0x100, 0x200, 0x400, 0x800, 0x1000, 0x2000, 0x4000
TREMOLO, PINCH, VIBRATO, MUTE, IGNORE, SLIDE_UN, ACCENT, LINKED, LINKED_FROM = 0x10, 0x8000, 0x10000, 0x20000, 0x40000, 0x400000, 0x4000000, 0x8000000, 0x10000000
FRET_HAND_MUTE, STRUM = 0x8, 0x80000000
TECHNIQUES = {"bend": BEND, "slide": SLIDE | SLIDE_UN, "vibrato": VIBRATO, "hammer-on": HAMMER, "pull-off": PULL,
              "tremolo": TREMOLO, "harmonic": HARMONIC | PINCH, "palm mute": PALM, "mute": MUTE | FRET_HAND_MUTE,
              "tap": TAP, "slap": SLAP | PLUCK, "accent": ACCENT, "sustain": SUSTAIN}


class Trouble(Exception):
    """Something to tell the player, not a fault of the program."""


# --- what strangers wrote ----------------------------------------------------------------------------------------------
def clean(text, most=40):
    """A name out of a song, or a line somebody said, as one short line. Whoever made the song wrote it, and an assistant reads it."""
    text = re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in str(text))).strip()
    return text if len(text) <= most else text[:most - 1] + "\u2026"


def cleaned(value, most=40, key=""):
    """The same for every text in what was read from JSON."""
    if isinstance(value, dict):
        return {(clean(k, 60) if isinstance(k, str) else k): cleaned(v, most, k) for k, v in value.items()}
    if isinstance(value, list):
        return [cleaned(v, most) for v in value]
    return clean(value, 200 if key in ("song", "arrangement", "selected", "said", "why", "error") else most) if isinstance(value, str) else value


# --- where the game keeps things ---------------------------------------------------------------------------------------
def homes():
    if os.environ.get("ASSISTANT_HOME"):
        return [os.environ["ASSISTANT_HOME"]]
    base = os.path.expanduser("~/Library/Application Support/RS Re-ARMed") if sys.platform == "darwin" else \
        os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "rs-rearmed")
    return [base, os.path.join(base, "learn-play")]


def ask_game(line, home=None):
    """The mod's answer to a command, or None when no game with the mod runs."""
    for h in [home] if home else homes():
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(6)
        try:
            s.connect(os.path.join(h, "assistant.sock"))
            s.sendall(line.encode() + b"\n")
            got = b""
            while not got.endswith(b"\n"):
                part = s.recv(4096)
                if not part or len(got) > 65536:
                    break
                got += part
            got = json.loads(got)
            answer = cleaned(got)
            answer.update((k, got[k]) for k in ("program", "snapshots") if k in got)  # (paths, for this server alone)
            if answer.get("off"):
                raise Trouble("Song Assistant is switched off. The player can turn it on in Re-ARMed Mods, under Practice; it works at once.")
            answer["home"] = h
            return answer
        except (OSError, ValueError):
            continue
        finally:
            s.close()
    return None


def data(home):
    return os.path.join(home, "mods-data", "rearmed-mods", "assistant")


def new_asks():
    """What the player has said (assistant.c, keep_ask) since this was last asked, and in the last half an hour: older things are over."""
    out = []
    for h in homes():
        path = os.path.join(data(h), "asks.jsonl")
        try:
            os.rename(path, path + ".read")  # nothing of it is kept once it is read
        except OSError:
            continue
        time.sleep(0.05)  # (the game may be at the end of a line in it)
        with open(path + ".read", "rb") as f:
            lines = f.read(1 << 20).splitlines()
        os.unlink(path + ".read")
        for line in lines:
            try:
                q = cleaned(json.loads(line), 200)
                if time.time() - q["when"] < 1800:
                    out.append(q)
            except (ValueError, KeyError, TypeError):
                continue
    return out


def newest(pattern):
    found = [p for h in homes() for p in glob.glob(os.path.join(data(h), pattern))]
    return sorted(found, key=os.path.getmtime, reverse=True)


# --- a chart ------------------------------------------------------------------------------------------------------------
class Note:
    __slots__ = "level index t sus mask string fret chord slide slide_un finger bend phrase iteration".split()

    def __init__(self, level, index, row):
        self.level, self.index = level, index
        (self.t, self.sus, self.mask, self.string, self.fret, self.chord, self.slide, self.slide_un, self.finger,
         self.bend, self.phrase, self.iteration) = row

    @property
    def is_chord(self):
        return self.chord >= 0


class Chart:
    def __init__(self, path):
        try:
            with open(path) as f:
                c = json.load(f)
            self.read(path, dict(cleaned(c), name=clean(c["name"], 200)))
        except (ValueError, KeyError, IndexError, TypeError, ZeroDivisionError):
            raise Trouble("The chart %s can't be read." % clean(os.path.basename(path)[:-5], 60))

    def read(self, path, c):
        self.path, self.name = path, c["name"]
        if not all(math.isfinite(x) for x in [c["length"]] + [b[0] for b in c["beats"]] + [n[0] for l in c["levels"] for n in l]):
            raise ValueError
        self.length, self.capo, self.tuning = c["length"], max(c["capo"], 0), c["tuning"]
        self.bass = self.name.lower().rsplit("_", 1)[-1].startswith("bass")  # (the song itself may be named so)
        self.phrases, self.iterations, self.sections, self.chords = c["phrases"], c["iterations"], c["sections"], c["chords"]
        self.beats = c["beats"]
        self.tones, self.hands = c.get("tones", []), c.get("hands")  # (not in a chart kept by an older version)
        self.beat_times = [b[0] for b in self.beats]
        self.levels = [[Note(l, i, row) for i, row in enumerate(rows)] for l, rows in enumerate(c["levels"])]
        self.full = sorted((n for l in self.levels for n in l if 0 <= n.phrase < len(self.phrases)
                            and self.phrases[n.phrase]["most"] == n.level), key=lambda n: n.t)
        if any(n.string > 5 for l in self.levels for n in l):
            raise Trouble("%s is for a guitar with more than six strings. Song Assistant doesn't know those yet." % self.name)

    # strings as players count them: 1 the thinnest
    @property
    def nstrings(self):
        return 4 if self.bass else 6

    def said(self, string):
        return self.nstrings - string

    def tuned(self, string):
        """The open string as it is tuned, without the capo."""
        return (BASS if self.bass else GUITAR)[string] + self.tuning[string]

    def pitch(self, string, fret):  # (frets count from the nut with a capo too; 0 is the string from the capo on)
        return self.tuned(string) + (fret if fret > 0 else self.capo)

    def pitches(self, n):
        if not n.is_chord:
            return [self.pitch(n.string, n.fret)]
        return [self.pitch(s, f) for s, f in enumerate(self.chords[n.chord]["frets"]) if f >= 0]

    def frets(self, n):
        return self.chords[n.chord]["frets"] if n.is_chord else [n.fret if s == n.string else -1 for s in range(6)]

    def chord_name(self, n):
        c = self.chords[n.chord]
        return c["name"].strip() or "".join("x" if f < 0 else str(f) if f < 10 else "(%d)" % f for f in c["frets"])

    def section_at(self, t):
        for s in self.sections:
            if s["start"] <= t < s["end"]:
                return s
        return None

    def bar_beat(self, t):
        """The bar and the beat in it, both from 1, with its fraction."""
        k = bisect.bisect_right(self.beat_times, t + 0.005) - 1
        if k < 0:
            return 0, 1.0
        nxt = self.beat_times[k + 1] if k + 1 < len(self.beats) else self.beat_times[k] + 0.5
        part = max(0.0, (t - self.beat_times[k]) / max(nxt - self.beat_times[k], 1e-3))
        return self.beats[k][1] + 1, self.beats[k][2] + 1 + part

    def beat_length(self, t):
        k = min(max(bisect.bisect_right(self.beat_times, t) - 1, 0), len(self.beats) - 2)
        return self.beat_times[k + 1] - self.beat_times[k] if k >= 0 else 0.5

    def beat_at(self, t):
        """Beats since the song's first, with a fraction."""
        k = min(max(bisect.bisect_right(self.beat_times, t + 1e-4) - 1, 0), len(self.beats) - 2)
        return k + (t - self.beat_times[k]) / max(self.beat_times[k + 1] - self.beat_times[k], 1e-3)

    def time_at(self, x):
        k = min(max(int(math.floor(x + 1e-6)), 0), len(self.beats) - 2)
        return self.beat_times[k] + (x - k) * (self.beat_times[k + 1] - self.beat_times[k])

    def beat_of(self, bar, beat=1.0):
        """The same for a bar and a beat in it, both from 1."""
        k = next((k for k, b in enumerate(self.beats) if b[1] + 1 == bar), None)
        if k is None:
            raise Trouble("There is no bar %s: the song has %d." % (bar, self.beats[-1][1] + 1 if self.beats else 0))
        return k + beat - 1

    def tempo(self, a, b):
        gaps = [y - x for x, y in zip(self.beat_times, self.beat_times[1:]) if a <= x < b and y > x]
        return 60 / statistics.median(gaps) if gaps else 0

    def spans(self, section=None, start=None, end=None, bars=None, every=False):
        """[(from, to, what)]: a section by name ("solo", "solo 2"), seconds, or bars ("12-16"). `every`: a name without a
        number is each section of that name; else the first."""
        if section:
            whole = [s for s in self.sections if section.strip().lower() in (s["name"].lower(), self.section_label(s).lower())]
            if whole:  # as it is written, first: there are sections called "riff2"
                exact = section.strip().lower() != whole[0]["name"].lower()
                return [(s["start"], s["end"], self.section_label(s)) for s in (whole if every or exact else whole[:1])]
            m = re.match(r"^\s*(.*?)\s*#?(\d+)?\s*$", section.lower())
            name, number = m.group(1), m.group(2)
            singular = name[:-1] if name.endswith("s") else name
            singular = "chorus" if name == "choruses" else singular
            hits = [s for s in self.sections if s["name"].lower() in (name, singular)] or \
                   [s for s in self.sections if singular and singular in s["name"].lower()]
            if number and hits:
                exact = hits[int(number) - 1:int(number)]
                if not exact:
                    raise Trouble("There are only %d of \"%s\"." % (len(hits), name))
                hits = exact
            if not hits:
                raise Trouble("No section \"%s\" in %s. It has: %s." % (section, self.name, ", ".join(self.section_names())))
            return [(s["start"], s["end"], self.section_label(s)) for s in (hits if every or number else hits[:1])]
        if bars:
            m = re.match(r"^\s*(\d+)\s*(?:-\s*(\d+))?\s*$", str(bars))
            if not m:
                raise Trouble("Bars are given as \"12\" or \"12-16\".")
            a, b = int(m.group(1)), int(m.group(2) or m.group(1))
            times = [t for t, bar, _ in self.beats if a <= bar + 1 <= b]
            if not times:
                raise Trouble("No bars %s: the song has %d." % (bars, self.beats[-1][1] + 1 if self.beats else 0))
            after = [t for t, bar, _ in self.beats if bar + 1 > b]
            return [(times[0], after[0] if after else self.length, "bars %d-%d" % (a, b))]
        if start is not None or end is not None:
            a, b = float(start or 0), float(end if end is not None else self.length)
            if b <= a:
                raise Trouble("The end has to be after the start.")
            return [(a, b, "%s-%s" % (clock(a), clock(b)))]
        return [(0.0, self.length + 1, "the whole song")]

    def section_label(self, s):
        same = [x for x in self.sections if x["name"] == s["name"]]
        return s["name"] if len(same) == 1 else "%s %d" % (s["name"], same.index(s) + 1)

    def section_names(self):
        return [self.section_label(s) for s in self.sections]

    def between(self, a, b, notes=None):
        return [n for n in (self.full if notes is None else notes) if a - 0.002 <= n.t < b - 0.002]


def clock(t):
    return "%d:%04.1f" % (t // 60, t % 60)


def techniques(mask):
    return [name for name, bits in TECHNIQUES.items() if mask & bits and name not in ("sustain", "accent")]


def find_chart(name=None):
    """A chart by its name or a part of it; without one, what is played now or was loaded last."""
    files = newest("charts/*.json")
    if not files:
        raise Trouble("No chart is known yet. Start a song in the game with Song Assistant on in Re-ARMed Mods; its chart is kept as it loads.")
    base = lambda p: os.path.basename(p)[:-5]
    if not name:
        state = ask_game("state")
        if state and state.get("arrangement"):
            name = re.sub(r"[^A-Za-z0-9_-]", "_", state["arrangement"])
        else:
            runs = [r for r in map(load_run, newest("runs/*.jsonl")[:10]) if r.arrangement]
            name = re.sub(r"[^A-Za-z0-9_-]", "_", runs[0].arrangement) if runs else base(files[0])
    exact = [p for p in files if base(p).lower() == name.lower()]
    words = re.findall(r"[a-z0-9]+", name.lower())
    some = exact or [p for p in files if all(w in base(p).lower() for w in words)]
    if not some:
        raise Trouble("No chart \"%s\". Known: %s." % (name, ", ".join(base(p) for p in files[:30])))
    if len({base(p) for p in some}) > 1:
        raise Trouble("Which one: %s?" % ", ".join(sorted({base(p) for p in some})[:20]))
    return Chart(some[0])


# --- explaining it ------------------------------------------------------------------------------------------------------
SCALES = {"major": (0, 2, 4, 5, 7, 9, 11), "natural minor": (0, 2, 3, 5, 7, 8, 10), "harmonic minor": (0, 2, 3, 5, 7, 8, 11),
          "dorian": (0, 2, 3, 5, 7, 9, 10), "phrygian": (0, 1, 3, 5, 7, 8, 10), "mixolydian": (0, 2, 4, 5, 7, 9, 10),
          "lydian": (0, 2, 4, 6, 7, 9, 11), "minor pentatonic": (0, 3, 5, 7, 10), "major pentatonic": (0, 2, 4, 7, 9),
          "blues": (0, 3, 5, 6, 7, 10)}
MAJOR = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88)  # Krumhansl and Kessler's key profiles
MINOR = (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)


def plain(name):
    """A chart's or a song's name as the mod names its files (assistant_file_name)."""
    return re.sub(rb"[^A-Za-z0-9_-]", b"_", name.encode()).decode()


def harmony(chart):
    """What Nashville Numbers found of the song from all its arrangements: {"key", "tonic", "mode", "set", "likely", "chords"},
    or None before the game has loaded the song with Song Assistant on."""
    best = None
    for p in newest("harmony/*.json"):
        song = os.path.basename(p)[:-5].lower()
        if plain(chart.name).lower().startswith(song + "_") and (best is None or len(song) > len(best[0])):
            best = (song, p)
    try:
        with open(best[1]) as f:
            return cleaned(json.load(f))
    except (TypeError, OSError, ValueError):
        return None


def key_text(chart):
    """The song's key in a sentence, and (tonic, major or minor), or None."""
    h = harmony(chart)
    if h:
        text = "%s%s" % (h["key"], " (%s)" % h["mode"] if h["mode"] in ("mixolydian", "dorian") else " major" if h["mode"] == "major" else "")
        if h["set"]:
            return "Key of the song: %s, set by the player in Nashville Numbers." % text, (h["tonic"], h["mode"])
        others = [k for k in h["likely"] if k != h["key"]][:2]
        return "Key of the song: %s, found by Nashville Numbers from all the song's arrangements%s." % (text, " (then likely: %s)" % ", ".join(others) if others else ""), (h["tonic"], h["mode"])
    ks = keys(weights(chart, chart.full))
    if not ks:
        return None
    return "Likely key: %s %s (next best %s %s); a guess from this part's notes alone, as Nashville Numbers hasn't read the song yet." % (
        NAMES[ks[0][1]], ks[0][2], NAMES[ks[1][1]], ks[1][2]), (ks[0][1], ks[0][2])


def song_chords(chart, a, b, most=48):
    """[(from, chord, numeral)] of the song's harmony in a..b, whatever this part plays."""
    out = []
    for x, y, name, numeral in (harmony(chart) or {}).get("chords", []):
        if y > a + 0.05 and x < b - 0.05 and (not out or out[-1][1] != name):
            out.append((max(x, a), name, numeral))
    return out[:most]


def weights(chart, notes):
    w = [0.0] * 12
    for k, n in enumerate(notes):
        if n.mask & (MUTE | FRET_HAND_MUTE):
            continue
        gap = notes[k + 1].t - n.t if k + 1 < len(notes) else 0.5
        for p in chart.pitches(n):
            w[p % 12] += max(n.sus, min(max(gap, 0.05), 1.0))
            if n.bend >= 0.5 and not n.is_chord:
                w[(p + round(n.bend)) % 12] += max(n.sus, 0.1) / 2
    return w


def correlation(xs, ys):
    x, y = statistics.fmean(xs), statistics.fmean(ys)
    return sum((a - x) * (b - y) for a, b in zip(xs, ys)) / math.sqrt(sum((a - x) ** 2 for a in xs) * sum((b - y) ** 2 for b in ys))


def keys(w):
    """[(how well, tonic, "major"/"minor")], the best first."""
    if not sum(w):
        return []
    out = []
    for mode, prof in (("major", MAJOR), ("minor", MINOR)):
        for tonic in range(12):
            try:
                out.append((correlation([w[(tonic + k) % 12] for k in range(12)], prof), tonic, mode))
            except ZeroDivisionError:
                return []
    return sorted(out, reverse=True)


def scales(w, tonic):
    """[(share of the playing time in it, notes of it that are used, name)] on that tonic, the best first."""
    total = sum(w) or 1
    used = {k for k in range(12) if w[k] > 0.01 * total}
    out = []
    for name, steps in SCALES.items():
        have = {(tonic + s) % 12 for s in steps}
        out.append((sum(w[k] for k in have) / total, len(used & have) / len(have), name))
    return sorted(out, key=lambda x: (round(x[0], 2), x[1]), reverse=True)


def tab(chart, notes, per_line=4):
    """Text tablature, `per_line` bars in a row; a column for each moment something is played."""
    if not notes:
        return "(nothing is played here)"
    bars = defaultdict(lambda: defaultdict(list))
    for n in notes:
        bars[chart.bar_beat(n.t)[0]][round(n.t, 3)].append(n)
    blocks = []
    for bar in sorted(bars):
        head, rows = "", [""] * chart.nstrings
        for t in sorted(bars[bar]):
            cells = {}
            names = []
            for n in bars[bar][t]:
                if n.is_chord:
                    names.append(chart.chord_name(n))
                for s, f in enumerate(chart.frets(n)):
                    if f < 0 or s >= chart.nstrings:
                        continue
                    pre = "h" if n.mask & HAMMER else "p" if n.mask & PULL else "t" if n.mask & TAP else ""
                    post = ""
                    if not n.is_chord:
                        post += "b%g" % n.bend if n.bend else ""
                        post += ("/" if n.slide > n.fret else "\\") + str(n.slide) if n.slide >= 0 else ""
                        post += "/" if n.slide_un > n.fret else "\\" if n.slide_un >= 0 else ""
                        post += "~" if n.mask & VIBRATO else ""
                    cells[s] = "x" if n.mask & (MUTE | FRET_HAND_MUTE) else \
                        pre + ("<%d>" % f if n.mask & (HARMONIC | PINCH) else str(f)) + post
            beat = chart.bar_beat(t)[1]
            mark = "%d" % round(beat) if abs(beat - round(beat)) < 0.06 else "."
            if names:
                mark += names[0]
            if any(n.mask & PALM for n in bars[bar][t]):
                mark += "pm"
            width = max([len(c) for c in cells.values()] + [len(mark)]) + 1
            head += mark.ljust(width)
            for s in range(chart.nstrings):
                rows[s] += cells.get(s, "").ljust(width, "-")
        blocks.append((bar, head, rows))
    out = []
    for k in range(0, len(blocks), per_line):
        some = blocks[k:k + per_line]
        out.append("     " + "  ".join(h for _, h, _ in some))
        for s in reversed(range(chart.nstrings)):
            name = NAMES[chart.pitch(s, 0) % 12]
            out.append(name.rjust(2) + " |" + "|".join("-" + r[s] for _, _, r in some) + "|")
        out.append("    bars %d-%d" % (some[0][0], some[-1][0]) if len(some) > 1 else "    bar %d" % some[0][0])
    return "\n".join(out)


def tuning_text(chart):
    letters = " ".join(NAMES[chart.tuned(s) % 12] for s in range(chart.nstrings))
    t = chart.tuning[:chart.nstrings]
    known = {(0,) * 6: "E standard", (-1,) * 6: "Eb standard", (-2,) * 6: "D standard", (-2, 0, 0, 0, 0, 0): "drop D",
             (-3, -1, -1, -1, -1, -1): "drop Db", (0,) * 4: "E standard", (-1,) * 4: "Eb standard", (-2, 0, 0, 0): "drop D"}
    return known.get(tuple(t), "custom tuning") + " (%s)" % letters + (", capo %d" % chart.capo if chart.capo else "")


def overview(chart):
    key = key_text(chart)
    out = ["%s, %s, %s, about %.0f BPM, %d notes and chords at full difficulty" % (
        chart.name, clock(chart.length), tuning_text(chart), chart.tempo(0, chart.length), len(chart.full))]
    if key:
        out.append(key[0])
    out.append("Sections (time, bars, notes, chords, notes a second, techniques):")
    for s in chart.sections:
        ns = chart.between(s["start"], s["end"])
        tech = defaultdict(int)
        for n in ns:
            for x in techniques(n.mask):
                tech[x] += 1
        top = ", ".join("%s %d" % x for x in sorted(tech.items(), key=lambda x: -x[1])[:4])
        chords = sum(n.is_chord for n in ns)
        out.append("- %s: %s-%s, bars %d-%d, %d notes, %d chords, %.1f/s%s" % (
            chart.section_label(s), clock(s["start"]), clock(s["end"]), chart.bar_beat(s["start"])[0],
            chart.bar_beat(max(s["start"], s["end"] - 0.02))[0], len(ns) - chords, chords, len(ns) / max(s["end"] - s["start"], 1), "; " + top if top else ""))
        under = song_chords(chart, s["start"], s["end"], 12)
        if under:
            out[-1] += "; the song's chords " + " ".join(c for _, c, _ in under)
    return "\n".join(out)


def passage(chart, a, b, what):
    ns = chart.between(a, b)
    out = ["%s, %s (%s to %s), about %.0f BPM, %s" % (chart.name, what, clock(a), clock(b), chart.tempo(a, b), tuning_text(chart))]
    if not ns:
        return out[0] + "\nNothing is played here."
    w = weights(chart, ns)
    total = sum(w)
    here, song = keys(w), key_text(chart)
    if total:
        out.append("Notes by playing time: " + ", ".join("%s %.0f%%" % (NAMES[k], 100 * w[k] / total)
                                                         for k in sorted(range(12), key=lambda k: -w[k]) if w[k] > 0.005 * total))
    if here and song:
        out.append(song[0])
        if here[0][1] != song[1][0]:
            out.append("These notes alone lean to %s %s, then %s %s." % (NAMES[here[0][1]], here[0][2], NAMES[here[1][1]], here[1][2]))
        for tonic in dict.fromkeys((song[1][0], here[0][1])):
            out.append("Scales on %s: " % NAMES[tonic] + ", ".join("%s %.0f%%" % (n, 100 * share) for share, _, n in scales(w, tonic)[:4]))
    names = []
    for n in ns:
        if n.is_chord and (not names or names[-1][1] != chart.chord_name(n)):
            names.append((n, chart.chord_name(n)))
    if names:
        out.append("Chords this part plays, in order: " + ", ".join("%s (%s, bar %d)" % (
            name, " ".join(NAMES[p % 12] for p in chart.pitches(n)), chart.bar_beat(n.t)[0]) for n, name in names[:40]))
    under = song_chords(chart, a, b)
    if under:
        out.append("The song's chords here, from all its parts: " + ", ".join("%s (%s, bar %d%s)" % (
            c, numeral, chart.bar_beat(t)[0], " beat %d" % chart.bar_beat(t)[1] if chart.bar_beat(t)[1] > 1.5 else "") for t, c, numeral in under))
    shown = ns[:220]
    out.append("Tab (a digit above is the beat; h p hammer-on and pull-off, b bend in semitones, ~ vibrato, x mute, pm palm mute, < > harmonic):")
    out.append(tab(chart, shown))
    if len(shown) < len(ns):
        out.append("(%d more notes: ask for fewer bars)" % (len(ns) - len(shown)))
    return "\n".join(out)


def note_times(chart, a, b):
    """The passage note by note with its times, for changes to single notes."""
    out = []
    for n in chart.between(a, b)[:150]:
        bar, beat = chart.bar_beat(n.t)
        what = "chord %s" % chart.chord_name(n) if n.is_chord else "string %d fret %d (%s)" % (
            chart.said(n.string), n.fret, NAMES[chart.pitch(n.string, n.fret) % 12])
        out.append("%.3f  bar %d beat %.2f  %s%s" % (n.t, bar, beat, what, "  " + ", ".join(techniques(n.mask)) if techniques(n.mask) else ""))
    return "\n".join(out)


# --- changing it --------------------------------------------------------------------------------------------------------
OPS = {"only_chords": "leaves out the single notes", "only_single_notes": "leaves out the chords",
       "chords_to_lowest_note": "each chord becomes its lowest note", "thin": "leaves out notes closer together than min_gap_beats, keeping those on the beat",
       "remove_techniques": "keeps the notes but plays them plain", "drop_notes_with": "leaves out the notes with these techniques",
       "keep_frets": "leaves out single notes outside min_fret to max_fret", "keep_strings": "leaves out single notes on other strings",
       "silence": "leaves out everything", "refret": "plays notes at another place on the neck, at the same pitch",
       "add_notes": "adds single notes", "write": "puts a part of your own in place of what is there: `part`, single notes and chords by bar and beat",
       "strum": "chords in place of what is there: `chords` by bar, each strummed at the beats `strums` until the next (for a bass, their root notes)",
       "repeat": "a drill: the bars `from_bars` again and again over the place, in place of what is there", "full_difficulty": "the whole chart, whatever level the player is at"}


def strength(chart, t):
    """How strong a moment is in its bar: the lower the stronger."""
    beat = chart.bar_beat(t)[1]
    for k, grid in enumerate((1, 0.5, 0.25)):
        if abs(beat / grid - round(beat / grid)) * grid < 0.07:
            return k if k or abs(beat - 1) > 0.07 else -1
    return 3


def bits_of(op):
    bits = 0
    for t in op.get("techniques") or []:
        key = t.lower().strip().replace("_", " ")
        key = {"hopo": "hammer-on", "bends": "bend", "slides": "slide", "hammer on": "hammer-on", "pull off": "pull-off"}.get(key, key)
        if key not in TECHNIQUES and key.endswith("s"):
            key = key[:-1]
        if key not in TECHNIQUES:
            raise Trouble("No technique \"%s\". There are: %s." % (t, ", ".join(TECHNIQUES)))
        bits |= TECHNIQUES[key]
    if not bits:
        raise Trouble("%s needs `techniques`." % op["op"])
    return bits


MASKS = {"hammer-on": HAMMER, "pull-off": PULL, "vibrato": VIBRATO, "palm mute": PALM, "mute": MUTE, "harmonic": HARMONIC, "tremolo": TREMOLO, "accent": ACCENT}


class Writer:
    """New notes in place of what a passage has, as lines for the mod."""

    def __init__(self, chart):
        self.c, self.lines, self.shapes, self.new, self.times, self.odd = chart, [], [], {}, [], []

    def chord(self, text):
        """The number of a chord's shape in the chart, and its frets."""
        if text not in self.new:
            c = self.c
            got = chords.shape(text, [c.pitch(s, 0) for s in range(6)])
            if not got:
                raise Trouble("No shape is known for \"%s\". Give its frets from the thickest string, like \"x02210\"." % text)
            name, frets, hand = got
            if name:  # (found from the capo on)
                frets = [f + c.capo if f > 0 else f for f in frets]
            elif any(0 < f <= c.capo for f in frets):
                raise Trouble("\"%s\" has a fret behind the capo: count the frets from the nut, and 0 for a string from the capo on." % text)
            self.shapes.append("k %s %s" % (" ".join(map(str, frets + hand + [c.pitch(s, f) if f >= 0 else -1 for s, f in enumerate(frets)])), name))
            self.new[text] = (len(c.chords) + len(self.shapes) - 1, frets)
        return self.new[text]

    def everywhere(self, line, t):
        self.lines += [line % l for l in range(len(self.c.levels))]  # at every level: each phrase shows one of them
        self.times.append(t)

    def hands(self, a, b, places):
        """The hand's place over a..b for [(time, frets)]: it moves only when four frets don't reach."""
        lo = hi = None
        start, at = a, defaultdict(list)
        for t, frets in places:
            at[round(t, 3)] += [f for f in frets if f > 0]  # what is held together goes together, however far apart
        for t, frets in sorted(at.items()):
            if not frets:
                continue
            x, y = min(frets), max(frets)
            if lo is None or max(hi, y) - min(lo, x) <= 3 or t - 0.01 < start + 0.005:
                lo, hi = (x, y) if lo is None else (min(lo, x), max(hi, y))
                continue
            self.lines.append("p %.3f %.3f %d %d" % (start, t - 0.01, lo, max(4, hi - lo + 1)))
            start, lo, hi = t - 0.01, x, y
        self.lines.append("p %.3f %.3f %d %d" % (start, b, lo or 1, max(4, (hi or 1) - (lo or 1) + 1)))

    def write(self, a, b, items):
        """items: [(beat, beats long, {"string", "fret", "techniques", "slide_to", "bend"} or {"chord"})]"""
        c, places, held, last, there = self.c, [], [], None, {}
        for x, long, n in sorted(items, key=lambda i: i[0]):
            t = c.time_at(x)
            used, what = there.setdefault(round(t, 2), set()), "all" if n.get("chord") else n["string"]
            if what in used or "all" in used or (used and what == "all"):
                raise Trouble("Bar %d beat %.4g has two notes on one string, or something beside a chord." % c.bar_beat(t))
            used.add(what)
            if not a - 0.01 <= t < b:
                bar, beat = c.bar_beat(t)
                raise Trouble("Bar %d beat %g is outside the place the part is for." % (bar, beat))
            keep = max(c.time_at(x + long) - t, 0)
            if n.get("chord"):
                k, frets = self.chord(n["chord"])
                # the game draws the notes of a chord with this bit, and a box for one again
                fresh = not held or held[-1][0] != k or t - held[-1][3] > 4 * c.beat_length(t)
                self.everywhere("b %%d %.4f %d %.3f %d" % (t, k, keep if long >= 1.5 else 0, STRUM if fresh else 0), t)
                places.append((t, frets))
                if not fresh:
                    held[-1][2:] = [t + max(keep, 0.1), t]
                else:
                    if held:
                        held[-1][2] = min(held[-1][2], max(t - 0.02, held[-1][1] + 0.01))
                    held.append([k, t, t + max(keep, 0.1), t])
                last = None
                continue
            s, f = c.nstrings - int(n["string"]), int(n["fret"])
            if not 0 <= s < c.nstrings or not 0 <= f <= 24:
                raise Trouble("There is no string %s fret %s." % (n["string"], n["fret"]))
            if 0 < f <= c.capo:
                raise Trouble("Fret %d is behind the capo on %d." % (f, c.capo))
            bits = 0
            for q in n.get("techniques") or []:
                q = q.lower().replace("_", " ")
                if q not in MASKS:
                    raise Trouble("A written note can have: %s; and `slide_to`, `bend`." % ", ".join(MASKS))
                bits |= MASKS[q]
            slide, bend = int(n.get("slide_to") or -1), float(n.get("bend") or 0)
            if slide > 24 or not 0 <= bend <= 3:
                raise Trouble("A slide ends on fret 1 to 24, and a bend is of up to 3 semitones.")
            long_note = long >= 1 or slide > 0 or bend or bits & (VIBRATO | TREMOLO)
            self.everywhere("n %%d %.4f %d %d %.3f %d %d %.1f" % (t, s, f, max(keep * 0.95, 0.12) if long_note else 0, bits, slide, bend), t)
            places.append((t, [f] + ([slide] if slide > 0 else [])))
            if last and f and last[1] and abs(f - last[1]) > 5 and (t - last[0]) < 0.35:
                self.odd.append("%s: from fret %d to %d in %.2f s" % ("bar %d beat %.4g" % c.bar_beat(t), last[1], f, t - last[0]))
            last = (t, f)
        self.lines += ["H %d %.3f %.3f" % tuple(h[:3]) for h in held]
        self.hands(a, b, places)

    def copies(self, a, b, x, y):
        """The full chart's notes of the beats x..y over a..b, as often as they fit."""
        c, places, held = self.c, [], []
        some = [(c.beat_at(n.t) - x, n) for n in c.between(c.time_at(x), c.time_at(y), c.full)]
        if not some:
            raise Trouble("There are no notes in those bars.")
        nexts = {}
        for k, (_, n) in enumerate(some):  # a link only to a note that is copied too
            nexts[n] = any(not m.is_chord and m.string == n.string for _, m in some[k + 1:])
        at = c.beat_at(a)
        while c.time_at(at) < b - 0.01 and at < len(c.beats):
            fresh = True  # each time round, the first chord with its notes
            for off, n in some:
                t = c.time_at(at + off)
                if t >= b - 0.01:
                    break
                keep = c.time_at(c.beat_at(n.t + n.sus) - x + at) - t if n.sus > 0.001 else 0
                self.everywhere("y %d %d %.4f %.4f %%d %.3f %d %d" % (n.level, n.index, n.t, t, keep, 0 if nexts[n] else n.mask & LINKED, STRUM if fresh and n.is_chord else 0), t)
                fresh = fresh and not n.is_chord
                places.append((t, c.frets(n)))
                if n.is_chord:
                    if held and held[-1][0] == n.chord:
                        held[-1][2] = t + max(keep, 0.1)
                    else:
                        if held:
                            held[-1][2] = min(held[-1][2], max(t - 0.02, held[-1][1] + 0.01))
                        held.append([n.chord, t, t + max(keep, 0.1)])
            at += y - x
        self.lines += ["H %d %.3f %.3f" % tuple(h) for h in held]
        self.hands(a, b, places)


def written(chart, op, a, b, w):
    """One of the writing changes over a..b."""
    c, kind = chart, op["op"]
    if kind == "write":
        part = op.get("part") or []
        if not part:
            raise Trouble("write needs `part`.")
        w.write(a, b, [(c.beat_of(int(n["bar"]), float(n.get("beat") or 1)), float(n.get("beats") or 0.5), n) for n in part])
    elif kind == "strum":
        given = sorted((c.beat_of(int(n["bar"]), float(n.get("beat") or 1)), n["chord"]) for n in op.get("chords") or [])
        if not given:
            raise Trouble("strum needs `chords`.")
        strums, items = sorted(float(x) for x in op.get("strums") or [1]), []
        bars = sorted({bar + 1 for t, bar, _ in c.beats if a - 0.01 <= t < b - 0.01})
        for bar in bars:
            for beat in strums:
                x = c.beat_of(bar, beat)
                if not a - 0.01 <= c.time_at(x) < b - 0.01 or x < given[0][0] - 0.01 or (x + 0.01 >= c.beat_of(bar + 1) if bar + 1 in bars else False):
                    continue
                items.append((x, [n for at, n in given if at <= x + 0.01][-1]))
        ends = [x for x, _ in items[1:]] + [c.beat_at(b)]
        out = []
        for (x, name), end in zip(items, ends):
            n = {"chord": name}
            if c.bass:
                got = chords.parse(name)
                if not got:
                    raise Trouble("For a bass, `chords` are names like \"Am\".")
                s, f = min(((s, (got[2] - c.pitch(s, 0)) % 12) for s in range(2)), key=lambda q: q[1])
                n = {"string": c.said(s), "fret": f + c.capo if f else 0}
            out.append((x, min(end - x, 4), n))
        w.write(a, b, out)
    else:
        m = re.match(r"^\s*(\d+)\s*(?:-\s*(\d+))?\s*$", str(op.get("from_bars") or ""))
        if not m:
            raise Trouble("repeat needs `from_bars`, like \"12\" or \"12-13\".")
        x = c.beat_of(int(m.group(1)))
        last = int(m.group(2) or m.group(1))
        y = next((k for k, q in enumerate(c.beats) if q[1] + 1 > last), len(c.beats) - 1)
        if not 0 < y - x <= 32:
            raise Trouble("repeat takes up to 32 beats.")
        w.copies(a, b, x, y)


def weak_bars(chart, a=None, b=None):
    """[(notes missed, of how many, bar)] from the last three runs of the song's own notes, the most missed first."""
    known = {(round(n.t, 2), n.string) for n in chart.full}
    rows, used = defaultdict(lambda: [0, 0]), 0
    for r in runs(most=40):
        if r.arrangement != chart.name or used == 3 or not r.hits:
            continue
        ns = [n for n in r.notes if (a is None or n["t"] >= a) and (b is None or n["t"] < b)]
        if len(ns) < 8 or sum((round(n["t"], 2), n["s"]) in known for n in ns) < 0.9 * len(ns):
            continue
        used += 1
        for n in ns:
            q = rows[chart.bar_beat(n["t"])[0]]
            q[0] += not n["hit"]
            q[1] += 1
    return sorted(((m, n, bar) for bar, (m, n) in rows.items() if m >= 2 and m >= 0.25 * n), key=lambda x: (-x[0] * x[0] / x[1], x[2]))


def compile_edit(chart, changes):
    """The mod's edit file for a list of changes, and a summary of what they do at full difficulty."""
    drop, root, strip, moved, adds, extra, full = set(), set(), defaultdict(int), {}, [], [], False
    every = [n for l in chart.levels for n in l]
    new, places = Writer(chart), []
    for op in changes:
        kind = op.get("op")
        if kind not in OPS:
            raise Trouble("No change \"%s\". There are: %s." % (kind, ", ".join(OPS)))
        if kind == "full_difficulty":
            full = True
            continue
        spans = chart.spans(op.get("section"), op.get("start"), op.get("end"), op.get("bars"), every=True)
        for a, b, what in spans:
            left = lambda: [n for n in chart.between(a, b, every) if n not in drop]
            if kind in ("write", "strum", "repeat"):
                if any(x < b - 0.01 and a < y - 0.01 for x, y in places):
                    raise Trouble("Two of the changes write to the same place. Give one part for it.")
                places.append((a, b))
                drop.update(left())
                extra.append("h %.3f %.3f" % (a, b))
                written(chart, op, a, b, new)
                continue
            if kind == "only_chords":
                drop.update(n for n in left() if not n.is_chord)
            elif kind == "only_single_notes":
                drop.update(n for n in left() if n.is_chord and n not in root)
                extra.append("h %.3f %.3f" % (a, b))
            elif kind == "chords_to_lowest_note":
                root.update(n for n in left() if n.is_chord)
                extra.append("h %.3f %.3f" % (a, b))
            elif kind == "silence":
                drop.update(left())
                extra.append("h %.3f %.3f" % (a, b))
            elif kind == "drop_notes_with":
                bits = bits_of(op)
                drop.update(n for n in left() if n.mask & bits)
            elif kind == "remove_techniques":
                bits = bits_of(op)
                for n in left():
                    if n.mask & bits:
                        strip[n] |= n.mask & bits
            elif kind == "keep_frets":
                lo, hi = int(op.get("min_fret", 0)), int(op.get("max_fret", 24))
                drop.update(n for n in left() if not n.is_chord and not lo <= n.fret <= hi)
            elif kind == "keep_strings":
                keep = {chart.nstrings - int(s) for s in op.get("strings") or []}
                if not keep:
                    raise Trouble("keep_strings needs `strings`: 1 is the thinnest.")
                drop.update(n for n in left() if not n.is_chord and n.string not in keep)
            elif kind == "thin":
                gap = float(op.get("min_gap_beats") or 0.5)
                for level in chart.levels:
                    kept = []
                    for n in sorted((n for n in chart.between(a, b, level) if n not in drop), key=lambda n: (strength(chart, n.t), n.t)):
                        k = bisect.bisect(kept, n.t)
                        need = gap * chart.beat_length(n.t) * 0.9
                        if (k and 0.001 < n.t - kept[k - 1] < need) or (k < len(kept) and 0.001 < kept[k] - n.t < need):
                            drop.add(n)
                        else:
                            kept.insert(k, n.t)
            elif kind in ("refret", "add_notes"):
                rows = op.get("notes") or []
                if not rows:
                    raise Trouble("%s needs `notes`." % kind)
                put = []
                for r in rows:
                    t, s, f = float(r["time"]), chart.nstrings - int(r["string"]), int(r["fret"])
                    if not 0 <= s < chart.nstrings or not 0 <= f <= 24:
                        raise Trouble("There is no string %s fret %s." % (r["string"], f))
                    put.append((t, f))
                    if kind == "add_notes":
                        for l in range(len(chart.levels)):  # at every level: each phrase shows one of them
                            adds.append((l, t, s, f, float(r.get("sustain") or 0)))
                        continue
                    same = [n for n in every if abs(n.t - t) < 0.02 and not n.is_chord and chart.pitch(n.string, n.fret) == chart.pitch(s, f)]
                    if not same:
                        there = [n for n in chart.full if abs(n.t - t) < 0.02]
                        raise Trouble("At %.3f %s: a note is moved to a place with the same pitch only." % (
                            t, "is %s" % ", ".join("a chord" if n.is_chord else "string %d fret %d" % (chart.said(n.string), n.fret) for n in there) if there else "is no note"))
                    for n in same:
                        moved[n] = (s, f)
                fretted = [f for _, f in put if f] or [1]
                lo, hi = min(fretted), max(fretted)
                extra.append("p %.3f %.3f %d %d" % (min(t for t, _ in put) - 0.01, max(t for t, _ in put) + 0.05, lo, max(4, hi - lo + 1)))
                break  # (single notes have their own times: the spans don't matter)
    # what a dropped note leaves behind: a link to it, and a hammer-on or pull-off from it
    for level in chart.levels:
        before = {}
        for n in level:
            if n.is_chord:
                before.clear()
                continue
            was = before.get(n.string)
            if was is not None and was in drop and n not in drop:
                strip[n] |= n.mask & (HAMMER | PULL)
            if was is not None and was not in drop and n in drop and was.mask & LINKED:
                strip[was] |= LINKED
            before[n.string] = n
    if len(new.lines) + len(adds) > 60000:
        raise Trouble("That is too much at once. Name a shorter place.")
    lines = ["assistant-edit 1 %d" % len(every)]
    lines += ["d %d %d %.4f" % (n.level, n.index, n.t) for n in drop]
    lines += ["r %d %d %.4f" % (n.level, n.index, n.t) for n in root if n not in drop]
    lines += ["s %d %d %.4f %d" % (n.level, n.index, n.t, bits) for n, bits in strip.items() if bits and n not in drop]
    lines += ["f %d %d %.4f %d %d" % (n.level, n.index, n.t, s, f) for n, (s, f) in moved.items() if n not in drop]
    lines += ["a %d %.4f %d %d %.3f" % x for x in adds]
    lines += extra + new.shapes + new.lines + (["full"] if full else []) + ["end"]
    rows = []
    for s in chart.sections:
        ns = chart.between(s["start"], s["end"])
        gone = sum(n in drop for n in ns)
        added = sum(1 for l, t, *_ in adds if l == 0 and s["start"] <= t < s["end"]) + sum(s["start"] - 0.002 <= t < s["end"] - 0.002 for t in new.times)
        other = sum(n not in drop and (n in root or n in moved or strip.get(n, 0) != 0) for n in ns)
        if gone or added or other:
            rows.append("- %s: %d of %d notes and chords stay%s%s" % (
                chart.section_label(s), len(ns) - gone, len(ns), ", %d of them changed" % other if other else "", ", %d written" % added if added else ""))
    if new.new:
        rows.append("Chord shapes, from the thickest string: " + ", ".join("%s %s" % (k, "".join("x" if f < 0 else str(f) if f < 10 else "(%d)" % f for f in v[1])) for k, v in new.new.items()))
    if new.odd:
        rows.append("Hard to reach at this tempo, look at them again: " + "; ".join(new.odd[:8]))
    if full:
        rows.append("- The whole chart is shown at full difficulty.")
    return "\n".join(lines) + "\n", rows


def edit_paths(chart):
    base = os.path.join(os.path.dirname(os.path.dirname(chart.path)), "edits", os.path.basename(chart.path)[:-5])
    return base + ".json", base + ".edit", base + ".done"


def changes_of(chart):
    try:
        with open(edit_paths(chart)[0]) as f:
            return json.load(f)
    except OSError:
        return []


def write_edit(chart, changes):
    kept, edit, _ = edit_paths(chart)
    if not changes:
        for p in edit_paths(chart):
            if os.path.exists(p):
                os.unlink(p)
        return []
    text, rows = compile_edit(chart, changes)
    if not rows:
        raise Trouble("That changes nothing in %s." % chart.name)
    os.makedirs(os.path.dirname(edit), exist_ok=True)
    for path, body in ((edit, text), (kept, json.dumps(changes, indent=1))):
        with open(path + ".new", "w") as f:
            f.write(body)
        os.replace(path + ".new", path)
    return rows


# --- how it was played ---------------------------------------------------------------------------------------------------
class Run:
    def __init__(self, path):
        self.path, self.id = path, os.path.basename(path)[:-6]
        self.song = self.arrangement = ""
        self.when, self.altered, self.finished, self.jumps, self.pauses, self.notes = 0, 0, None, [], [], []
        self.heard = []  # what the game heard: [part, from, to, MIDI note], None in an older run, which doesn't say
        part, told, now = 0, False, 0.0
        with open(path) as f:
            for line in f:
                try:
                    x = json.loads(line)
                    x = cleaned(x, 200 if x.get("k") == "arrangement" else 40)
                except ValueError:
                    continue  # the last line of a run that is on, or of a crash
                k = x.get("k")
                now = x.get("t", now)
                if k in ("h", "jump", "pause", "end") and self.heard and self.heard[-1][2] is None:
                    self.heard[-1][2] = x.get("from", now)
                if k == "h":
                    told = True
                    if x["m"]:
                        self.heard.append([part, x["t"], None, x["m"]])
                elif k == "start":
                    self.song, self.when = x["song"], x["when"]
                elif k == "arrangement":
                    self.arrangement, self.altered = x["name"], x["altered"]
                elif k == "pause":
                    self.pauses.append(x["t"])
                elif k == "jump":
                    self.jumps.append((x["from"], x["to"]))
                    part += 1
                elif k == "end":
                    self.finished = x["finished"]
                elif k == "n" and x["counted"]:
                    x["part"] = part
                    self.notes.append(x)
        if not told:
            self.heard = None
        elif self.heard and self.heard[-1][2] is None:
            self.heard[-1][2] = now
        # the game calls the notes under the pause missed
        self.notes = [n for n in self.notes if n["hit"] or not any(-0.4 <= n["t"] - p <= 0.6 for p in self.pauses)]
        # misses in a row before the first hit of a part, or after its last one: the player wasn't playing (reaching for the
        # guitar, or for the keys), unless nothing was hit in the whole run
        self.idle = 0
        if any(n["hit"] for n in self.notes):
            keep, k = [], 0
            while k < len(self.notes):
                j = k
                while j < len(self.notes) and self.notes[j]["part"] == self.notes[k]["part"]:
                    j += 1
                some = self.notes[k:j]
                hits = [i for i, n in enumerate(some) if n["hit"]]
                a, b = (hits[0], hits[-1] + 1) if hits else (0, 0)
                if a < 6 and hits:
                    a = 0
                if len(some) - b < 4 and hits:
                    b = len(some)
                self.idle += len(some) - (b - a)
                keep += some[a:b]
                k = j
            self.notes = keep

    @property
    def hits(self):
        return sum(n["hit"] for n in self.notes)


def load_run(path):
    return Run(path)


def runs(song=None, most=20):
    out = []
    for p in newest("runs/*.jsonl"):
        r = Run(p)
        if len(r.notes) < 5:
            continue
        if song and not all(w in (r.song + " " + r.arrangement).lower() for w in re.findall(r"[a-z0-9]+", song.lower())):
            continue
        out.append(r)
        if len(out) == most:
            break
    return out


def find_run(which=None, song=None):
    got = runs(song, 200)
    if which and which != "last":
        got = [r for r in got if r.id == which]
    if not got:
        raise Trouble("No such run is recorded. One is, each time a song is played with the mod installed.")
    return got[0]


def percent(hit, n):
    return "%d of %d (%.0f%%)" % (hit, n, 100 * hit / n) if n else "none"


def features(run, chart):
    """Each note with what may have made it hard: [(note, {group: value})]."""
    out, last = [], None
    for n in run.notes:
        f = {}
        s = chart.section_at(n["t"]) if chart else None
        if s:
            f["section"] = chart.section_label(s)
        same_part = last if last and last["part"] == n["part"] and n["t"] > last["t"] else None
        if n["s"] < 0:
            f["kind"] = "chords"
            f["chord"] = n["chord"].strip() or "".join("x" if x < 0 else str(x) for x in n["frets"])
        else:
            f["kind"] = "single notes"
            f["frets"] = "open strings" if n["f"] == 0 else "frets 1-4" if n["f"] < 5 else "frets 5-9" if n["f"] < 10 else "frets 10-14" if n["f"] < 15 else "frets 15 and up"
            count = 4 if chart and chart.bass else 6
            f["string"] = "string %d" % (count - n["s"])
            if same_part and same_part["s"] >= 0:
                if n["f"] and same_part["f"] and abs(n["f"] - same_part["f"]) >= 5:
                    f["move"] = "after a jump of 5 frets or more"
                elif abs(n["s"] - same_part["s"]) >= 2:
                    f["move"] = "after skipping a string"
        if same_part:
            if (n["s"] < 0) != (same_part["s"] < 0):
                f["change"] = "chord to single note" if n["s"] >= 0 else "single note to chord"
            elif n["s"] < 0 and n["frets"] != same_part["frets"]:
                f["change"] = "chord to another chord"
            gap = (n["t"] - same_part["t"]) / max(n["speed"], 1) * 100
            f["pace"] = "under 0.15 s after the last" if gap < 0.15 else "0.15-0.3 s after the last" if gap < 0.3 else "0.3-0.6 s after the last" if gap < 0.6 else "over 0.6 s after the last"
        out.append((n, f, techniques(n["m"])))
        last = n
    return out


def timing(notes):
    """Milliseconds early (-) or late (+), in the player's time, of the hits that say so. A string that still rings is
    heard as the same note the moment it may be hit (seen in real runs: 0.17 s early, whoever plays), so only a note whose
    frets are all others than the last one's counts."""
    out, last = [], None
    frets = lambda n: {(s, f) for s, f in enumerate(n["frets"]) if f >= 0} if n["s"] < 0 else {(n["s"], n["f"])}
    for n in notes:
        if n["hit"] and last and last["part"] == n["part"] and 0 < n["t"] - last["t"] < 4 and not frets(n) & frets(last):
            out.append((n["p"] - n["t"]) * 1000 / max(n["speed"], 1) * 100)
        last = n
    return out


def spread(ms):
    """Half of what the middle half of them spans: a few that are far off don't matter."""
    q = statistics.quantiles(ms, n=4)
    return (q[2] - q[0]) / 2


def misses(run, chart):
    """What was heard at each missed single note: [(note, kind, MIDI note or 0, ms late, for "early" and "late")]. The game
    names the note 0.04 s after the pick; what this player's hits show is used instead when there are enough of them."""
    if run.heard is None:
        return []
    parts, last = defaultdict(list), None
    for h in run.heard:
        # as a note begins, the game may take it for another for a frame or two
        if h[2] - h[1] >= 0.03:
            parts[h[0]].append(h)
    starts = {k: [h[1] for h in v] for k, v in parts.items()}
    near = lambda n, a, b: parts[n["part"]][bisect.bisect_left(starts.get(n["part"], []), a):bisect.bisect_right(starts.get(n["part"], []), b)]
    pitch = lambda n: chart.pitch(n["s"], n["f"])
    single = lambda n: n is not None and n["s"] >= 0
    lags = [min((h[1] - n["t"] for h in near(n, n["t"] - 0.15, n["t"] + 0.25) if h[3] == pitch(n)), key=abs, default=None)
            for n in run.notes if n["hit"] and single(n)]
    lags = [x for x in lags if x is not None]
    lag = statistics.median(lags) if len(lags) >= 8 else 0.04
    out, ns = [], run.notes
    for k, n in enumerate(ns):
        if n["hit"] or not single(n) or n["m"] & (MUTE | FRET_HAND_MUTE | HARMONIC | PINCH | IGNORE):
            continue  # (these have no pitch of their own fret)
        before = ns[k - 1] if k and ns[k - 1]["part"] == n["part"] and ns[k - 1]["t"] < n["t"] else None
        after = ns[k + 1] if k + 1 < len(ns) and ns[k + 1]["part"] == n["part"] and ns[k + 1]["t"] > n["t"] else None
        at, scale, want = n["t"] + lag, max(n["speed"], 1) / 100, pitch(n)
        reach = lambda other: min(0.3 * scale, abs(other["t"] - n["t"]) / 2) if other else 0.3 * scale
        got = near(n, at - reach(before), at + reach(after))
        h = next((x for x in got if x[3] == want), None) or min(got, key=lambda x: abs(x[1] - at), default=None)
        if not h:
            ring = next((x for x in parts[n["part"]] if x[1] < at < x[2]), None)
            out.append((n, "ringing" if ring else "nothing", ring[3] if ring else 0, 0))
            continue
        m, ms = h[3], (h[1] - at) * 1000 / scale
        if m == want:
            kind = "right"
            if abs(ms) >= 60:
                kind = "late" if ms > 0 else "early"
        elif single(before) and m == pitch(before):
            kind = "before"
        elif single(after) and m == pitch(after):
            kind = "after"
        elif abs(m - want) in (1, 2) and n["f"] > 0 and n["f"] + m - want >= 0:
            kind = "%s fret%s too %s" % ("a" if abs(m - want) == 1 else "two", "" if abs(m - want) == 1 else "s", "high" if m > want else "low")
        elif n["s"] + 1 < chart.nstrings and m == chart.pitch(n["s"] + 1, n["f"]):
            kind = "thinner"
        elif n["s"] > 0 and m == chart.pitch(n["s"] - 1, n["f"]):
            kind = "thicker"
        elif (m - want) % 12 == 0:
            kind = "octave"
        else:
            kind = "other"
        out.append((n, kind, m, ms))
    return out


KINDS = {"right": "the right note, in time, but not taken (a technique, or not clear enough)", "late": "the right note, too late", "early": "the right note, too early",
         "nothing": "no note at all", "ringing": "nothing new, the last note was still ringing", "before": "the note before it again", "after": "the note after it already",
         "thinner": "the same fret one string thinner", "thicker": "the same fret one string thicker", "octave": "the same note in another octave", "other": "some other note"}


def slips(run, chart):
    """What was played in place of the missed notes, as lines for the review."""
    got = misses(run, chart)
    if not got:
        return []
    kinds = defaultdict(int)
    for _, kind, _, _ in got:
        kinds[kind] += 1
    out = ["What the game heard at the %d missed single notes:" % len(got)]
    out += ["- %s: %d" % (KINDS.get(kind, kind), k) for kind, k in sorted(kinds.items(), key=lambda x: -x[1])]
    same = defaultdict(list)
    for n, kind, m, ms in got:
        if kind not in ("nothing", "ringing", "right"):
            same[(n["s"], n["f"], kind, 0 if kind in ("late", "early") else m)].append((n, ms))
    often = sorted((v for v in same.items() if len(v[1]) >= 3), key=lambda v: -len(v[1]))[:6]
    if often:
        out.append("The same slip again and again:")
    for (s, f, kind, m), ns in often:
        every = [n for n in run.notes if n["s"] == s and n["f"] == f]
        a = ns[0][0]["t"]
        sec = chart.section_at(a)
        out.append("- string %d fret %d (%s): %s%s, %d of the %d times it was played, first at %s%s" % (
            chart.said(s), f, NAMES[chart.pitch(s, f) % 12], KINDS.get(kind, kind), " (%s)" % NAMES[m % 12] if m else " by %.0f ms" % abs(statistics.median(x[1] for x in ns)),
            len(ns), len(every), clock(a), " (%s, bar %d)" % (chart.section_label(sec) if sec else "no section", chart.bar_beat(a)[0])))
    return out


def chance(k, n, p):
    """How likely k or more of n are missed when each is at the rate p."""
    return sum(math.comb(n, j) * p ** j * (1 - p) ** (n - j) for j in range(k, n + 1)) if p < 1 else 1.0


def analyse(run, chart):
    n, hit = len(run.notes), run.hits
    out = ["%s, %s: %s hit%s%s" % (run.arrangement or run.song, run.id, percent(hit, n),
                                   "" if run.finished else ", not played to the end" if run.finished == 0 else ", still on",
                                   ", with a changed arrangement, speed or loop" if run.altered else "")]
    if not hit:
        return out[0] + "\nNothing was hit at all, so the game probably didn't hear the guitar. Check the cable and the calibration first."
    if run.idle:
        out.append("Left out: %d notes missed in a row at the start or the end of a stretch, when the player likely wasn't playing." % run.idle)
    speeds = sorted({x["speed"] for x in run.notes})
    if speeds != [100]:
        out.append("Speed: " + ", ".join("%g%%" % s for s in speeds))
    levels = [x["level"] / x["most"] for x in run.notes if x["most"] > 0]
    if levels:
        out.append("Difficulty shown: %.0f%% of the whole chart's levels on average" % (100 * statistics.mean(levels)))
    miss = 1 - hit / n
    feats = features(run, chart)
    # by section, in the song's order
    if chart:
        rows = defaultdict(list)
        for x, f, _ in feats:
            if "section" in f:
                rows[f["section"]].append(x)
        every = timing(run.notes)
        base = statistics.median(every) if len(every) >= 8 else 0
        out.append("By section (hits; where there are enough notes that show it, timing against this player's own usual, and its spread):")
        for name in chart.section_names():
            xs = rows.get(name)
            if not xs:
                continue
            ms = timing(xs)
            line = "- %s: %s" % (name, percent(sum(x["hit"] for x in xs), len(xs)))
            if len(ms) >= 8:
                line += ", %+.0f ms, spread %.0f ms" % (statistics.median(ms) - base, spread(ms))
            out.append(line)
            half = xs[len(xs) // 2]["t"]
            early, late = timing([x for x in xs if x["t"] < half]), timing([x for x in xs if x["t"] >= half])
            if len(early) >= 8 and len(late) >= 8 and abs(statistics.median(late) - statistics.median(early)) >= 30:
                out[-1] += " (drifts %+.0f ms from its first half to its second)" % (statistics.median(late) - statistics.median(early))
    # where misses come together
    spots, falls, k = [], set(), 0
    ns = run.notes
    while k < len(ns):
        j, lost, last_miss = k, 0, k
        while j < len(ns) and ns[j]["part"] == ns[k]["part"] and not ns[k]["hit"] and j - last_miss <= 2:
            if not ns[j]["hit"]:
                lost, last_miss = lost + 1, j
            j += 1
        if lost >= 4 and chance(lost, last_miss - k + 1, miss) * len(ns) < 0.2:  # (more than chance makes somewhere in the run)
            falls.update(range(k, last_miss + 1))
            spots.append((lost, ns[k]["t"], ns[last_miss]["t"], last_miss - k + 1))
        k = max(last_miss + 1, k + 1)
    if spots:
        out.append("Where misses come together:")
        for lost, a, b, m in sorted(spots, reverse=True)[:6]:
            where = ""
            if chart:
                s = chart.section_at(a)
                where = " (%s, bars %d-%d)" % (chart.section_label(s) if s else "no section", chart.bar_beat(a)[0], chart.bar_beat(b)[0])
            out.append("- %s to %s%s: %d of %d missed" % (clock(a), clock(b), where, lost, m))
    # What costs the most, over what the rest of the run would. The worst kind first, then the worst of what is left without
    # it: else a bend's string and fret are blamed as well
    left = []
    for at, (x, f, tech) in enumerate(feats):
        if at in falls:
            continue  # (a place that fell apart says little of its kinds of note)
        kinds = {("chord " + v) if k == "chord" else v for k, v in f.items() if k != "section"} | set(tech)
        left.append((x["hit"], kinds))
    cost = []
    while len(cost) < 5 and left:
        rate = 1 - sum(h for h, _ in left) / len(left)
        groups = defaultdict(list)
        for h, kinds in left:
            for k in kinds:
                groups[k].append(h)
        worst = None
        for name, hs in groups.items():
            rest = len(left) - len(hs)
            other = (len(left) * rate - (len(hs) - sum(hs))) / rest if rest >= 6 else rate
            lost = len(hs) - sum(hs)
            if len(hs) >= 6 and chance(lost, len(hs), max(other, 0.02)) * len(groups) < 0.02:
                over = lost - other * len(hs)
                if not worst or over > worst[0]:
                    worst = (over, name, "- %s: %s hit, about %.0f more misses than at the rate of the rest" % (name, percent(sum(hs), len(hs)), over))
        if not worst or worst[0] < 2:
            break
        cost.append(worst[2])
        left = [(h, kinds) for h, kinds in left if worst[1] not in kinds]
    out.append("What was harder than the rest (outside those places, and each without the notes of the ones above it):" if cost else "No kind of note stands out as harder than the rest.")
    out += cost
    # the same place again and again: a loop
    parts = defaultdict(list)
    for x in ns:
        parts[x["part"]].append(x["hit"])
    passes = [(p, h) for p, h in parts.items() if len(h) >= 5]
    if len(passes) > 1:
        out.append("Passes, in order (split at each jump in the song): " + ", ".join("%.0f%% of %d" % (100 * sum(h) / len(h), len(h)) for _, h in passes[:30]))
    told = slips(run, chart) if chart else []
    out += told
    out.append("The heard notes can be wrong now and then: a slip that comes again is worth telling, a single one is not. What was wrong with a missed chord isn't known." if told
               else "Not known: what was played in place of a missed note, only that it wasn't heard as the right one.")
    return "\n".join(out)


# --- the coach in the game (../mod/coach.c) ----------------------------------------------------------------------------
def dropped(chart):
    """The notes the player's own changes leave out: (level, index)."""
    try:
        with open(edit_paths(chart)[1]) as f:
            return {tuple(map(int, line.split()[1:3])) for line in f if line.startswith("d ")}
    except OSError:
        return set()


def turned(k, bits):
    return int(format(k, "0%db" % bits)[::-1], 2) if bits else 0


def ranked(chart, a, b):
    """The passage's notes at full difficulty, in order, each with the share of the notes from which it is there: the
    bar's first beat, then the beats, then what is between them, each kind spread over the passage as it comes."""
    gone = dropped(chart)
    notes = [n for n in chart.between(a, b) if (n.level, n.index) not in gone]
    kinds = defaultdict(list)
    for i, n in enumerate(notes):
        kinds[strength(chart, n.t)].append(i)
    order = []
    for k in sorted(kinds):
        bits = max(1, (len(kinds[k]) - 1).bit_length())
        order += [i for _, i in sorted((turned(at, bits), i) for at, i in enumerate(kinds[k]))]
    rank = {i: (at + 1) / len(notes) for at, i in enumerate(order)}
    out, before = [], {}
    for i, n in enumerate(notes):
        prev = before.get(n.string, -1) if not n.is_chord else -1
        if prev >= 0 and n.mask & LINKED_FROM and notes[prev].mask & LINKED:
            rank[i] = rank[prev]  # held on from the note before: they come together
        out.append((n.t, rank[i], prev))
        if n.is_chord:
            before.clear()
        else:
            before[n.string] = i
    return out


def fifth(x):
    return min(1.0, max(0.2, round(x * 5) / 5))


def plan_text(chart, parts, loop=None):
    """parts: [(from, to, amount, label)], and a fifth, the percent of the speed there"""
    lines = ["assistant-plan 1"] + (["loop %g %g %g" % loop] if loop else [])
    rows = []
    parts = sorted(parts)
    for a, b, amount, label, *slow in parts:
        lines.append("part %.4f %.4f %.2f %s" % (a, b, amount, label))
        if slow:
            lines.append("slow %g" % slow[0])
        for t, bar, beat in chart.beats:
            if beat == 0 and a - 4 < t < b:
                lines.append("bar %.4f %d" % (t, bar + 1))
        base = len(rows)
        rows += [(t, r, p + base if p >= 0 else -1) for t, r, p in ranked(chart, a, b)]
    if not rows:
        raise Trouble("Nothing is played there.")
    if len(parts) > 48 or len(rows) > 6000:  # (what the mod takes: PARTS and NOTES in assistant_coach.c)
        raise Trouble("That is too much at once. Name fewer sections.")
    return "\n".join(lines + ["n %.4f %.4f %d" % r for r in rows] + ["end"]) + "\n"


def side_file(chart, folder, ending):
    return os.path.join(os.path.dirname(os.path.dirname(chart.path)), folder, os.path.basename(chart.path)[:-5] + ending)


def screen_notes(chart):
    """[(time, seconds, [line, ...])]: what the game shows as the song comes there"""
    try:
        with open(side_file(chart, "plans", ".notes")) as f:
            rows = [l.rstrip("\n").split(" ", 3) for l in f if l.startswith("note ")]
        return [(float(t), float(n), text.split("\t")) for _, t, n, text in rows]
    except (OSError, ValueError):
        return []


def keep_screen_notes(chart, notes):
    path = side_file(chart, "plans", ".notes")
    if notes:
        write_file(path, "".join("note %.3f %g %s\n" % (t, n, "\t".join(lines)) for t, n, lines in sorted(notes)))
    elif os.path.exists(path):
        os.unlink(path)


def write_file(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w") as f:
        f.write(text)
    os.replace(path + ".new", path)


def progress(chart, a=None, b=None):
    """The coach's passes, the oldest first; those of one passage with a and b."""
    out = []
    try:
        with open(side_file(chart, "progress", ".jsonl")) as f:
            for line in f:
                try:
                    x = json.loads(line)
                except ValueError:
                    continue
                if a is None or (abs(x["from"] - a) < 0.5 and abs(x["to"] - b) < 0.5):
                    out.append(x)
    except OSError:
        pass
    return out


def played(chart, a, b):
    """(hits, notes) of the newest run that has the passage at full speed and near full difficulty, or None."""
    for r in runs(most=30):
        if r.arrangement != chart.name:
            continue
        ns = [n for n in r.notes if a <= n["t"] < b and n["speed"] >= 95 and (n["most"] <= 0 or n["level"] >= 0.8 * n["most"])]
        if len(ns) >= 6 and len(ns) >= 0.5 * len(chart.between(a, b)):
            return sum(n["hit"] for n in ns), len(ns)
    return None


def where_to_start(chart, a, b):
    """(speed, amount, why)"""
    import time
    old = [x for x in progress(chart, a, b) if x["mode"] == "loop" and x["hits"]]
    if old:
        x = old[-1]
        speed, amount = x["next_speed"], x["next_amount"]
        if time.time() - x["when"] > 12 * 3600:  # another day: a step easier to warm up
            if speed > 70:
                speed = max(70, speed - 5)
            else:
                amount = fifth(amount - 0.2)
        return speed, amount, "from where the last practice of it ended"
    got = played(chart, a, b)
    if got:
        share = got[0] / got[1]
        if share >= 0.85:
            return 85, 1.0, "as %s were hit when it was last played" % percent(*got)
        return 70, fifth(share if share > 0.6 else 0.4), "as only %s were hit when it was last played" % percent(*got)
    return 70, 0.6, "as nothing is known of how it goes yet"


def weak_sections(chart, below=0.8):
    """[(from, to, share, label)] of the newest run with sections hit less than that."""
    for r in runs(most=30):
        if r.arrangement != chart.name or r.hits < 20:
            continue
        out = []
        for s in chart.sections:
            ns = [n for n in r.notes if s["start"] <= n["t"] < s["end"]]
            if len(ns) >= 6 and sum(n["hit"] for n in ns) / len(ns) < below:
                out.append((s["start"], s["end"], sum(n["hit"] for n in ns) / len(ns), chart.section_label(s)))
        return out
    return []
