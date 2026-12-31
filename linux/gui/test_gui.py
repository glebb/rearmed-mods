#!/usr/bin/env python3
"""The Linux settings app (linux/gui): its lists held to the Mac app's sources (gui/Sources/RSModsMac), the Mac
app's own tests of the settings file, the store, the library and the backups on the Linux modules, its launcher's menu
entry, and, where there is GTK and a display, every page of the window made with every mod on, a switch turned, a key
recorded, the wheel over the controls, a list opened and a page's place.

    python3 linux/gui/test_gui.py        (test.sh runs it on Linux; the first part runs anywhere)
"""
import contextlib
import datetime
import filecmp
import io
import locale
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import backups  # noqa: E402
import captions  # noqa: E402
import catalog  # noqa: E402
import keys  # noqa: E402
import library  # noqa: E402
from ini import IniDocument  # noqa: E402
import store as store_module  # noqa: E402
from store import Prefs, SettingsStore  # noqa: E402

SWIFT = os.path.join(HERE, "..", "..", "gui", "Sources", "RSModsMac")
STR = r'"((?:[^"\\]|\\.)*)"'


def swift(name):
    with open(os.path.join(SWIFT, name), encoding="utf-8") as f:
        return f.read()


def s(literal):
    """A Swift string literal's value."""
    return re.sub(r"\\u\{([0-9A-Fa-f]+)\}", lambda m: chr(int(m.group(1), 16)), literal).replace('\\"', '"').replace("\\\\", "\\")


class TheMacsLists(unittest.TestCase):
    """catalog.py is Catalog.swift: a mod added to the Mac app and not here fails a test."""

    @classmethod
    def setUpClass(cls):
        cls.src = swift("Catalog.swift")
        cls.sections = dict(re.findall(r'static let (\w+) = "([^"]+)"', cls.src[cls.src.index("enum Section"):cls.src.index("struct ModToggle")]))

    def block(self, start, end="\n    ]"):
        b = self.src[self.src.index(start):]
        return b[:b.index(end)]

    def test_the_sections(self):
        self.assertEqual(catalog.SECTIONS, self.sections)

    def test_the_mods(self):
        mods = [(s(m.group(1)), m.group(2), s(m.group(3)), s(m.group(4)) if m.group(4) else None,
                 self.sections[m.group(5)] if m.group(5) else self.sections["toggles"])
                for m in re.finditer(r'ModToggle\(label: %s, key: %s,\s*help: %s(?:,\s*note: %s)?(?:,\s*section: Section\.(\w+))?\)'
                                     % (STR, STR, STR, STR), self.block("static let mods: [ModToggle]", "// The sidebar's pages"))]
        self.assertGreater(len(mods), 45)
        self.assertEqual(catalog.MODS, mods)

    def test_the_pages_and_every_mod_on_one(self):
        pages = [(s(m.group(1)), m.group(2), re.findall(r'"(\w+)"', m.group(3)), s(m.group(4)) if m.group(4) else None)
                 for m in re.finditer(r'ModCategory\(name: %s, icon: %s, keys: \[(.*?)\](?:,\s*footnote: %s)?\)' % (STR, STR, STR),
                                      self.block("static let categories", "// The keys of a mod, for its row"), re.S)]
        self.assertEqual([tuple(c) for c in catalog.CATEGORIES], [tuple(p) for p in pages])
        placed = [k for c in catalog.CATEGORIES for k in c[2]]
        self.assertEqual(sorted(placed), sorted(m[1] for m in catalog.MODS))

    def test_the_keys(self):
        for mine, name in ((catalog.MOD_KEYBINDS, "modKeybinds"), (catalog.AUDIO_KEYBINDS, "audioKeybinds")):
            theirs = [(s(m.group(1)), self.sections[m.group(2)], m.group(3), m.group(4))
                      for m in re.finditer(r'Keybind\(label: %s, section: Section\.(\w+), key: "(\w+)",\s*mod: (?:"(\w+)"|nil)\)' % STR,
                                           self.block("static let %s: [Keybind]" % name))]
            self.assertEqual(mine, theirs, name)
        for b in catalog.MOD_KEYBINDS + catalog.AUDIO_KEYBINDS:
            self.assertIn(b[2], catalog.DEFAULTS[b[1]], b[2])
            self.assertTrue(b[3] is None or catalog.mod(b[3]), b)

    def test_the_defaults(self):
        theirs = {}
        for m in re.finditer(r"Section\.(\w+): \[(.*?)\],\n", self.src[self.src.index("static let defaults"):], re.S):
            theirs[self.sections[m.group(1)]] = dict((k, s(v)) for k, v in re.findall(r'"(\w+)": %s' % STR, m.group(2)))
        self.assertEqual(catalog.DEFAULTS, theirs)

    def test_the_other_lists(self):
        def pairs(name):
            return [(s(a), s(b)) for a, b in re.findall(r"\(%s, %s\)" % (STR, STR), self.block("static let %s" % name))]
        self.assertEqual(catalog.GUITAR_SPEAK_KEYS, pairs("guitarSpeakKeys"))
        self.assertEqual(catalog.EXTENDED_RANGE_TUNINGS, pairs("extendedRangeTunings"))
        self.assertEqual(catalog.SPACING_KEYS, pairs("spacingKeys"))
        self.assertEqual(catalog.HIGHWAY_COLORS, pairs("highwayColors: ["))  # (not the section's name, before it)
        self.assertEqual(catalog.GUITARCADE_TONES, pairs("guitarcadeTones"))
        self.assertEqual(catalog.COMMON_TUNINGS, [(s(n), [int(x) for x in v.split(",")]) for n, v in re.findall(
            r"\(%s, \[([-\d, ]+)\]\)" % STR, self.block("static let commonTunings", "static let openStrings"))])
        self.assertEqual(catalog.TONE_SLOTS, [(s(a), s(b), c == "true") for a, b, c in re.findall(
            r"\(%s, %s, (true|false)\)" % (STR, STR), self.block("static let toneSlots", "// Each Guitarcade"))])
        for mine, name in ((catalog.STRING_NAMES, "stringNames"), (catalog.DEFAULT_COLORS, "defaultColors"),
                           (catalog.DEFAULT_COLORBLIND_COLORS, "defaultColorblindColors")):
            self.assertEqual(mine, re.findall(STR, re.search(r"static let %s = \[(.*?)\]" % name, self.src).group(1)))
        self.assertEqual(catalog.NOT_YET, re.findall(STR, self.block("static let notYetOnMac", "static let modKeybinds")))
        self.assertIn('static let lowBColor = "%s"' % catalog.LOW_B_COLOR, self.src)
        self.assertIn('static let lowF7Color = "%s"' % catalog.LOW_F7_COLOR, self.src)

    def test_the_small_print(self):
        settings = re.sub(r"\\u\{([0-9A-Fa-f]+)\}", lambda m: chr(int(m.group(1), 16)), swift("ModSettings.swift"))
        for text in captions.MACS:
            self.assertIn(text, settings, text[:40])
        self.assertIn(captions.KEYBINDINGS_AUDIO, swift("Views.swift"))

    def test_every_mod_with_settings_on_the_mac_has_them_here(self):
        """The Mac app's settings, mod by mod (ModSettings.mods), are in app.py but for the mods Linux has not got."""
        theirs = set(re.findall(r'"(\w+)"', re.search(r"static let mods: Set<String> = \[(.*?)\]", swift("ModSettings.swift"), re.S).group(1)))
        with open(os.path.join(HERE, "app.py"), encoding="utf-8") as f:
            mine = set(re.findall(r"def settings_(\w+)\(self\)", f.read()))
        self.assertEqual(mine, theirs - set(catalog.NOT_ON_LINUX))
        for key in catalog.NOT_ON_LINUX:
            self.assertTrue(catalog.mod(key), key)
            self.assertTrue(catalog.linux_note(catalog.mod(key)).startswith("Not on Linux"), key)

    def test_the_key_names(self):
        theirs = [(n, int(c, 16)) for n, c in re.findall(r'\("(\w+)", (0x[0-9a-f]+)\)', swift("KeyNames.swift"))]
        self.assertEqual(list(keys.TABLE), theirs)
        for code, name in keys.EVDEV.items():
            self.assertIn(name, keys.CODE, code)
        places = [n for n in keys.EVDEV.values()]
        self.assertEqual(len(places), len(set(places)))  # a key's name is one place on the keyboard
        # every key the mods' defaults use can be pressed here
        for section in (catalog.KEYBINDS, catalog.AUDIO_KEYBINDS_SECTION):
            for value in catalog.DEFAULTS[section].values():
                self.assertIn(value[3:] if value.startswith("VK_") else value, places, value)
        self.assertEqual((keys.ini_value_for_evdev(19), keys.ini_value_for_evdev(51), keys.ini_value_for_evdev(125)), ("R", "VK_OEM_COMMA", None))
        self.assertEqual((keys.display("VK_OEM_COMMA"), keys.display("r"), keys.display("VK_NUMPAD3"), keys.display("VK_PRIOR"), keys.display("")),
                         (",", "R", "Keypad 3", "Page Up", ""))
        self.assertTrue(keys.is_known("") and keys.is_known("VK_F5") and not keys.is_known("VK_NOPE"))

    def test_f11_is_rs_rearmeds_on_linux(self):
        """RS Re-ARMed's Linux program keeps F11 for full screen and never gives it to the game: pressed, it is a key
        the mods can't use, and one in the file (from a Mac) says why it does nothing."""
        self.assertIsNone(keys.ini_value_for_evdev(87))
        self.assertTrue(keys.is_known("VK_F11"))  # (the mods know the name: the file is read as it is)
        self.assertIn("full-screen key on Linux", keys.not_passed("VK_F11"))
        self.assertIn("full-screen key on Linux", keys.not_passed("f11"))
        self.assertEqual([keys.not_passed(v) for v in ("VK_F12", "VK_F13", "R", "")], [None] * 4)
        with open(os.path.join(HERE, "..", "..", "src", "rsmods_ini.c"), encoding="utf-8") as f:
            src = f.read()  # (and the RSMods.ini the library writes on Linux says so)
        head = src[src.index("static const char DEFAULT_INI[]"):src.index('"[Toggle Switches]')]
        self.assertRegex(head, r'#ifdef __linux__\n\s*"; F11 and Alt\+Enter are RS Re-ARMed\'s full-screen keys on Linux')

    def test_tunings_notes_and_spacings(self):
        self.assertEqual(catalog.tuning_strings("-5 -5,-5\t-5 -5 -5"), [-5] * 6)
        self.assertIsNone(catalog.tuning_strings("0 0 0 0 0"))
        self.assertIsNone(catalog.tuning_strings("0 0 0 0 0 25"))
        self.assertIsNone(catalog.tuning_strings("0 0 0 0 0 x"))
        self.assertEqual(catalog.tuning_notes([-5] * 6), "B1 E2 A2 D3 F#3 B3")
        self.assertEqual((catalog.note_name(52), catalog.note_name(0), catalog.note_name(-1)), ("E3", "C-1", ""))
        self.assertEqual([catalog.spacing_text(v) for v in (0, 0.4, 0.5, 1.25, 9)], ["", "", "0.5", "1.2", "4.0"])
        self.assertEqual([catalog.spacing_slider(t) for t in ("", "2.5", "0.2", "x")], [0, 2.5, 0, 0])


