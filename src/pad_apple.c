// The controllers macOS has a driver for (DualSense, DualShock 4, Xbox, Switch Pro, MFi), through Apple's
// GameController. In C, as the rest of the library, by the Objective-C runtime.
//
// The framework is loaded when the mod starts, not with the library: a player without the mod has none of it running.
// The controllers are looked for on the main thread, once a second. Their controls are read on the game's thread each
// frame. A tap between two frames (one can take long while a list loads its pictures) would be missed that way, so
// each change is also noted as it comes, on a queue of its own.
#include "pad_read.h"

#ifdef __APPLE__
#include <dispatch/dispatch.h>
#include <dlfcn.h>
#include <math.h>
#include <objc/message.h>
#include <objc/runtime.h>
#include <pthread.h>
#include <stdatomic.h>
#include <time.h>

#include "rsmods.h"

extern void *objc_autoreleasePoolPush(void);
extern void objc_autoreleasePoolPop(void *);
extern id objc_retain(id);
extern void objc_release(id);

#define MSG(type, obj, name, ...) (((type (*)(id, SEL, ##__VA_ARGS__))objc_msgSend)((id)(obj), sel_registerName(name)))
#define MSG1(type, obj, name, T, v) (((type (*)(id, SEL, T))objc_msgSend)((id)(obj), sel_registerName(name), v))

enum { MAX_PADS = 4 };
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;
static id g_controller[MAX_PADS], g_gamepad[MAX_PADS];  // retained
static uint32_t g_tapped;                               // pressed since the last pad_read
static dispatch_queue_t g_queue;
static atomic_int g_looking;

static int has(id obj, const char *sel) { return MSG1(BOOL, obj, "respondsToSelector:", SEL, sel_registerName(sel)); }

static float value(id gamepad, const char *element, const char *axis) {
  id e = MSG(id, gamepad, element);
  if (e && axis) e = MSG(id, e, axis);
  return e ? MSG(float, e, "value") : 0;
}

static const struct { const char *element, *part; } CONTROL[PAD_BUTTONS] = {
    [PAD_UP] = {"dpad", "up"}, [PAD_DOWN] = {"dpad", "down"}, [PAD_LEFT] = {"dpad", "left"},
    [PAD_RIGHT] = {"dpad", "right"}, [PAD_SOUTH] = {"buttonA"}, [PAD_EAST] = {"buttonB"}, [PAD_WEST] = {"buttonX"},
    [PAD_NORTH] = {"buttonY"}, [PAD_L1] = {"leftShoulder"}, [PAD_R1] = {"rightShoulder"},
    // (L2 and R2: pad_core.c, by how far they are in)
    [PAD_L3] = {"leftThumbstickButton"}, [PAD_R3] = {"rightThumbstickButton"}, [PAD_START] = {"buttonMenu"},
    [PAD_VIEW] = {"buttonOptions"},
};

// A GCExtendedGamepad's controls, added to *s: the further of two sticks counts
void pad_apple_add(id gamepad, pad_state *s) {
  for (int k = 0; k < PAD_BUTTONS; k++) {
    if (!CONTROL[k].element) continue;
    id e = MSG(id, gamepad, CONTROL[k].element);  // (nil: the controller hasn't it)
    if (e && CONTROL[k].part) e = MSG(id, e, CONTROL[k].part);
    if (e && MSG(BOOL, e, "isPressed")) s->down |= 1u << k;
  }
  const float lx = value(gamepad, "leftThumbstick", "xAxis"), ly = value(gamepad, "leftThumbstick", "yAxis");
  const float rx = value(gamepad, "rightThumbstick", "xAxis"), ry = value(gamepad, "rightThumbstick", "yAxis");
  if (hypotf(lx, ly) > hypotf(s->lx, s->ly)) s->lx = lx, s->ly = ly;
  if (hypotf(rx, ry) > hypotf(s->rx, s->ry)) s->rx = rx, s->ry = ry;
  s->l2 = fmaxf(s->l2, value(gamepad, "leftTrigger", NULL));
  s->r2 = fmaxf(s->r2, value(gamepad, "rightTrigger", NULL));
}

// Start and Create at once: macOS would hold them back, to see whether a long press is one of its own shortcuts
static void no_gesture(id gamepad, const char *element) {
  id e = MSG(id, gamepad, element);
  if (e && has(e, "setPreferredSystemGestureState:")) MSG1(void, e, "setPreferredSystemGestureState:", long, 2);  // Disabled
}

