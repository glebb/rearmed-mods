# rs-tonehost

Plays the guitar through an Audio Unit of your own in place of the game's tones. It is an add-on: it uses the network guard
that RS Re-ARMed installs, and nothing in RS Re-ARMed needs it. It works for one player, in both editions, and has only
been tried with Helix Native.

Two pieces:

- **The mod** is `ToneHost` ([`src/mod_tone_host.c`](../src/mod_tone_host.c), on with `ToneHost = on` in `RSMods.ini`). On a
  tone change the game sets every knob of the gear as a Wwise RTPC by name, then the tone's balance, about two seconds
  before the change in the song. The mod sends these as one line. While the host runs, the game's guitar is silent
  (`Mixer_Player1` at 0; notes still score). With no host the mod does nothing, and the game plays its own tones; a host
  that stops gives the game its guitar back within about a second, and a host that starts later gets the tone in play.
- **The host** (`tonehost.m`, `RS Tone Host.app`). A separate process, so a plug-in's licence check, window or crash
  stays out of the game. It has two plug-in instances, or up to four with `slots`: one plays, another takes the next tone's saved state, and a
  crossfade joins them. A load is audible; an instance standing by is not.

The game's effects still run: this mutes them, it doesn't remove them.

## Build and run

From the app: Re-ARMed Mods carries the host, and with Helix Native on the Mac its Your Own Plug-in settings have **Set Up
Helix Native**. One click installs the host, makes a sound for every amp of the game from the Helix on this Mac, and
plays each through the plug-in, heard by nobody. It takes some seconds; run it again after a Helix update. The makers
are Python, so macOS's command line tools have to be there, which macOS offers to install. Then choose the interface.

From the source, for Helix Native, with the game closed:

```bash
tonehost/helix/setup.sh --input "HX Stomp" --channel 5 --output "HX Stomp"
```

