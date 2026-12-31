# Proposal: one mod source for every RS Re-ARMed edition

A draft for discussion, written 2026-12-31 against RS Re-ARMed's `main` at `cad949de` (the mod interface of 1.25.0, not
released). It comes from reading RS Re-ARMed, rearmed-mods, Song Bridge and RS Companion. Nothing in it has been built,
and every name and struct below is a suggestion.

## Goal

A mod's author writes one source. It builds and behaves the same for the Mac game and Learn & Play, on the Mac and on
Linux, with no `#ifdef` for the system and no game address.

One source, not one file: a Mac still needs a `.dylib`, and Linux a `.so` for each processor.

## Where we are

Most of this exists. `rc_mod.h` hides the difference between the two games, and 1.25.0 adds songs, notes, the highway,
charts, keys, settings, file edits and drawn text. rearmed-mods already builds for both systems from one `src/`: 13 of
its 87 C files have a branch for the system.

What still makes an author write code for one system, or keeps them from trusting the interface:

- Much of the new interface has not been run on Linux.
- Decryption, hashing and archive reading are missing, so each mod brings its own.
- A few calls exist on one system only.
- Song details and Score Attack's statistics are missing, so RS Companion searches the game's memory for some of its data.

## Summary

| # | Change | When |
|---|---|---|
| 1 | A conformance mod | Before 1.25.0 |
| 2 | The same behaviour on every system, or a documented difference | Before 1.25.0 |
| 3 | `rc_can`: ask what is supported | 1.25.0 if there is time |
| 4 | `rc_song.h`: song details | After |
| 5 | More on the companion feed, with Score Attack | After |
| 6 | `rc_archive.h` and `rc_crypto.h`: shared services | After |
| 7 | More kinds of settings | After |
| 8 | The one-system calls on both | After |
| 9 | A mod SDK, stability levels, and released mods in the release test | After |

Only 1 and 2 should come before the release: once mods are built with 1.25.0, its calls can't change. The rest only adds.

## Before 1.25.0

### 1. A conformance mod

`tools/mods/conformance`: one mod that uses every public call in a real game run, and logs a line for each.

```
[conformance] rc_note_on_judge: pass
[conformance] rs_scene_on_draw: FAIL: never called in 600 frames of a song
[conformance] 41 passed, 1 failed, 3 not reached
```

- The tests already compile the samples. This shows that the calls work in the game.
- "Not reached" is separate from a failure: a run without a guitar can't check a hit.
- It checks that an altered song isn't saved, so it is run on a copy of the saves.
- Input: the Mac has `RS_AUDIO_FAKE_INPUT`. Linux has no such switch, but its unattended runs play a recording into a
  made-up PipeWire cable, which does the same job.

**Done when** it has run in both games on the Mac and x86-64 Linux, and on arm64 Linux where there is hardware, and the
results are in the comparison table of the README.

### 2. The same behaviour everywhere

| Difference | On the Mac | On Linux | Suggestion |
|---|---|---|---|
| Loopback IP connections | Allowed | Refused, in the game and in what a mod starts | Keep both, and document unix sockets as the only portable way |
| A mid point hook added after startup | Accepted | Refused | Refuse it everywhere, or log a warning on the Mac. Check released mods first |
| The thread of `si_io` | The input's | Can be the output's | Document that a hook may not assume a thread |

`RS_MODS_STRICT=1` on the Mac would apply Linux's rules to the first two. An author without a Linux PC then finds the
problem at home.

### 3. `rc_can`

```c
int rc_can(const char *what);   // 1: this game, system and renderer have it. 0: not
if (rc_can("scene.draw")) rs_scene_on_draw(draw, NULL);
```

The highway plan had this, and it wasn't built. `RC_MOD_NEEDS` accepts or refuses a whole mod. A mod with one optional
feature has to look names up itself, which rearmed-mods does with `dlsym` in about 40 places. The answer should depend
on the renderer too, as the render API does.

## After 1.25.0

### 4. `rc_song.h`: song details

A mod gets a song's key today, but not its title. rearmed-mods (for Discord) and RS Companion each find the archive and
read its manifests themselves.

```c
typedef struct rc_song {
  uint32_t size;         // set by the caller
  char key[128];
  char title[256], artist[256], album[256];   // UTF-8
  int32_t year;
  float length;          // seconds
  char archive[1024];    // the file it is in; songs.psarc has many songs
  int32_t arrangements;  // how many
} rc_song;

typedef struct rc_song_arrangement {
  uint32_t size;
  char id[36];           // the PersistentID, as in rc_chart.id
  char file[64];         // "cherubrock_lead"
  char name[64];
  int32_t kind;          // RC_ARRANGEMENT_
  int32_t bonus, alternate;
  int16_t tuning[8];
  int32_t capo;
} rc_song_arrangement;

int rc_song_get(const char *key, rc_song *out);   // 0; 1: being read, ask again; -1: no such song
int rc_song_arrangement_get(const char *key, int at, rc_song_arrangement *out);
```

- It has to work while the player browses, on `RC_GAME_SONG_SELECTED`. `rc_chart_of` can't: a chart is loaded only as a
  song starts. `rc_arrangement.h` knows only the song whose page was opened.
- Archives are read on a thread of the app's own, never on the game's. That is why the answer can be "being read".
- **Open:** whether the game's own song database in memory has all of this. If so, no archive is read.

### 5. The companion feed

