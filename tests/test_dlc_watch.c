// The automatic re-enumeration's watch of the dlc folder (src/dlc_watch.h): which changes of a real folder count, and
// when one is complete.
#include <stdio.h>
#include <stdlib.h>
#include <sys/time.h>
#include <unistd.h>

#include "check.h"
#include "dlc_watch.h"

static char dir[] = "/tmp/rsm-dlc-watch.XXXXXX", outside[] = "/tmp/rsm-dlc-out.XXXXXX";

static const char *at(const char *name) {
  static char p[2][256];
  static int k;
  k = !k;
  snprintf(p[k], sizeof p[k], "%s/%s", dir, name);
  return p[k];
}
static void put(const char *path, int size, time_t mtime) {
  FILE *f = fopen(path, "w");
  CHECK(f != NULL);
  if (!f) return;
  for (int i = 0; i < size; i++) fputc('x', f);
  fclose(f);
  utimes(path, (struct timeval[2]){{mtime, 0}, {mtime, 0}});
}

static void test_snapshot(void) {
  CHECK(dlc_snapshot(at("missing")) == 0);
  const uint64_t empty = dlc_snapshot(dir);
  put(at("a_m.psarc"), 10, 1000);
  const uint64_t one = dlc_snapshot(dir);
  CHECK(one != empty);
  CHECK(dlc_snapshot(dir) == one);
  // not songs
  put(at(".DS_Store"), 5, 1000);
  put(at("b_m.psarc.crdownload"), 5, 1000);
  put(at("psarc"), 5, 1000);
  CHECK(dlc_snapshot(dir) == one);
  // the same name: more bytes, or written again with as many
  put(at("a_m.psarc"), 11, 1000);
  CHECK(dlc_snapshot(dir) != one);
  put(at("a_m.psarc"), 10, 1001);
  CHECK(dlc_snapshot(dir) != one);
  put(at("a_m.psarc"), 10, 1000);
  CHECK(dlc_snapshot(dir) == one);
  // another name, the number of files the same
  CHECK(rename(at("a_m.psarc"), at("a2_m.psarc")) == 0);
  CHECK(dlc_snapshot(dir) != one);
  CHECK(rename(at("a2_m.psarc"), at("a_m.psarc")) == 0);
  CHECK(dlc_snapshot(dir) == one);
  // in a folder, and in one that is a link
  mkdir(at("sub"), 0755);
  CHECK(dlc_snapshot(dir) == one);
  put(at("sub/C_M.PSARC"), 3, 1000);
  const uint64_t two = dlc_snapshot(dir);
  CHECK(two != one);
  char song[256];
  snprintf(song, sizeof song, "%s/d_m.psarc", outside);
  put(song, 4, 1000);
  CHECK(symlink(outside, at("linked")) == 0);
  CHECK(dlc_snapshot(dir) != two);
  unlink(song), unlink(at("linked"));
  CHECK(dlc_snapshot(dir) == two);
  unlink(at("sub/C_M.PSARC"));
  CHECK(dlc_snapshot(dir) == one);
}

static void test_watch(void) {
  dlc_watch w = {0};
  CHECK(!dlc_watch_waiting(&w));
  CHECK(!dlc_watch_step(&w, 1, 0));  // what the game found at its start
  CHECK(!dlc_watch_step(&w, 1, 5) && !dlc_watch_waiting(&w));
  // a song being copied: not while it grows, once when it is whole
  CHECK(!dlc_watch_step(&w, 2, 10) && dlc_watch_waiting(&w));
  CHECK(!dlc_watch_step(&w, 3, 11));
  CHECK(!dlc_watch_step(&w, 4, 12));
  CHECK(!dlc_watch_step(&w, 4, 13));
  CHECK(dlc_watch_step(&w, 4, 14) && !dlc_watch_waiting(&w));
  CHECK(!dlc_watch_step(&w, 4, 15) && !dlc_watch_step(&w, 4, 60));
  // a copy that stood still and went on is looked at again
  CHECK(!dlc_watch_step(&w, 5, 61));
  CHECK(dlc_watch_step(&w, 5, 63));
  // there and gone again: nothing to look for
  CHECK(!dlc_watch_step(&w, 6, 70));
  CHECK(!dlc_watch_step(&w, 5, 71) && !dlc_watch_waiting(&w));
  CHECK(!dlc_watch_step(&w, 5, 80));
  // turned off and on: starts from the folder as it is then
  w.started = 0;
  CHECK(!dlc_watch_step(&w, 9, 90) && !dlc_watch_step(&w, 9, 99));
}

int main(void) {
  CHECK(mkdtemp(dir) && mkdtemp(outside));
  test_snapshot();
  test_watch();
  unlink(at("a_m.psarc")), unlink(at(".DS_Store")), unlink(at("b_m.psarc.crdownload")), unlink(at("psarc"));
  CHECK(rmdir(at("sub")) == 0 && rmdir(dir) == 0 && rmdir(outside) == 0);
  return check_done("dlc_watch");
}
