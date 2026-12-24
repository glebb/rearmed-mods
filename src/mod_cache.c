// RSMods: Custom Tunings and the default tones (its app's Set & Forget mods: SetAndForgetMods.cs AddCustomTunings,
// SetDefaultTones and SetGuitarArcadeTone). The game names the tunings it knows from manifests/tuning.database.json,
// and takes its default tones (slot 1 of the tone stick for Rhythm, Lead and Bass; each Guitarcade game's) from
// manifests/tonemanager.database.json, both in cache7.7z inside cache.psarc; a tuning's name is looked up in the
// localization, localization/maingame.csv in cache4.7z. RSMods' app writes them into the game's cache.psarc, which
// stays changed until it is restored.
//
// Here cache.psarc stays as it is. The library registers an edit of each of the three files (rsmods_assets.h), and RS
// Re-ARMed gives the game the archives with every mod's edits in them, made from the ones it would have opened (its
// overlay's, with its menu entries, or for three and four players the copy with theirs, else cache.psarc's). With both
// mods off nothing is registered. A change takes effect at the next start, as the game reads the files once.
//
// The tunings are [Custom Tunings]' lines, a name and the strings' semitones. As in RSMods' app, each gets a line of
// its own in the localization, its name in every language, under an id of its own from 39700 on (RSMods'
// are from 37500, where another mod's may be too); its definition is named "$[<id>]<name>". (The tuner's list shows "$[-1]<name>" as the name, but a song's details look the id up and show #-1#
// for it.) The two files are in different archives, which the game opens one after the other, cache7.7z first in the
// runs looked at: the edit that runs first picks the ids free in its own file, and the other one takes them.
//
// The tones are the profiles' saved tones (CustomTones), by name, as in RSMods' app, whose GearList the game's tone
// takes; here its Volume too, so it sounds as it does in the profile. The Guitarcade tones are found by their keys. The
// names of the profiles' tones go to rearmed-mods/tones.txt for the app, whichever mods are on.
#include <dirent.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

#include "rsmods.h"
#include "rsmods_assets.h"
#include "rsmods_cache.h"

#define DIR_NAME "rearmed-mods"
#define TONES_LIST DIR_NAME "/tones.txt"
#define TUNINGS_FILE "manifests/tuning.database.json"
#define TONES_FILE "manifests/tonemanager.database.json"
#define LOCALIZATION_FILE "localization/maingame.csv"
#define MAX_TUNINGS 128
#define MAX_PROFILES 16
#define MAX_TONES 512

// [Default Tones]: the game's tones RSMods' app sets (not the emulated bass's, which it leaves alone on purpose)
static const struct {
  const char *setting, *key;
} SLOTS[] = {
    {"Rhythm", "ToneDefault"},           {"Lead", "ToneDefault_Lead"},       {"Bass", "ToneDefault_Bass"},
    {"TempleOfBends", "gc_tob_02"},      {"ScaleWarriors", "gc_sw_01"},      {"StringSkipSaloon", "gc_sss_01"},
    {"ScaleRacer", "gc_sr_01"},          {"StarChordsLaser", "gc_sc_01"},    {"NinjaSlideN", "gc_ns_01"},
    {"HurtlinHurdles", "gc_hurdles_01"}, {"HarmonicHeist", "gc_hheist_01"}, {"DucksRedux", "gc_dp_02"},
    {"RainbowLaser", "gc_cd_02"},        {"GoneWailin", "gc_wrd_01"},
};
#define NSLOTS (sizeof SLOTS / sizeof SLOTS[0])

static uint8_t *read_file(const char *path, size_t *n) {
  FILE *f = fopen(path, "rb");
  if (!f) return NULL;
  uint8_t *d = NULL;
  if (!fseek(f, 0, SEEK_END)) {
    long len = ftell(f);
    rewind(f);
    if (len > 0 && len < (64l << 20) && (d = malloc((size_t)len + 1)) && fread(d, 1, (size_t)len, f) != (size_t)len) {
      free(d);
      d = NULL;
    }
    if (d) *n = (size_t)len;
  }
  fclose(f);
  return d;
}

