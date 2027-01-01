"""Installs the mods library the app carries (rearmed-mods.so, built by linux/build.sh) into RS Re-ARMed's mods
folders: <home>/mods for the Mac game, <home>/learn-play/mods for Learn & Play, the same file in both, for each
edition installed. RS Re-ARMed loads them at startup. With it goes Song Assistant's part outside the game (assistant/:
the server an assistant talks to, and the guide), into <home>/assistant, one for both editions. The Mac app's
ModsLibrary.swift, without Song Stems' helper and Song Assistant's listener, which are Mac programs.
"""
import argparse
import filecmp
import os
import platform
import re
import shutil
import subprocess
import sys

from store import default_home

FILE_NAME = "rearmed-mods.so"
VERSION_MARKER = b"rearmed-mods-version:"
HERE = os.path.dirname(os.path.abspath(__file__))

# This machine: "x86_64" or "aarch64" on Linux
MACHINE = platform.machine()
# The machines a library is built for, by its ELF header's e_machine (byte 18): (Linux's name, what a player reads)
BUILDS = {0x3E: ("x86_64", "x86-64"), 0xB7: ("aarch64", "arm64")}


def other_machine(path):
    """The names in BUILDS of the machine the library is for and of this one, when they are two; else None. An app for
    the other machine may open here (box64 and FEX run x86-64 programs on arm64, and the app is the system's Python's),
    but the game can't load its library."""
    try:
        with open(path, "rb") as f:
            head = f.read(20)
    except OSError:
        return None
    built = BUILDS.get(head[18]) if len(head) == 20 and head[:4] == b"\x7fELF" else None
    here = next((b for b in BUILDS.values() if b[0] == MACHINE), None)
    return (built, here) if built and here and built != here else None


# The states, as the Mac app's: (name, version or None). Two are not the Mac app's: OTHER_MACHINE (other_machine), and
# MISSING, one game with the library and the other without, which is an update to the Mac app.
NO_REARMED, NOT_INSTALLED, MISSING, INSTALLED, UPDATE_AVAILABLE, NEWER_INSTALLED, NO_BUNDLED, OTHER_MACHINE = (
    "noRearmed", "notInstalled", "missing", "installed", "updateAvailable", "newerInstalled", "noBundledLibrary",
    "otherMachine")


def carried():
    """The library this app carries: beside the app (a packaged copy), or the build of the sources it is in."""
    for path in (os.path.join(HERE, FILE_NAME), os.path.join(HERE, "..", "..", "build", "linux", FILE_NAME)):
        if os.path.isfile(path):
            return os.path.abspath(path)
    return None


def carried_assistant():
    """Song Assistant's folder this app carries: in the AppImage it is where the repository has it."""
    path = os.path.abspath(os.path.join(HERE, "..", "..", "assistant"))
    return path if os.path.isfile(os.path.join(path, "server.py")) else None


def assistant_files(folder):
    """The names of Song Assistant's files that are installed: its server and the guide, not the tests or the Mac's
    listener."""
    return sorted(n for n in os.listdir(folder)
                  if n == "GUIDE.md" or n.endswith(".py") and not n.startswith("test_"))


def version_of(path):
    """The version tag the library carries (rsm_version_tag in src/rsmods.c), or None."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    at = data.find(VERSION_MARKER)
    if at < 0:
        return None
    tail = data[at + len(VERSION_MARKER):at + len(VERSION_MARKER) + 32]
    return tail.split(b"\0", 1)[0].decode("utf-8", "replace")


def is_newer(version, other):
    """Versions are major.minor.patch (VERSION); one that doesn't parse is never newer."""
    if not version[:1].isdigit():
        return False
    key = lambda v: [int(p) if p.isdigit() else p for p in re.findall(r"\d+|\D+", v)]
    try:
        return key(version) > key(other)
    except TypeError:
        return False


# The programs of RS Re-ARMed on Linux: the Mac game's and Learn & Play's
PROGRAMS = ("rs-rearmed", "rs2014_lp")


def game_running():
    for name in PROGRAMS:
        try:
            if subprocess.run(["pgrep", "-x", name], stdout=subprocess.DEVNULL).returncode == 0:
                return True
        except OSError:
            return False
    return False


def edition_name(edition):
    return "Learn & Play" if os.path.basename(edition) == "learn-play" else "the Mac game"


