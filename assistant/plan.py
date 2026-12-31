"""What to practise, from everything that was played: the places that go badly in every song, how each has gone over the
days, and a plan for the minutes there are."""
import datetime
import json
import os
import time
from collections import defaultdict

import songs

DAY = 86400
ENOUGH = 8  # notes of a section in a run, to say something of it


class Place:
    """A section of an arrangement: its tries, the oldest first, as (when, share hit, notes, share of the levels shown)."""

    def __init__(self, chart, name):
        self.chart, self.name, self.tries = chart, name, []

    @property
    def now(self):  # the last two tries, the last one counting double: one bad evening says little
        a = [t[1] for t in self.tries[-2:]]
        return a[0] if len(a) == 1 else (a[0] + 2 * a[1]) / 3

    @property
    def best(self):
        return max(t[1] for t in self.tries)

    @property
    def notes(self):
        return max(t[2] for t in self.tries)

    @property
    def when(self):
        return self.tries[-1][0]

    @property
    def level(self):
        return self.tries[-1][3]


def gather(only=None, most=400):
    """({(arrangement, section): Place}, [run]) of every run that is kept, or of the songs that `only` names."""
    places, charts, kept = {}, {}, []
    for run in reversed(songs.runs(None, most)):
        if not run.arrangement or not run.hits:
            continue
        if only and not any(w.lower() in (run.song + " " + run.arrangement).lower() for w in only):
            continue
        if run.arrangement not in charts:
            try:
                charts[run.arrangement] = songs.find_chart(run.arrangement)
            except songs.Trouble:
                charts[run.arrangement] = None
        chart = charts[run.arrangement]
        if not chart:
            continue
        kept.append(run)
        rows, whole_ = defaultdict(list), defaultdict(int)
        for n in chart.full:
            s = chart.section_at(n.t)
            if s:
                whole_[chart.section_label(s)] += 1
        for n in run.notes:
            s = chart.section_at(n["t"])
            if s:
                rows[chart.section_label(s)].append(n)
        for name, ns in rows.items():
            # (slowed down, or thinned by the coach: a loop that goes well says nothing of the song as it is)
            if len(ns) < ENOUGH or (run.altered and (min(n["speed"] for n in ns) < 95 or len(ns) < 0.6 * whole_[name])):
                continue
            p = places.setdefault((chart.name, name), Place(chart, name))
            levels = [n["level"] / n["most"] for n in ns if n["most"] > 0]
            p.tries.append((run.when, sum(n["hit"] for n in ns) / len(ns), len(ns), sum(levels) / len(levels) if levels else 1))
    return places, kept


def ago(when, now):
    days = (datetime.date.fromtimestamp(now) - datetime.date.fromtimestamp(when)).days
    return "today" if days <= 0 else "yesterday" if days == 1 else "%d days ago" % days


def weak(places, now):
    """The places worth work, the most first: what goes badly, has many notes, was played lately, and isn't out of reach yet."""
    out = []
    for p in places.values():
        rate = p.now
        if rate >= 0.88:
            continue
        reach = 1 if rate >= 0.35 else 0.5
        fresh = 1 if now - p.when < 14 * DAY else 0.6 if now - p.when < 45 * DAY else 0.3
        out.append(((1 - rate) * min(p.notes, 60) * reach * fresh, p))
    return [p for _, p in sorted(out, key=lambda x: -x[0])]


def due(places, now):
    """Places that were weak once and went well the last time: again after 2, 5 and 12 days, the longer the better they went."""
    out = []
    for p in places.values():
        if len(p.tries) < 2 or p.tries[-1][1] < 0.88 or min(t[1] for t in p.tries[:-1]) >= 0.8:
            continue
        good = 0
        for t in reversed(p.tries):
            if t[1] < 0.88:
                break
            good += 1
        wait = (2, 5, 12)[min(good, 3) - 1]
        if now - p.when >= wait * DAY:
            out.append(p)
    return sorted(out, key=lambda p: p.when)


