// The Controller mod's controls to buttons (src/pad_core.c): the table, the sticks' edges, repeats, letting go.
#include <string.h>

#include "check.h"
#include "pad_core.h"

static char g_log[1024];  // "+4 -4 ": button 4 pressed, let go
static pad p;
static double t;

static void send(int b, int down) {
  char s[16];
  snprintf(s, sizeof s, "%c%d ", down ? '+' : '-', b);
  strncat(g_log, s, sizeof g_log - strlen(g_log) - 1);
}
// One frame: what it sent
static const char *step(pad_state s, unsigned where) {
  g_log[0] = 0;
  t += 1 / 60.;
  pad_step(&p, &s, t, where, send);
  return g_log;
}
// Seconds of the same: how many presses
static int hold(pad_state s, double seconds, unsigned where) {
  int n = 0;
  for (const double end = t + seconds; t < end;) {
    const char *l = step(s, where);
    for (; *l; l++) n += *l == '+';
  }
  return n;
}
static void fresh(void) { pad_init(&p); t = 100; }
#define BTN(b) ((pad_state){.down = 1u << (b)})
#define NONE ((pad_state){0})
#define SENT(s, where, want) CHECK(!strcmp(step(s, where), want))

static void test_buttons(void) {
  static const int want[PAD_BUTTONS] = {
      RC_BUTTON_UP, RC_BUTTON_DOWN, RC_BUTTON_LEFT, RC_BUTTON_RIGHT, RC_BUTTON_CONFIRM, RC_BUTTON_BACK, RC_BUTTON_WEST,
      RC_BUTTON_NORTH, RC_BUTTON_L1, RC_BUTTON_R1, RC_BUTTON_L2, RC_BUTTON_R2, RC_BUTTON_L3, RC_BUTTON_R3,
      RC_BUTTON_START, RC_BUTTON_VIEW};
  fresh();
  for (int k = 0; k < PAD_BUTTONS; k++) {
    char a[16], b[16];
    snprintf(a, sizeof a, "+%d ", want[k]);
    snprintf(b, sizeof b, "-%d ", want[k]);
    SENT(BTN(k), 0, a);
    SENT(BTN(k), 0, "");
    SENT(NONE, 0, b);
  }
}

static void test_swap_and_pause(void) {
  fresh();
  SENT(BTN(PAD_SOUTH), PAD_SWAP, "+5 ");
  SENT(BTN(PAD_SOUTH), 0, "");  // (turned off while it is held: what was pressed is let go)
  SENT(NONE, 0, "-5 ");
  SENT(BTN(PAD_EAST), PAD_SWAP, "+4 ");
  SENT(NONE, PAD_SWAP, "-4 ");
  // Start pauses and, in the pause menu, goes back to the song, also with the two swapped
  SENT(BTN(PAD_START), PAD_IN_SONG, "+14 ");
  SENT(BTN(PAD_START), PAD_PAUSED, "");
  SENT(NONE, PAD_PAUSED, "-14 ");
  SENT(BTN(PAD_START), PAD_PAUSED | PAD_SWAP, "+5 ");
  SENT(NONE, PAD_IN_SONG | PAD_SWAP, "-5 ");
}

static void test_where(void) {
  static const struct { const char *menu; unsigned where; } AT[] = {
      {"LearnASong_Game", PAD_IN_SONG}, {"SessionMode_Game", PAD_IN_SONG}, {"Split_Game", PAD_IN_SONG},
      {"LearnASong_Pause", PAD_PAUSED}, {"RiffRepeater_Pause", PAD_PAUSED}, {"SessionMode_PauseGame", PAD_PAUSED},
      {"SessionMode_PauseGameMP", PAD_PAUSED}, {"SessionMode_PauseMP", PAD_PAUSED}, {"SessionMode_PauseTuner", 0},
      {"LearnASong_RiffRepeater", PAD_RIFF}, {"RiffRepeater", PAD_RIFF}, {"MissionMenu", PAD_MISSIONS},
      {"LearnASong_PauseTunerMP", 0}, {"MainMenu", 0}, {"", 0}};
  for (size_t k = 0; k < sizeof AT / sizeof *AT; k++) CHECK(pad_where(AT[k].menu) == AT[k].where);
}

static void test_repeat(void) {
  fresh();
  CHECK(hold(BTN(PAD_DOWN), 0.38, 0) == 1);
  const int rows = hold(BTN(PAD_DOWN), 1, 0);
  CHECK(rows >= 9 && rows <= 13);
  CHECK(!strcmp(step(NONE, 0), "-1 "));
  CHECK(hold(NONE, 1, 0) == 0);
  const int pages = hold((pad_state){.ry = -1}, 1.4, 0);
  CHECK(pages >= 5 && pages <= 7);
  step(NONE, 0);
  CHECK(hold(BTN(PAD_SOUTH), 2, 0) == 1);  // nothing else is pressed twice
  step(NONE, 0);
  CHECK(hold(BTN(PAD_L1), 2, 0) == 1);
  step(NONE, 0);
  CHECK(hold(BTN(PAD_L2), 2, 0) > 5);
  step(NONE, 0);
  CHECK(hold(BTN(PAD_L2), 2, PAD_RIFF) == 1);  // the game goes on with it by itself
  step(NONE, 0);
  CHECK(hold((pad_state){.rx = 1}, 2, 0) == 1);  // the end of the list
}

