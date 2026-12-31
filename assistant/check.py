"""Looks a chart over for mistakes, a custom song's above all: what can't be played, what the game shows wrongly, and notes
that are off the beat. The limits are set so that the game's own charts come out clean or nearly so."""
import bisect
import statistics

import songs
import sound

LINKED = 0x8000000
MOST = 6  # places told of each kind


def where(chart, t):
    bar, beat = chart.bar_beat(t)
    return "%s (bar %d beat %.3g)" % (songs.clock(t), bar, beat)


def strings(chart, n):
    return [(s, f) for s, f in enumerate(chart.frets(n)) if f >= 0]


def off_grid(chart):
    """Milliseconds each note is from the nearest 16th, or 16th triplet, of its beat."""
    out = []
    for n in chart.full:
        k = bisect.bisect_right(chart.beat_times, n.t) - 1
        if 0 <= k < len(chart.beats) - 1:
            a, b = chart.beat_times[k], chart.beat_times[k + 1]
            x = (n.t - a) / (b - a)
            near = min((abs(x - i / d), x - i / d) for d in (4, 6) for i in range(d + 1))
            out.append((n, near[1] * (b - a) * 1000))
    return out


def look(chart):
    """[(how bad, what, [time])], the worst first: 0 can't be played or is lost, 1 looks or feels wrong, 2 worth knowing."""
    found = {}

    def add(bad, what, t):
        found.setdefault((bad, what), []).append(t)
    notes = chart.full
    last = {}
    before = None
    for n in notes:
        if n.t > chart.length:
            add(0, "a note after the end of the song", n.t)
        if chart.beats and n.t < chart.beat_times[0] - 0.05:
            add(0, "a note before the first beat", n.t)
        frets = strings(chart, n)
        for s, f in frets:
            if s in last:
                m = last[s]
                if n.t - m.t < 0.002:
                    add(0, "two notes at once on one string", n.t)
                elif m.t + m.sus > n.t + 0.03:
                    add(1, "a note begins while the one before it on the string still sounds", n.t)
                fret_before = dict(strings(chart, m)).get(s, 0)
                if not n.is_chord and not m.is_chord and n.t - m.t < 1:
                    if n.mask & songs.HAMMER and 0 < f < fret_before:
                        add(1, "a hammer-on that goes down (a pull-off?)", n.t)
                    if n.mask & songs.PULL and f > fret_before > 0:
                        add(1, "a pull-off that goes up (a hammer-on?)", n.t)
            last[s] = n
            if 0 < f <= chart.capo:
                add(0, "a note behind the capo", n.t)
        hold = [f for _, f in frets if f > 0]
        if hold and max(hold) - min(hold) > (4 if min(hold) < 5 else 5 if min(hold) < 12 else 7):
            add(0, "a chord wider than a hand (%s)" % " ".join("x" if f < 0 else str(f) for f in chart.chords[n.chord]["frets"]), n.t)
        if n.is_chord:
            c = chart.chords[n.chord]
            missing = [s for s, f in enumerate(c["frets"]) if f > 0 and c["fingers"][s] < 0]
            if missing and n.mask & songs.STRUM:
                add(2, "a chord with no fingering", n.t)
        elif n.slide == n.fret and n.slide > 0:
            add(1, "a slide to its own fret", n.t)
        if before and hold and n.t - before[0] < 0.12 and min(abs(a - b) for a in hold for b in before[1]) > 7:
            add(0, "a jump of over 7 frets with no time for it", n.t)
        if hold:
            before = (n.t, hold)
        if chart.hands and n.level < len(chart.hands):
            place = [h for h in chart.hands[n.level] if h[0] <= n.t + 0.02 and n.t < h[1] + 0.02]
            if hold and place and not any(h[2] <= f <= h[2] + h[3] - 1 for h in place for f in hold):
                add(1, "a note outside the lit frets", n.t)
            elif hold and not place:
                add(1, "a note with no lit frets", n.t)
    # the beats
    gaps = [b - a for a, b in zip(chart.beat_times, chart.beat_times[1:])]
    for k in range(1, len(gaps)):
        if gaps[k - 1] > 0 and not 0.6 < gaps[k] / gaps[k - 1] < 1.67 and notes and notes[0].t < chart.beat_times[k] < notes[-1].t:
            add(2, "the tempo changes at once (as it should at an ending)", chart.beat_times[k])
    off = off_grid(chart)
    if len(off) >= 40:
        # (compared with random times: they would be a quarter of a 16th away on average)
        beat = statistics.median(gaps)
        ms = [o for _, o in off]
        m = statistics.median(ms)
        typical = statistics.median(abs(o - m) for o in ms)  # (about their middle: all of them may be late)
        if typical > beat * 1000 / 4 * 0.12:
            found[(1, "the notes don't sit on the beats: half of them are %.0f ms or more from any 16th or triplet, so the bars are likely off" % typical)] = []
        elif abs(m) > 18:
            found[(1, "every note is %s the beat by about %.0f ms: the notes or the beats need moving" % ("after" if m > 0 else "ahead of", abs(m)))] = []
    # the rest of it
    if not chart.sections:
        found[(1, "no sections: Riff Repeater has nothing to choose from")] = []
    if len(chart.levels) < 2:
        found[(2, "one difficulty only: the game can't make it easier")] = []
    try:
        a = sound.attributes(chart)
        if a:
            names = {t.get("Key") for t in a.get("Tones") or []} | {t.get("Name") for t in a.get("Tones") or []}
            for t, k in chart.tones:
                name = a.get("Tone_" + "ABCD"[k]) if 0 <= k < 4 else None
                if not name or name not in names:
                    add(1, "a change to a tone the song doesn't have", t)
    except songs.Trouble:
        pass
    return sorted(((bad, what, at) for (bad, what), at in found.items()), key=lambda x: (x[0], -len(x[2])))


def text(chart):
    got = look(chart)
    head = "%s: %d notes and chords at full difficulty, %d levels, %s" % (chart.name, len(chart.full), len(chart.levels), songs.tuning_text(chart))
    if not got:
        return head + "\nNothing looks wrong. This checks how the chart is made, not whether the notes are the record's."
    out = [head]
    for bad, title in enumerate(("Can't be played, or is lost:", "Looks or feels wrong:", "Worth knowing:")):
        some = [(w, at) for b, w, at in got if b == bad]
        if some:
            out.append(title)
        for what, at in some:
            out.append("- %s%s" % (what, ": %d time%s, %s%s" % (len(at), "" if len(at) == 1 else "s", ", ".join(where(chart, t) for t in at[:MOST]), " ..." if len(at) > MOST else "") if at else ""))
    if chart.hands is None:
        out.append("The lit frets weren't checked: load the song once more for that.")
    out.append("This checks how the chart is made, not whether the notes are the record's.")
    return "\n".join(out)