class TheSettingsFile(unittest.TestCase):
    """The Mac app's IniDocumentTests."""
    text = "; a comment\n[Toggle Switches]\nToggleLoft = on\n\n[Keybinds]\nRewindKey = Z\n"

    def test_a_round_trip_changes_nothing(self):
        self.assertEqual(IniDocument(self.text).text, self.text)

    def test_reads_ignore_case_and_the_last_wins(self):
        d = IniDocument("[A]\nkey = 1\nKEY = 2\n")
        self.assertEqual(d.value("a", "Key"), "2")
        self.assertIsNone(d.value("a", "other"))

    def test_set_changes_the_line_in_place(self):
        d = IniDocument(self.text)
        d.set("Toggle Switches", "ToggleLoft", "off")
        self.assertEqual(d.text, self.text.replace("ToggleLoft = on", "ToggleLoft = off"))

    def test_set_changes_every_occurrence(self):
        d = IniDocument("[A]\nk = 1\nk = 2\n")
        d.set("A", "k", "3")
        self.assertEqual(d.value("A", "k"), "3")
        self.assertNotIn("= 1", d.text)

    def test_a_new_key_goes_in_its_section(self):
        d = IniDocument(self.text)
        d.set("Toggle Switches", "Sunlight", "on")
        self.assertLess(d.lines.index("Sunlight = on"), d.lines.index("[Keybinds]"))

    def test_a_new_section_goes_at_the_end(self):
        d = IniDocument(self.text)
        d.set("Highway Colors", "CustomHighwayColors", "on")
        self.assertTrue(d.text.endswith("[Highway Colors]\nCustomHighwayColors = on\n"))
        self.assertIn("; a comment", d.text)

    def test_an_empty_file(self):
        d = IniDocument("")
        d.set("A", "k", "1")
        self.assertEqual(d.text, "[A]\nk = 1\n")

    def test_a_value_is_one_line(self):
        d = IniDocument("[SongListTitles]\nSongListTitle_1 = \n\n[Keybinds]\nRewindKey = Z\n")
        d.set("SongListTitles", "SongListTitle_1", "Mine\n[Keybinds]\r\nRewindKey = Q")
        self.assertEqual(d.value("SongListTitles", "SongListTitle_1"), "Mine [Keybinds] RewindKey = Q")
        self.assertEqual(d.value("Keybinds", "RewindKey"), "Z")
        d.set_entries("Custom Tunings", [("Low\nB", "-5 -5 -5 -5 -5 -5\nX = 1")])
        self.assertEqual([k for k, _ in d.entries("Custom Tunings")], ["Low B"])

    def test_a_list_section(self):
        d = IniDocument("[A]\nk = 1\n\n[Custom Tunings]\n; how to write one\nB Standard = -5 -5 -5 -5 -5 -5\n"
                        "C# Drop B = -5 -3 -3 -3 -3 -3\n\n[Z]\nz = 2\n")
        e = d.entries("custom tunings")
        self.assertEqual([k for k, _ in e], ["B Standard", "C# Drop B"])
        self.assertEqual(e[0][1], "-5 -5 -5 -5 -5 -5")
        d.set_entries("Custom Tunings", [("Open C", "-4 -2 -2 0 1 0"), ("B Standard", "-5 -5 -5 -5 -5 -5")])
        self.assertEqual(d.text, "[A]\nk = 1\n\n[Custom Tunings]\n; how to write one\nOpen C = -4 -2 -2 0 1 0\n"
                                 "B Standard = -5 -5 -5 -5 -5 -5\n\n[Z]\nz = 2\n")
        d.set_entries("Custom Tunings", [])
        self.assertEqual(d.text, "[A]\nk = 1\n\n[Custom Tunings]\n; how to write one\n\n[Z]\nz = 2\n")
        d.set_entries("Custom Tunings", [("F Standard", "1 1 1 1 1 1")])  # after the section's comment
        self.assertEqual([k for k, _ in d.entries("Custom Tunings")], ["F Standard"])
        self.assertLess(d.lines.index("; how to write one"), d.lines.index("F Standard = 1 1 1 1 1 1"))
        n = IniDocument("[A]\nk = 1\n")
        n.set_entries("Custom Tunings", [("X", "0 0 0 0 0 0")])
        self.assertEqual(n.text, "[A]\nk = 1\n\n[Custom Tunings]\nX = 0 0 0 0 0 0\n")


class Folders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rsm-gui-")
        self.addCleanup(shutil.rmtree, self.tmp, True)  # (a cleanup: it runs when a setUp after this one skips too)
        self.home = os.path.join(self.tmp, "home")
        self.game = os.path.join(self.home, "game")
        os.makedirs(self.game)
        self.prefs = Prefs(os.path.join(self.tmp, "config", "app.ini"))

    def store(self, text=None):
        if text is not None:
            with open(os.path.join(self.game, "RSMods.ini"), "w", encoding="utf-8") as f:
                f.write(text)
        return SettingsStore(self.game, self.prefs)


