// The Controller mod's controls to the game's buttons. See pad_core.h.
#include "pad_core.h"

#include <math.h>
#include <string.h>

// The console's own layout (the game's ui_inputmap and ui_inputactions). Only the right stick in the menus is new
static const int8_t BUTTON[PAD_BUTTONS] = {
    [PAD_UP] = RC_BUTTON_UP, [PAD_DOWN] = RC_BUTTON_DOWN, [PAD_LEFT] = RC_BUTTON_LEFT, [PAD_RIGHT] = RC_BUTTON_RIGHT,
    [PAD_SOUTH] = RC_BUTTON_CONFIRM, [PAD_EAST] = RC_BUTTON_BACK, [PAD_WEST] = RC_BUTTON_WEST,
    [PAD_NORTH] = RC_BUTTON_NORTH, [PAD_L1] = RC_BUTTON_L1, [PAD_R1] = RC_BUTTON_R1, [PAD_L2] = RC_BUTTON_L2,
    [PAD_R2] = RC_BUTTON_R2, [PAD_L3] = RC_BUTTON_L3, [PAD_R3] = RC_BUTTON_R3, [PAD_START] = RC_BUTTON_START,
    [PAD_VIEW] = RC_BUTTON_VIEW,
};
enum { UP, DOWN, LEFT, RIGHT };
static const int8_t ARROWS[4] = {RC_BUTTON_UP, RC_BUTTON_DOWN, RC_BUTTON_LEFT, RC_BUTTON_RIGHT};
static const int8_t TONES[4] = {RC_BUTTON_TONE_3, RC_BUTTON_TONE_1, RC_BUTTON_TONE_2, RC_BUTTON_TONE_4};
static const int8_t PAGES[4] = {RC_BUTTON_PAGE_UP, RC_BUTTON_PAGE_DOWN, RC_BUTTON_TOP, RC_BUTTON_BOTTOM};
// The pause menu has Page Down and Page Up for the song's previous and next section
static const int8_t SECTIONS[4] = {-1, -1, RC_BUTTON_PAGE_DOWN, RC_BUTTON_PAGE_UP};

#define PRESS 0.5f   // a stick or a trigger is in at this much,
#define LEAVE 0.35f  // and out again below this
#define FULL 0.85f   // a list's start and end: a full push, as they go far
#define TURN 0.15f   // the left stick turns to the other axis when that is this much further out

#define FIRST 0.4  // seconds until a held button is sent again

static double every(int button, unsigned where) {
  switch (button) {
    case RC_BUTTON_UP: case RC_BUTTON_DOWN: case RC_BUTTON_LEFT: case RC_BUTTON_RIGHT: return 0.08;
    case RC_BUTTON_PAGE_UP: case RC_BUTTON_PAGE_DOWN: return 0.2;
    // (Riff Repeater's selection, which these move, goes on by itself while they are held)
    case RC_BUTTON_L2: case RC_BUTTON_R2: return where & PAD_RIFF ? 0 : 0.2;
    default: return 0;
  }
}

static int target(int source, unsigned where) {
  if (source >= PAD_RS) {
    const int d = source - PAD_RS;
    if (where & PAD_MISSIONS && PAGES[d] == RC_BUTTON_TOP) return -1;
    return where & PAD_IN_SONG ? TONES[d] : where & PAD_PAUSED ? SECTIONS[d] : PAGES[d];
  }
  if (source >= PAD_LS) return ARROWS[source - PAD_LS];
  if (source == PAD_START && where & PAD_PAUSED) return RC_BUTTON_BACK;  // the game's Start only pauses
  const int b = BUTTON[source];
  if (!(where & PAD_SWAP)) return b;
  return b == RC_BUTTON_CONFIRM ? RC_BUTTON_BACK : b == RC_BUTTON_BACK ? RC_BUTTON_CONFIRM : b;
}

static int far_dir(float x, float y) { return fabsf(x) > fabsf(y) ? (x < 0 ? LEFT : RIGHT) : y < 0 ? DOWN : UP; }
static float along(float x, float y, int dir) { return dir == UP ? y : dir == DOWN ? -y : dir == LEFT ? -x : x; }

