"""A song's tones and its tuning, from what its archive says of an arrangement (the mod keeps it as songs/NAME.json)."""
import json
import os
import re

import songs

# The gear's places in the order the signal goes through them
CHAIN = ("PrePedal1", "PrePedal2", "PrePedal3", "PrePedal4", "Amp", "PostPedal1", "PostPedal2", "PostPedal3", "PostPedal4", "Rack1", "Rack2", "Rack3", "Rack4", "Cabinet")
PLACES = {"PrePedal": "pedal before the amp", "Amp": "amp", "PostPedal": "pedal in the loop", "Rack": "rack", "Cabinet": "cabinet"}


def attributes(chart):
    for h in songs.homes():
        d, name = os.path.join(songs.data(h), "songs"), os.path.basename(chart.path)
        try:
            # (the archive may write the name with other capitals than the game)
            name = next((n for n in os.listdir(d) if n.lower() == name.lower()), name)
            with open(os.path.join(d, name)) as f:
                got = json.load(f)
        except (OSError, ValueError):
            continue
        for e in (got.get("Entries") or {}).values():
            if e.get("Attributes"):
                return songs.cleaned(e["Attributes"])
    return None


def words(key):
    """"Pedal_TubeDrive" -> "Tube Drive": the game's names are plain enough to tell what the gear is."""
    key = re.sub(r"^(Bass_)?(Pedal|Rack|Amp|Cab|DI)_", r"\1", key).replace("_", " ")
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[a-wyz])(?=[0-9])", " ", key).strip()


def gear(tone):
    out, have = [], tone.get("GearList") or {}
    for place in CHAIN:
        g = have.get(place)
        if not g:
            continue
        knobs = ", ".join("%s %g" % (words(re.sub("^" + re.escape(g.get("Key", "")) + "_?", "", k)), round(v, 1)) for k, v in list((g.get("KnobValues") or {}).items())[:24]
                          if isinstance(v, (int, float)))
        out.append("%s: %s%s" % (PLACES[place.rstrip("1234")], words(g.get("Key") or g.get("Type") or "?"), " (%s)" % knobs if knobs else ""))
    return out


def tones(chart):
    """What plays when: [(from, to, name)], and each tone of the arrangement by name."""
    a = attributes(chart)
    if not a:
        raise songs.Trouble("The song's tones aren't known yet. They are once the game has loaded the song with Song Assistant on.")
    every = {t.get("Key") or t.get("Name"): t for t in a.get("Tones") or []}
    slot = [a.get("Tone_" + x) or "" for x in "ABCD"]
    base = a.get("Tone_Base") or (next(iter(every)) if every else "")
    when, now, at = [], base, 0.0
    for t, k in chart.tones:
        name = slot[k] if 0 <= k < 4 and slot[k] else base
        if name != now:
            if t > at:
                when.append((at, t, now))
            now, at = name, t
    when.append((at, chart.length, now))
    return when, every


def label(tone, key):
    kinds = [re.sub(r"^\$\[\d+\]", "", d).lower() for d in (tone.get("ToneDescriptors") or [])[:4]]
    return "%s%s" % (tone.get("Name") or key, " (%s)" % ", ".join(kinds) if kinds else "")


def tones_text(chart):
    when, every = tones(chart)
    out = ["%s: %d tone%s" % (chart.name, len({n for _, _, n in when}), "" if len({n for _, _, n in when}) == 1 else "s")]
    for key in list(dict.fromkeys(n for _, _, n in when))[:8]:
        t = every.get(key)
        places = []
        for a, b, n in when:
            if n == key:
                s = chart.section_at(a + 0.1)
                places.append("%s-%s%s" % (songs.clock(a), songs.clock(b), " from %s" % chart.section_label(s) if s else ""))
        out.append("%s. Plays %s." % (label(t, key) if t else key + " (not in the song's file)", "; ".join(places[:12]) + (" and more" if len(places) > 12 else "")))
        if t:
            out += ["  %s" % g for g in gear(t)] or ["  no gear"]
    out.append("The names are the game's own for its gear, most of them after a real one. Knobs are the game's, mostly 0 to 100.")
    return "\n".join(out)


def tuning(chart, before=None):
    """How to tune for a chart: every string's note, and how far it is from `before` (a chart), else from E standard."""
    out = ["%s: %s" % (chart.name, songs.tuning_text(chart))]
    other = before if before and before.nstrings == chart.nstrings else None
    rows = []
    for s in reversed(range(chart.nstrings)):
        midi = chart.tuned(s)
        by = midi - other.tuned(s) if other else chart.tuning[s]
        rows.append("- string %d: %s%d%s" % (chart.nstrings - s, songs.NAMES[midi % 12], midi // 12 - 1, ", %s %d semitone%s" % ("up" if by > 0 else "down", abs(by), "" if abs(by) == 1 else "s") if by else ", as it is"))
    out.append("From the tuning of %s:" % other.name if other else "From E standard:")
    out += rows
    if chart.capo > 0:
        out.append("Then a capo on fret %d. The notes above are the strings without it." % chart.capo)
    cents = (attributes(chart) or {}).get("CentOffset") or 0
    if abs(cents) >= 1:
        out.append("The song is tuned %+.0f cents off A = 440 Hz (A = %.1f Hz)." % (cents, 440 * 2 ** (cents / 1200)))
    return "\n".join(out)