class TheStore(Folders):
    """The Mac app's SettingsStoreTests, and what the app remembers."""

    def test_custom_string_colors_is_two_or_zero(self):
        st = self.store("")
        self.assertFalse(st.is_on("CustomStringColors"))  # the default, 0, is off
        st.toggle("CustomStringColors", True)
        self.assertEqual(st.value(catalog.TOGGLES, "CustomStringColors"), "2")
        self.assertTrue(st.is_on("CustomStringColors"))
        st.toggle("CustomStringColors", False)
        self.assertEqual(st.value(catalog.TOGGLES, "CustomStringColors"), "0")

    def test_separate_note_colors_sets_both_keys_and_needs_its_mode(self):
        st = self.store("")
        st.toggle("SeparateNoteColors", True)
        self.assertEqual((st.value(catalog.TOGGLES, "SeparateNoteColors"), st.value(catalog.SETTINGS, "SeparateNoteColorsMode")), ("on", "2"))
        self.assertTrue(st.is_on("SeparateNoteColors"))
        st.toggle("SeparateNoteColors", False)
        self.assertEqual(st.value(catalog.SETTINGS, "SeparateNoteColorsMode"), "0")
        self.assertFalse(self.store("[Toggle Switches]\nSeparateNoteColors = on\n").is_on("SeparateNoteColors"))

    def test_highway_colors_live_in_their_own_section(self):
        st = self.store("")
        st.toggle("CustomHighwayColors", True)
        self.assertEqual(st.ini.value(catalog.HIGHWAY_COLORS_SECTION, "CustomHighwayColors"), "on")
        self.assertIsNone(st.ini.value(catalog.TOGGLES, "CustomHighwayColors"))

    def test_a_color_is_cleared_to_empty(self):
        st = self.store("")
        self.assertIsNone(st.color_value(catalog.STRING_COLORS, "string0_N"))
        st.set(catalog.STRING_COLORS, "string0_N", "112233")
        self.assertEqual(st.color_value(catalog.STRING_COLORS, "string0_N"), "112233")
        st.set(catalog.STRING_COLORS, "string0_N", "")
        self.assertIsNone(st.color_value(catalog.STRING_COLORS, "string0_N"))

    def test_a_key_the_game_just_wrote_is_not_lost(self):
        st = self.store("[Mod Settings]\nSunlightMode = 1\n")
        path = os.path.join(self.game, "RSMods.ini")
        with open(path + ".new", "w") as f:   # what rsm_set does: a new file over the old one
            f.write("[Mod Settings]\nSunlightMode = 2\n")
        os.utime(path + ".new", (time.time() + 5, time.time() + 5))
        os.replace(path + ".new", path)
        reloads = st.reloads
        st.set(catalog.TOGGLES, "ToggleLoft", "on")
        with open(path) as f:
            saved = f.read()
        self.assertIn("SunlightMode = 2", saved)
        self.assertIn("ToggleLoft = on", saved)
        self.assertEqual(st.reloads, reloads + 1)  # read again: the window draws it, though the save left no change to see
        self.assertFalse(st.reload_if_changed())

    def test_a_file_that_cant_be_read_is_not_saved_over(self):
        path = os.path.join(self.game, "RSMods.ini")
        st = self.store()                     # none yet: the first change makes it
        self.assertEqual(st.status, "No RSMods.ini yet: it is created when you change a setting")
        self.assertIsNone(st.problem)
        st.set(catalog.TOGGLES, "ToggleLoft", "on")
        self.assertTrue(os.path.isfile(path))
        os.remove(path)
        os.makedirs(path)                     # a folder of that name: it can't be read
        st = self.store()
        self.assertTrue(st.problem.startswith("Couldn't read RSMods.ini: "), st.problem)
        st.set(catalog.TOGGLES, "ToggleLoft", "off")
        self.assertEqual(st.status, "Not saved: RSMods.ini couldn't be read.")
        self.assertTrue(st.problem.startswith("Couldn't read RSMods.ini: "))  # (no save was tried)
        self.assertFalse(os.path.exists(path + ".rearmed-mods-app"))
        os.rmdir(path)
        text = "; mine\n[Toggle Switches]\nToggleLoft = on\nFretless = on\n"
        st = self.store(text)
        if os.geteuid() != 0:                 # (root reads it all the same)
            os.chmod(path, 0)
            st.use(self.game)
            self.assertTrue(st.problem.startswith("Couldn't read RSMods.ini: "), st.problem)
            st.toggle("Fretless", False)
            reloads = st.reloads
            self.assertFalse(st.reload_if_changed())  # tried again, still unreadable: the page isn't drawn again
            self.assertEqual(st.reloads, reloads)
            os.chmod(path, 0o644)
            with open(path) as f:
                self.assertEqual(f.read(), text)
            self.assertTrue(st.reload_if_changed())   # read again once it can be, though chmod left its date
        self.assertIsNone(st.problem)
        st.toggle("Fretless", False)
        with open(path) as f:
            self.assertEqual(f.read(), text.replace("Fretless = on", "Fretless = off"))

    def test_the_backup_status_says_what_happened(self):
        def backed_up():
            out = []
            done = threading.Event()
            self.store().back_up_profiles(even_if_off=True, done=lambda status: (out.append(status), done.set()))
            self.assertTrue(done.wait(30))
            return out[0]
        self.assertEqual(backed_up(), "No profiles found to back up")
        steam = os.path.join(self.home, "steam")
        for account in ("123", "456"):
            os.makedirs(os.path.join(steam, account, "221680", "remote"))
            with open(os.path.join(steam, account, "221680", "remote", "LocalProfiles.json"), "w") as f:
                f.write("list")
        self.assertEqual(backed_up(), "Backed up the profiles (2 save folders)")
        self.assertEqual(backed_up(), "The profiles haven't changed since their last backup")
        shutil.rmtree(os.path.join(self.game, backups.ROOT_NAME, "456"))
        with open(os.path.join(self.game, backups.ROOT_NAME, "456"), "w") as f:  # a file where its backups go
            f.write("")
        self.assertEqual(backed_up(), "Couldn't back up the profiles: Not a directory")

    def test_a_key_of_a_mod_that_is_off_is_no_conflict(self):
        both = "[Toggle Switches]\nCameraDirector = on\nRainbowNotes = on\n[Keybinds]\nCameraSideKey = N\nRainbowNotesKey = N\n"
        self.assertIn("Keybinds/CameraSideKey", self.store(both).duplicate_keys())
        self.assertNotIn("Keybinds/CameraSideKey", self.store(both.replace("RainbowNotes = on", "RainbowNotes = off")).duplicate_keys())

    def test_a_key_that_does_nothing_on_linux_is_no_conflict(self):
        for b in catalog.KEYS_NOT_ON_LINUX:
            self.assertIn(b, [k[2] for k in catalog.MOD_KEYBINDS])
        both = "[Toggle Switches]\nCameraDirector = on\nSongAssistant = on\n[Keybinds]\nCameraSideKey = A\nAssistantTalkKey = A\n"
        self.assertEqual(self.store(both).duplicate_keys(), set())

    def test_new_keys_round_trip_through_the_file(self):
        st = self.store("")
        self.assertIsNone(st.ini.value(catalog.SEVEN_STRING, "lowrange"))  # absent: the library's default, on
        self.assertEqual(catalog.DEFAULTS[catalog.SEVEN_STRING]["lowrange"], "1")
        st.set(catalog.SEVEN_STRING, "spacing_bass5", "1.5")
        st.set(catalog.SEVEN_STRING, "diagrams7", "0")
        again = self.store()
        self.assertEqual((again.value(catalog.SEVEN_STRING, "spacing_bass5"), again.value(catalog.SEVEN_STRING, "diagrams7")), ("1.5", "0"))

    def test_the_enumeration_mode_is_kept_while_the_mod_is_off(self):
        st = self.store("")
        self.assertEqual(st.enumeration_mode, "manual")
        st.enumeration_mode = "automatic"
        self.assertEqual(st.value(catalog.TOGGLES, "ForceReEnumeration"), "off")  # the mod is off: the file is as it was
        st.toggle("ForceReEnumeration", True)
        self.assertEqual(st.value(catalog.TOGGLES, "ForceReEnumeration"), "automatic")
        st.toggle("ForceReEnumeration", False)
        self.assertEqual(SettingsStore(self.game, Prefs(self.prefs.path)).enumeration_mode, "automatic")

    def test_numbers_in_the_files_units(self):
        st = self.store("[Mod Settings]\nRewindBy = 5000\n")
        self.assertEqual(st.number("RewindBy", 1000), 5.0)
        st.set_number("RewindBy", 7.5, 1000)
        self.assertEqual(st.value(catalog.SETTINGS, "RewindBy"), "7500")
        for typed, written in ((2.5, "3"), (6.5, "7"), (-2.5, "-3"), (2.4, "2"), (-0.4, "0")):  # (as the Mac rounds)
            st.set_number("SecondaryMonitorXPosition", typed)
            self.assertEqual(st.value(catalog.SETTINGS, "SecondaryMonitorXPosition"), written)
        st = self.store("[Mod Settings]\nSecondaryMonitorXPosition = nan\nSecondaryMonitorYPosition = -inf\n")
        self.assertEqual((st.number("SecondaryMonitorXPosition"), st.number("SecondaryMonitorYPosition")), (0.0, 0.0))

    def test_the_file_is_kept_but_for_the_line_changed(self):
        text = "; mine\n[Toggle Switches]\n; about the loft\nToggleLoft = off\nSomethingElse = 7\n"
        st = self.store(text)
        st.toggle("ToggleLoft", True)
        with open(st.ini_path) as f:
            self.assertEqual(f.read(), text.replace("ToggleLoft = off", "ToggleLoft = on"))
        self.assertEqual(st.status, "Saved. The game picks up changes while it runs.")

    def test_a_folder_that_is_not_there_and_one_chosen(self):
        st = SettingsStore(os.path.join(self.tmp, "nowhere", "game"), self.prefs)
        self.assertFalse(st.folder_exists)
        self.assertIn("wasn't found", st.problem)
        st.set(catalog.TOGGLES, "ToggleLoft", "on")
        self.assertEqual(st.problem, "Not saved: the game folder wasn't found.")
        st.use(self.game)
        self.assertIsNone(st.problem)
        self.assertEqual(SettingsStore(None, Prefs(self.prefs.path)).game_folder, self.game)  # remembered
        self.assertEqual(st.home, self.home)

    def test_editions(self):
        lp = os.path.join(self.home, "learn-play", "game")
        self.assertFalse(self.store().has_other_edition)
        os.makedirs(lp)
        st = self.store()
        self.assertTrue(st.has_other_edition)
        self.assertFalse(st.is_learn_play)
        st.show_learn_play(True)
        self.assertEqual((st.game_folder, st.is_learn_play, st.home), (lp, True, self.home))
        self.assertEqual(st.ini_path, os.path.join(lp, "RSMods.ini"))  # each edition its own
        self.assertEqual(SettingsStore(None, Prefs(self.prefs.path)).game_folder, lp)  # remembered
        self.assertTrue(st.has_other_edition)
        st.show_learn_play(False)
        self.assertEqual((st.game_folder, st.is_learn_play), (self.game, False))
        os.rmdir(self.game)
        self.assertTrue(st.has_other_edition)   # the one shown is gone: the switch leads to the one there is
        st.show_learn_play(True)
        self.assertFalse(st.has_other_edition)  # Learn & Play alone

    def test_a_remembered_game_that_was_removed_opens_on_the_other(self):
        lp = os.path.join(self.home, "learn-play", "game")
        os.makedirs(lp)
        for gone, there in ((lp, self.game), (self.game, lp)):
            self.prefs.set("GameFolder", gone)
            os.rmdir(gone)
            st = SettingsStore(None, self.prefs)
            self.assertEqual((st.game_folder, st.problem, st.has_other_edition), (there, None, False))
            os.makedirs(gone)
            self.assertEqual(SettingsStore(None, self.prefs).game_folder, gone)  # still the one remembered
        os.rmdir(lp)
        self.assertEqual(SettingsStore(lp, self.prefs).game_folder, lp)  # one asked for is the one shown
        os.rmdir(self.game)
        self.assertIn("wasn't found", SettingsStore(None, self.prefs).problem)  # neither is there

    def test_learn_play_alone_is_the_folder_shown_first(self):
        old = os.environ.get("RS_NATIVE_HOME")
        self.addCleanup(lambda: os.environ.__setitem__("RS_NATIVE_HOME", old) if old is not None
                        else os.environ.pop("RS_NATIVE_HOME", None))
        os.environ["RS_NATIVE_HOME"] = self.home
        self.assertEqual(store_module.default_game_folder(), self.game)
        os.makedirs(os.path.join(self.home, "learn-play", "game"))
        self.assertEqual(store_module.default_game_folder(), self.game)  # both: the Mac game's
        os.rmdir(self.game)
        self.assertEqual(store_module.default_game_folder(), os.path.join(self.home, "learn-play", "game"))

    def test_the_profiles_of_both_editions_are_backed_up(self):
        lp = os.path.join(self.home, "learn-play", "game")
        for edition, account in ((self.home, "123"), (os.path.dirname(lp), "456")):
            remote = os.path.join(edition, "steam", account, "221680", "remote")
            os.makedirs(remote)
            with open(os.path.join(remote, "LocalProfiles.json"), "w") as f:
                f.write("list")
        os.makedirs(lp, exist_ok=True)
        out, done = [], threading.Event()
        SettingsStore(lp, self.prefs).back_up_profiles(even_if_off=True, done=lambda s: (out.append(s), done.set()))
        self.assertTrue(done.wait(30))
        self.assertEqual(out[0], "Backed up the profiles (2 save folders)")
        # each into its own game folder
        self.assertTrue(os.path.isdir(os.path.join(self.game, backups.ROOT_NAME, "123", backups.TIER_NAME)))
        self.assertTrue(os.path.isdir(os.path.join(lp, backups.ROOT_NAME, "456", backups.TIER_NAME)))

    def test_each_editions_backups_are_kept_by_its_own_settings(self):
        lp = os.path.join(self.home, "learn-play", "game")
        editions = {self.game: os.path.join(self.home, "steam"), lp: os.path.join(self.home, "learn-play", "steam")}
        save = lambda folder: os.path.join(editions[folder], "123", "221680", "remote")
        tier = lambda folder: os.path.join(folder, backups.ROOT_NAME, "123", backups.TIER_NAME)

        def back_up(shown, mac, learn_play, mac_has, lp_has, status, even_if_off=False):
            """Both editions, each with 5 backups, changed profiles and an RSMods.ini: how many each has after it."""
            shutil.rmtree(self.home)
            for folder, text in ((self.game, mac), (lp, learn_play)):
                os.makedirs(save(folder))
                with open(os.path.join(save(folder), "LocalProfiles.json"), "w") as f:
                    f.write("list")
                for day in range(1, 6):
                    os.makedirs(os.path.join(tier(folder), "2026-01-0%d_10-00-00" % day))
                if text is UNREADABLE:
                    os.mkdir(os.path.join(folder, "RSMods.ini"))
                elif text is not None:
                    with open(os.path.join(folder, "RSMods.ini"), "w") as f:
                        f.write(text)
            out, done = [], threading.Event()
            SettingsStore(shown, self.prefs).back_up_profiles(even_if_off, lambda s: (out.append(s), done.set()))
            done.wait(30 if status else 0.2)
            self.assertEqual((len(backups.backups(tier(self.game))), len(backups.backups(tier(lp))), out),
                             (mac_has, lp_has, [status] if status else []), (shown, mac, learn_play, even_if_off))
        UNREADABLE = object()  # (a folder of its name: root can't read that either)
        ini = lambda switch, keep: "[GUI Settings]\nBackupProfile = %s\nNumberOfBackups = %s\n" % (switch, keep)
        both = "Backed up the profiles (2 save folders)"
        one = "%s: Backed up the profiles (1 save folder)"
        for shown in (self.game, lp):  # the edition shown says nothing about the other
            back_up(shown, ini("on", 50), ini("on", 2), 6, 2, both)
            back_up(shown, ini("on", 2), ini("on", 50), 2, 6, both)
            back_up(shown, ini("off", 2), ini("on", 3), 5, 3, one % "Learn & Play")
            back_up(shown, ini("on", 3), ini("off", 2), 3, 5, one % "Mac game")
            back_up(shown, ini("off", 2), ini("off", 2), 5, 5, None)
            back_up(shown, None, "", 6, 6, both)                           # no file, no key: on, and 50
            back_up(shown, ini("on", "many"), ini("on", ""), 6, 6, both)   # no number: 50
            back_up(shown, ini("on", 0), ini("on", -3), 1, 1, both)        # never less than the one just made
            back_up(shown, ini("on", 2), UNREADABLE, 2, 6, both)           # can't be read: on, and none deleted
            back_up(shown, UNREADABLE, ini("off", 2), 6, 5, one % "Mac game")
            # Back Up Now: both, each keeping its own number
            back_up(shown, ini("off", 2), ini("on", 3), 2, 3, both, True)
            back_up(shown, ini("on", 3), ini("off", 2), 3, 2, both, True)
            back_up(shown, ini("off", 4), ini("off", 50), 4, 6, both, True)

    def test_the_backups_kept_are_the_files_as_it_is_now(self):
        lp = os.path.join(self.home, "learn-play", "game")
        os.makedirs(lp)
        st = self.store("[GUI Settings]\nNumberOfBackups = 9\n")
        self.assertEqual((st.backups_kept(self.game), st.backups_kept(lp)), (9, 50))
        st.set(catalog.GUI_SETTINGS, "NumberOfBackups", "8")
        self.assertEqual((st.backups_kept(self.game), st.backups_kept(lp)), (8, 50))
        for folder, keep in ((self.game, 7), (lp, 6)):  # an editor's or the game's change, not read again yet
            path = os.path.join(folder, "RSMods.ini")
            with open(path, "w") as f:
                f.write("[GUI Settings]\nNumberOfBackups = %d\n" % keep)
            os.utime(path, (time.time() + 3, time.time() + 3))
        self.assertEqual((st.backups_kept(self.game), st.backups_kept(lp)), (7, 6))
        os.makedirs(st.ini_path + ".rearmed-mods-app")  # a change that can't be saved: the number the page shows
        st.set(catalog.GUI_SETTINGS, "NumberOfBackups", "20")
        self.assertIn("Couldn't save", st.problem)
        self.assertEqual((st.backups_kept(self.game), st.backups_kept(lp)), (20, 6))
        self.assertEqual(st.game_folder, self.game)  # and the edition shown stays

    def test_the_tones_the_library_listed(self):
        st = self.store("")
        self.assertEqual(st.profile_tones(), [])
        os.makedirs(os.path.join(self.game, "rearmed-mods"))
        with open(os.path.join(self.game, "rearmed-mods", "tones.txt"), "w") as f:
            f.write("guitar\tMy Lead\nbass\tLow One\nnonsense\n")
        self.assertEqual(st.profile_tones(), [("My Lead", False), ("Low One", True)])