static void test_left_stick(void) {
  fresh();
  SENT(((pad_state){.ly = -0.45f}), 0, "");
  SENT(((pad_state){.ly = -0.55f}), 0, "+1 ");
  SENT(((pad_state){.ly = -0.40f}), 0, "");  // still in
  SENT(((pad_state){.ly = -0.30f}), 0, "-1 ");
  // a diagonal stays with the direction it was in, and turns once the other is clearly further
  SENT(((pad_state){.ly = 0.7f}), 0, "+0 ");
  SENT(((pad_state){.lx = 0.72f, .ly = 0.65f}), 0, "");
  SENT(((pad_state){.lx = 0.9f, .ly = 0.4f}), 0, "-0 +3 ");
  // the d-pad and the stick the same way are one press
  SENT(((pad_state){.lx = 0.9f, .down = 1u << PAD_RIGHT}), 0, "");
  SENT(BTN(PAD_RIGHT), 0, "");
  SENT(NONE, 0, "-3 ");
}

static void test_right_stick(void) {
  fresh();
  SENT(((pad_state){.ry = 0.6f}), 0, "+16 ");
  SENT(((pad_state){.ry = 0.1f, .rx = 1}), 0, "-16 ");  // round the edge isn't the end of the list
  SENT(((pad_state){.rx = 1}), 0, "");
  SENT(NONE, 0, "");
  SENT(((pad_state){.rx = 0.7f}), 0, "");  // not far enough
  SENT(((pad_state){.rx = 0.9f}), 0, "+19 ");
  SENT(NONE, 0, "-19 ");
  SENT(((pad_state){.rx = -1}), 0, "+18 ");
  SENT(NONE, 0, "-18 ");
  SENT(((pad_state){.rx = -1}), PAD_MISSIONS, "");
  SENT(NONE, PAD_MISSIONS, "");
  SENT(((pad_state){.rx = 1}), PAD_MISSIONS, "+19 ");
  SENT(NONE, PAD_MISSIONS, "-19 ");
  // the pause menu's sections
  SENT(((pad_state){.rx = 1}), PAD_PAUSED, "+16 ");
  SENT(NONE, PAD_PAUSED, "-16 ");
  SENT(((pad_state){.ry = 1}), PAD_PAUSED, "");
  SENT(NONE, PAD_PAUSED, "");
  // the tone stick: down, left, up, right are slots 1 to 4
  SENT(((pad_state){.ry = -0.6f}), PAD_IN_SONG, "+20 ");
  SENT(NONE, PAD_IN_SONG, "-20 ");
  SENT(((pad_state){.rx = -0.6f}), PAD_IN_SONG, "+21 ");
  SENT(NONE, PAD_IN_SONG, "-21 ");
  SENT(((pad_state){.ry = 0.6f}), PAD_IN_SONG, "+22 ");
  SENT(NONE, PAD_IN_SONG, "-22 ");
  SENT(((pad_state){.rx = 0.6f}), PAD_IN_SONG, "+23 ");
  SENT(NONE, PAD_IN_SONG, "-23 ");
}

static void test_triggers(void) {
  fresh();
  SENT(((pad_state){.l2 = 0.4f}), 0, "");
  SENT(((pad_state){.l2 = 0.6f}), 0, "+10 ");
  SENT(((pad_state){.l2 = 0.4f}), 0, "");
  SENT(((pad_state){.l2 = 0.2f, .r2 = 1}), 0, "-10 +11 ");
  SENT(NONE, 0, "-11 ");
}

static void test_drop(void) {
  fresh();
  pad_state s = {.down = 1u << PAD_SOUTH, .ly = 1};
  SENT(s, 0, "+4 +0 ");
  g_log[0] = 0;
  pad_drop(&p, send);
  CHECK(!strcmp(g_log, "-4 -0 "));
  CHECK(hold(s, 1, 0) == 0);  // held since before: nothing until it is let go
  SENT(BTN(PAD_SOUTH), 0, "");
  SENT(s, 0, "+0 ");
  SENT(NONE, 0, "-0 ");
  SENT(BTN(PAD_SOUTH), 0, "+4 ");
}

int main(void) {
  test_buttons();
  test_swap_and_pause();
  test_where();
  test_repeat();
  test_left_stick();
  test_right_stick();
  test_triggers();
  test_drop();
  return check_done("pad");
}
