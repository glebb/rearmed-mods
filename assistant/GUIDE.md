# How to use Song Assistant

Song Assistant lets you talk with Claude about the song you play in Rocksmith. Claude explains it, coaches you and changes
it for you. Ask in your own words and language.

**It only does what you ask.** It may suggest something, and then it waits for your yes.

## Set it up

You need a Mac, Claude, and an RS Re-ARMed newer than 1.24.0. Song Assistant doesn't work on Linux yet, and it hasn't been
tried with Learn & Play.

1. Open Re-ARMed Mods and turn on Song Assistant, under Practice. Click Install Mods.
2. Connect Claude, once.
   - **Claude Code:** run this in Terminal:
     ```
     claude mcp add --scope user song-assistant -- python3 "$HOME/Library/Application Support/RS Re-ARMed/assistant/server.py"
     ```
   - **The Claude app:** open Settings, Developer, Edit Config, and add this with your own user name in it:
     ```
     {"mcpServers": {"song-assistant": {"command": "python3",
       "args": ["/Users/YOUR NAME/Library/Application Support/RS Re-ARMed/assistant/server.py"]}}}
     ```
   - If macOS offers to install the command line developer tools, accept. Then restart Claude.
3. Start Rocksmith and play a song in Learn a Song. Claude knows a song once you have played it with Song Assistant on.
4. Ask Claude: "What is the game doing?"

The game pauses when you click on another window. Say "go on" to Claude to bring it back, or turn on Prevent Pause Mid Song in
Re-ARMed Mods.

## What you can ask

**About the song**
- "What key is this in?" "Which scale fits the solo?" "Why does this chord work here?"
- "What are the chords of the chorus?" "What numbers are they in this key?"
- "Show me the tab of the second verse." For the place where you are in the song, say "this part".

**How it went**
- "How did that go?" "What should I work on?"
- "What did I play wrong?" It knows when you were a fret off, on the wrong string, or late.

**What to practise**
- "I have 20 minutes. What should I practise?" You get a warm-up, your weakest places and a song to play through.
- "How has my practice gone this week?" "What are my weakest spots?"

**Practice, while the song is on**
- "Help me learn the solo." The solo repeats with fewer notes. As you hit them, you get more notes, then more speed.
- "Loop bars 12 to 16 at 70% speed." "Stop the loop."

**Practice, for whole songs you have played before**
- "Make the hard parts easier until I can play them." Each time you play them well, more notes come back.
- "Slow down before the parts I struggle with." After each hard part, the song returns to full speed.
- Both stay on for that song. To end them: "Stop making it easier." "Stop slowing it down."

**Change the song**
- "Only the chords." "Leave out the bends." "Fewer notes in the solo." "An easier fingering for this."
- "Write me an easy solo for the bridge." "Give me a simple strumming part for the chorus."
- "Make a drill of the bar I miss the most."
- "Start it over." You see changed notes only after the song starts again.
- "Undo the changes to this song."

**Sound and tuning**
- "What tones does this song use?" "How do I get that sound with my own amp?"
- "How do I tune for this?" "My guitar is tuned for the last song. What do I change?"

**Custom songs**
- "Check this chart for mistakes." It finds notes that can't be played and notes off the beat. It can't tell whether the
  notes are the ones on the record.

**The game**
- "Pause." "Go on." To start a song, open its page in Learn a Song, then say "start it". Claude can't choose the song.
- "Write on the screen: relax your hand." "Remind me before each chorus to mute the strings." "Take those away."

## Talk while you play

Press **A** in a song, speak, and pause. A pedal that sends a key works too: choose its key in Re-ARMed Mods.

These work at once, in English:
- "Pause." "Go on." "Stop." Stop ends a loop. With no loop, it pauses.
- "Slower." "Faster." "Seventy percent."
- "Again." "Next section." "Go to the solo." "Go to bar 20." "Back ten seconds."
- "Loop this." "Loop bars 12 to 16."
- "Start over." This goes back to the beginning. It doesn't bring in changed notes.

For anything else, first type to Claude: "Listen to me while I play." Then ask with the A key. Short answers show in the game.

- The first time, macOS asks to let Song Assistant use the microphone and speech recognition. Allow both. Dictation has to
  be on in System Settings, under Keyboard.
- Use headphones, or the microphone hears the song too.
- Your Mac turns the speech into text by itself. The sound never leaves it.

## Good to know

- The game saves no progress in a song that is slowed down, looped or changed. To save it again, tell Claude "undo
  everything", then start the song again.
- Is the key wrong? Turn on Nashville Numbers in Re-ARMed Mods. In the song, press Q until the key is right.
- Calibrate your guitar in the game, or the advice about timing is wrong.
- Charts and what you played stay on your computer. What you ask about is sent to Claude so that it can answer.
