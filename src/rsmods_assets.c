// The library's edits of the game's own files. See rsmods_assets.h.
//
// RS Re-ARMed's two functions are newer than the library's oldest RS Re-ARMed, so they are looked up by name, as its
// file layer is (rsmods_files.c). Without them the mods that edit files stay off.
//
// The library 0.23.1 and older wrote whole archives and movies of its own beside the game's. Those are removed: nothing
// opens them any more.
#include <dlfcn.h>
#include <stdio.h>
#include <unistd.h>

#include "rsmods_assets.h"

static __typeof__(rc_asset_edit) *g_edit;
static __typeof__(rc_asset_set) *g_set;

static void remove_old_files(void) {
  static const char *const names[] = {"cache7.7z", "cache4.7z", "commonlib.gfx", "contentpanel.gfx", "ge_game.gfx"};
  char path[64];
  for (size_t i = 0; i < sizeof names / sizeof *names; i++) {
    snprintf(path, sizeof path, "rearmed-mods/%s", names[i]);  // the Mac game's
    unlink(path);
    snprintf(path, sizeof path, "Update/rearmed-mods-%s", names[i]);  // Learn & Play's
    unlink(path);
  }
}

int rsm_asset_edit(const char *name, rc_asset_fn fn, void *user) {
  static int looked;  // (the constructors run one after another)
  if (!looked) {
    looked = 1;
    remove_old_files();
    *(void **)&g_edit = dlsym(RTLD_DEFAULT, "rc_asset_edit");
    *(void **)&g_set = dlsym(RTLD_DEFAULT, "rc_asset_set");
    if (!g_edit || !g_set)
      fprintf(stderr, "[rsmods] this RS Re-ARMed can't edit the game's files: Custom Tunings, Change Default Tones and "
                      "Seven-String Guitar's chord diagrams stay off. Update RS Re-ARMed to have them\n");
  }
  return g_edit && g_set ? g_edit(name, fn, user) : -1;
}

void rsm_asset_set(rc_asset_out *out, const void *data, size_t n) { g_set(out, data, n); }
