// Controller (not in RSMods): the menus and the songs worked with a PlayStation, Xbox or similar controller, laid out as
// on a console. Neither game reads one here, but both still know what each button of a console's does on each screen.
// RS Re-ARMed's rc_button.h presses those; this reads the controllers (pad_read.h) and decides what to press
// (pad_core.c), the repeats of what is held too, as the game has none.
#include <dlfcn.h>
#include <stdio.h>

#include "pad_read.h"
#include "rsmods.h"

// By name: they are newer than the library's oldest RS Re-ARMed
static __typeof__(rc_button_send) *g_send;
static int g_ready;  // 1 the game knows the buttons, 2 and the controllers are looked for, -1 none to be had here
static pad g_pad;

static void send(int button, int down) { g_send(button, down); }

static unsigned where(void) {
  const char *m = rsm_menu();
  const size_t n = strlen(m);
  unsigned w = rsm_on("ControllerSwap") ? PAD_SWAP : 0;
  if (n > 5 && !strcmp(m + n - 5, "_Game")) w |= PAD_IN_SONG;
  if (n > 6 && !strcmp(m + n - 6, "_Pause")) w |= PAD_PAUSED;
  if (strstr(m, "RiffRepeater") && !(w & PAD_PAUSED)) w |= PAD_RIFF;
  if (!strcmp(m, "MissionMenu")) w |= PAD_MISSIONS;
  return w;
}

static void tick(void) {
  static int was;
  if (g_ready <= 0) return;
  const int on = rsm_on("Controller");
  if (on && g_ready == 1) {
    g_ready = pad_read_start() ? -1 : 2;
    if (g_ready < 0) fprintf(stderr, "[rsmods] Controller: controllers can't be read on this system\n");
    return;
  }
  pad_state s;
  if (on && !pad_read(&s)) {
    pad_step(&g_pad, &s, rsm_now(), where(), send);
    was = 1;
  } else if (was) {
    pad_drop(&g_pad, send);
    was = 0;
  }
}

// The game reads what its buttons do as it starts, so the mod turns on with the next start. Off, it is off at once
__attribute__((constructor)) static void init(void) {
  rsm_ini_poll();
  pad_init(&g_pad);
  if (!rsm_on("Controller")) return;
  int (*start)(void) = (int (*)(void))dlsym(RTLD_DEFAULT, "rc_button_init");
  *(void **)&g_send = dlsym(RTLD_DEFAULT, "rc_button_send");
  if (!start || !g_send)
    fprintf(stderr, "[rsmods] this RS Re-ARMed has no controller buttons: Controller stays off. It needs the one after 1.24.0\n");
  else if (!start())
    g_ready = 1;
}

const rsm_mod rsm_mod_controller = {"controller", tick, NULL, NULL, NULL};