RS Companion serves [RockSniffer](https://github.com/kokolihapihvi/RockSniffer)'s stream overlays. In RS Re-ARMed it
could do so from the feed alone, with no library in the game and no search of its memory for them.

| RockSniffer has | The feed today | To add |
|---|---|---|
| Song key, time, state, screen | Yes | Nothing |
| Hits, misses, accuracy | Yes | Nothing |
| Streaks | Only by counting `note` lines from the start | `streak` and `best` in `state`, `notes` and `note` |
| Arrangement played | No | An `arrangement` line: `player`, `id`, `file` |
| Title, artist, album, year, length, arrangements | No | A `song` line after `selected` and `start`, from `rc_song.h` |
| Sections, measures, lyrics, tuning, cover | No | Nothing: the program reads them from the archive the `song` line names |
| Score Attack: score, multiplier, perfect and late hits, phrases | No | A `score` line |

```json
{"event":"song","song":"CherubRock","title":"…","artist":"…","album":"…","year":1993,"length":298.1,"archive":"…","arrangements":[…]}
{"event":"arrangement","player":0,"id":"…","file":"cherubrock_lead"}
{"event":"score","player":0,"score":80856,"multiplier":8,"perfect":57,"late":8,"phrases":{"perfect":3,"good":6,"passed":0,"failed":1}}
```

- **Text.** `quoted` in `feed.c` escapes each byte above 0x7e by its number, so "ü" would arrive as two wrong characters.
  Write UTF-8 as it is, or escape by code point. Keys and menu names are ASCII, so nothing shows it today.
- **Size.** A line has 1,536 bytes now, too few for a `song` line. A client is dropped with 256 KB waiting, so a cover
  must never be in a line.
- **Score Attack in mods.** The same numbers belong in the C interface (`rc_score_get` in `rc_play.h`, for one). The
  tables name only its hits and misses. RS Companion's `docs/game-memory.md` has the other fields for both games. They
  follow RockSnifferLib's layout, and were not compared number by number with the screen.
- **Turning it on.** The feed is off by default, and should stay so. A row on the MOD SETTINGS page would let a companion
  say "turn on Companion feed" in place of explaining an environment switch.
- **HTTP stays outside.** Overlays need a web server on localhost. Linux refuses that in the game and in what a mod
  starts, so the companion program reads `feed.sock` and serves the pages.

The format can stay at 1: readers are told to skip what they don't know.

### 6. Shared services

rearmed-mods and Song Bridge each have about 450 lines of C in place of what macOS has and Linux hasn't, partly the same
code.

- **`rc_archive.h`**: open an archive, list it, read a file from it. It covers what most mods want, with no key and no
  cipher in the mod.
- **`rc_crypto.h`**: AES, SHA-256 and MD5, for the few that write archives or read profiles. RS Re-ARMed has an AES of its
  own already (`shims/game/src/crypto_aes.c`).
- **An audio device's rate and level**, which rearmed-mods asks Core Audio for, and on Linux finds as `dw_` names that
  were never meant as an interface.
- **Saving a picture** of the frame as a PNG.

Both libraries can then drop most of their compatibility folders.

### 7. More kinds of settings

`rc_setting` is a choice of up to 16 texts. rearmed-mods also needs:

- a number with a range and a step,
- a colour,
- a key, recorded by pressing it, that `rc_key_on` takes,
- a short text.

A new mod could then do without a settings app for each system. rearmed-mods would keep its own for now.

### 8. The one-system calls

| Call | Today | Suggestion |
|---|---|---|
| `rs_picture_grade` (a colour cube over the frame) | Linux | On the Mac too, in the Metal renderer |
| `rs_window_screen` (the screen to start on) | Linux | On the Mac too |

Both belong in a public header. rearmed-mods has a second version of each for the Mac, through AppKit and Core Image.

### 9. Releases and trust

- **An SDK** with each release: the headers, the template and the conformance mod in one archive. rearmed-mods copies the
  headers by hand, from several commits. A shared GitHub workflow could build the Mac and both Linux libraries.
- **Two levels, written down.** *Stable*: the named calls of `rc_game.h`, `rc_highway.h` and the rest. *Advanced*: hooks,
  mid points, edits and offsets, which work but follow the game's code. Seven-String Guitar stays on the advanced level.
- **Released mods in the release test.** `mod_use.py` checks the names they use. Starting both games once with the released
  rearmed-mods and Song Bridge would also find a change of behaviour.

## Order

1. The conformance mod, and the Linux runs. Fix what they find.
2. Decide on the differences in section 2, then release 1.25.0.
3. `rc_song.h` and the feed. RS Companion is the first user, and tests the interface with needs unlike rearmed-mods'.
4. Shared services, then remove the copies from rearmed-mods and Song Bridge.
5. Settings, the one-system calls and the SDK.

rearmed-mods moves its simpler mods to the new calls alongside: keys, text and colours first.

## Not proposed

- **A scripting layer** (Lua, WebAssembly). It would give one file for all systems, and a second interface to keep up.
- **`rc_view.h`, `rc_part.h`, `rc_page.h`** from the highway plan. No mod needs them yet.
- **Tone Host on Linux.** Its helper hosts Audio Units. That is a port of the helper, not a matter for the interface.

## Questions

1. Is `rc_can` worth adding before the release, so that the first mods can rely on it?
2. Can the Mac refuse late mid point hooks without breaking a released mod?
3. Does the game's song database have the details for `rc_song.h`?
4. Should RS Re-ARMed read archives for mods at all, or only say where they are?
5. Who can run the conformance mod on arm64 Linux for each release?
