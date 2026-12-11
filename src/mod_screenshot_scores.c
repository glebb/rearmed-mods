// RSMods: screenshot the score screens (ScreenShotScoresMod.cpp). 8 s after a score screen opens, once per
// screen. RSMods presses F12 for a Steam screenshot; RS Re-ARMed runs without the Steam client, so the frame is
// saved here, as a PNG in ~/Pictures/RS Re-ARMed/ (<song key> <date> <time>.png), on Linux in RS Re-ARMed in the
// desktop's pictures folder (score_folder).
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>

#include "rsmods.h"

static char g_menu[64];
static double g_at;
static int g_taken;

#ifdef __linux__
// On Linux the pictures folder is the desktop's, which may name it in its own language: $XDG_PICTURES_DIR, else
// XDG_PICTURES_DIR in user-dirs.dirs (as xdg-user-dirs writes it: "$HOME/Bilder" or an absolute path, the last line
// wins), else ~/Pictures. Its RS Re-ARMed folder is made with every folder above it that isn't there.
static void score_folder(char *dir, size_t n, const char *home) {
  const char *x = getenv("XDG_PICTURES_DIR"), *c = getenv("XDG_CONFIG_HOME");
  char conf[900], line[1024];
  snprintf(dir, n, "%s/Pictures", home);
  if (x && *x == '/') {
    snprintf(dir, n, "%s", x);
  } else {
    if (c && *c == '/') snprintf(conf, sizeof conf, "%s/user-dirs.dirs", c);
    else snprintf(conf, sizeof conf, "%s/.config/user-dirs.dirs", home);
    FILE *f = fopen(conf, "r");
    while (f && fgets(line, sizeof line, f)) {
      char *p = line + strspn(line, " \t");
      if (strncmp(p, "XDG_PICTURES_DIR", 16)) continue;
      p += 16 + strspn(p + 16, " \t");
      if (*p++ != '=') continue;
      p += strspn(p, " \t");
      if (*p++ != '"') continue;
      size_t k = 0;
      if (!strncmp(p, "$HOME/", 6)) {
        snprintf(dir, n, "%s/", home);
        k = strlen(dir);
        p += 6;
      } else if (*p != '/') {
        continue;
      }
      for (; *p && *p != '"' && *p != '\n' && k + 1 < n; p++) {
        if (*p == '\\' && p[1]) p++;  // (shell-escaped)
        dir[k++] = *p;
      }
      dir[k] = 0;
    }
    if (f) fclose(f);
  }
  size_t k = strlen(dir);
  snprintf(dir + k, n - k, "/RS Re-ARMed");
  for (char *p = dir + 1; *p; p++)
    if (*p == '/') {
      *p = 0;
      mkdir(dir, 0755);
      *p = '/';
    }
  mkdir(dir, 0755);
}
#endif

static void tick(void) {
  if (!rsm_on("ScreenShotScores")) return;
  if (!rsm_menu_in(RSM_SCORE_SCREENS)) {
    *g_menu = 0;
    return;
  }
  const char *m = rsm_menu();
  if (strcmp(m, g_menu)) {
    snprintf(g_menu, sizeof g_menu, "%s", m);
    g_at = rsm_now() + 8;
    g_taken = 0;
    return;
  }
  if (g_taken || rsm_now() < g_at) return;
  g_taken = 1;
  const char *home = getenv("HOME");
  if (!home) return;
  char dir[900], path[1024], stamp[32], name[128];
#ifdef __linux__
  score_folder(dir, sizeof dir, home);
#else
  snprintf(dir, sizeof dir, "%s/Pictures/RS Re-ARMed", home);
  mkdir(dir, 0755);
#endif
  time_t t = time(NULL);
  strftime(stamp, sizeof stamp, "%Y-%m-%d %H.%M.%S", localtime(&t));
  // The song key is a custom song's own text: as a file's name it stays in the folder
  snprintf(name, sizeof name, "%s", *rsm_song_key() ? rsm_song_key() : "score");
  for (char *p = name; *p; p++)
    if (*p == '/' || *p == ':' || (unsigned char)*p < 0x20) *p = '_';
  snprintf(path, sizeof path, "%s/%s %s.png", dir, name, stamp);
  rsm_screenshot(path);
}

const rsm_mod rsm_mod_screenshot_scores = {"screenshot_scores", tick, NULL, NULL, NULL};
