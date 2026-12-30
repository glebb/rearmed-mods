// Song Assistant: what assistant.c and assistant_coach.c share, and RS Re-ARMed's calls they need. Those are newer than
// the oldest RS Re-ARMed this library loads in, so they are found by name when it loads, and used as rc_...() all the
// same. Without them Song Assistant stays off.
#ifndef RSM_ASSISTANT_H
#define RSM_ASSISTANT_H
#include <stdio.h>

#include "rc_chart.h"
#include "rc_game.h"
#include "rc_mod.h"
#include "rc_notes.h"
#include "rc_play.h"
#include "rc_player.h"
#include "rs_overlay.h"

#define SAY(...) fprintf(stderr, "[assistant] " __VA_ARGS__)
#define ASSISTANT_CALLS(X)                                                                                             \
  X(rc_chart_insert) X(rc_chart_keep) X(rc_chart_keep_level) X(rc_chart_lowest) X(rc_chart_note_add)                   \
  X(rc_chart_note_bend) X(rc_chart_note_init) X(rc_chart_note_remove) X(rc_chart_of) X(rc_chart_on_load)               \
  X(rc_chart_remove) X(rc_game_get) X(rc_game_on) X(rc_game_seek) X(rc_mod_dir) X(rc_mods_home) X(rc_note_on_spawn)    \
  X(rc_play_altered) X(rc_play_can_time) X(rc_play_loop) X(rc_play_on_level) X(rc_play_speed) X(rc_play_speed_now)     \
  X(rc_player_follow) X(rc_player_get) X(rs_overlay_draw_text) X(rs_overlay_register) X(rs_overlay_text_size)
#ifndef ASSISTANT_LINKED  // (the tests link these calls)
#define X(name) __typeof__(name) *name##_;
typedef struct { ASSISTANT_CALLS(X) } assistant_calls;
#undef X
extern assistant_calls assistant_rc;
#define rc_chart_insert assistant_rc.rc_chart_insert_
#define rc_chart_keep assistant_rc.rc_chart_keep_
#define rc_chart_keep_level assistant_rc.rc_chart_keep_level_
#define rc_chart_lowest assistant_rc.rc_chart_lowest_
#define rc_chart_note_add assistant_rc.rc_chart_note_add_
#define rc_chart_note_bend assistant_rc.rc_chart_note_bend_
#define rc_chart_note_init assistant_rc.rc_chart_note_init_
#define rc_chart_note_remove assistant_rc.rc_chart_note_remove_
#define rc_chart_of assistant_rc.rc_chart_of_
#define rc_chart_on_load assistant_rc.rc_chart_on_load_
#define rc_chart_remove assistant_rc.rc_chart_remove_
#define rc_game_get assistant_rc.rc_game_get_
#define rc_game_on assistant_rc.rc_game_on_
#define rc_game_seek assistant_rc.rc_game_seek_
#define rc_mod_dir assistant_rc.rc_mod_dir_
#define rc_mods_home assistant_rc.rc_mods_home_
#define rc_note_on_spawn assistant_rc.rc_note_on_spawn_
#define rc_play_altered assistant_rc.rc_play_altered_
#define rc_play_can_time assistant_rc.rc_play_can_time_
#define rc_play_loop assistant_rc.rc_play_loop_
#define rc_play_on_level assistant_rc.rc_play_on_level_
#define rc_play_speed assistant_rc.rc_play_speed_
#define rc_play_speed_now assistant_rc.rc_play_speed_now_
#define rc_player_follow assistant_rc.rc_player_follow_
#define rc_player_get assistant_rc.rc_player_get_
#define rs_overlay_draw_text assistant_rc.rs_overlay_draw_text_
#define rs_overlay_register assistant_rc.rs_overlay_register_
#define rs_overlay_text_size assistant_rc.rs_overlay_text_size_
#endif

int assistant_on(void);  // SongAssistant is on, as of the game's last frame; any thread
extern char assistant_dir[900];
void assistant_file_name(char *out, size_t n, const char *s);
void assistant_json(FILE *f, const char *s);
int coach_init(void);  // 0, or -1: notes can't be left out here
// "loop", "grow" or "off", on the game's thread; 0, or -1 with why in the state
int coach_command(const char *what);
void coach_say(const char *text, double seconds);  // over the game; a tab begins its second line
void coach_notes(void);                              // plans/NAME.notes was changed
void coach_state(FILE *f);  // as a JSON value
void coach_quiet(void);     // off, and nothing on the screen
double coach_from(void);    // where the coach's passage begins again, -1 when it has none
void coach_speed(float v);  // the player has set the song's speed: the coach goes on from it
int coach_busy(void);       // a passage over and over, or sections that grow

// assistant_talk.c, on the game's thread: does what was said when all of it is a plain command. 1: done, or told why not, in
// `said`; 0: it is none
int talk_do(const char *text, char *said, size_t n);
int assistant_control(const char *what);  // "pause", "resume": 0, or not
int assistant_loop(double from, double to);
int assistant_looping(void);
double assistant_loop_from(void);
#endif