class TheLibrary(Folders):
    """The Mac app's ModsLibraryTests: the Mac game and Learn & Play."""

    def setUp(self):
        super().setUp()
        self.lp_game = os.path.join(self.home, "learn-play", "game")
        os.makedirs(self.lp_game)

    def lp_installed(self):
        return os.path.join(self.home, "learn-play", "mods", library.FILE_NAME)

    def tagged(self, version, name):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as f:
            f.write(b"\x7fELF...rearmed-mods-version:" + version.encode() + b"\0rest " + name.encode())
        return path

    def library(self, version="0.7.0", running=lambda: False):
        return library.ModsLibrary(self.tagged(version, "carried.so"), running)

    def installed(self):
        return os.path.join(self.home, "mods", library.FILE_NAME)

    def test_no_rearmed(self):
        lib = self.library()
        lib.refresh(os.path.join(self.tmp, "elsewhere", "game"))
        self.assertEqual(lib.state, (library.NO_REARMED, None))

    def test_an_app_without_the_library(self):
        lib = library.ModsLibrary("", lambda: False)
        lib.refresh(self.game)
        self.assertEqual(lib.state, (library.NO_BUNDLED, None))

    def test_install_and_remove_cover_both_editions(self):
        lib = self.library()
        lib.refresh(self.game)
        self.assertEqual(lib.state, (library.NOT_INSTALLED, None))
        self.assertEqual(lib.detail(), "Install them into RS Re-ARMed's mods folders. The settings below work either way.")
        lib.install(self.game)
        self.assertEqual(lib.state, (library.INSTALLED, "0.7.0"))
        self.assertEqual(lib.message, "Installed. Start RS Re-ARMed to use the mods.")
        self.assertTrue(os.access(self.installed(), os.X_OK) and os.access(self.lp_installed(), os.X_OK))
        self.assertEqual((lib.title(), lib.kind()), ("Mods 0.7.0 installed", "good"))
        lib.refresh(self.lp_game)
        self.assertEqual(lib.state, (library.INSTALLED, "0.7.0"))  # the same from Learn & Play's folder
        lib.uninstall(self.lp_game)
        self.assertEqual(lib.state, (library.NOT_INSTALLED, None))
        self.assertFalse(os.path.exists(self.installed()) or os.path.exists(self.lp_installed()))

    def test_only_one_edition_installed(self):
        shutil.rmtree(os.path.dirname(self.lp_game))
        lib = self.library()
        lib.install(self.game)
        self.assertEqual(lib.state, (library.INSTALLED, "0.7.0"))
        self.assertEqual(lib.detail(), "RS Re-ARMed loads them at startup. Settings take effect while the game runs.")
        self.assertFalse(os.path.exists(os.path.join(self.home, "learn-play")))
        lib.uninstall(self.game)
        os.rmdir(self.game)
        os.makedirs(self.lp_game)  # Learn & Play alone
        lib.refresh(self.lp_game)
        self.assertEqual(lib.detail(), "Install them into RS Re-ARMed's mods folder. The settings below work either way.")
        lib.install(self.lp_game)
        self.assertEqual(lib.state, (library.INSTALLED, "0.7.0"))
        self.assertTrue(os.path.isfile(self.lp_installed()))
        self.assertFalse(os.path.exists(self.installed()))

    def test_the_other_machines_library_is_not_installed(self):
        self.addCleanup(setattr, library, "MACHINE", library.MACHINE)

        def built_for(e_machine, name, version="0.7.0"):
            path = self.tagged(version, name)
            with open(path, "rb") as f:
                tag = f.read()
            with open(path, "wb") as f:
                f.write(b"\x7fELF" + bytes(14) + bytes([e_machine, 0]) + tag)
            return path

        x86_64, arm64 = built_for(0x3E, "x86_64.so"), built_for(0xB7, "aarch64.so", "0.6.0")
        for machine, right, wrong, texts in (
                ("aarch64", arm64, x86_64, ("This app is for x86-64 PCs", "This PC is arm64. To install the mods, "
                 "download Re-ARMed_Mods-0.7.0-aarch64.AppImage. The settings below work either way.")),
                ("x86_64", x86_64, arm64, ("This app is for arm64 PCs", "This PC is x86-64. To install the mods, "
                 "download Re-ARMed_Mods-0.6.0-x86_64.AppImage. The settings below work either way."))):
            library.MACHINE = machine
            lib = library.ModsLibrary(right, lambda: False)
            lib.install(self.lp_game)
            self.assertEqual(lib.state[0], library.INSTALLED)
            lib = library.ModsLibrary(wrong, lambda: False)
            lib.refresh(self.lp_game)
            self.assertEqual(lib.state, (library.OTHER_MACHINE, None))
            lib.install(self.lp_game)
            self.assertEqual(lib.state, (library.OTHER_MACHINE, None))
            self.assertEqual((lib.title(), lib.detail(), lib.message, lib.kind()), texts + (None, "warning"))
            self.assertTrue(filecmp.cmp(self.lp_installed(), right, shallow=False))  # the one that works stays
        shutil.copy(built_for(0xB7, "newer.so", "0.8.0"), self.lp_installed())  # (a home copied from the other machine)
        lib = library.ModsLibrary(x86_64, lambda: False)
        lib.refresh(self.lp_game)
        self.assertEqual(lib.state, (library.UPDATE_AVAILABLE, "0.8.0"))  # newer, but the game can't load it
        lib.install(self.lp_game)
        self.assertTrue(filecmp.cmp(self.lp_installed(), x86_64, shallow=False))
        library.MACHINE = "arm64"  # (a Mac's name, where the tests run: neither of Linux's two)
        self.assertIsNone(library.other_machine(x86_64))

    def test_an_edition_without_it_is_named(self):
        lib = self.library()
        lib.install(self.game)
        os.remove(self.lp_installed())
        lib.refresh(self.game)
        self.assertEqual((lib.state, lib.kind()), ((library.MISSING, None), "action"))
        self.assertEqual(lib.title(), "The mods are missing from Learn & Play")
        self.assertEqual(lib.detail(), "Install version 0.7.0 there too.")
        os.rename(self.installed(), self.lp_installed())
        lib.refresh(self.lp_game)
        self.assertEqual(lib.title(), "The mods are missing from the Mac game")
        shutil.copy(self.tagged("0.6.0", "old.so"), self.lp_installed())
        lib.refresh(self.game)
        self.assertEqual(lib.detail(), "Install version 0.7.0 there, and update Learn & Play from 0.6.0.")
        lib.install(self.game)
        self.assertEqual(lib.state, (library.INSTALLED, "0.7.0"))

    def test_an_edition_without_it_beside_a_newer_one(self):
        lib = self.library()
        lib.install(self.game)
        os.remove(self.installed())
        shutil.copy(self.tagged("0.10.0", "new.so"), self.lp_installed())
        lib.refresh(self.game)
        self.assertEqual(lib.title(), "The mods are missing from the Mac game")
        self.assertEqual(lib.detail(), "Install version 0.7.0 there. Learn & Play keeps its newer 0.10.0.")
        lib.install(self.game)
        self.assertEqual((library.version_of(self.installed()), library.version_of(self.lp_installed())),
                         ("0.7.0", "0.10.0"))
        self.assertEqual(lib.state, (library.NEWER_INSTALLED, "0.10.0"))
        os.rename(self.lp_installed(), self.installed())
        lib.refresh(self.game)
        self.assertEqual(lib.detail(), "Install version 0.7.0 there. The Mac game keeps its newer 0.10.0.")

    def test_an_older_library_is_an_update_and_a_newer_one_never(self):
        lib = self.library()
        os.makedirs(os.path.dirname(self.installed()))
        os.makedirs(os.path.dirname(self.lp_installed()))
        shutil.copy(self.tagged("0.6.0", "old.so"), self.installed())
        shutil.copy(self.tagged("0.6.0", "old.so"), self.lp_installed())
        lib.refresh(self.game)
        self.assertEqual(lib.state, (library.UPDATE_AVAILABLE, "0.6.0"))
        self.assertEqual(lib.detail(), "Installed: 0.6.0. Update to this app's version.")
        shutil.copy(self.tagged("0.7.0", "carried.so"), self.installed())  # the app's in one, an older one in the other
        lib.refresh(self.game)
        self.assertEqual(lib.state, (library.UPDATE_AVAILABLE, "0.6.0"))
        shutil.copy(self.tagged("0.6.0", "old.so"), self.installed())
        shutil.copy(self.tagged("0.10.0", "new.so"), self.lp_installed())  # an older one and a newer one
        lib.refresh(self.game)
        self.assertEqual(lib.state, (library.UPDATE_AVAILABLE, "0.6.0"))
        lib.install(self.game)
        self.assertEqual(library.version_of(self.lp_installed()), "0.10.0")
        self.assertEqual(lib.state, (library.NEWER_INSTALLED, "0.10.0"))
        shutil.copy(self.tagged("0.6.0", "old.so"), self.lp_installed())
        shutil.copy(self.tagged("0.7.0", "other-build.so"), self.installed())  # the same version, another file
        lib.refresh(self.game)
        self.assertEqual(lib.state, (library.UPDATE_AVAILABLE, "0.7.0"))

    def test_song_assistants_part_goes_with_the_library(self):
        part, installed = os.path.join(self.tmp, "assistant"), os.path.join(self.home, "assistant")

        def put(folder, name, text):
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, name), "w") as f:
                f.write(text)
        for name in ("server.py", "songs.py", "GUIDE.md", "test_assistant.py"):
            put(part, name, name + " 1")
        put(os.path.join(part, "listen"), "listen.m", "the Mac's")
        lib = library.ModsLibrary(self.tagged("0.7.0", "carried.so"), lambda: False, part)
        lib.install(self.lp_game)  # (from either game's folder, one for both)
        self.assertEqual(lib.state, (library.INSTALLED, "0.7.0"))
        self.assertEqual(sorted(os.listdir(installed)), ["GUIDE.md", "server.py", "songs.py"])
        put(installed, "notes.txt", "the player's")  # a file of its own is no update
        lib.refresh(self.game)
        self.assertEqual(lib.state, (library.INSTALLED, "0.7.0"))
        put(part, "server.py", "server.py 2")
        os.remove(os.path.join(part, "songs.py"))
        lib.refresh(self.game)
        self.assertEqual(lib.state, (library.UPDATE_AVAILABLE, "0.7.0"))
        lib.install(self.game)
        self.assertEqual(lib.state, (library.INSTALLED, "0.7.0"))
        self.assertEqual(sorted(os.listdir(installed)), ["GUIDE.md", "notes.txt", "server.py"])
        self.assertTrue(filecmp.cmp(os.path.join(part, "server.py"), os.path.join(installed, "server.py"), shallow=False))
        shutil.copy(self.tagged("0.10.0", "new.so"), self.installed())  # a newer library's stay as they are
        put(installed, "server.py", "server.py 3")
        lib.install(self.game)
        self.assertEqual(lib.state, (library.NEWER_INSTALLED, "0.10.0"))
        with open(os.path.join(installed, "server.py")) as f:
            self.assertEqual(f.read(), "server.py 3")
        lib.uninstall(self.game)
        self.assertFalse(os.path.exists(installed))
        put(installed, "notes.txt", "another program's")  # a folder without the server is not the mods'
        lib.uninstall(self.game)
        self.assertTrue(os.path.exists(installed))

    def test_nothing_changes_while_the_game_runs(self):
        lib = self.library(running=lambda: True)
        lib.install(self.game)
        self.assertFalse(os.path.exists(self.installed()))
        self.assertEqual(lib.message, "Quit RS Re-ARMed first.")
        lib.refresh(self.game)
        self.assertIsNone(lib.message)  # gone once the app looks again

    def test_either_editions_program_running_is_the_game_running(self):
        seen = []
        real = library.subprocess.run
        self.addCleanup(setattr, library.subprocess, "run", real)

        class Done:
            def __init__(self, code):
                self.returncode = code
        library.subprocess.run = lambda argv, **_: (seen.append(argv[-1]), Done(0 if argv[-1] == "rs2014_lp" else 1))[1]
        self.assertTrue(library.game_running())
        self.assertEqual(seen, ["rs-rearmed", "rs2014_lp"])

    def command_line(self, *arguments, version="0.7.0", running=False, carried=None):
        """--install, as RS Re-ARMed's installer runs it, with the repository's Song Assistant: (exit status, stdout, stderr)"""
        carried = self.tagged(version, "carried.so") if carried is None else carried
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(library, "carried", lambda: carried), \
                mock.patch.object(library.ModsLibrary.__init__, "__defaults__", (None, lambda: running, None)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                status = library.main(list(arguments or ("--install", "--home", self.home)))
            except SystemExit as e:
                status = e.code
        return status, out.getvalue(), err.getvalue()

    def test_command_line_install(self):
        for wrong in (["--install", "--home"], ["--install", "--home", ""], ["--install", "--hom", self.home],
                      ["--install", "x"], ["--home", self.home]):
            self.assertEqual(self.command_line(*wrong)[0], 2, wrong)
        self.assertFalse(os.path.exists(self.installed()))
        done = (0, "Installed. Start RS Re-ARMed to use the mods.\n", "")
        self.assertEqual(self.command_line(), done)
        self.assertEqual([library.version_of(p) for p in (self.installed(), self.lp_installed())], ["0.7.0"] * 2)
        self.assertEqual(self.command_line(), done)  # again: the same
        # Song Assistant's server, as it was installed, answers an assistant with its tools
        ask = '{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}\n'
        ran = subprocess.run([sys.executable, os.path.join(self.home, "assistant", "server.py")], input=ask,
                             capture_output=True, text=True, timeout=60, env=dict(os.environ, ASSISTANT_HOME=self.home))
        self.assertIn('"game_state"', ran.stdout, ran.stderr)

    def test_command_line_install_refuses(self):
        self.assertEqual(self.command_line(running=True), (1, "", "Quit RS Re-ARMed first.\n"))
        elsewhere = os.path.join(self.tmp, "elsewhere")
        self.assertEqual(self.command_line("--install", "--home", elsewhere),
                         (1, "", "RS Re-ARMed is not installed in %s.\n" % elsewhere))
        self.assertEqual(self.command_line(carried="")[0], 1)
        x86_64 = os.path.join(self.tmp, "x86_64.so")
        with open(x86_64, "wb") as f:
            f.write(b"\x7fELF" + b"\0" * 14 + b"\x3e\0" + b"rearmed-mods-version:0.7.0\0")
        with mock.patch.object(library, "MACHINE", "aarch64"):
            status, _, err = self.command_line(carried=x86_64)
        self.assertEqual(status, 1)
        self.assertIn("Re-ARMed_Mods-0.7.0-aarch64.AppImage", err)
        self.assertFalse(os.path.exists(self.installed()) or os.path.exists(self.lp_installed()))

    def test_command_line_install_leaves_a_newer_library(self):
        self.command_line(version="0.8.0")
        os.remove(self.lp_installed())
        self.assertEqual(self.command_line(),
                         (0, "Version 0.8.0 is installed, newer than this app's: it stays.\n", ""))
        self.assertEqual([library.version_of(p) for p in (self.installed(), self.lp_installed())], ["0.8.0", "0.7.0"])

    def test_versions(self):
        self.assertTrue(library.is_newer("0.10.0", "0.9.9"))
        self.assertFalse(library.is_newer("0.7.0", "0.7.0"))
        self.assertFalse(library.is_newer("unknown", "0.1.0"))
        self.assertIsNone(library.version_of(os.path.join(self.tmp, "absent")))


class TheBackups(unittest.TestCase):
    """The Mac app's ProfileBackupsTests."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="rsm-backups-")
        self.game = os.path.join(self.home, "game")
        self.save = os.path.join(self.home, "steam", "123", "221680", "remote")
        self.tier = os.path.join(self.game, "Profile_AutoBackups", "123", "Before GUI")
        os.makedirs(self.save), os.makedirs(self.game)
        self.write("LocalProfiles.json", "list"), self.write("ABCD_PRFLDB", "profile")

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def write(self, name, text):
        with open(os.path.join(self.save, name), "w") as f:
            f.write(text)

    @staticmethod
    def at(seconds):
        return datetime.datetime.fromtimestamp(1_800_000_000 + seconds, datetime.timezone.utc)

    def test_copies_changed_folders_and_keeps_the_newest(self):
        first = backups.back_up(self.game, 2, self.at(0))
        self.assertEqual([os.path.basename(p) for p in first], ["2027-01-15_08-00-00"])
        with open(os.path.join(first[0], "ABCD_PRFLDB")) as f:
            self.assertEqual(f.read(), "profile")
        self.assertEqual(backups.state(first[0]), backups.state(self.save))  # the files' times are kept
        self.assertEqual(backups.back_up(self.game, 2, self.at(60)), [])     # nothing changed
        for i, text in enumerate(["two", "three!"]):
            self.write("ABCD_PRFLDB", text)
            self.assertEqual(len(backups.back_up(self.game, 2, self.at(120 * (i + 1)))), 1)
        kept = backups.backups(self.tier)
        self.assertEqual([os.path.basename(p) for p in kept], ["2027-01-15_08-02-00", "2027-01-15_08-04-00"])
        with open(os.path.join(kept[1], "ABCD_PRFLDB")) as f:
            self.assertEqual(f.read(), "three!")

    def test_only_account_folders_with_a_profile_list(self):
        os.makedirs(os.path.join(self.home, "steam", "notanaccount", "221680", "remote"))
        os.makedirs(os.path.join(self.home, "steam", "456", "221680", "remote"))
        self.assertEqual([a for a, _ in backups.save_folders(os.path.join(self.home, "steam"))], ["123"])

    def test_other_folders_in_the_tier_are_left_alone(self):
        os.makedirs(os.path.join(self.tier, "my notes"))
        backups.back_up(self.game, 1, self.at(0))
        self.write("ABCD_PRFLDB", "changed")
        backups.back_up(self.game, 1, self.at(600))
        self.assertTrue(os.path.isdir(os.path.join(self.tier, "my notes")))
        self.assertEqual(len(backups.backups(self.tier)), 1)

    def test_a_backup_that_fails_says_why(self):
        os.makedirs(os.path.dirname(self.tier))
        with open(self.tier, "w") as f:   # a file where the backups go
            f.write("")
        failed = []
        self.assertEqual(backups.back_up(self.game, 2, self.at(0), failed), [])
        self.assertEqual(failed, ["File exists"])
        # copytree's error holds each file's: the reason, without its number and path
        error = shutil.Error([("a", "b", "[Errno 28] No space left on device: 'b'")])
        self.assertEqual(backups._reason(error), "No space left on device")
        self.assertEqual(backups._reason(shutil.Error([])), "a file couldn't be copied")


class TheLauncher(unittest.TestCase):
    """rearmed-mods --menu from the AppImage: the menu's entry starts a copy of it kept in the data folder."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rsm-launcher-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.appdir = os.path.join(self.tmp, "AppDir")
        share = os.path.join(self.appdir, "usr", "share", "rearmed-mods")  # (as linux/appimage.sh lays it out)
        os.makedirs(os.path.join(share, "linux", "gui"))
        os.makedirs(os.path.join(share, "gui", "icon"))
        shutil.copy(os.path.join(HERE, "rearmed-mods"), os.path.join(share, "linux", "gui"))
        with open(os.path.join(share, "gui", "icon", "AppIcon.svg"), "w") as f:
            f.write("<svg/>")
        self.launcher = os.path.join(share, "linux", "gui", "rearmed-mods")
        self.appimage = os.path.join(self.tmp, "Re-ARMed_Mods-1.0-x86_64.AppImage")
        self.data = os.path.join(self.tmp, "data")
        self.entry = os.path.join(self.data, "applications", "rearmed-mods.desktop")
        self.kept = os.path.join(self.data, "rearmed-mods", "Re-ARMed_Mods.AppImage")

    def menu(self, text, readable=True):
        """rearmed-mods --menu from an AppImage of TEXT, which can't be copied unless READABLE (a full disk's case)."""
        if os.path.exists(self.appimage):
            os.chmod(self.appimage, 0o644)
        with open(self.appimage, "w") as f:
            f.write(text)
        os.chmod(self.appimage, 0o755 if readable else 0)
        env = dict(os.environ, APPIMAGE=self.appimage, APPDIR=self.appdir, XDG_DATA_HOME=self.data)
        return subprocess.run(["sh", self.launcher, "--menu"], env=env, capture_output=True, text=True)

    def test_a_copy_that_fails_leaves_the_menu_as_it_was(self):
        if os.geteuid() == 0:
            self.skipTest("root reads an unreadable file all the same")
        done = self.menu("the first", readable=False)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("couldn't copy the AppImage and its icon", done.stderr)
        self.assertFalse(os.path.exists(self.entry))
        self.assertEqual(os.listdir(os.path.dirname(self.kept)), [])  # (no part of a copy left)
        done = self.menu("the first")
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(self.entry) as f:
            entry = f.read()
        self.assertIn('Exec="%s"' % self.kept, entry)
        done = self.menu("a newer one", readable=False)  # the entry and the copy kept before stay as they were
        self.assertEqual(done.returncode, 1, done.stdout)
        with open(self.entry) as f:
            self.assertEqual(f.read(), entry)
        with open(self.kept) as f:
            self.assertEqual(f.read(), "the first")
        self.assertEqual(os.listdir(os.path.dirname(self.kept)), [os.path.basename(self.kept)])

    def test_install_needs_no_window_and_writes_no_entry(self):
        share = os.path.dirname(self.launcher)
        for name in os.listdir(HERE):
            if name.endswith(".py"):
                shutil.copy(os.path.join(HERE, name), share)
        with open(os.path.join(share, library.FILE_NAME), "wb") as f:
            f.write(b"\x7fELF...rearmed-mods-version:0.7.0\0")
        bin_dir = os.path.join(self.tmp, "bin")  # (no game is running, whatever this machine runs)
        os.makedirs(bin_dir)
        with open(os.path.join(bin_dir, "pgrep"), "w") as f:
            f.write("#!/bin/sh\nexit 1\n")
        os.chmod(os.path.join(bin_dir, "pgrep"), 0o755)
        home = os.path.join(self.tmp, "a home")
        os.makedirs(os.path.join(home, "game"))
        env = dict(os.environ, XDG_DATA_HOME=self.data, PATH=bin_dir + os.pathsep + os.environ["PATH"])
        done = subprocess.run(["sh", self.launcher, "--install", "--home", home], env=env, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(library.version_of(os.path.join(home, "mods", library.FILE_NAME)), "0.7.0")
        self.assertFalse(os.path.exists(self.entry))

    def start(self, appimage=True):
        """rearmed-mods (no switch) from the AppImage, or from a checkout, with a python3 that says it was started."""
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        with open(os.path.join(bin_dir, "python3"), "w") as f:
            f.write('#!/bin/sh\n[ "$1" = -c ] || echo started\n')
        os.chmod(os.path.join(bin_dir, "python3"), 0o755)
        if not os.path.exists(self.appimage):
            with open(self.appimage, "w") as f:
                f.write("this one")
        env = dict(os.environ, XDG_DATA_HOME=self.data, PATH=bin_dir + os.pathsep + os.environ["PATH"])
        env.pop("APPIMAGE", None)
        env.pop("APPDIR", None)
        if appimage:
            env.update(APPIMAGE=self.appimage, APPDIR=self.appdir)
        done = subprocess.run(["sh", self.launcher], env=env, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (0, "started\n"), done.stderr)  # (whatever became of the entry)
        return done

    def read(self, path):
        with open(path) as f:
            return f.read()

    def test_a_start_writes_a_hidden_entry_for_the_title_bars_icon(self):
        # (KWin takes a Wayland window's icon from the entry named as its app id, and from nothing else)
        self.start()
        entry = self.read(self.entry)
        self.assertIn('Exec="%s"' % os.path.realpath(self.appimage), entry)
        named_icon = os.path.join(self.data, "icons", "hicolor", "scalable", "apps", "rearmed-mods.svg")
        # (the icon by its file's path: Plasma's taskbar keeps a name it didn't find once for the whole login)
        for line in ("NoDisplay=true", "Icon=" + named_icon, "StartupWMClass=rearmed-mods"):
            self.assertIn(line + "\n", entry)
        self.assertEqual(self.read(named_icon), "<svg/>")
        self.assertFalse(os.path.exists(self.kept))  # (no copy kept: that is the menu's)
        self.assertEqual([n for n in os.listdir(os.path.dirname(self.entry)) if n.endswith(".new")], [])
        with open(os.path.join(self.appdir, "usr", "share", "rearmed-mods", "gui", "icon", "AppIcon.svg"), "w") as f:
            f.write("<svg>newer</svg>")
        self.start()
        self.assertEqual(self.read(named_icon), "<svg>newer</svg>")
        self.start(appimage=False)  # (from a checkout: the entry starts the script)
        self.assertIn('Exec="%s"' % os.path.realpath(self.launcher), self.read(self.entry))

    def test_a_hidden_entry_naming_the_icon_by_its_theme_name_is_written_again(self):
        self.start()
        entry = self.read(self.entry)
        named_icon = os.path.join(self.data, "icons", "hicolor", "scalable", "apps", "rearmed-mods.svg")
        with open(self.entry, "w") as f:  # (as the test builds before wrote it)
            f.write(entry.replace("Icon=" + named_icon, "Icon=rearmed-mods"))
        self.start()
        self.assertEqual(self.read(self.entry), entry)

    def test_the_menus_entry_names_the_icon_by_its_path(self):
        self.assertEqual(self.menu("the first").returncode, 0)
        named_icon = os.path.join(self.data, "icons", "hicolor", "scalable", "apps", "rearmed-mods.svg")
        self.assertIn("Icon=%s\n" % named_icon, self.read(self.entry))
        self.assertEqual(self.read(named_icon), "<svg/>")

    def test_a_backslash_in_the_icons_path_is_written_as_a_desktop_entry_string(self):
        self.data = os.path.join(self.tmp, "da\\ta")
        self.entry = os.path.join(self.data, "applications", "rearmed-mods.desktop")
        self.start()
        named_icon = os.path.join(self.data, "icons", "hicolor", "scalable", "apps", "rearmed-mods.svg")
        self.assertTrue(os.path.exists(named_icon))
        self.assertIn("Icon=%s\n" % named_icon.replace("\\", "\\\\"), self.read(self.entry))

    def test_a_start_leaves_an_entry_that_is_not_its_own(self):
        os.makedirs(os.path.dirname(self.entry))
        with open(self.entry, "w") as f:
            f.write("[Desktop Entry]\nName=mine\n")
        self.start()
        self.assertEqual(self.read(self.entry), "[Desktop Entry]\nName=mine\n")
        os.remove(self.entry)
        self.assertEqual(self.menu("the first").returncode, 0)  # the menu's entry replaces the hidden one
        menu_entry = self.read(self.entry)
        self.assertNotIn("NoDisplay", menu_entry)
        self.start()
        self.assertEqual(self.read(self.entry), menu_entry)

    def test_a_hidden_entry_keeps_no_copy(self):
        self.start()
        os.makedirs(os.path.dirname(self.kept))
        with open(self.kept, "w") as f:  # (left by the menu, whose entry is gone)
            f.write("the first")
        self.start()
        self.assertEqual(self.read(self.kept), "the first")
        self.assertIn('Exec="%s"' % self.kept, self.read(self.entry))

    def test_a_home_that_cant_be_written_still_starts_the_app(self):
        os.makedirs(self.data)
        with open(os.path.join(self.data, "applications"), "w") as f:  # (not a folder)
            f.write("")
        self.start()
        if os.geteuid() != 0:  # (root writes a read-only folder all the same)
            shutil.rmtree(self.data)
            os.makedirs(self.data, 0o555)
            self.addCleanup(os.chmod, self.data, 0o755)
            self.start()
            self.assertEqual(os.listdir(self.data), [])


class TheScreens(unittest.TestCase):
    """Start On Secondary Monitor's list: GDK's screens, by their corners in the desktop's coordinates."""

    def setUp(self):
        try:
            import app
        except (ImportError, ValueError):
            skip_window(self, "needs GTK 3 (PyGObject)")
        self.app = app

    def test_corners_in_the_desktops_coordinates_and_one_name_twice_told_apart(self):
        class Geometry:
            def __init__(self, x, y, width, height):
                self.x, self.y, self.width, self.height = x, y, width, height

        class Monitor:
            def __init__(self, make, model, geometry):
                self.make, self.model, self.geometry = make, model, geometry

            def get_manufacturer(self):
                return self.make

            def get_model(self):
                return self.model

            def get_geometry(self):
                return self.geometry

            def get_scale_factor(self):
                return 2

        class Display:
            def __init__(self, *monitors):
                self.monitors = monitors

            def get_n_monitors(self):
                return len(self.monitors)

            def get_monitor(self, i):
                return self.monitors[i]

        # Wayland's order, which need not put the main screen first: each corner is the desktop's, not the first's
        two = Display(Monitor("Optoma Corporation", "Optoma UHD", Geometry(1920, 0, 1920, 1080)),
                      Monitor("ViewSonic Corporation", "XG2401 SERIES", Geometry(0, 0, 1920, 1080)))
        self.assertEqual(self.app.screens(two), [("Optoma Corporation Optoma UHD (1920 x 1080)", (1920, 0)),
                                                 ("ViewSonic Corporation XG2401 SERIES (1920 x 1080)", (0, 0))])
        same = Display(Monitor("Dell", "U2419H", Geometry(0, 0, 1920, 1080)),
                       Monitor("Dell", "U2419H", Geometry(1920, 0, 1920, 1080)),
                       Monitor(None, None, Geometry(-1280, 200, 1280, 720)))
        self.assertEqual(self.app.screens(same), [("Dell U2419H (1920 x 1080) at 0, 0", (0, 0)),
                                                  ("Dell U2419H (1920 x 1080) at 1920, 0", (1920, 0)),
                                                  ("Screen 3 (1280 x 720)", (-1280, 200))])

        class X11Display(Display):  # GDK's X11 at 200%: its geometry halved, SDL's in pixels
            pass

        scaled = X11Display(Monitor("LG", "27UL850", Geometry(0, 0, 1920, 1080)),
                            Monitor("LG", "27UP850", Geometry(1920, 0, 1920, 1080)))
        self.assertEqual(self.app.screens(scaled), [("LG 27UL850 (3840 x 2160)", (0, 0)),
                                                    ("LG 27UP850 (3840 x 2160)", (3841, 0))])  # (3840 or 3841)


def window_toolkit():
    """GTK, where it is there and there is a display to make a window on."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return None
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
        return Gtk if Gtk.init_check(None)[0] else None
    except (ImportError, ValueError):
        return None


def skip_window(test, why):
    """A window test skips without GTK or a display, but fails where RSM_WINDOW_TESTS=1 says they are there
    (linux/container-build.sh --test, on its virtual display), so that a run that can't make the window isn't a pass."""
    if os.environ.get("RSM_WINDOW_TESTS") == "1":
        test.fail(why + ", and RSM_WINDOW_TESTS=1 says there is one")
    test.skipTest(why)


class Press:
    """A key press, as on_key reads it: the key's place on the keyboard (the kernel's code)."""

    def __init__(self, code):
        self.hardware_keycode = code + 8


class TheWindow(Folders):
    def setUp(self):
        super().setUp()
        self.Gtk = window_toolkit()
        if not self.Gtk:
            skip_window(self, "needs GTK 3 (PyGObject) and a display")
        import app
        self.app = app
        st = self.store("[Custom Tunings]\nB Standard = -5 -5 -5 -5 -5 -5\n")
        for m in catalog.MODS:
            st.toggle(m[1], True)
        self.window = app.App(st, library.ModsLibrary("", lambda: False))
        self.window.show_all()
        self.pump()

    def tearDown(self):
        if getattr(self, "window", None):
            self.window.destroy()
            self.pump()
        super().tearDown()

    def pump(self):
        while self.Gtk.events_pending():
            self.Gtk.main_iteration()

    def settle(self):
        """The events, and what GTK does at its next frames (the page's size and place)."""
        end = time.time() + 0.3
        while time.time() < end:
            self.pump()
            time.sleep(0.01)

    def show(self, page):
        self.window.page = page
        self.window.show_page()
        self.settle()

    def find(self, root, kind):
        """The widgets of KIND under ROOT, in the order they are shown."""
        out, todo = [], [root]
        while todo:
            w = todo.pop(0)
            if isinstance(w, kind):
                out.append(w)
            if isinstance(w, self.Gtk.Container):
                todo = w.get_children() + todo
        return out

    def wheel(self, widget, smooth=False):
        """A notch of the mouse wheel down over WIDGET, as GTK passes it on: to the widget, then to those around it.
        Discrete, as Wayland gives each notch too, or smooth, as X11 does."""
        Gdk = self.app.Gdk
        e = Gdk.Event.new(Gdk.EventType.SCROLL)
        e.window = widget.get_window()
        e.direction = Gdk.ScrollDirection.SMOOTH if smooth else Gdk.ScrollDirection.DOWN
        e.delta_y = 1.0 if smooth else 0.0
        pointer = Gdk.Display.get_default().get_default_seat().get_pointer()
        e.set_device(pointer)
        e.set_source_device(pointer)
        self.Gtk.propagate_event(widget, e)
        e.window = None  # (set without a reference of its own: none to give back when the event goes)
        self.settle()

    def click_list(self, c):
        """A click of the mouse on a list's button."""
        Gdk = self.app.Gdk
        for kind in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
            e = Gdk.Event.new(kind)
            e.button.window, e.button.button = c.button.get_event_window(), 1
            e.button.x, e.button.y = c.button.get_allocated_width() / 2, c.button.get_allocated_height() / 2
            e.set_device(Gdk.Display.get_default().get_default_seat().get_pointer())
            c.button.event(e)
        self.settle()

    def press(self, name, code):
        """A key pressed in the window, as GTK gets it: to the window, then to what has the focus."""
        Gdk = self.app.Gdk
        e = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        e.window = self.window.get_window()
        e.keyval, e.hardware_keycode = Gdk.keyval_from_name(name), code + 8
        e.set_device(Gdk.Display.get_default().get_default_seat().get_keyboard())
        self.window.event(e)
        e.window = None  # (as in wheel)
        self.settle()

    def labels(self, widget=None):
        """Every text the window shows."""
        out, todo = [], [widget or self.window]
        while todo:
            w = todo.pop()
            if isinstance(w, self.Gtk.Label):
                out.append(w.get_text())
            if isinstance(w, self.Gtk.Container):
                todo += w.get_children()
        return out

    def test_every_page_with_every_mod_on(self):
        w = self.window
        for name, _, mod_keys, _ in catalog.CATEGORIES:
            w.page = name
            w.show_page()
            self.pump()
            shown = self.labels(w.scroller)
            for key in mod_keys:
                m = catalog.mod(key)
                self.assertIn(m[0], shown, key)
                self.assertTrue(w.rows[key][1].get_active(), key)
                # its settings and keys are under it, but for a mod Linux has not got, which says so instead
                under = w.rows[key][0].get_children()
                has = hasattr(w, "settings_" + key) or catalog.linux_keybinds_of(key)
                self.assertEqual(bool(under), bool(has) and key not in catalog.NOT_ON_LINUX, key)
                if key in catalog.NOT_ON_LINUX:
                    self.assertIn(catalog.NOT_ON_LINUX[key], shown)
            self.assertEqual(w.badges[name].get_text(), str(len(mod_keys)))
        w.page = self.app.KEYBINDINGS
        w.show_page()
        self.pump()
        self.assertEqual(len(w.key_buttons), len(catalog.MOD_KEYBINDS) + len(catalog.AUDIO_KEYBINDS))
        self.assertIn("Camera Zoom", self.labels(w.scroller))
        # with every mod on, only the keys that do nothing on Linux are dimmed, and say why
        dimmed = {}
        todo = [w.scroller]
        while todo:
            x = todo.pop()
            if isinstance(x, self.Gtk.Label) and x.get_style_context().has_class("dim"):
                dimmed[x.get_text()] = x.get_tooltip_text()
            if isinstance(x, self.Gtk.Container):
                todo += x.get_children()
        self.assertEqual(dimmed, {b[0]: catalog.key_not_on_linux(b) for b in catalog.MOD_KEYBINDS + catalog.AUDIO_KEYBINDS
                                  if catalog.key_not_on_linux(b)})
        self.assertEqual(set(dimmed), {"Guitar or Bass in Song", "Song Assistant: Talk"})
        # a classic scrollbar: GTK 3's overlay one couldn't be grabbed once a page had replaced another
        self.assertFalse(w.scroller.get_overlay_scrolling())

    def test_start_on_secondary_monitor_picks_a_screen_from_a_list(self):
        w, st, app = self.window, self.window.store, self.app
        original = app.screens
        self.addCleanup(setattr, app, "screens", original)
        app.screens = lambda display=None: [("Main (1920 x 1080)", (0, 0)), ("Projector (1920 x 1080)", (1920, 0))]
        w.page = next(name for name, _, mod_keys, _ in catalog.CATEGORIES if "SecondaryMonitor" in mod_keys)
        w.show_page()
        self.pump()

        def shown():
            under = w.rows["SecondaryMonitor"][0]
            todo, combo = [under], None
            while todo:
                x = todo.pop()
                if isinstance(x, self.Gtk.ComboBoxText):
                    combo = x
                if isinstance(x, self.Gtk.Container):
                    todo += x.get_children()
            return combo, self.labels(under)

        combo, texts = shown()
        self.assertEqual(combo.get_active_id(), "0")  # 0, 0 by default: the screen there
        self.assertNotIn("Left", texts)                # and no numbers
        self.assertIn(captions.SECONDARY_MONITOR, texts)
        combo.set_active_id("1")
        self.pump()
        self.assertEqual((st.value(catalog.SETTINGS, "SecondaryMonitorXPosition"),
                          st.value(catalog.SETTINGS, "SecondaryMonitorYPosition")), ("1920", "0"))
        combo, texts = shown()
        self.assertEqual(combo.get_active_id(), "1")
        combo.set_active_id("other")  # Other position: the numbers, as they are
        self.pump()
        combo, texts = shown()
        self.assertEqual(combo.get_active_id(), "other")
        self.assertIn("Left", texts)
        self.assertIn(captions.SECONDARY_MONITOR_OTHER, texts)
        self.assertEqual(st.value(catalog.SETTINGS, "SecondaryMonitorXPosition"), "1920")
        combo.set_active_id("0")
        self.pump()
        combo, texts = shown()
        self.assertEqual((combo.get_active_id(), st.value(catalog.SETTINGS, "SecondaryMonitorXPosition")), ("0", "0"))
        self.assertNotIn("Left", texts)
        st.set(catalog.SETTINGS, "SecondaryMonitorXPosition", "500")  # a point that is no screen's corner
        w.rebuild("SecondaryMonitor")
        self.pump()
        combo, texts = shown()
        self.assertEqual(combo.get_active_id(), "other")
        self.assertIn("Left", texts)

    def test_a_switch_a_key_a_search_and_a_change_made_elsewhere(self):
        w, st = self.window, self.window.store
        w.page = "Highway & Neck"
        w.show_page()
        self.pump()
        under, switch = w.rows["CameraDirector"]
        self.assertTrue(under.get_children())
        switch.set_active(False)
        self.pump()
        self.assertEqual(st.value(catalog.TOGGLES, "CameraDirector"), "off")
        self.assertFalse(under.get_children())            # its settings are gone with it
        self.assertEqual(w.badges["Highway & Neck"].get_text(), str(len(catalog.category_mods("Highway & Neck")) - 1))
        switch.set_active(True)
        self.pump()
        button = next(b for b, section, key, _ in w.key_buttons if key == "CameraZoomKey")
        self.assertEqual(button.get_label(), "K")
        button.clicked()
        self.assertEqual(button.get_label(), "Press a key\u2026")
        self.assertTrue(w.on_key(w, Press(125)))           # a key the mods have no name for
        self.assertEqual(button.get_label(), "Key not supported")
        w.on_key(w, Press(1))                              # Escape: as it was
        self.assertEqual((button.get_label(), st.value(catalog.KEYBINDS, "CameraZoomKey")), ("K", "K"))
        button.clicked()
        w.on_key(w, Press(36))                             # the J key's place: the Camera Reset key's too
        self.assertEqual((button.get_label(), st.value(catalog.KEYBINDS, "CameraZoomKey")), ("J", "J"))
        self.assertTrue(button.get_style_context().has_class("conflict"))
        self.assertFalse(w.on_key(w, Press(36)))           # no field is waiting: the key is the window's
        button.clicked()
        w.on_key(w, Press(14))                             # Backspace clears
        self.assertEqual((button.get_label(), st.ini.value(catalog.KEYBINDS, "CameraZoomKey")), ("None", ""))
        w.search.set_text("lyrics")
        self.pump()
        self.assertEqual(list(w.rows), ["Lyrics"])
        self.assertIn("Not on Linux yet: Auto Tune Song, Fast Song Scan, Fast Profile Load/Save.", self.labels(w.scroller))
        w.search.set_text("")
        self.pump()
        # the file changed by another hand (the game, an editor) is read again
        with open(st.ini_path, "a") as f:
            f.write("\n[Toggle Switches]\nFretless = off\n")
        os.utime(st.ini_path, (time.time() + 3, time.time() + 3))
        w.tick()
        self.pump()
        self.assertFalse(w.rows["Fretless"][1].get_active())
        self.assertEqual(w.status_label.get_text(), "RSMods.ini changed outside the app; reloaded")

    def test_the_editions_switch_shows_with_learn_play_and_changes_the_file_shown(self):
        w, st = self.window, self.window.store
        self.assertFalse(w.editions.get_visible())  # the Mac game alone: no choice to show
        lp = os.path.join(self.home, "learn-play", "game")
        os.makedirs(lp)
        with open(os.path.join(lp, "RSMods.ini"), "w") as f:
            f.write("[Toggle Switches]\nFretless = off\n")
        w.refresh_library()  # (as the window comes forward)
        self.assertTrue(w.editions.get_visible())
        self.assertEqual(w.editions.get_tooltip_text(), "Each edition has its own RSMods.ini.")
        self.assertEqual([b.get_label() for b in w.editions.get_children()], ["Mac game", "Learn & Play"])
        self.assertTrue(w.edition_mac.get_active())
        self.show("Highway & Neck")
        self.assertTrue(w.rows["Fretless"][1].get_active())
        w.edition_lp.set_active(True)
        self.settle()
        self.assertEqual(st.game_folder, lp)
        self.assertFalse(w.rows["Fretless"][1].get_active())  # Learn & Play's file
        # (with ~ for the home where the test's folder is in it: Docker's build has /tmp as its home)
        self.assertEqual(os.path.expanduser(w.folder_label.get_text()), lp)
        w.rows["Fretless"][1].set_active(True)
        self.pump()
        with open(os.path.join(lp, "RSMods.ini")) as f:
            self.assertIn("Fretless = on", f.read())
        w.edition_mac.set_active(True)
        self.settle()
        self.assertEqual(st.game_folder, self.game)
        self.assertTrue(w.rows["Fretless"][1].get_active())

    def test_the_bar_offers_the_mods_to_the_edition_without_them(self):
        carried = os.path.join(self.tmp, "carried.so")
        with open(carried, "wb") as f:
            f.write(b"rearmed-mods-version:0.7.0\0")
        w = self.window
        w.library = library.ModsLibrary(carried, lambda: False)
        w.library.install(self.game)
        os.makedirs(os.path.join(self.home, "learn-play", "game"))
        w.refresh_library()  # (as the window comes forward)
        self.assertIn("The mods are missing from Learn & Play", self.labels(w.library_bar))
        buttons = {b.get_label(): b for b in self.find(w.library_bar, self.Gtk.Button)}
        self.assertEqual(set(buttons), {"Install Mods", "Remove"})
        buttons["Install Mods"].clicked()
        self.assertTrue(os.path.isfile(os.path.join(self.home, "learn-play", "mods", library.FILE_NAME)))
        self.assertEqual([b.get_label() for b in self.find(w.library_bar, self.Gtk.Button)], ["Remove Mods"])

    def test_learn_play_alone_has_no_editions_switch(self):
        lp = os.path.join(self.home, "learn-play", "game")
        os.makedirs(lp)
        self.window.store.use(lp)
        self.window.refresh_library()
        self.assertTrue(self.window.editions.get_visible())
        shutil.rmtree(self.game)
        self.window.refresh_library()
        self.assertFalse(self.window.editions.get_visible())

    def test_a_list_that_grows_and_a_number(self):
        w, st = self.window, self.window.store
        w.page = "Songs & Lists"
        w.show_page()
        self.pump()
        self.assertIn("B1 E2 A2 D3 F#3 B3", self.labels(w.rows["CustomTunings"][0]))
        st.set_entries(catalog.CUSTOM_TUNINGS, st.entries(catalog.CUSTOM_TUNINGS) + [("Open C", "-4 -2 -2 0 1 0")])
        w.rebuild("CustomTunings")
        self.pump()
        self.assertIn("C2 G2 C3 G3 C4 E4", self.labels(w.rows["CustomTunings"][0]))
        row = w.number_field("Rewind By", "RewindBy", 0, 120, 0.5, "seconds", 1000)
        self.assertEqual(row.spin.get_value(), 5.0)
        row.spin.set_value(7.5)
        self.assertEqual(st.value(catalog.SETTINGS, "RewindBy"), "7500")

    def test_a_change_made_elsewhere_and_read_by_a_switch_is_drawn(self):
        w, st = self.window, self.window.store
        w.page = "Highway & Neck"
        w.show_page()
        self.pump()
        with open(st.ini_path, "a") as f:     # the game writes a key, and a switch is turned before the next tick
            f.write("\n[Toggle Switches]\nFretless = off\n")
        os.utime(st.ini_path, (time.time() + 3, time.time() + 3))
        w.rows["CameraDirector"][1].set_active(False)
        self.pump()
        self.assertEqual((st.value(catalog.TOGGLES, "Fretless"), st.value(catalog.TOGGLES, "CameraDirector")), ("off", "off"))
        w.tick()
        self.pump()
        self.assertFalse(w.rows["Fretless"][1].get_active())
        self.assertFalse(w.rows["CameraDirector"][1].get_active())

    def test_a_key_waiting_when_its_mod_is_turned_off(self):
        w = self.window
        w.page = "Highway & Neck"
        w.show_page()
        self.pump()
        button = next(b for b, _, key, _ in w.key_buttons if key == "CameraZoomKey")
        button.clicked()
        self.assertIs(w.recording, button)
        w.rows["CameraDirector"][1].set_active(False)  # its keys go with its settings
        self.pump()
        self.assertIsNone(w.recording)
        self.assertFalse(w.on_key(w, Press(1)))        # no field is waiting: the key is the window's

    def test_f11_is_never_recorded_and_one_in_the_file_says_why(self):
        w, st = self.window, self.window.store
        self.show("Highway & Neck")
        button = next(b for b, _, key, _ in w.key_buttons if key == "CameraZoomKey")
        button.clicked()
        w.on_key(w, Press(87))                              # F11: RS Re-ARMed's full-screen key, never the game's
        self.assertEqual((button.get_label(), st.value(catalog.KEYBINDS, "CameraZoomKey")), ("Key not supported", "K"))
        w.on_key(w, Press(1))
        st.set(catalog.KEYBINDS, "CameraZoomKey", "VK_F11")  # (from a Mac, where the game gets it)
        w.after_change()
        self.assertEqual(button.get_label(), "F11")
        self.assertTrue(button.get_style_context().has_class("conflict"))
        self.assertEqual(button.get_tooltip_text(), keys.NOT_PASSED["F11"])
        self.show(self.app.KEYBINDINGS)                     # and on the Keybindings page
        button = next(b for b, _, key, _ in w.key_buttons if key == "CameraZoomKey")
        self.assertEqual((button.get_label(), button.get_tooltip_text()), ("F11", keys.NOT_PASSED["F11"]))

    def test_the_wheel_scrolls_the_page_and_changes_no_setting(self):
        w, st, Gtk = self.window, self.window.store, self.Gtk
        page = w.scroller.get_vadjustment()
        for name, key, kind in (("Highway & Neck", "CameraDirector", Gtk.Scale),   # Zoom
                                ("Highway & Neck", "ExtendedRange", Gtk.ComboBoxText),
                                ("Screen", "NashvilleNumbers", Gtk.ComboBoxText),
                                ("Screen", "SecondaryMonitor", Gtk.ComboBoxText),
                                ("Practice", "AllowRewind", Gtk.SpinButton)):      # Rewind By
            self.show(name)
            widget = self.find(w.rows[key][0], kind)[0]
            shown = widget.get_active_id if kind is Gtk.ComboBoxText else widget.get_value
            was = shown()
            with open(st.ini_path) as f:
                before = f.read()
            for smooth in (False, True):
                at = page.get_value()
                self.wheel(widget, smooth)
                self.assertGreater(page.get_value(), at, (key, smooth))
            self.assertEqual(shown(), was, key)
            with open(st.ini_path) as f:
                self.assertEqual(f.read(), before, key)

    def test_a_list_opens_whole_by_its_button(self):
        """dropdown.py: every entry of a short list in sight, under the button or above it, and no menu of GTK's (whose
        scroll arrows covered a list of three under KDE Plasma's theme)."""
        import dropdown
        w, st, Gtk = self.window, self.window.store, self.Gtk

        def in_sight(c):
            bar = c.scroll.get_vadjustment()
            rows = [r.get_allocation() for r in c.rows.get_children()]
            return sum(a.y >= bar.get_value() and a.y + a.height <= bar.get_value() + bar.get_page_size() for a in rows)
        for name, _, _, _ in catalog.CATEGORIES:            # every list of the app is of this kind
            self.show(name)
            for c in self.find(w.scroller, Gtk.ComboBoxText):
                self.assertIsInstance(c, dropdown.Dropdown, name)
        self.show("Highway & Neck")
        tunings, colors = self.find(w.rows["ExtendedRange"][0], Gtk.ComboBoxText)
        page = w.scroller.get_vadjustment()
        page.set_value(page.get_upper())
        self.settle()
        for c, n in ((colors, 3), (tunings, len(catalog.EXTENDED_RANGE_TUNINGS))):
            self.click_list(c)
            self.assertTrue(c.popover.get_mapped())
            self.assertFalse(c.get_property("popup-shown"))  # GTK's own menu stayed shut
            self.assertEqual(len(c.rows.get_children()), n)
            whole = not c.scroll.get_vscrollbar().get_mapped()  # (the long one, with a scrollbar if there is no room)
            self.assertTrue(whole or n > 3)
            self.assertEqual(in_sight(c) == n, whole)
            self.assertGreater(in_sight(c), 2)
            c.close()
            self.settle()
            self.assertIsNone(c.popover)
        self.click_list(colors)
        colors.rows.get_row_at_index(1).activate()          # ZZ's colors
        self.settle()
        self.assertEqual((st.value(catalog.TOGGLES, "CustomStringColors"), colors.popover), ("1", None))
        self.click_list(tunings)
        w.show_page()                                       # the page drawn again under an open list (a change elsewhere)
        self.settle()
        colors = self.find(w.rows["ExtendedRange"][0], Gtk.ComboBoxText)[1]
        self.click_list(colors)
        self.assertTrue(colors.popover.get_mapped())

    def test_a_key_pressed_in_an_open_list_is_not_the_binding_being_recorded(self):
        w, st, Gtk = self.window, self.window.store, self.Gtk
        seen = 0
        for name, _, _, _ in catalog.CATEGORIES:
            self.show(name)
            if not w.key_buttons:
                continue
            button, section, key, _ = w.key_buttons[0]
            bound = st.value(section, key)
            for c in [c for c in self.find(w.scroller, Gtk.ComboBoxText) if c.get_mapped()][:2]:  # (two a page: some have many)
                for opened in (self.click_list, lambda c: (c.popup(), self.settle())):  # the mouse, a screen reader
                    button.clicked()
                    self.assertIs(w.recording, button)
                    page = w.scroller.get_child().get_child()
                    w.scroller.get_vadjustment().set_value(c.translate_coordinates(page, 0, 0)[1] - 200)  # in sight
                    self.settle()
                    opened(c)
                    self.assertIsNone(w.recording)
                    self.assertNotEqual(button.get_label(), "Press a key\u2026")
                    self.assertTrue(c.popover.get_mapped())
                    chosen = c.get_active_id()
                    self.press("Down", 108)                 # the list's
                    self.assertTrue(c.popover.get_mapped())
                    self.press("Escape", 1)
                    self.assertIsNone(c.popover)
                    self.assertEqual((st.value(section, key), c.get_active_id()), (bound, chosen), (name, key))
                    seen += 1
        self.assertGreater(seen, 2)

    def test_a_key_field_waits_only_while_it_has_the_focus(self):
        w, st = self.window, self.window.store
        self.show("Highway & Neck")
        zoom, height = (next(b for b, _, key, _ in w.key_buttons if key == k) for k in ("CameraZoomKey", "CameraHeightKey"))
        w.search.grab_focus()
        zoom.clicked()                                      # (as a screen reader presses it: with the focus elsewhere)
        self.press("j", 36)
        self.assertEqual((w.recording, st.value(catalog.KEYBINDS, "CameraZoomKey")), (None, "J"))
        zoom.clicked()
        height.clicked()                                    # one field at a time
        self.assertIs(w.recording, height)
        self.assertEqual(zoom.get_label(), "J")
        w.search.grab_focus()
        self.press("z", 44)                                 # typed into the search, not bound
        self.assertEqual((w.recording, w.search.get_text(), st.value(catalog.KEYBINDS, "CameraHeightKey")), (None, "z", "H"))

    def test_a_page_chosen_opens_at_its_top(self):
        w = self.window
        page = w.scroller.get_vadjustment()

        def choose(name):
            w.sidebar.select_row(next(r for r in w.sidebar.get_children() if getattr(r, "page", None) == name))
            self.settle()
        choose("Screen")
        page.set_value(page.get_upper() - page.get_page_size())  # its foot: Start On Secondary Monitor
        self.settle()
        at = page.get_value()
        self.assertGreater(at, 0)
        w.show_page()                                       # the same page drawn again (a tick, a change elsewhere)
        self.settle()
        self.assertEqual(page.get_value(), at)
        choose("Highway & Neck")
        self.assertEqual(page.get_value(), 0)
        w.search.set_text("o")                              # a search opens at its top, and keeps its place as typed
        self.settle()
        self.assertEqual(page.get_value(), 0)
        page.set_value(200)
        self.settle()
        w.search.set_text("on")
        self.settle()
        self.assertEqual(page.get_value(), 200)
        choose("Colors")                                    # (which ends the search)
        self.assertEqual((w.search.get_text(), page.get_value()), ("", 0))

    def test_a_number_shown_rounded_is_written_only_when_changed(self):
        w, st = self.window, self.window.store
        for key, value in (("CustomNSPTimeLimit", "10990"), ("RewindBy", "1234"), ("CheckForNewSongsInterval", "2500")):
            st.set(catalog.SETTINGS, key, value)
        with open(st.ini_path) as f:
            before = f.read()
        fields = [w.number_field("Time between songs", "CustomNSPTimeLimit", 2, 60, 0.1, "seconds", 1000),
                  w.number_field("Rewind By", "RewindBy", 0, 120, 0.5, "seconds", 1000),
                  w.number_field("Check every", "CheckForNewSongsInterval", 1, 600, unit="seconds", scale=1000),
                  w.number_field("Each press", "RRSpeedInterval", 1, 100, unit="%")]
        point = locale.localeconv()["decimal_point"]  # (the desktop's: GTK has set it)
        self.assertEqual([f.spin.get_text() for f in fields], [t.replace(".", point) for t in ("10.99", "1.23", "2.5", "2")])
        for f in fields:
            f.spin.update()                                 # what a click in and out of a field does: its text read
        with open(st.ini_path) as f:
            self.assertEqual(f.read(), before)
        fields[1].spin.spin(self.Gtk.SpinType.STEP_FORWARD, 0.5)
        self.assertEqual(st.value(catalog.SETTINGS, "RewindBy"), "1730")
        fields[1].spin.set_text("3")
        fields[1].spin.update()
        self.assertEqual(st.value(catalog.SETTINGS, "RewindBy"), "3000")
        fields[3].spin.set_text("5" + point + "75")       # a whole percent in the file: the field shows what it has
        fields[3].spin.update()
        self.assertEqual((st.value(catalog.SETTINGS, "RRSpeedInterval"), fields[3].spin.get_text()), ("6", "6"))

    def test_a_switch_shown_twice_shows_a_change_through_either(self):
        """Custom String Colors' switch and Extended Range's Colors are one key: a search for "colors" shows both."""
        w, st = self.window, self.window.store
        w.search.set_text("colors")
        self.settle()
        under, switch = w.rows["CustomStringColors"]
        colors = self.find(w.rows["ExtendedRange"][0], self.Gtk.ComboBoxText)[1]
        self.assertEqual((colors.get_active_id(), switch.get_active()), ("2", True))
        colors.set_active_id("1")                           # ZZ's colors: Custom String Colors is off
        self.settle()
        self.assertEqual(st.value(catalog.TOGGLES, "CustomStringColors"), "1")
        self.assertFalse(switch.get_active())
        self.assertFalse(under.get_children())
        self.assertEqual(w.badges["Colors"].get_text(), str(len(catalog.category_mods("Colors")) - 1))
        switch.set_active(True)
        self.settle()
        self.assertEqual((st.value(catalog.TOGGLES, "CustomStringColors"), colors.get_active_id()), ("2", "2"))
        self.assertTrue(under.get_children())
        colors.set_active_id("0")
        self.settle()
        self.assertEqual((switch.get_active(), st.value(catalog.TOGGLES, "CustomStringColors")), (False, "0"))

    def test_a_colorblind_well_follows_its_normal_color(self):
        w, st, Gtk = self.window, self.window.store, self.Gtk
        w.page = "Seven-String"
        w.show_page()
        self.pump()
        todo, grid = list(w.rows["SevenString"][0].get_children()), None
        while grid is None:                   # the first grid: the colors'
            x = todo.pop(0)
            if isinstance(x, Gtk.Grid):
                grid = x
            elif isinstance(x, Gtk.Container):
                todo = x.get_children() + todo

        def cell(column, row):
            box = grid.get_child_at(column, row).get_children()
            return (next(c for c in box if isinstance(c, Gtk.ColorButton)),
                    next(c for c in box if isinstance(c, Gtk.Button) and not isinstance(c, Gtk.ColorButton)))
        (low_b, low_b_reset), (low_b_blind, _), (string7_blind, _) = cell(1, 1), cell(2, 1), cell(2, 2)
        red = self.app.Gdk.RGBA()
        red.parse("#FF0000")
        low_b.set_rgba(red)
        low_b.emit("color-set")
        self.assertEqual(st.value(catalog.SEVEN_STRING, "string6_N"), "FF0000")
        self.assertEqual(low_b_blind.get_rgba().to_string(), "rgb(255,0,0)")       # none of its own: it follows
        self.assertEqual(string7_blind.get_rgba().to_string(), "rgb(255,102,204)")  # String 7's pink, as it was
        low_b_reset.clicked()
        self.assertEqual(low_b_blind.get_rgba().to_string(), "rgb(200,200,200)")   # light grey again, with it


if __name__ == "__main__":
    unittest.main()