class ModsLibrary:
    def __init__(self, bundled=None, game_is_running=game_running, assistant=None):
        """The app's own library and Song Assistant's folder, or those given: a library given alone has none."""
        self.assistant = carried_assistant() if bundled is None and assistant is None else assistant
        self.bundled = bundled if bundled is not None else carried()
        self.game_is_running = game_is_running
        self.state = (NOT_INSTALLED, None)
        self.message = None
        self.home = os.path.expanduser("~")
        self.versions = {}  # the version in each edition's folder that has the library

    @property
    def bundled_version(self):
        return version_of(self.bundled) if self.bundled else None

    def editions(self):
        """The installed editions' folders, each with its game/ and mods/: the Mac game's, Learn & Play's."""
        return [e for e in (self.home, os.path.join(self.home, "learn-play")) if os.path.isdir(os.path.join(e, "game"))]

    def installed_path(self, edition=None):
        return os.path.join(edition or self.home, "mods", FILE_NAME)

    def has_newer(self, edition):
        """Whether the edition has a newer library than the app's, and one for this machine: the app leaves it alone."""
        path = self.installed_path(edition)
        return is_newer(version_of(path) or "", self.bundled_version) and not other_machine(path)

    @property
    def assistant_folder(self):
        return os.path.join(self.home, "assistant")

    def assistant_current(self):
        """Whether Song Assistant's files are installed as the app has them. A file of its own there is no update."""
        if not self.assistant:
            return True
        try:
            return all(filecmp.cmp(os.path.join(self.assistant, n), os.path.join(self.assistant_folder, n), shallow=False)
                       for n in assistant_files(self.assistant))
        except OSError:
            return False

    def _install_assistant(self):
        names = assistant_files(self.assistant)
        os.makedirs(self.assistant_folder, exist_ok=True)
        for n in names:  # (each renamed over the old one: a server may be running from them)
            target = os.path.join(self.assistant_folder, n)
            shutil.copyfile(os.path.join(self.assistant, n), target + ".new")
            os.replace(target + ".new", target)
        for n in set(assistant_files(self.assistant_folder)) - set(names):  # an earlier version's
            os.remove(os.path.join(self.assistant_folder, n))

    def _set_home(self, game_folder):
        parent = os.path.dirname(os.path.abspath(game_folder))
        self.home = os.path.dirname(parent) if os.path.basename(parent) == "learn-play" else parent

    def refresh(self, game_folder):
        self.message = None
        self._set_home(game_folder)
        editions = self.editions()
        if not editions:
            self.state = (NO_REARMED, None)
            return
        version = self.bundled_version
        if not self.bundled or not version:
            self.state = (NO_BUNDLED, None)
            return
        if other_machine(self.bundled):
            self.state = (OTHER_MACHINE, None)
            return
        self.versions = {e: version_of(self.installed_path(e)) or "unknown" for e in editions
                         if os.path.isfile(self.installed_path(e))}
        newer = [v for e, v in self.versions.items() if self.has_newer(e)]
        # another library than the app's, but for a newer one, which install leaves in place
        old = [v for e, v in self.versions.items()
               if not self.has_newer(e) and not filecmp.cmp(self.installed_path(e), self.bundled, shallow=False)]
        if not self.versions:
            self.state = (NOT_INSTALLED, None)
        elif len(self.versions) < len(editions):
            self.state = (MISSING, None)
        elif old:
            self.state = (UPDATE_AVAILABLE, old[0])
        elif newer:
            self.state = (NEWER_INSTALLED, newer[0])
        else:
            self.state = (INSTALLED if self.assistant_current() else UPDATE_AVAILABLE, version)

    def install(self, game_folder):
        """Whether every edition has the library after it: the app's, or a newer one, which stays."""
        self._set_home(game_folder)
        if not self.bundled:
            return False
        if other_machine(self.bundled):
            self.refresh(game_folder)  # (which says so)
            return False
        if self.game_is_running():
            self.message = "Quit RS Re-ARMed first."
            return False
        done = False
        try:
            for edition in self.editions():
                target = self.installed_path(edition)
                if self.has_newer(edition):
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                # a new file renamed over the old one, never a loaded library overwritten in place
                shutil.copyfile(self.bundled, target + ".new")
                os.chmod(target + ".new", 0o755)
                os.replace(target + ".new", target)
            # (beside a newer library, Song Assistant's files are that one's)
            if not any(self.has_newer(e) for e in self.editions()) and not self.assistant_current():
                self._install_assistant()
            result = "Installed. Start RS Re-ARMed to use the mods."
            done = True
        except OSError as e:
            result = "Install failed: %s" % (e.strerror or e)
        self.refresh(game_folder)
        self.message = result
        return done

    def uninstall(self, game_folder):
        self._set_home(game_folder)
        if self.game_is_running():
            self.message = "Quit RS Re-ARMed first."
            return
        try:
            for edition in self.editions():
                if os.path.exists(self.installed_path(edition)):
                    os.remove(self.installed_path(edition))
            if os.path.isfile(os.path.join(self.assistant_folder, "server.py")):
                shutil.rmtree(self.assistant_folder)
            result = "Removed. RS Re-ARMed starts without the mods."
        except OSError as e:
            result = "Remove failed: %s" % (e.strerror or e)
        self.refresh(game_folder)
        self.message = result

    # What the bar says (the Mac app's LibraryBar)
    def title(self):
        name, v = self.state
        if name == OTHER_MACHINE:
            return "This app is for %s PCs" % other_machine(self.bundled)[0][1]
        return {NO_REARMED: "RS Re-ARMed is not installed", NOT_INSTALLED: "The mods are not installed",
                MISSING: "The mods are missing from %s"
                % " and ".join(edition_name(e) for e in self.editions() if e not in self.versions),
                INSTALLED: "Mods %s installed" % v, NEWER_INSTALLED: "Mods %s installed" % v,
                UPDATE_AVAILABLE: "Mods update: %s" % (self.bundled_version or ""),
                NO_BUNDLED: "This build of the app carries no mods library"}[name]

    def detail(self):
        name, v = self.state
        if name == OTHER_MACHINE:
            here = other_machine(self.bundled)[1]
            return ("This PC is %s. To install the mods, download Re-ARMed_Mods-%s-%s.AppImage. The settings below work "
                    "either way." % (here[1], self.bundled_version, here[0]))
        return {NO_REARMED: "Install RS Re-ARMed first; the mods run in it. (Or choose its game folder below.)",
                NOT_INSTALLED: "Install them into RS Re-ARMed's mods folder%s. The settings below work either way."
                % ("s" if len(self.editions()) > 1 else ""),
                MISSING: self._missing_detail(),
                INSTALLED: "RS Re-ARMed loads them at startup. Settings take effect while the game runs.",
                NEWER_INSTALLED: "That's newer than this app's %s, so the app leaves it in place." % (self.bundled_version or ""),
                UPDATE_AVAILABLE: "Installed: %s. Update to this app's version." % v,
                NO_BUNDLED: "Build the library with linux/build.sh, then open this app again."}[name]

    def _missing_detail(self):
        """What Install Mods does while one game has the library and the other has none."""
        ours = self.bundled_version or ""
        text = "Install version %s there" % ours
        for edition, v in self.versions.items():
            if self.has_newer(edition):
                return "%s. %s keeps its newer %s." % (text, edition_name(edition).replace("the", "The"), v)
            if v != ours:
                return "%s, and update %s from %s." % (text, edition_name(edition), v)
        return text + " too."

    def kind(self):
        """"good", "action" or "warning": the bar's icon and colour."""
        name = self.state[0]
        return "good" if name in (INSTALLED, NEWER_INSTALLED) else "action" if name in (
            NOT_INSTALLED, MISSING, UPDATE_AVAILABLE) else "warning"


