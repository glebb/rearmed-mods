// What the Controller mod makes of a controller: which control presses which of the game's buttons on which screen, the
// sticks' edges and what repeats while held. No game, no system: a reader (pad_apple.c) gives the controls, and `send`
// gets the buttons (rc_button.h). Tested in tests/test_pad.c.
#ifndef RS_PAD_CORE_H
#define RS_PAD_CORE_H

#include <stdint.h>

#include "rc_button.h"

// The controls, by place and not by letter: Cross (Xbox's A) is the lowest of the four
enum {
  PAD_UP, PAD_DOWN, PAD_LEFT, PAD_RIGHT, PAD_SOUTH, PAD_EAST, PAD_WEST, PAD_NORTH,
  PAD_L1, PAD_R1, PAD_L2, PAD_R2, PAD_L3, PAD_R3, PAD_START, PAD_VIEW, PAD_BUTTONS
};

typedef struct {
  uint32_t down;        // 1 << PAD_
  float lx, ly, rx, ry;  // -1 to 1, up and right positive
  float l2, r2;         // 0 to 1
} pad_state;

// Where the player is, and the mod's setting: bits
enum {
  PAD_IN_SONG = 1,  // playing: the right stick is the tone stick
  PAD_PAUSED = 2,   // a pause menu
  PAD_RIFF = 4,     // Riff Repeater: L2 and R2 are not sent again
  PAD_MISSIONS = 16,  // Path/Input: the list's start (Home) would close it
  PAD_SWAP = 8,     // Cross goes back, Circle selects
};

enum { PAD_LS = PAD_BUTTONS, PAD_RS = PAD_LS + 4, PAD_SOURCES = PAD_RS + 4 };  // each stick's up, down, left, right
typedef struct {
  uint32_t on, wait;                // the sources that are pressed; those that do nothing until they are let go
  int8_t target[PAD_SOURCES];       // the button a pressed source holds, from its press to its release; -1 none
  uint8_t held[RC_BUTTON_COUNT];    // by how many sources
  double again[RC_BUTTON_COUNT];    // when it is sent again
  int8_t ls, rs;                    // the direction each stick is in, 0 to 3, or -1
  uint8_t rs_out;                   // the right stick has been in one since it was last at rest
} pad;

typedef void (*pad_send_fn)(int button, int down);

// Where the player is on the game's screen of this name (rsm_menu): PAD_ bits, without the setting's
unsigned pad_where(const char *menu);

void pad_init(pad *p);
// The controls as they are at `now` (seconds). Every frame, with `where` as it is then
void pad_step(pad *p, const pad_state *s, double now, unsigned where, pad_send_fn send);
// Lets everything go. What is held on the controller does nothing until it has been let go
void pad_drop(pad *p, pad_send_fn send);

#endif
