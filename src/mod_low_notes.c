// RSMods: the lowest note the game can hear (QualityOfLife.cpp, LowerNoteDetectionFloor). The game's note detection drops
// every candidate below MIDI 24 (C1), so the lowest string of a bass tuned more than four semitones down (a B standard
// bass's B0) is never heard. This makes the limit 18 (F#0), about as low as the detection finds a pitch. As in RSMods it
// is always on: no setting.
//
// The limit is a field of the detection, which the game's reset of one writes (detection_floor; Learn & Play 0x105cbf3,
// the Mac 0x10021bda7). The mid point seven_pr0 is later in the same reset, so the field is written again there. With
// Seven-String Guitar on, its pitch part has the limit follow each song's lowest string at the same point
// (seven_pitch_det_floor), and this does nothing.
#include <dlfcn.h>

#include "seven.h"

static void on_reset(rc_mid_frame *f, void *user) {
  (void)user;
  if (seven_on || !RC_HAS_OFF(detection_floor)) return;
  uint8_t *det = (uint8_t *)(uintptr_t)SEVEN_GET(f, "detection");
  if (!det) return;
  uint8_t *at = det + RC_OFF(detection_floor);
  const int32_t floor = RC_LD(int32_t, at);
  if (floor <= SEVEN_FLOOR_MIN) return;
  RC_ST(int32_t, at, SEVEN_FLOOR_MIN);
  static int lines = 4;
  if (lines > 0 && lines--) rsm_log("low notes: detection %p hears from MIDI %d (was %d)", (void *)det, SEVEN_FLOOR_MIN, floor);
}

__attribute__((constructor)) static void low_notes_init(void) {
  if (!dlsym(RTLD_DEFAULT, "rc_mid_add_name")) return;  // an RS Re-ARMed without mid points
  if (!RC_HAS_OFF(detection_floor) || rc_mid_add_name("seven_pr0", on_reset, NULL) < 0)
    rsm_log("low notes: this RS Re-ARMed hasn't the detection's lowest note: notes below C1 are not heard");
}