static void take(int slot, id controller, id gamepad) {
  no_gesture(gamepad, "buttonMenu");
  no_gesture(gamepad, "buttonOptions");
  MSG1(void, controller, "setHandlerQueue:", dispatch_queue_t, g_queue);
  void (^changed)(id, id) = ^(id g, id element) {
    (void)element;
    pad_state s = {0};
    pad_apple_add(g, &s);
    if (s.l2 >= 0.5f) s.down |= 1u << PAD_L2;
    if (s.r2 >= 0.5f) s.down |= 1u << PAD_R2;
    pthread_mutex_lock(&g_lock);
    g_tapped |= s.down;
    pthread_mutex_unlock(&g_lock);
  };
  MSG1(void, gamepad, "setValueChangedHandler:", id, (id)changed);  // (which copies it)
  pthread_mutex_lock(&g_lock);
  g_controller[slot] = objc_retain(controller), g_gamepad[slot] = objc_retain(gamepad);
  pthread_mutex_unlock(&g_lock);
  id name = MSG(id, controller, "vendorName");
  const char *n = name ? MSG(const char *, name, "UTF8String") : NULL;
  rsm_log("controller: %s", n ? n : "one with no name");
}

static void leave(int slot) {
  pthread_mutex_lock(&g_lock);
  id controller = g_controller[slot], gamepad = g_gamepad[slot];
  g_controller[slot] = g_gamepad[slot] = NULL;
  pthread_mutex_unlock(&g_lock);
  MSG1(void, gamepad, "setValueChangedHandler:", id, (id)NULL);
  objc_release(gamepad), objc_release(controller);
  rsm_log("controller: one is gone");
}

// On the main thread
static void look(void) {
  Class cls = objc_getClass("GCController");
  id all = cls ? MSG(id, cls, "controllers") : NULL;
  const unsigned long n = all ? MSG(unsigned long, all, "count") : 0;
  for (int k = 0; k < MAX_PADS; k++)
    if (g_controller[k] && !MSG1(BOOL, all, "containsObject:", id, g_controller[k])) leave(k);
  for (unsigned long i = 0; i < n; i++) {
    id c = MSG1(id, all, "objectAtIndex:", unsigned long, i), g = MSG(id, c, "extendedGamepad");
    int slot = -1, known = 0;
    for (int k = MAX_PADS; k--;) known |= g_controller[k] == c, slot = g_controller[k] ? slot : k;
    if (g && !known && slot >= 0) take(slot, c, g);
  }
}

int pad_read_can(void) { return 1; }

int pad_read_start(void) {
  if (!dlopen("/System/Library/Frameworks/GameController.framework/GameController", RTLD_LAZY)) return -1;
  Class cls = objc_getClass("GCController");
  if (!cls) return -1;
  g_queue = dispatch_queue_create("rearmed-mods.controller", DISPATCH_QUEUE_SERIAL);
  dispatch_async(dispatch_get_main_queue(), ^{
    // (macOS 11.3's; before it, and in a program built for less, the default is to go on reading behind other apps)
    if (has((id)cls, "setShouldMonitorBackgroundEvents:")) MSG1(void, cls, "setShouldMonitorBackgroundEvents:", BOOL, 0);
    look();
  });
  return 0;
}

int pad_read(pad_state *s) {
  static double next;
  const double now = rsm_now();
  if (now >= next && !atomic_exchange(&g_looking, 1)) {
    next = now + 1;
    dispatch_async(dispatch_get_main_queue(), ^{
      look();
      atomic_store(&g_looking, 0);
    });
  }
  *s = (pad_state){0};
  void *pool = objc_autoreleasePoolPush();  // (Learn & Play's game thread has none)
  id app = MSG(id, objc_getClass("NSApplication"), "sharedApplication");
  const int front = app && MSG(BOOL, app, "isActive");
  pthread_mutex_lock(&g_lock);
  for (int k = 0; k < MAX_PADS; k++)
    if (g_gamepad[k]) pad_apple_add(g_gamepad[k], s);
  s->down |= g_tapped;
  g_tapped = 0;
  pthread_mutex_unlock(&g_lock);
  objc_autoreleasePoolPop(pool);
  return front ? 0 : -1;
}

#else  // Linux: not yet
int pad_read_can(void) { return 0; }
int pad_read_start(void) { return -1; }
int pad_read(pad_state *s) {
  *s = (pad_state){0};
  return -1;
}
#endif