// ------------------------------------------------------------------------------------------------
// The profiles' tones
// ------------------------------------------------------------------------------------------------
typedef struct {
  char *json[MAX_PROFILES];
  int n;
  rsm_tone tones[MAX_TONES];
  int ntones;
  double newest;  // the newest profile's modification time
} profiles;

static double mtime_of(const char *path) {
  struct stat st;
  return stat(path, &st) ? -1 : (double)st.st_mtimespec.tv_sec + st.st_mtimespec.tv_nsec * 1e-9;
}

// The save folder's profiles (*_PRFLDB): newest first, so a name in two is taken from the one used last
static void load_profiles(profiles *p, int decode) {
  char folder[1024], path[1300];
  unsigned long long account;
  struct {
    char name[256];
    double t;
  } files[MAX_PROFILES];
  int nf = 0;
  memset(p, 0, sizeof *p);
  p->newest = -1;
  if (!rsm_save_folder(folder, sizeof folder, &account)) return;
  DIR *d = opendir(folder);
  for (struct dirent *e; d && (e = readdir(d)) && nf < MAX_PROFILES;) {
    size_t len = strlen(e->d_name);
    if (len < 8 || strcmp(e->d_name + len - 7, "_PRFLDB") || len >= sizeof files[0].name) continue;
    snprintf(path, sizeof path, "%s/%s", folder, e->d_name);
    snprintf(files[nf].name, sizeof files[nf].name, "%s", e->d_name);
    files[nf].t = mtime_of(path);
    if (files[nf].t > p->newest) p->newest = files[nf].t;
    nf++;
  }
  if (d) closedir(d);
  if (!decode) return;
  uint64_t a = RC_ADDR(key_profile);
  if (!a) return;
  for (int i = 0; i < nf; i++)  // newest first
    for (int j = i + 1; j < nf; j++)
      if (files[j].t > files[i].t) {
        __typeof__(files[0]) t = files[i];
        files[i] = files[j];
        files[j] = t;
      }
  for (int i = 0; i < nf; i++) {
    size_t n;
    snprintf(path, sizeof path, "%s/%s", folder, files[i].name);
    uint8_t *data = read_file(path, &n);
    char *json = data ? rsm_profiles_decode(data, n, (const uint8_t *)(uintptr_t)RC_A(a)) : NULL;
    free(data);
    if (!json) continue;
    p->json[p->n++] = json;
    p->ntones += rsm_profile_tones(json, p->tones + p->ntones, MAX_TONES - p->ntones);
  }
}

static void free_profiles(profiles *p) {
  for (int i = 0; i < p->n; i++) free(p->json[i]);
}

static const rsm_tone *tone_named(const profiles *p, const char *name) {
  for (int i = 0; i < p->ntones; i++)
    if (!strcmp(p->tones[i].name, name)) return &p->tones[i];
  return NULL;
}

// rearmed-mods/tones.txt: "guitar" or "bass", a tab and the name, a line a tone, for the app's lists
static void write_tone_list(const profiles *p) {
  FILE *f = fopen(TONES_LIST ".part", "w");
  if (!f) return;
  for (int i = 0; i < p->ntones; i++) {
    int dup = 0;
    for (int j = 0; j < i && !dup; j++) dup = !strcmp(p->tones[i].name, p->tones[j].name);
    if (!dup && !strchr(p->tones[i].name, '\n')) fprintf(f, "%s\t%s\n", p->tones[i].bass ? "bass" : "guitar", p->tones[i].name);
  }
  fclose(f);
  rename(TONES_LIST ".part", TONES_LIST);
}

// The profiles' tones, with the app's list of them written when a profile is newer than it. An edit asks on whichever
// thread opens the archive, and the first frame's tick on the game's: one at a time. free_profiles and free after it;
// NULL without memory.
static profiles *read_profiles(int decode) {
  static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
  profiles *p = calloc(1, sizeof *p);  // large: not on the game thread's stack
  if (!p) return NULL;
  pthread_mutex_lock(&lock);
  load_profiles(p, 0);
  int list = mtime_of(TONES_LIST) < p->newest;
  if (decode || list) load_profiles(p, 1);
  if (list && p->n) {
    mkdir(DIR_NAME, 0755);
    write_tone_list(p);
  }
  pthread_mutex_unlock(&lock);
  return p;
}

