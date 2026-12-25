# Three and four players: what rearmed-mods needs

Written 2026-12-20, from reading both code bases. Nothing here was run in the game.

RS Re-ARMed's branch `four-players` (rs-rearmed, 168 commits past 1.23.0, not released) adds a third and a fourth
player to Multiplayer's Play a Song and Nonstop Play, switched on by **Players** in its settings
(`RS_MODS_PLAYERS=3` or `4`; off by default, and then nothing of it runs). This file says what that does to
rearmed-mods, the changes to make for a joint release, and what is left alone and documented.

The aim, as decided: a release of both soon, with the fewest changes. What doesn't break a game for two to four
players is left as it is and documented. Two things have to work: Remove Skyline, and the 7/8-string mod. A mod that
works for Player 1 alone is fine.

Marks: ✔ read in the code on both sides by the session that wrote this; (review) from one of three read-only
reviews, not checked again; (run) only a game run can settle it.

## How four players works

The game stays a game for two, and players 3 and 4 are added around it
(`rs-rearmed/tools/ws7/recomp/overrides/mods/players*.c`; `rs-rearmed/docs/mac/DESIGN.md`, the bullet "A third and a
fourth player").

- **Game code edits.** The edit group `four_players` (73 edits on the Mac, 228 in Learn & Play) makes player counts
  4 and moves the tone system's per-player fields (`tone_now`, `tone_next`, `tone_playing`, `tone_changing`) into a
  larger object. No edit or mid point of it overlaps the mods' groups (`seven_string`, `seven_line`, `seven_glow`,
  `seven_barre`, `plain_packages`) ✔.