Helix Native has to be installed and authorized, no more: nothing is done by hand, and Helix's own library isn't
touched. The interface can be chosen in Re-ARMed Mods' Tone Host settings in place of `--input`, `--channel` and
`--output`. Then set `ToneHost = on` in `RSMods.ini`: the
game starts the host (three times, 30 s apart, if it doesn't come; again when one that came has ended), and the host
ends a few seconds after the game does, a crash included. `start.sh` and `stop.sh` in
`RS Re-ARMed/tonehost` do it by hand; `"stay_after_game": true` keeps it running. Everything is in that folder.

Every five seconds `host.log` has a line with the guitar's peak and the host's own, and how long the host took over
a buffer: `a buffer took 0.41 ms at most (shifter 0.12), 0 long, 0 overloads`. A buffer of 64 lasts 1.33 ms; `long`
counts those that took over three quarters of what one lasts, and `overloads` the times the system said one was not
ready, each of which is a gap in the sound. If clicks come with those, a larger `"buffer"` (128) is the cure.

`"keep_guitar_s": 120` in the config has the host keep the last so many seconds of the guitar as it comes in (after
the input's gain, before Pitch Shifter and the gate) and write them to `guitar.wav` in that folder when it quits: for
looking into a sound that only your own guitar makes. Without it nothing is kept.

A setup from before plug-ins had profiles keeps playing as it is. `tonehost/migrate.sh helix-native "Helix Native"` moves
it into a profile as it is.

For another Audio Unit, with the game closed:

```bash
tonehost/install.sh
```

Then, in Re-ARMed Mods' settings for Your Own Plug-in, choose the interface and click Add a Plug-in. It lists the Audio
Unit effects installed, and has you set two sounds, a clean one and a driven one, each in the plug-in's own window with
the guitar playing through it. Closing the window saves the sound. Both are then played through the plug-in unheard, and
the plug-in becomes a profile that can be chosen: the clean sound for a tone with no drive pedal and little amp gain,
the driven one for the rest, each as loud as the other. Change Its Sounds opens them again. More than two sounds, or
knobs that follow the game's, are a profile written by hand, below.

By hand, the host opens that window with

```bash
open -n -W "RS Tone Host.app" --args --config config.json --edit aufx SND1 Shed clean.plist
```

and `build/tonehost/rs-tone-editor aufx SND1 Shed clean.plist` does the same with no sound and no interface. The state is
written when the window closes. `auval -a` lists the codes.

macOS asks for the microphone the first time, and again after every rebuild, as an ad-hoc signature changes with the
build. Until it is answered the host hangs in `AudioDeviceCreateIOProcID`, and killing it there loses the question: start
it with `open`, as `start.sh` does, so the prompt is the app's own, and answer it. Running it through `nohup` or the
system `perl` drops `DYLD_INSERT_LIBRARIES`, and the network guard with it.

The mod looks for the FIFO at `~/Library/Application Support/RS Re-ARMed/tonehost/commands`, or at `RS_TONEHOST_FIFO`.

## The config and a plug-in's profile

`config.json` is the player's: the interface, the buffer, the gate, and `profile`, the plug-in chosen. A plug-in is a
folder, `plugins/ID`, with `profile.json` and its states, or for Helix Native its presets; `levels.plist` is kept there
too, so going back to a plug-in keeps what was measured.

```
tonehost/
  config.json                 "profile": "helix-native"
  plugins/helix-native/
    profile.json              name, plugin, plugin_version, templates, map
    presets/*.bin             Helix Native's: a frame and blocks; another plug-in has states/*.plist
```

The host lays the profile over the config, so anything below can be in either, and a config with `plugin`, `templates`
and `map` in itself and no `profile` plays as before. Here they are together:

```json
{
  "profile": "helix-native",
  "input": {"device": "HX Stomp", "channel": 4, "gain_db": 0},
  "output": {"device": "HX Stomp"},
  "buffer": 64,
  "fade_ms": 20,
  "gate": {"margin_db": 12, "tight_db": 8, "min_db": -72, "max_db": -40, "hold_ms": [150, 40], "release_ms": [120, 30]},
  "fifo": "/path/to/commands",

  "name": "Helix Native",
  "plugin": {"type": "aumf", "subtype": "6HPA", "manufacturer": "LSIX"},
  "plugin_version": 198658,
  "templates": {
    "clean": {"state": "clean.plist", "output_db": 14.56, "params": {"0": 0.5, "32": -13.95}},
    "driven": {
      "state": "driven.plist", "output_db": 5.94, "params": {"32": 17.65},
      "follow": [
        {"param": 0, "from": "amp_gain", "scale": 0.93, "offset": 0},
        {"param": 3, "from": "_Gain", "prefix": "Pedal_", "scale": 0.0098, "offset": 0}
      ]
    }
  },
  "map": {
    "gain_knobs": ["_Gain", "_Loudness1", "_Loudness2", "_Drive"],
    "drive_pedals": ["Pedal_GermaniumDrive"],
    "clean": "clean", "driven": "driven", "driven_from_gain": 0.3,
    "by_prefix": {"Amp_MarshallJCM800": "driven"}
  }
}
```

- **When a plug-in is set up.** The host starts only if the plug-in is installed, `clean`, `driven` and every `by_prefix`
  name a template, and every template's state is there and was saved from this plug-in, or its preset where it has
  that and no state; otherwise `host.log` says what is missing and the game keeps its tones. `rs-tonehost --config FILE --check` says the same and opens nothing.
  `--check-sound` goes on from there: it opens the plug-in, with no device and nothing heard, sends the reference guitar
  through every template's state with its `params`, and fails on a state the plug-in refuses or one that is silent, as
  a plug-in that isn't authorized is. A template with a preset and no state has its preset handed to the engine, which
  has to take it unchanged, and that has to sound. When all play it writes `checked.json` beside the states, with a hash
  of them, and one of the presets. Run
  it with the network guard, as `helix/setup.sh` does. Re-ARMed Mods' Tone Host settings offer only the plug-ins that
  pass the first check and whose `checked.json` is of the states, or of the presets where there are no states, as they
  are, and name the others with the reason: so after saving a state again, run `--check-sound` again. So write a profile
  last: make it in a folder whose name starts with a dot, which nobody reads, and rename it. `plugin_version` is what
  `rs-tonehost --plugin TYPE SUBTYPE MANUFACTURER` printed when the states were saved; with another version installed the
  settings say so, and the plug-in still plays. `"made_by": "Re-ARMed Mods"` marks a profile its Add a Plug-in made,
  whose sounds it offers to change.
- `channel` counts from 0. The host sets 48 kHz on its devices. With no `output` the sound follows the system's output,
  as the game's does.
  Input and output on one device give the lowest latency: one callback and nothing held between them. A virtual device
  such as Loopback adds a hop. `buffer` can go below the 128 the game's input works in: the game collects what comes,
  from RS Re-ARMed 1.9.0, and the host sets its size again if something changes it.
- For more than one interface, `"setups": [{"input": {…}, "output": {…}}, …]`: when the host starts with the devices of
  `input` and `output` not connected, the first of these that is connected takes their place. The Mac's own microphone
  never does, as it would feed back: it plays only as the `input` chosen. With none connected the host ends, `host.log`
  says so, and the game keeps its tones. Re-ARMed Mods' Tone Host
  settings choose the plug-in and the interface, its channel, gain and output, and keep each interface played in this list.
- `gate` works on the input after `gain_db`, ahead of the plug-in; leave it out for none. It learns the guitar's noise,
  the quietest 100 ms lately, rising only for a level that holds steady, so a note ringing out doesn't take the gate up
  with it. It opens `margin_db` above that, kept between `min_db` and `max_db`. A tone's gain moves it
  from loose to tight: `tight_db` more threshold, and `hold_ms` and `release_ms` from their first value to the second. A
  template's `tight` scales that. The game's Noise Gate pedal, where a tone has one, sets a lowest threshold.
- `state` is an Audio Unit's `ClassInfo` saved as a property list, relative to the profile's folder, or to the config's
  where the config has the plug-in itself.
- Where the profile names the plug-in's `engine`, as Helix Native's does ([`helix/README.md`](helix/README.md)), the host
  puts a tone's preset together and hands it to the engine: no state loads and no knob moves. The profile has a `frame`,
  a preset with nothing in it, the `spots` in it where a block can go, and its `blocks` in the chain's order, each a
  file with the parameter that turns it on and the `places` of its parameters' values. A template has a `block`, its
  amp, in place of a state. A tone gets the amp and the blocks its rules turn on, each in the next spot: a block the
  tone has no gear for isn't there at all. Where a tone says its chain (`@chain`, below) the blocks go in that order, each
  where its `gear` is, once for each of its gear the tone has; otherwise in the profile's. A tone's level is measured
  without the blocks marked `moving`, a flanger for one, whose sweep makes it louder and quieter. Only presets `--check-sound` has passed are played. A template with a state
  as well goes by its state unless the config has `"direct": true`; then `--check-sound` also holds the blocks against
  what the plug-in has with the state loaded, and if the engine refuses a preset `host.log` says so and tones go by
  their states.
- `params` are Audio Unit parameter ids and values, set when the template starts. `follow` puts a game knob on a
  parameter: `amp_gain` is the amp's gain knob from 0 to 1, anything else a knob whose name ends in `from`.
- The game says a tone only as it changes, and a state's load and its knobs' ramps take half a second after that. So
  the mod sends a song's plan as the song loads: the changes the loaded song has (a time and a slot each) and each
  slot's tone from the arrangement's manifest, a line a frame (one the FIFO has no room for goes again with a later
  frame), then where the song is, every other frame. The host has the next tone
  ready in the slot nobody hears, its level measured, and plays it `early_ms` (100) before its place. With no plan (the
  song's arrangements differ in their tones and have as many levels, or the game is one the mod can't read a song of)
  the host keeps where each tone came, in `changes.plist`, and is ahead from the song's second play.
  `slots`, 2 to 4, is how many instances there are, and an instance takes memory.
- `target_db` makes every tone equally loud with a guitar: before a tone is heard, a reference guitar goes through the
  instance nobody hears, and the tone's gain is set from how loud it comes out, in LUFS: the meter of ITU-R BS.1770,
  which counts a low for less than a high, as the ear does. The reference guitar is made up, half a second that goes
  round: a power chord, a softer chord and a soft note dying away, shaped after recorded dry guitar in where its sound
  is and in how much of the time it is loud. `trim_db` in a template moves a tone from there.
  `probe_peak_db` is how hard the reference guitar plays: at -12 it is as loud as a guitar whose `peak in` lines in
  `host.log` read about -10 in ordinary playing and -7 hit hard. A clean tone is as loud as the playing and a distorted
  one as loud whatever comes in, so a guitar played harder than the reference has its clean tones louder than its
  distorted ones, and one played softer has them quieter: `probe_peak_db` is the place to correct that.
  The phrase repeats until two rounds agree, as a plug-in ramps a knob that was moved, and the level is kept in `levels.plist`
  until the config's templates or rules change: a tone measured once changes within 0.1 s where its slot still has it, else in 0.3 s and a load, or in 0.1 s and a load where its preset is handed to the engine, which has no knobs to ramp. Without `target_db` the template's `output_db` applies.
- The system's volume controls the guitar, wherever the sound goes: the host follows it where it plays straight to an
  interface, and where it plays through the system's own output that device turns the guitar down as it does everything
  else. So does the game's guitar fader, which the mod passes on. `"ignore_system_volume": true` turns the first off.
- `trim` in the map, `{"db": 1.5, "with": ["Pedal_X"], "clean": true}`, moves the level of a tone that has that gear, or of a
  clean one: no drive pedal, and the amp's gain under `driven_from_gain`.
- `follow` with `"present": ["Pedal_X"]` turns a switch parameter on when the tone has that gear; `with` and `without`
  apply a rule only if the tone has, or lacks, the gear. A template's rules come after the map's. `"clamp": true` keeps
  a rule's value between 0 and 1, and `"least"` keeps it from going under a value.
- `by_prefix` picks a template by a knob name's start; otherwise a drive pedal or an amp gain from `driven_from_gain`
  up picks `driven`, and anything else `clean`.

`helix/` makes all this for Helix Native: `gear.json` is the game's gear onto Helix models, and `make_presets.py` writes
one preset per Helix amp as the plug-in's engine takes it, and the rules, from Line 6's model files in the install.

Commands on the FIFO: `gear KEY=VALUE ...`, `mixer VALUE`, `shift SEMITONES` (Pitch Shifter: the guitar is shifted by
that much before the plug-in, as the game's own input is; a fraction when its A is away from 440 Hz, `-0.4787` for
A428), `time SONG SECONDS` and a song's plan (`plan SONG`,
`plantone SLOT KEY=VALUE ... @chain=GEAR,GEAR`, `planat TIME:SLOT ...`, `planend`) from the mod, `offset VALUE` from
[RS Companion](https://github.com/glebb/rs-mac-companion), `use TEMPLATE`, `mute` and `quit` by hand.

A song's manifest has each tone's gear by slot, and the mod sends that as `@chain`: pedals, amp, the pedals of its loop,
cabinet, racks. The game doesn't say it as it sets a tone, so a `gear` line has none: the host gives such a tone the
chain of the plan's tone with the same knobs.

`offset` is how much too hot a song's tones are against its record, in thirds of the gain knob: an AI's answer, 0 if there
is none. It comes as a song loads, and lowers `amp_gain` for a tone at a third or more, so clean parts stay as they are. A
change takes the tone in play through the instance nobody hears, as any tone change does.

## What is measured, and what isn't

Offline, against the game with a test signal: on one song a template with the tone's amp, compressor and drive pedal
came within 0.29 dB RMS of the distorted tone's level and 1.41 dB of the clean one's, the clean amp being a stand-in.
How loud a tone is, offline: eight excerpts of recorded dry guitar (8 s each, from Guitar-TECHS,
zenodo.org/records/14963133) through 105 guitar tones of a library's 1,199, each as Helix Native plays it, the guitar as
loud as the reference at -12. What the reference guitar says of a tone is the recordings' loudness within 1.3 dB for
nine tones in ten and 4.8 dB for the worst, leaning neither to clean tones nor to distorted ones (under 0.5 dB); the
recordings themselves are 1.5 dB apart within a tone. The single low pluck that was the reference before: 4.2 dB for
nine in ten and 15 dB for the worst, and one song's two tones, a crunchy clean and a distorted one, 6 dB apart with the
distorted the quieter (now 0.1 dB). Not measured: bass tones with a bass (recordings slowed to an octave down say the
phrase does no worse there than the pluck did), a player's own level, which `probe_peak_db` stands for, and none of this
is by ear.
A Helix instance costs about 3% of a core with a tone's own blocks, where the whole chain with most of it switched off cost 7.5%, and two take about 1.4 GB; the one standing by renders only around a switch. Not done:
measuring each amp's drive against the game, latency measured end to end, two players.
