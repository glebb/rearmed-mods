// The Mac's reading of a controller (src/pad_apple.c), from one GameController makes up: no controller is needed.
#include <math.h>
#include <stdarg.h>

#include "check.h"

void rsm_log(const char *fmt, ...) { (void)fmt; }
double rsm_now(void) { return 0; }

#include "pad_apple.c"

static id at(id gamepad, const char *element, const char *part) {
  id e = MSG(id, gamepad, element);
  return part ? MSG(id, e, part) : e;
}
static void set(id button, float v) { MSG1(void, button, "setValue:", float, v); }
static pad_state read_it(id gamepad) {
  pad_state s = {0};
  pad_apple_add(gamepad, &s);
  return s;
}

int main(void) {
  CHECK(pad_read_can());
  CHECK(!pad_read_start());
  Class cls = objc_getClass("GCController");
  id c = objc_retain(MSG(id, cls, "controllerWithExtendedGamepad")), g = c ? MSG(id, c, "extendedGamepad") : NULL;
  CHECK(g != NULL);
  if (!g) return check_done("pad_apple");
  CHECK(!read_it(g).down);
  for (int k = 0; k < PAD_BUTTONS; k++) {
    if (!CONTROL[k].element) continue;
    id e = at(g, CONTROL[k].element, CONTROL[k].part);
    if (!e) {  // (optional ones: the sticks' buttons and Options)
      printf("pad_apple: the made-up controller has no %s\n", CONTROL[k].element);
      continue;
    }
    if (CONTROL[k].part) {  // the d-pad's four are set through its axes
      void (*xy)(id, SEL, float, float) = (void (*)(id, SEL, float, float))objc_msgSend;
      xy(MSG(id, g, "dpad"), sel_registerName("setValueForXAxis:yAxis:"), k == PAD_LEFT ? -1 : k == PAD_RIGHT,
         k == PAD_DOWN ? -1 : k == PAD_UP);
      CHECK(read_it(g).down == 1u << k);
      xy(MSG(id, g, "dpad"), sel_registerName("setValueForXAxis:yAxis:"), 0, 0);
    } else {
      set(e, 1);
      CHECK(read_it(g).down == 1u << k);
      set(e, 0);
    }
    CHECK(!read_it(g).down);
  }
  void (*xy)(id, SEL, float, float) = (void (*)(id, SEL, float, float))objc_msgSend;
  xy(at(g, "leftThumbstick", NULL), sel_registerName("setValueForXAxis:yAxis:"), -0.5f, 0.75f);
  xy(at(g, "rightThumbstick", NULL), sel_registerName("setValueForXAxis:yAxis:"), 1, -0.25f);
  set(at(g, "leftTrigger", NULL), 0.5f);
  set(at(g, "rightTrigger", NULL), 1);
  const pad_state s = read_it(g);
  CHECK(fabsf(s.lx + 0.5f) < 0.02f && fabsf(s.ly - 0.75f) < 0.02f);
  CHECK(fabsf(s.rx - 1) < 0.02f && fabsf(s.ry + 0.25f) < 0.02f);
  CHECK(fabsf(s.l2 - 0.5f) < 0.02f && s.r2 > 0.98f);
  // of two controllers' sticks the further one counts
  pad_state two = {.lx = 0.1f, .rx = -1, .ry = -1};
  pad_apple_add(g, &two);
  CHECK(two.ly > 0.7f && two.rx == -1 && two.ry == -1);
  // taken and left without a fault
  take(0, c, g);
  CHECK(g_gamepad[0] == g);
  leave(0);
  CHECK(!g_gamepad[0]);
  return check_done("pad_apple");
}