static int left_dir(int was, float x, float y) {
  const int to = far_dir(x, y);
  if (was >= 0 && along(x, y, was) >= LEAVE && along(x, y, to) < along(x, y, was) + TURN) return was;
  return along(x, y, to) >= PRESS ? to : -1;
}

// The right stick goes back to rest before another direction counts: a page turned a little askew isn't the list's end
static int right_dir(pad *p, float x, float y, unsigned where) {
  if (p->rs >= 0 && along(x, y, p->rs) >= LEAVE) return p->rs;
  if (fabsf(x) < LEAVE && fabsf(y) < LEAVE) p->rs_out = 0;
  if (p->rs_out) return -1;
  const int to = far_dir(x, y), t = target(PAD_RS + to, where);
  if (along(x, y, to) < (t == RC_BUTTON_TOP || t == RC_BUTTON_BOTTOM ? FULL : PRESS)) return -1;
  p->rs_out = 1;
  return to;
}

static int ends(const char *s, const char *with) {
  const size_t n = strlen(s), k = strlen(with);
  return n > k && !strcmp(s + n - k, with);
}

unsigned pad_where(const char *menu) {
  if (ends(menu, "_Game")) return PAD_IN_SONG;
  // (all but the first are Session Mode's)
  if (ends(menu, "_Pause") || ends(menu, "_PauseGame") || ends(menu, "_PauseGameMP") || ends(menu, "_PauseMP"))
    return PAD_PAUSED;
  if (strstr(menu, "RiffRepeater")) return PAD_RIFF;
  return !strcmp(menu, "MissionMenu") ? PAD_MISSIONS : 0;
}

void pad_init(pad *p) {
  memset(p, 0, sizeof *p);
  memset(p->target, -1, sizeof p->target);
  p->ls = p->rs = -1;
}

static void let_go(pad *p, int source, pad_send_fn send) {
  const int b = p->target[source];
  p->on &= ~(1u << source);
  p->target[source] = -1;
  if (b >= 0 && !--p->held[b]) send(b, 0);
}

void pad_step(pad *p, const pad_state *s, double now, unsigned where, pad_send_fn send) {
  uint32_t in = s->down & ((1u << PAD_BUTTONS) - 1);
  if (s->l2 >= (p->on & 1u << PAD_L2 ? LEAVE : PRESS)) in |= 1u << PAD_L2;
  if (s->r2 >= (p->on & 1u << PAD_R2 ? LEAVE : PRESS)) in |= 1u << PAD_R2;
  p->ls = (int8_t)left_dir(p->ls, s->lx, s->ly);
  p->rs = (int8_t)right_dir(p, s->rx, s->ry, where);
  if (p->ls >= 0) in |= 1u << (PAD_LS + p->ls);
  if (p->rs >= 0) in |= 1u << (PAD_RS + p->rs);
  p->wait &= in;
  in &= ~p->wait;

  // releases first: a stick that turns lets the one arrow go before it presses the other
  for (int k = 0; k < PAD_SOURCES; k++)
    if (p->on & ~in & 1u << k) let_go(p, k, send);
  for (int k = 0; k < PAD_SOURCES; k++) {
    if (!(in & ~p->on & 1u << k)) continue;
    const int b = target(k, where);
    p->on |= 1u << k;
    p->target[k] = (int8_t)b;
    if (b < 0 || p->held[b]++) continue;
    p->again[b] = now + FIRST;
    send(b, 1);
  }
  for (int b = 0; b < RC_BUTTON_COUNT; b++) {
    const double t = every(b, where);
    if (!p->held[b] || !t || now < p->again[b]) continue;
    p->again[b] = now + t;
    send(b, 1);
  }
}

void pad_drop(pad *p, pad_send_fn send) {
  for (int k = 0; k < PAD_SOURCES; k++)
    if (p->on & 1u << k) let_go(p, k, send);
  p->wait = ~0u;
}