- **Inputs.** Players 3 and 4 have the input ids 6 and 8 (the game's two have 0 and 2), a note detector each, and
  their own sound events (`Play_Player3_Input`, `Play_Player4_Input`).
- **A song.** Each has a Learn a Song game, a guitar keeper, a tone store, a view and a camera of their own. Four
  highways are a quarter of the screen each; with three, Player 1 has the lower half. The room is off, the
  headstocks are hidden, and there is one skyline, Player 1's, along the top.
- **Pages for two.** The tuner, the calibration and the results are shown twice, the second time answered for
  players 3 and 4 as if they were players 1 and 2. The second results page is a stage of its own,
  `LearnASong_SongReview34`.
- **Files.** The menu overlay has a folder `players/` (the two sound banks, and a `cache7.7z` with the tone
  manager's four nodes, the options' second page, the results' second page and the arrangement buttons), which the
  game opens before the overlay's own (`rs_mods_players_name`, `mods_shared.c:132`).
- **Colours.** A string's colour for player 3 or 4 is asked as the game's player with the same colour set
  (`players_colours.c`).
- **Hook points.** 162 new ones, not released to mods.

A fact about the mods that matters throughout ✔: a Multiplayer song's stage is `Split_Game`
(`tests/game/gt_game.py:45`), which `RSM_SONG_MODES` (`src/rsmods.c:201`) doesn't have. So the mods that act "in a
song" by that list are off during a Multiplayer song, with two players as well, and on in its pause menu
(`LearnASong_Pause`). Whether Nonstop Play's song in Multiplayer is `Split_Game` or `NonStopPlay_Game` is (run).

## Changes

### RS Re-ARMed (`four-players`)

**R1. Export the player a guitar request is for.** `players_guitars.c` keeps it in `g_at_work` (line 38), static
today. On the Mac the request for player 3 or 4 is `guitar_request(<a copy of the keeper>, 1, ...)`
(`players_guitars.c:93`), so the mod's point `seven_gkm`, which is inside that function, sees a keeper that isn't
the game's and player 1 for both ✔. Learn & Play passes the real number (`players_guitars.c:296`). A function a mod
finds with `dlsym`, as it finds `rc_edit_enable` (`src/mod_seven_string.c:94`): absent in an older RS Re-ARMed, and
the mod then does what it does today. One entry in `docs/release/next.md` under "For a mod's author".

### rearmed-mods

**M1. Remove Skyline acts in a Multiplayer song.** `src/mod_skyline.c:13` tests `RSM_SONG_MODES`, so
`ToggleSkylineWhen = song` leaves the skyline on while a Multiplayer song plays and takes it off in the pause menu
✔; `startup` works already. Count `Split_Game` as a song for this mod alone, not in `RSM_SONG_MODES`, which would
switch every other in-song mod on in Multiplayer. With more than two playing the players' code keeps Player 1's bar
shown (`players_skyline.c:28`) and doesn't touch the render step the mod switches off, so the two don't fight
(review).

**M2. Seven-String: each player's own string count.** Today a third or fourth player's guitar is built with
Player 2's count ✔:

- `on_gkm` (`src/seven_strings.c:277`) makes any player but 0 into 1, and stores the keeper it is given as the
  game's manager (`:281`), which on the Mac is the players' copy. The mod's readers of players 1 and 2
  (`player_guitar`, `profile_count`, `profile_wide`, `:152-175`) then read the copy.
- `on_gkt` (`:369`) drops the stored tuning of a player past 1, though the players' code stores one for each of
  players 3 and 4 under their own number, before their guitars are made (`players_tuner.c:189-197`).

The change: `on_gkt` keeps the wanted count of players 2 and 3 (`seven_set_desired`), with no rebuild, as their
guitars are made anew for each tuner turn and each song. `on_gkm` takes the player from R1 when there is one, and
keeps `g_manager` as it is for a request that is players 3 or 4's. The rest (lanes, grid, floor, chord frames,
glow, detection) goes by the guitar object and follows the count (review).

**M3. Seven-String: room for four.** `SEVEN_PLAYERS` 2 to 4 (`src/seven_model.h:10`; the desired counts and the
extended-bass setups of `seven_model.c:40, 60`), and `g_song` 4 to 8 (`src/seven_pitch.c:140`). With two slots for
four detectors, a setup of players 3 or 4 can push out the extended-bass setup of player 1 or 2, who then loses the
low B (review). Check every loop over `SEVEN_PLAYERS` for one that reads the guitar manager's two holders.

**M4. Custom Tunings and Default Tones with Players on.** `src/mod_cache.c` writes its own `cache7.7z` from the
overlay's `cache7.7z` (`open_source`, `:224`) and answers the game's open of that name (`before_open`, `:371`). With
Players 3 or 4 the game opens `patchupdate/players/cache7.7z` ✔:

- On the Mac the mod's hook sees that name, which is not one of its two, and the game opens the players' copy: both
  mods are silently off, in single player too.
- In Learn & Play the hook changes the path before RS Re-ARMed's override looks for the players' copy, so the game
  opens the mods' archive, made without the players' files: their menu pages and tone nodes are gone.

The change: with `RS_MODS_PLAYERS` 3 or 4 in the environment, the source is the overlay's `players/cache7.7z` when
it has one, and the Mac's hook knows that name as `cache7.7z`'s. `cache4.7z` (the localization) is not in `players/`
and stays as it is.

**M5. The other players' tone knobs are not Player 1's.** A knob's sound parameter is `<knob>` for Player 1,
`<knob>_01` for Player 2 (`players_tones.c:6-7`), and `_02`, `_03` for players 3 and 4 (`players_tones.c:204,
258-267`). `before_rtpc` in `src/mod_tone_host.c:131` takes any name with a gear prefix into Player 1's gear line,
and the one in `src/mod_extended_range.c:265` takes any `Bass_` name as "the tone is a bass's" ✔. Pass over names
that end `_01`, `_02`, `_03` in both, after checking in `tonehost/helix/gear.json` and the game's knob names that
none of Player 1's ends so. The bass flag also decides Song Stems' part and Pitch Shifter Auto.

**M6. The hidden-objects limit.** `MAX_HIDDEN` 512 (`src/rsmods_scene.c:225`) counts the matches of every mod that
hides by name, on or off. Four guitars and highways about double the scene (review, run): raise it, so the
skyline's render steps are still found. The log's `scene: scan matched N objects` says how many there are.

**Also:** the copy of RS Re-ARMed's headers in `include/rs-rearmed/` is older than the branch's (`rc_hook.h`
differs); bring it up to the release's.

## One game run before the release

A song for four on both editions, mods on: a 7-string chart for player 3, a 5-string bass for player 4, Remove
Skyline on (both `song` and `startup`), Custom Tunings and Default Tones on. What it settles:

- the skyline goes, and stays gone through the pause menu and its tuner;
- each player's guitar has its chart's count (the log's `... loaded with N strings (player P)`), and players 1 and
  2's are as with two;
- 7 and 8 lanes fit a quarter-screen highway with the closer view;
- strings 7 and 8 are coloured for players 3 and 4;
- the players' pages are there with Custom Tunings on (the log's `players: cache7.7z from ...`), and the custom
  tunings are in the tuner's list;
- Camera Director with a zoom other than 100: what the pause menu and Nonstop Play do to the views;
- Nonstop Play's stage name in Multiplayer.

Something that breaks there gets the smallest guard, the mod off with more than two playing; anything else goes to
the list below. A `players4` case in `tests/game` beside `coop` is the lasting form of this run.

## Left alone, and documented

A section "With three or four players" in the README, a line each:

- **Seven-String, for players 1 and 2 only:** Tone_E to Tone_Z (`src/seven_tones.c:162, 179, 214, 464, 566`); the
  low B's bend hold (`src/seven_bass.c:74, 87`); the tuner's peg colours (`src/seven_strings.c:635-644`); an
  extended bass's low B and high C in their own colours (`src/seven_colours.c:510-538`, by the stand-in on the Mac,
  not at all in Learn & Play). Strings 7 and 8 may have no colour for a third or fourth player whose colour-blind
  setting is neither Player 1's nor Player 2's (`players_colours.c:27, 76-99`).