def main(argv=None):
    """--install [--home DIR]: what Install Mods does, with no window (and no GTK), for RS Re-ARMed's installer. It exits
    with 0 when every game in DIR has the mods, this app's version or a newer one, which stays; 1 when not, with why
    on stderr; 2 for arguments it doesn't know. RS Re-ARMed's installer rests on these: keep them."""
    parser = argparse.ArgumentParser(prog="rearmed-mods", allow_abbrev=False)
    parser.add_argument("--install", action="store_true", required=True)
    parser.add_argument("--home", metavar="DIR", help="RS Re-ARMed's folder (default: %(default)s)", default=default_home())
    args = parser.parse_args(argv)
    if not args.home:
        parser.error("--home needs a folder")  # ("" would be the current one)
    lib = ModsLibrary()
    game = os.path.join(os.path.abspath(args.home), "game")
    lib.refresh(game)
    if lib.state[0] == NO_REARMED:
        print("RS Re-ARMed is not installed in %s." % args.home, file=sys.stderr)
        return 1
    if lib.state[0] in (NO_BUNDLED, OTHER_MACHINE):
        print("%s. %s" % (lib.title(), lib.detail()), file=sys.stderr)
        return 1
    if not lib.install(game):
        print(lib.message, file=sys.stderr)
        return 1
    if lib.state[0] == NEWER_INSTALLED:
        print("Version %s is installed, newer than this app's: it stays." % lib.state[1])
    else:
        print(lib.message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
