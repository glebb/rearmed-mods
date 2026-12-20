// The lowest note the game hears (src/mod_low_notes.c), with the game's runtime stubbed: a detection's reset gives 18,
// not the game's 24; Seven-String Guitar's own limit, and one already lower, stay.
#include <stdarg.h>

#include "check.h"
#include "mod_low_notes.c"

const int rc_guest_ptr_size = 8;
uint64_t rc_slide;
int seven_on;
static uint8_t detection[0x40];
enum { FLOOR_AT = 0x14 };
static rc_mid_fn hooked;

int64_t rc_off(const char *name) { return !strcmp(name, "detection_floor") ? FLOOR_AT : RC_NO_OFF; }
__attribute__((used, visibility("default"))) int rc_mid_add_name(const char *name, rc_mid_fn fn, void *user) {
  (void)user;
  if (strcmp(name, "seven_pr0")) return -1;
  hooked = fn;
  return 3;
}
int rc_mid_value(int point, const char *value) { return point == 3 && !strcmp(value, "detection") ? 0 : -1; }
uint64_t rc_mid_get(const rc_mid_frame *f, int value) { return value == 0 ? (uint64_t)(uintptr_t)f->c : 0; }
void rsm_log(const char *fmt, ...) { (void)fmt; }

static int after_reset(int32_t floor) {
  memset(detection, 0xee, sizeof detection);
  RC_ST(int32_t, detection + FLOOR_AT, floor);
  rc_mid_frame f = {.c = (rc_ctx *)detection, .point = 3};
  hooked(&f, NULL);
  for (int i = 0; i < (int)sizeof detection; i++)  // nothing else is written
    if ((i < FLOOR_AT || i >= FLOOR_AT + 4) && detection[i] != 0xee) return -1;
  return RC_LD(int32_t, detection + FLOOR_AT);
}

int main(void) {
  CHECK(hooked != NULL);  // by the constructor
  if (!hooked) return check_done("low_notes");
  CHECK(after_reset(24) == 18);
  CHECK(after_reset(24) == 18);  // every reset
  CHECK(after_reset(18) == 18);
  CHECK(after_reset(16) == 16);  // another mod's, lower
  seven_on = 1;
  CHECK(after_reset(24) == 24);  // the pitch part's to set
  seven_on = 0;
  rc_mid_frame none = {.c = NULL, .point = 3};
  hooked(&none, NULL);  // no detection: nothing to write
  return check_done("low_notes");
}