- **Player 1 only, and in a Multiplayer song only in its pause menu:** Show Current Note, Show Current Accuracy,
  Nashville Numbers, Song Timer, Camera Director (not for Multiplayer).
- **Players 1 and 2 only:** the volume and mute keys (`src/mod_volume.c:12-28`), Prevent Buggy Tones
  (`src/mod_buggy_tones.c:13`).
- **The last arrangement loaded:** Tone Host's song plan, Pitch Shifter Auto and Nashville's `charted` follow it,
  as with two players today (`seven_pp1` fires for every chart).
- **The results of players 3 and 4** (`LearnASong_SongReview34`): no score screenshot, and a loop is cleared and
  the speed reset there.
- **Nonstop Play's timer** under 9 seconds hides the later players' numbers between songs
  (`players_nonstop.c:35`).
- **Backup Profile** doesn't copy `players.txt` (the app's home), which has what players 3 and 4 chose and their
  songs' statistics.
- **Pitch Shifter** shifts every input by the same amount, players 3 and 4's too.

Unaffected (review): Sunlight, Remove Headstock, Loft, Lyrics, Riff Repeater's speed, Linear Riff Repeater, Song
Lists, Custom Song List Titles, Song Previews, Force ReEnumeration, Two RTC, Extended Note Detection, Background
Audio, Discord, Secondary Monitor, Input Volume.

## Release

RS Re-ARMed with R1 and rearmed-mods with M1 to M6 go out together. The README's requirements name that RS
Re-ARMed version for three and four players; with an older one the mods are as today. Unit tests for M2 to M5
(`tests/test_seven_model.c`, `test_seven_spacing.c`'s rebuild cases, `test_cache.c`, a test of the suffix rule);
the game run for the rest.

In rs-rearmed, `four-players` is checked out in the main checkout and other worktrees are at work on `players-*`
branches: make R1 in a worktree of its own.

## Not done, and why

- Seven-String as first-class for players 3 and 4 (their own Tone_E to Z, bend hold, peg colours, bass colours):
  set aside for the minimal release. It needs more from RS Re-ARMed: the real player at the colour points and in
  the tuner's second turn, and the eight-column colour table in the players' fallback.
- An API for the count of players and each one's place on the screen, for the mods' text: nothing in this release
  needs it.

## Done, 2026-12-20

R1 and M1 to M6 are made, with the headers and the README's section. The game run above passed on both editions
(Nickelback for four: P1 and P3 on the 7-string Lead, P2 and P4 on the 5-string Bass): each one's count in the log
and the pictures, the skyline gone through the pause menu and its tuner, the mods' cache7.7z from `players/`. It
found two more, both fixed: on the Mac, a third or fourth player's strings took Player 2's extended-bass colours
(RS Re-ARMed's `rs_players_colour_for`, which `src/seven_colours.c` asks), and the skyline came back in the
Multiplayer pause menu's tuner, `LearnASong_PauseTunerMP` (two players too). Seen and left: a played string's glow
on an extended bass's low B is the stock green, as before. Not yet: a lasting `players4` case in `tests/game`.

## Since then

An extended bass's low B and high C have their own colours for players 3 and 4 too, and for every player also where
the note is hit or missed and in the lit string's glow (`src/seven_colours.c`). Learn & Play reads the glow in place,
with Player 1's colours for every guitar: it is set at RS Re-ARMed's mid point `seven_cbglow`, which 1.24.0 lacks. The
glow stays the guitar's colour there.
Learn & Play's hit and MISS colours with three or four players need an RS Re-ARMed that has `rc_mid_add_order`; with
1.24.0 they are the stock ones once a third or fourth player's instrument has been made. Four players played it on both
editions, 2026-12-25 (Learn & Play with an RS Re-ARMed that has the order, and again with the glow's point).