// ------------------------------------------------------------------------------------------------
// The edits
// ------------------------------------------------------------------------------------------------
static rsm_tuning g_tunings[MAX_TUNINGS];  // [Custom Tunings], read at the start
static int g_ntunings;
static int g_ids;  // the tunings have their ids (RS Re-ARMed never runs two edits at the same time)

static int read_tunings(rsm_tuning *t, int max) {
  int n = 0;
  const char *k, *v;
  for (int i = 0; n < max && rsm_ini_entry("Custom Tunings", i, &k, &v); i++) {
    if (rsm_tuning_parse(k, v, &t[n]))
      n++;
    else
      rsm_log("custom tunings: \"%s = %s\" isn't a name and six numbers", k, v);
  }
  return n;
}

static int edit_tunings(void *user, const uint8_t *in, size_t n, rc_asset_out *out) {
  (void)user, (void)n;
  if (!g_ids) rsm_tunings_ids((const char *)in, g_tunings, g_ntunings);
  char *e = rsm_tunings_edit((const char *)in, g_tunings, g_ntunings);
  if (!e) {
    rsm_log("custom tunings: %s isn't as expected", TUNINGS_FILE);
    return -1;
  }
  g_ids = 1;
  rsm_asset_set(out, e, strlen(e));
  free(e);
  rsm_log("custom tunings: %d tunings", g_ntunings);
  return 1;
}

// The tunings' lines in the localization
static int edit_localization(void *user, const uint8_t *in, size_t n, rc_asset_out *out) {
  (void)user;
  size_t len = 0;
  int taken = 0;
  char *e = rsm_localization_add((const char *)in, n, g_tunings, g_ntunings, &len, &taken);
  if (!e) return -1;
  g_ids = 1;
  rsm_asset_set(out, e, len);
  free(e);
  if (taken)
    rsm_log("custom tunings: %d of the names' ids are other texts in %s: those show the text", taken, LOCALIZATION_FILE);
  return 1;
}

static int edit_tones(void *user, const uint8_t *in, size_t n, rc_asset_out *out) {
  (void)user, (void)n;
  rsm_tone_change ch[NSLOTS];
  int nch = 0, applied = 0;
  profiles *prof = read_profiles(1);
  if (!prof) return -1;
  for (size_t i = 0; i < NSLOTS; i++) {
    const char *name = rsm_get("Default Tones", SLOTS[i].setting);
    if (!name || !*name) continue;
    const rsm_tone *tone = tone_named(prof, name);
    if (!tone) {
      rsm_log("default tones: %s: no tone \"%s\" in the profiles", SLOTS[i].setting, name);
      continue;
    }
    ch[nch++] = (rsm_tone_change){SLOTS[i].key, tone};
    rsm_log("default tones: %s is \"%s\"", SLOTS[i].setting, name);
  }
  char *e = nch ? rsm_tones_edit((const char *)in, ch, nch, &applied) : NULL;
  if (e && applied) {
    rsm_asset_set(out, e, strlen(e));
    rsm_log("default tones: %d tones", applied);
  } else if (nch) {
    rsm_log("default tones: %s isn't as expected", TONES_FILE);
  }
  free(e);
  free_profiles(prof);
  free(prof);
  return !nch ? 0 : applied ? 1 : -1;
}

// The app's list of the tones, on the first frame
static void tick(void) {
  static int done;
  if (done) return;
  done = 1;
  profiles *p = read_profiles(0);
  if (p) free_profiles(p);
  free(p);
}

const rsm_mod rsm_mod_cache = {"cache", tick, NULL, NULL, NULL};

__attribute__((constructor)) static void init(void) {
  rsm_ini_poll();
  if (rsm_on("CustomTunings") && (g_ntunings = read_tunings(g_tunings, MAX_TUNINGS)) &&
      !rsm_asset_edit(TUNINGS_FILE, edit_tunings, NULL))
    rsm_asset_edit(LOCALIZATION_FILE, edit_localization, NULL);
  if (rsm_on("DefaultTones")) rsm_asset_edit(TONES_FILE, edit_tones, NULL);
}
