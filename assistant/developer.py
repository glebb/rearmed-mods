"""For whoever works on RS Re-ARMed or a mod: tools with which a coding agent drives a test game and sees what came of it.
They are there only with ASSISTANT_DEVELOPER=1 in the server's environment, never for a player. Use a test install, with
ASSISTANT_HOME set to its folder: they press keys in the game."""
import base64
import glob
import os
import re
import time

import songs

KEYS = {"up": (126, 0xF700), "down": (125, 0xF701), "left": (123, 0xF702), "right": (124, 0xF703), "enter": (36, 13), "return": (36, 13), "escape": (53, 27), "delete": (117, 0xF728),
        "backspace": (51, 127), "tab": (48, 9), "space": (49, 32)}
LETTERS = dict(zip("asdfhgzxcv", range(10)), b=11, q=12, w=13, e=14, r=15, y=16, t=17, o=31, u=32, i=34, p=35, l=37, j=38, k=40, n=45, m=46)
LETTERS.update({"1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29, " ": 49, "/": 44, ".": 47, ",": 43, "-": 27})


def state():
    s = songs.ask_game("state")
    if not s:
        raise songs.Trouble("The test game doesn't answer.")
    return s


def short(s):
    return "menu %s, %s%s, song %s, selected %s, time %.2f, %d hit, %d missed" % (
        s["menu"] or "(none)", "playing" if s["playing"] else "no song on", ", paused" if s["paused"] else "", s["song"] or "-", s["selected"] or "-", s["time"], s["hits"], s["misses"])


def press_keys(a):
    keys = list(a.get("keys") or [])
    pairs = []
    for k in keys:
        if k.lower() not in KEYS:
            raise songs.Trouble("A key is one of %s; letters go in `text`." % ", ".join(KEYS))
        pairs.append(KEYS[k.lower()])
    for c in (a.get("text") or "").lower():
        if c not in LETTERS:
            raise songs.Trouble("\"%s\" can't be typed." % c)
        pairs.append((LETTERS[c], ord(c)))
    for code, ch in pairs:
        s = songs.ask_game("key %d %d" % (code, ch))
        if not s or not s.get("ok"):
            raise songs.Trouble("The game didn't take a key%s." % (": " + s["error"] if s and s.get("error") else ""))
        time.sleep(float(a.get("pause", 0.25)))
    return short(state())


def wait_for(a):
    end = time.time() + min(float(a.get("seconds", 20)), 50)
    while True:
        s = songs.ask_game("state")
        if s and s.get("ok") and (a.get("menu") is None or re.search(a["menu"], s["menu"] or "")) and (a.get("selected") is None or re.search(a["selected"], s["selected"] or "", re.I)) \
                and (a.get("playing") is None or bool(s["playing"]) == a["playing"]) and (a.get("time") is None or s["time"] >= a["time"]):
            return "It is so: " + short(s)
        if time.time() >= end:
            raise songs.Trouble("It didn't come. Now: %s" % (short(s) if s and s.get("ok") else "the game doesn't answer"))
        time.sleep(0.05)


def screenshot(a):
    d = state().get("snapshots")
    if not d:
        raise songs.Trouble("Start the test game with RS_GL_SNAPSHOT_DIR=<a folder> and RS_GL_SNAPSHOT_SECS=1: the game then writes its pictures there.")
    since, end = time.time(), time.time() + 8
    while time.time() < end:
        new = [p for p in glob.glob(os.path.join(d, "*.png")) if os.path.getmtime(p) >= since]
        for p in sorted(new, key=os.path.getmtime):
            with open(p, "rb") as f:
                b = f.read()
            if b[-8:-4] == b"IEND":
                return [{"type": "text", "text": "%s\n%s" % (p, short(state()))}, {"type": "image", "data": base64.b64encode(b).decode(), "mimeType": "image/png"}]
        time.sleep(0.1)
    raise songs.Trouble("No picture came in 8 seconds.")


OBJ = lambda **p: {"type": "object", "properties": p, "additionalProperties": False}
TOOLS = [
    (press_keys, "Test game: presses keys, one after another, then says where the game is. `keys` first, then `text` (for the song search, which \"/\" opens).",
     OBJ(keys={"type": "array", "items": {"type": "string", "enum": sorted(KEYS)}}, text={"type": "string"}, pause={"type": "number", "description": "Seconds after each, 0.25 by default"}), False),
    (wait_for, "Test game: waits until everything given is so, or fails after `seconds`.",
     OBJ(menu={"type": "string", "description": "A regular expression of the menu's name"}, selected={"type": "string", "description": "Of the selected song's key"}, playing={"type": "boolean"},
         time={"type": "number", "description": "The song has come this far"}, seconds={"type": "number"}), True),
    (screenshot, "Test game: a picture of what it shows now.", OBJ(), True),
]