def whole(runs):
    """{arrangement: (share hit, when)} of the last run of each that went through most of the song."""
    out = {}
    for r in runs:
        if len(r.notes) >= 40 and (r.finished or r.notes[-1]["t"] - r.notes[0]["t"] > 90):
            out[r.arrangement] = (r.hits / len(r.notes), r.when)
    return out


def bars(p):
    s = next(s for s in p.chart.sections if p.chart.section_label(s) == p.name)
    return "bars %d-%d" % (p.chart.bar_beat(s["start"])[0], p.chart.bar_beat(max(s["start"], s["end"] - 0.02))[0])


def told(p, now):
    text = "%.0f%% hit %s" % (100 * p.tries[-1][1], ago(p.when, now))
    if len(p.tries) > 1:
        text += ", %.0f%% at best in %d tries" % (100 * p.best, len(p.tries))
    if p.level < 0.7:
        text += ", with %.0f%% of its difficulty shown" % (100 * p.level)
    return text


def make(minutes, only=None, now=None):
    """[(minutes, title, why, how)] for a sitting."""
    now = now or time.time()
    places, runs = gather(only)
    if not places:
        raise songs.Trouble("Nothing%s has been recorded yet, so there is nothing to plan from. Play a song or two with Song Assistant on first, at full speed and unchanged." % (" of that" if only else ""))
    work, again, full = weak(places, now), due(places, now), whole(runs)
    left, plan = minutes, []
    latest = max(places.values(), key=lambda p: p.when).chart
    last, lead = latest.name, work[0].chart if work else latest
    # the fewest changes of the tuning: what is in the first one's tuning before the rest
    same = lambda c: (c.nstrings, tuple(c.tuning), c.capo) == (lead.nstrings, tuple(lead.tuning), lead.capo)
    good = [(rate, name) for name, (rate, _) in full.items() if rate >= 0.85]
    charts = {p.chart.name: p.chart for p in places.values()}
    if minutes >= 15:
        fits = sorted((g for g in good if g[1] in charts and same(charts[g[1]])), reverse=True)
        warm = 3 if minutes < 40 else 5
        if fits:
            plan.append((warm, "Warm up with %s" % fits[0][1], "it goes well (%.0f%%) and has the same tuning as what comes next" % (100 * fits[0][0]), "just play it, or some of it"))
        else:
            easy = [p for p in places.values() if p.now >= 0.9 and same(p.chart)]
            p = max(easy, key=lambda p: p.when) if easy else None
            plan.append((warm, "Warm up with %s of %s" % (p.name, p.chart.name) if p else "Warm up: slow, even notes up and down the scale of the first song", "it goes well (%.0f%%)" % (100 * p.now) if p else "nothing that goes well yet has this tuning", "slowly, with a light hand"))
        left -= warm
    end = 0
    if minutes >= 15:
        length = max(1, round(lead.length / 60 + 0.5))
        end = min(length, max(4, minutes // 4))
        left -= end
    review = 3 if again and left >= 9 else 0
    left -= review
    count = max(1, min(4, left // 5)) if work else 0
    chosen = []
    for p in sorted(work[:12], key=lambda p: not same(p.chart)):
        if len(chosen) < count and sum(q.chart.name == p.chart.name for q in chosen) < (2 if len({w.chart.name for w in work[:12]}) > 1 else 4):
            chosen.append(p)
    for k, p in enumerate(chosen):
        spent = left // len(chosen) + (1 if k < left % len(chosen) else 0)
        how = "coach_passage with this section" if p.now < 0.75 else "practise it in a loop, a little slower than it should be, then at full speed"
        plan.append((spent, "%s of %s (%s)" % (p.name, p.chart.name, bars(p)), told(p, now), how + ("" if same(p.chart) else "; it needs another tuning: %s" % songs.tuning_text(p.chart))))
    if not chosen and left > 0:
        plan.append((left, "Something new, or a harder arrangement of %s" % last, "nothing you have played goes badly", "play it once through, then ask how it went"))
    if review:
        p = again[0]
        plan.append((review, "Back to %s of %s (%s)" % (p.name, p.chart.name, bars(p)), "it was hard once and went well %s; this keeps it" % ago(p.when, now), "once or twice at full speed"))
    if end:
        name = (chosen[0].chart if chosen else charts[last]).name
        plan.append((end, "Play %s from the start" % name, "to hear how the practised places sit in the song", "no stopping, whatever happens"))
    return plan


def text(minutes, only=None):
    plan = make(minutes, only)
    keep = {"when": int(time.time()), "minutes": minutes, "plan": plan}
    for h in songs.homes():
        d = songs.data(h)
        if os.path.isdir(d):
            songs.write_file(os.path.join(d, "practice.json"), json.dumps(keep))
            break
    out = ["A plan for %d minutes, from what was played:" % minutes]
    out += ["%d. %d min: %s. Why: %s. How: %s." % ((k + 1,) + row) for k, row in enumerate(plan)]
    out.append("Nothing is started. Give it in the player's words, ask whether it suits them, and start a part of it only when they say so.")
    return "\n".join(out)


def minutes_of(run):
    """About how long was played: from note to note, at the speed it had; a long rest in the song counts too, a jump doesn't."""
    ns = run.notes
    return sum((b["t"] - a["t"]) * 100 / max(b["speed"], 1) for a, b in zip(ns, ns[1:]) if a["part"] == b["part"] and 0 < b["t"] - a["t"] < 30) / 60


def history(days=14, only=None, now=None):
    """How the practice has gone: each day, and what has moved."""
    now = now or time.time()
    places, runs = gather(only)
    since = now - days * DAY
    some = [r for r in runs if r.when >= since]
    if not some:
        raise songs.Trouble("Nothing%s was played in the last %d days." % (" of that" if only else "", days))
    out, by = ["The last %d days:" % days], defaultdict(list)
    for r in some:
        by[time.strftime("%Y-%m-%d", time.localtime(r.when))].append(r)
    for day in sorted(by, reverse=True):
        rs = by[day]
        out.append("- %s: about %.0f min; %s" % (day, sum(map(minutes_of, rs)), ", ".join("%s %.0f%%" % (n, 100 * max(r.hits / len(r.notes) for r in rs if r.arrangement == n)) for n in dict.fromkeys(r.arrangement for r in rs))))
    moved = []
    for p in places.values():
        old = [t for t in p.tries if t[0] < since] or p.tries[:1]
        new = [t for t in p.tries if t[0] >= since and t is not old[-1]]
        if new and p.notes >= 12:
            moved.append((new[-1][1] - old[-1][1], p, old[-1][1], new[-1][1]))
    moved.sort(key=lambda m: -m[0])
    line = lambda m: "- %s of %s: from %.0f%% to %.0f%%" % (m[1].name, m[1].chart.name, 100 * m[2], 100 * m[3])
    up, down = [m for m in moved if m[0] >= 0.05][:6], [m for m in moved[::-1] if m[0] <= -0.05][:4]
    if up:
        out += ["Better than before:"] + list(map(line, up))
    if down:
        out += ["Worse than before:"] + list(map(line, down))
    spots = weak(places, now)[:6]
    if spots:
        out += ["The weakest places now, over all songs:"] + ["- %s of %s (%s): %s" % (p.name, p.chart.name, bars(p), told(p, now)) for p in spots]
    for h in songs.homes():
        try:
            with open(os.path.join(songs.data(h), "practice.json")) as f:
                k = json.load(f)
            done = [r for r in runs if r.when >= k["when"]]
            out.append("The last plan was made %s, for %d minutes. Played since: %s." % (ago(k["when"], now), k["minutes"], ", ".join(dict.fromkeys(r.arrangement for r in done)) or "nothing yet"))
            break
        except (OSError, ValueError, KeyError):
            continue
    return "\n".join(out)
