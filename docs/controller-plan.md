# Controller support for RS Re-ARMed: the plan

Written 2026-12-29, from reading rs-rearmed's `origin/main` (1.24.0 and after) and both games' own files. The keys were
tried in both games on the same day (see "The key test"); nothing else here was run. It answers
[rs-rearmed issue 31](https://github.com/bbelgg/rs-rearmed/issues/31).

Marks: ✔ read in the code or the games' files; (run) only a game run can settle it; (tested) seen in the key test.

## The aim

Every menu can be used from the sofa with a PlayStation, Xbox or similar controller, in both games, on the Mac and on
Linux (the Steam Deck too). Cross selects, Circle goes back, Start pauses.

## Where it goes

As decided on 2026-12-29: the controller is a mod, in rearmed-mods. RS Re-ARMed (the core) gets only what any mod that
controls the game needs: the game's buttons by name, to press and to listen to. A MIDI pedal, a foot switch or a remote
control can then be a mod of its own.

| In the core | In the mod |
|---|---|
| The buttons' names and key codes | Reading the controller: Apple's GameController on the Mac, SDL 3 on Linux |
| The Mac game's key table, Learn & Play's key map and the games' own bindings, with the codes added | Which control presses which button |
| Pressing a button past the hotkeys, and letting go when the window loses the keyboard | Dead zones, repeat, the right stick's paging |
| Telling mods of each press, and letting one take it | Combinations for the mods' own functions |
| The mods' settings page worked with buttons | Settings; later the on-screen keyboard and the icons |

**iPhone and iPad are left out** (decided 2026-12-29): they load no mods. `pad_core.c` is plain C all the same, so it
could be built into that app one day.

## What the games already have

- **The console button layout is still in both games** ✔. `manifests/ui_inputmap.database.json` gives each controller
  button a key: Cross is Return, Circle is Escape, and the rest are F1 to F10. `manifests/ui_inputactions.database.json`
  lists, for each thing a menu can do, the keys and the controller buttons that do it. Both files are the same in the
  two games, and their MacOS and Win32 lists have nearly all the controller buttons.
- **But both games ignore the controller names in those lists** (tested): F1 to F10 did nothing at first. The same tables
  have keyboard names for the same codes, `KeyF1` to `KeyF10`, which no action uses. With those added beside the
  controller names, by an edit of `ui_inputactions`, every button works (tested). Each screen then does what it did on a
  console, and we need no table of screens of our own. The prompts keep their keyboard names.
- **The Mac game can't read a controller** ✔. It has a gamepad class, but imports nothing that could read one.
- **Learn & Play can, through XInput** ✔, and RS Re-ARMed answers that none is connected (`win32_misc.c`). Leave it so:
  it would work in one game only, and every press would arrive twice.

## The buttons

The original layout stays: a button the game uses does what it did on a console. Only what the game leaves free gets
something new, marked *new*.

| Controller (PlayStation / Xbox) | The game's key | Does |
|---|---|---|
| D-pad, left stick | the arrows | one row or step at a time, repeating while held |
| Cross / A | Return | select |
| Circle / B | Escape | back |
| Square / X | F8 | song search, Skip Tuner, Riff Repeater, some screens' options |
| Triangle / Y | F7 | favourite, leaderboard, calibrate, remove |
| Start (Options / Menu) | F5 | the pause menu in a song; Tools in the main menu and the song list |
| Select (Create / View) | F6 | missions, Path/Input (CTRL), some TAB actions |
| L1 / LB, R1 / RB | F1, F3 | filter; sort; the start of Riff Repeater's selection |
| L2 / LT, R2 / RT | F2, F4 | previous and next group in a list; the end of Riff Repeater's selection |
| Right stick up, down, in menus | Page Up, Page Down | *new*: a page at a time, repeating while held |
| Right stick left, right, in menus | Home, End | *new*: start and end of the list, with a full push, once each |
| Right stick, in a song | 1, 2, 3, 4 | the tone slots, as on a console |
| R3 | F10 | reverse the sort |
| L3 | F9 | nothing in the game: free |
| PS / Xbox button | nothing | it is the system's |

- **Start doesn't leave the pause menu** (tested). To resume with it, the mod sends Circle's key there instead.
- **A held button doesn't repeat by itself** in a list (tested): 1.5 s of R2 or Page Down moved once. The mod sends the
  repeats. In Riff Repeater the game has a use of its own for a held L1, R1, L2 or R2: the selection's edge goes as far
  as it can (tested), so the mod sends none there.
- **Circle in a song** pauses too, as Escape does.
- **Start and end of a list** are the right stick's left and right (decided 2026-12-29), through the game's own actions
  `InputPageTop` and `InputPageBottom` ✔. R3 keeps reversing the sort. Home is also a key of Missions (`MissionNoBib`),
  and in Path/Input it closes the screen (tested, both games), so the stick's left sends nothing there. The main menu,
  Tools and a song's page do nothing with the right stick.
- **Bindings the PC lists lack** ✔, added by an edit of `ui_inputactions`: R1 for Switch Path (TAB) and
  Triangle for Restore gain (TAB; Learn & Play has it).

Every key of the iPhone and iPad key bar is covered: ENTER, ESC, SPACE, DELETE (Skip Tuner), CTRL, the search, TAB and
the arrows. ALT is Learn & Play's song filter, which is L1. KEYBOARD is step 5.

## The core's part: `rc_button.h`

```c
enum {  // the game's own buttons, by place
  RC_BUTTON_UP, RC_BUTTON_DOWN, RC_BUTTON_LEFT, RC_BUTTON_RIGHT,
  RC_BUTTON_SELECT, RC_BUTTON_BACK, RC_BUTTON_WEST, RC_BUTTON_NORTH,  // Cross, Circle, Square, Triangle
  RC_BUTTON_L1, RC_BUTTON_R1, RC_BUTTON_L2, RC_BUTTON_R2, RC_BUTTON_L3, RC_BUTTON_R3,
  RC_BUTTON_START, RC_BUTTON_VIEW,                                    // Options, Create
  RC_BUTTON_PAGE_UP, RC_BUTTON_PAGE_DOWN, RC_BUTTON_TOP, RC_BUTTON_BOTTOM,
  RC_BUTTON_TONE_1, RC_BUTTON_TONE_2, RC_BUTTON_TONE_3, RC_BUTTON_TONE_4,
};
// In the mod's constructor, before the game reads its bindings: adds the buttons to them. 0, or -1: not on this game
int rc_button_init(void);
// Presses a button (again while it is held, to repeat) or lets it go. Any thread: the game has it in its next frame
int rc_button_send(int button, int down);
// Each press and release, before the game has it, on the game's thread. 1: the mod's, and the game doesn't get it
typedef struct { uint32_t size; int32_t button, down; uint32_t held; } rc_button_event;  // held: a bit for each
int rc_button_on(int (*fn)(const rc_button_event *e, void *user), void *user);
```

A sketch: the names can change. How it works inside:

- **Codes of their own**, from 0x80 up, for all the buttons, Cross and the arrows too. Real keys would set off mods'
  hotkeys (rearmed-mods' settings can have F9, for one).
  - The Mac game's key table has no F-keys at all ✔. RS Re-ARMed already adds End to it (`rs_mods_keys_poll_once` in
    `mods.c`); the codes go in the same way. This table is Linux's Mac game too.
  - Learn & Play's `mac_keys` (`win32_input.c`) stops at 127 and grows by the same codes.
- **The bindings.** `rc_button_init` registers the edit of `ui_inputactions` (`rc_asset_edit`): `KeyF1` to `KeyF10`, at
  the end of each MacOS and Win32 list that has the controller's button, and the two missing ones above. It is the
  core's, once for all mods, as no button works without it. In Learn & Play the keyboard's own F-keys then press these
  buttons too. If that is unwanted, the edit can use codes that no key has, through `ui_inputmap` (run).
- **The settings page.** `mod_keys.c` lets codes from 0x80 through to the game while the page is open. The page takes the
  buttons instead: up, down, left, right, Cross to change, Circle to close.
- **The song search.** `mod_keys.c` learns that Square may open it and Circle closes it, so hotkeys rest as they should.
- **Letting go.** What is held goes up when the window loses the keyboard.
- **Nothing runs until a mod asks**, as with the core's other parts.
- It is an addition, so no mod in use breaks. If it makes 1.25.0, it is part of that mod interface; later, it needs
  the next level (`RC_MOD_API`).

Already there, and needing nothing: `rc_game.h` (the menu and the song),
`rs_overlay.h` (drawing), `rc_key_typing`, `rc_key_send` (letters).

## The mod's part: rearmed-mods

- `src/mod_controller.c`: the mod, its settings in `RSMods.ini` and the settings app (**Controller** on or off, **Swap
  select and back**).
- `src/pad_core.c`: the table above, dead zones, repeat (about 400 ms, then every 80 ms; slower for pages). Plain C,
  tested without a game. Several controllers act as one, and all is let go when one is unplugged.
- `src/pad_apple.c` and `linux/pad_sdl.c`: the two readers. On Linux the game starts SDL with video alone, so the mod
  starts SDL's gamepad part itself, in the SDL the game has loaded (run).
- With an RS Re-ARMed that has no `rc_button.h`, the mod stays off and the log says which is needed, as the others do.

## The key test

Run 2026-12-29 in the test installs of both games, with a throwaway mod and the core's build of 2026-12-25, by the log
and pictures. The Mac game got codes from 0x80, written into its key table; Learn & Play got its F-keys. The results are
the same in the two:

| Where | Works |
|---|---|
| Main menu, song list | Cross, Circle, Start (Tools), Select (Path/Input, from the list) |
| Song list | Page Up, Page Down, Home, End, L1 (filter), R1 (sort), L2 and R2 (groups), R3 (reverse), Triangle (favourite), Square (search; Circle closes it) |
| Tuner | Square (skip) |
| Song and pause | Start (pause), Square (Riff Repeater) |
| Riff Repeater | L1, R1, L2, R2 (the selection), Circle (back to the pause menu) |

L2 and R2 need a sort that has groups: on the Mac's Recommended they do nothing. Without the edit of the bindings only
Cross, Circle, the arrows, Page Up, Page Down, Home and End work, in either game.

Not tried: the two missing bindings, the tone slots, Circle in a song, a real controller, Linux, Multiplayer, the Tone
Designer, Session Mode and the Guitarcade.

## The steps

1. **Prove the keys**: done 2026-12-29, see "The key test".
2. **The core's part**: written 2026-12-29 on the local branch `controller-buttons` of rs-rearmed (29534f7d), not pushed. Its unit
   tests pass, and both games were worked through it: the menus, the settings page, a song, Riff Repeater, tone slots
   1 to 3. The two added bindings (Switch Path's R1, Restore Gain's Triangle) are not seen working yet, nor is Linux.
   The sample `tools/mods/samples/remote.c` shows the calls. Left: a pull request of its own to rs-rearmed.
3. **The mod on the Mac**, for both games: written 2026-12-29 on the local branch `controller-support`, not pushed. Its
   tests pass, and both games were worked through it with a made-up controller (one of GameController's own, so by the
   same code a real one goes through): the menus, the song list, the settings page, and a song from its page through the
   tuner, the tones, pause, going on, and Riff Repeater. Left: a real controller, plugged in and pulled out during the
   game; Multiplayer, the Tone Designer, Session Mode and the Guitarcade.
4. **The mod on Linux.** On a Steam Deck in Game Mode, check that Steam Input hands over a gamepad and doesn't send
   keys as well.
5. **Typing.** A new profile's name and the song search need letters: an on-screen keyboard, drawn with the overlay API.
   Until then they need a keyboard.
6. **More, if wanted.** Controller icons in the prompts (the games' tables name PlayStation and Xbox ones; which are in
   the PC files is (run)), and combinations for looping, rewind and the like.

Steps 1 to 4 are the first release.

## What could go wrong

- **Page Up and Page Down** move the song list (tested). Other long lists weren't tried: where one doesn't listen, the
  right stick sends fast arrows instead.
- **The pause menus have Page Up and Page Down for jumping in the song**: Page Up is the next section. So there the
  right stick's right and left are the next and the previous section, and its up and down do nothing.
- **A DualSense or DualShock 4 is a sound device too**, with a microphone. It must not become the guitar input or the
  output by itself. Test with one on USB and on Bluetooth.
- **Nintendo controllers** have A and B the other way round. Decide by place, not by letter, and check that both readers
  do.
- **Two mods that read controllers** would press everything twice. The core can't tell. The guide says to listen with
  `rc_button_on` rather than read the controller again.
- **Player 2.** The game has no PC binding for a second controller. Out of scope.

## Tests

- In the core: each button reaches the game with its code in both games; none sets off a hotkey; a mod can take one; the
  settings page keeps them; all are let go when the window loses the keyboard. The edit of `ui_inputactions` adds the
  bindings, and leaves a file alone that isn't as expected.
- In the mod: `pad_core.c` (each control, the sticks' edges, repeat, unplugging).
- A game run in each game, by controller alone: title, profile, a song list, the tuner, a song, pause, Riff Repeater,
  back out; then Path/Input, the options, the Tone Designer, Session Mode and the Guitarcade.
