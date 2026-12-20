// The automatic re-enumeration's eye on the dlc folder (mod_enumeration.c): what is in it, and when a change of it is
// complete. Apart from the mod so that the tests can use it (tests/test_dlc_watch.c).
#ifndef RS_DLC_WATCH_H
#define RS_DLC_WATCH_H

#include <fts.h>
#include <stdint.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>

static inline uint64_t dlc_mix(uint64_t h, const void *data, size_t n) {  // FNV-1a
  for (size_t i = 0; i < n; i++) h = (h ^ ((const uint8_t *)data)[i]) * 0x100000001b3ull;
  return h;
}

// A number for the song packages under dir: another when one is added, removed, renamed, or has another size or
// modification time. Other files (.DS_Store, a browser's unfinished download) don't count. Follows symlinks, as the
// launcher makes them.
static inline uint64_t dlc_snapshot(const char *dir) {
  char *paths[] = {(char *)dir, NULL};
  FTS *f = fts_open(paths, FTS_LOGICAL | FTS_NOCHDIR, NULL);
  if (!f) return 0;
  uint64_t sum = 0;  // a sum: the order the folder is read in doesn't matter
  for (FTSENT *e; (e = fts_read(f));) {
    if (e->fts_info != FTS_F || e->fts_namelen < 6 || strcasecmp(e->fts_name + e->fts_namelen - 6, ".psarc")) continue;
    const struct stat *s = e->fts_statp;
    const int64_t v[3] = {s->st_size, s->st_mtimespec.tv_sec, s->st_mtimespec.tv_nsec};
    sum += dlc_mix(dlc_mix(0xcbf29ce484222325ull, e->fts_path, e->fts_pathlen), v, sizeof v);
  }
  fts_close(f);
  return sum;
}

// A change is complete once the folder has stayed the same this long: a file still being copied grows, and gets its
// modification time at the end
#define DLC_QUIET_SECONDS 2.0

typedef struct {
  int started;
  uint64_t known, last;  // the folder the game knows, and as last seen
  double since;          // when `last` was first seen
} dlc_watch;

// The folder as it is now: 1 when the game should look for songs
static inline int dlc_watch_step(dlc_watch *w, uint64_t snapshot, double now) {
  if (!w->started) {
    *w = (dlc_watch){1, snapshot, snapshot, now};
    return 0;
  }
  if (snapshot != w->last) {
    w->last = snapshot;
    w->since = now;
    return 0;
  }
  if (w->last == w->known || now - w->since < DLC_QUIET_SECONDS) return 0;
  w->known = w->last;
  return 1;
}

// A change not yet complete: look again soon, not after the whole interval
static inline int dlc_watch_waiting(const dlc_watch *w) { return w->started && w->last != w->known; }

#endif
