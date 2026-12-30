// The coach: a passage with fewer notes, which come back as the player gets it right. The notes are left out as they
// appear, so nothing has to be loaded again. Two ways, each a plan that ../assistant/songs.py writes:
//   plans/NAME.loop   one passage over and over: first its notes come back, then its speed
//   plans/NAME.grow   some sections of the song, whenever it is played: each keeps its own share of the notes, and its
//                     own speed, which the song slows down to before it and leaves after it
// What each pass came to goes to progress/NAME.jsonl, and the shares and speeds of NAME.grow to plans/NAME.amounts.
//
// A plan, in lines:
//   assistant-plan 1
//   loop LEAD SPEED TARGET         a loop's: seconds before the passage, percent now and in the end
//   part FROM TO AMOUNT LABEL      a passage, and how much of its notes there is, 0 to 1
//   slow PERCENT                   the last part's speed, in a plan to grow
//   bar TIME NUMBER                the bars in the parts, in order
//   n TIME RANK PREV               a note, in order: it is there when AMOUNT is RANK or more. PREV: the note before it on
//                                  its string, by its place among these, -1 none
//   end
//
// plans/NAME.notes, apart from these: texts shown as the song comes to a place, "note TIME SECONDS TEXT", in order.
#include <math.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "assistant.h"

enum { PARTS = 48, NOTES = 6000, BARS = 600, PHRASES = 1024, TIMED = 512 };
#define TAIL 0.5f     // a passage ends this long after its last note may come: a late miss is told then
#define CLEAN 0.9f
#define POOR 0.6f
#define EASE 0.1       // seconds from one step of the speed to the next, each of 5%
#define FEWEST 4       // notes a passage keeps: fewer say nothing of how it went
enum { OFF, LOOP, GROW };
typedef struct { float from, to, amount, speed; char label[64]; int hits, n, whole, slow; } part;  // slow: 1 with a speed of its own
typedef struct { float t, rank; int prev; } plan_note;

static struct {  // the game's thread alone
  int mode, nparts, nnotes, nbars, pass, poor, judged;
  float lead, speed, floor, target, most;  // most: the player's own speed for a song with a plan
  part parts[PARTS];
  plan_note notes[NOTES];
  struct { float t; int number, misses, n; } bars[BARS];
  uint8_t full[PHRASES];  // the song's phrases that are shown whole
  struct { float t, ms; } timed[TIMED];
  int ntimed;
  float last_t;           // the note judged last, and what it sounds: a hit is told in time only when it isn't the same
  int8_t last[RC_NOTE_STRINGS];
  char name[200];
} g;
static const char *g_seen;  // the chart a plan to grow was looked for
static float g_time = -1;
static struct { float t, seconds; char text[200]; } g_notes[60];  // plans/NAME.notes
static int g_nnotes, g_notes_old = 1;
static char g_why[120];

static pthread_mutex_t g_text_lock = PTHREAD_MUTEX_INITIALIZER;
static char g_status[128], g_message[200];
static double g_until, g_eased;

#ifdef COACH_CLOCK  // the stand-in game of ../tests/coach_host.c
static double clock_now(void) { return COACH_CLOCK; }
#else
static double clock_now(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (double)t.tv_sec + (double)t.tv_nsec * 1e-9;
}
#endif
static void put(const char *text, double seconds) {
  pthread_mutex_lock(&g_text_lock);
  snprintf(g_message, sizeof g_message, "%s", text), g_until = clock_now() + seconds;
  pthread_mutex_unlock(&g_text_lock);
}
static void tell(const char *text, double seconds) {
  put(text, seconds);
  const char *nl = strchr(text, '\n');
  SAY("coach: %.*s%s%s\n", nl ? (int)(nl - text) : (int)strlen(text), text, nl ? " " : "", nl ? nl + 1 : "");
}
static void show(const char *text) {
  pthread_mutex_lock(&g_text_lock);
  if (strcmp(g_status, text)) snprintf(g_status, sizeof g_status, "%s", text);
  pthread_mutex_unlock(&g_text_lock);
}
static void on_draw(rs_overlay_frame *f, void *user) {
  (void)user;
  char status[sizeof g_status], message[sizeof g_message];
  pthread_mutex_lock(&g_text_lock);
  memcpy(status, g_status, sizeof status), memcpy(message, g_message, sizeof message);
  if (clock_now() > g_until) message[0] = 0;
  pthread_mutex_unlock(&g_text_lock);
  // One line, right to left, in what the game leaves free: the phrases' bar ends 0.125 of the height down, and the
  // lyrics (left) and the tone it switches to (right) start at 0.17
  const float high = (float)f->height, right = (float)f->width * 0.985f, room = (float)f->width * 0.97f;
  char *advice = strchr(message, '\n');
  if (advice) *advice++ = 0;
  struct { const char *text; float size, w; uint32_t rgba; } t[] = {
    {status, high / 34, 0, 0xd8e4f0ff}, {advice, high / 34, 0, 0xffffffff}, {message, high / 30, 0, 0xffd34dff}};
  float wide = 0, shrink = 1, x = right;
  for (int i = 0; i < 3; i++) {
    float h;
    if (!t[i].text || !*t[i].text || rs_overlay_text_size(f, t[i].text, t[i].size, &t[i].w, &h)) t[i].text = NULL;
    else wide += t[i].w + (wide > 0 ? high / 34 : 0);
  }
  // a long message goes first: without the status, then smaller
  if (wide > room && t[2].text && t[0].text) wide -= t[0].w + high / 34, t[0].text = NULL;
  if (wide > room) shrink = room / wide;
  for (int i = 0; i < 3; i++) {
    if (!t[i].text) continue;
    const float size = t[i].size * shrink;
    rs_overlay_draw_text(f, t[i].text, x, high * 0.165f - size, size, RS_OVERLAY_RIGHT, t[i].rgba);
    x -= (t[i].w + high / 34) * shrink;
  }
}

void coach_say(const char *text, double seconds) {
  char s[200];
  snprintf(s, sizeof s, "%s", text);
  char *tab = strchr(s, '\t');
  if (tab) *tab = '\n';
  put(s, seconds);  // (not in the log, which players send with a report: it may be what they said)
}
void coach_notes(void) { g_notes_old = 1; }
int coach_busy(void) { return g.mode != OFF; }
double coach_from(void) { return g.mode == LOOP ? fmaxf(0, g.parts[0].from - g.lead) : -1; }
static int part_at(float t);
void coach_speed(float v) {
  if (g.mode == OFF) return;
  g.speed = v;
  const int k = g.mode == GROW ? part_at(g_time) : -1;
  if (g.mode == LOOP) g.floor = fminf(g.floor, v), g.target = fmaxf(g.target, v);
  else if (k >= 0 && g.parts[k].slow) g.parts[k].speed = v;
  else g.most = v;
}
static void load_notes(const rc_chart *c) {
  char path[1300], line[300], name[200];
  g_nnotes = 0, g_notes_old = 0;
  assistant_file_name(name, sizeof name, c->name);
  snprintf(path, sizeof path, "%s/plans/%s.notes", assistant_dir, name);
  FILE *f = fopen(path, "r");
  if (!f) return;
  while (g_nnotes < 60 && fgets(line, sizeof line, f)) {
    line[strcspn(line, "\n")] = 0;
    if (sscanf(line, "note %f %f %199[^\n]", &g_notes[g_nnotes].t, &g_notes[g_nnotes].seconds, g_notes[g_nnotes].text) == 3) g_nnotes++;
  }
  fclose(f);
}

// --- the plan -------------------------------------------------------------------------------------------------------
static int part_at(float t) {
  for (int k = 0; k < g.nparts; k++) if (t >= g.parts[k].from - 0.003f && t < g.parts[k].to - 0.003f) return k;
  return -1;
}
static int note_at(float t) {
  int lo = 0, hi = g.nnotes;
  while (lo < hi) {
    int mid = (lo + hi) / 2;
    if (g.notes[mid].t < t - 0.003f) lo = mid + 1; else hi = mid;
  }
  return lo < g.nnotes && g.notes[lo].t <= t + 0.003f ? lo : -1;
}
static int is_there(int note, float amount) { return g.notes[note].rank <= amount + 1e-4f; }
static int expected(const part *p) {
  int n = 0;
  for (int k = 0; k < g.nnotes; k++) n += g.notes[k].t >= p->from - 0.003f && g.notes[k].t < p->to - 0.003f && is_there(k, p->amount);
  return n;
}
static float step(float amount, int up) {  // by fifths
  const float a = roundf(amount * 5) / 5 + (up ? 0.2f : -0.2f);
  return a > 0.99f ? 1 : a < 0.2f ? 0.2f : a;
}
static void enough(part *p) { while (p->amount < 1 && expected(p) < FEWEST) p->amount = step(p->amount, 1); }
static void start_pass(void) {
  for (int k = 0; k < g.nparts; k++) g.parts[k].hits = g.parts[k].n = 0, g.parts[k].whole = g_time <= g.parts[k].from + 0.1f;
  for (int k = 0; k < g.nbars; k++) g.bars[k].misses = g.bars[k].n = 0;
  g.ntimed = 0, g.last_t = -10, g.judged = 0;
}
static int refuse(const char *why) {
  snprintf(g_why, sizeof g_why, "%s", why);
  return -1;
}
static int load(const rc_chart *c, int mode) {  // 0, -1 with why, 1 when there is no such plan
  char path[1300], line[256], name[200];
  assistant_file_name(name, sizeof name, c->name);
  snprintf(path, sizeof path, "%s/plans/%s.%s", assistant_dir, name, mode == LOOP ? "loop" : "grow");
  FILE *f = fopen(path, "r");
  if (!f) return 1;
  memset(&g, 0, sizeof g);
  snprintf(g.name, sizeof g.name, "%s", name);
  int ended = 0, bad = !fgets(line, sizeof line, f) || strncmp(line, "assistant-plan 1", 16);
  while (!bad && !ended && fgets(line, sizeof line, f)) {
    line[strcspn(line, "\n")] = 0;
    if (!strcmp(line, "end")) ended = 1;
    else if (!strncmp(line, "loop ", 5)) bad = sscanf(line, "loop %f %f %f", &g.lead, &g.speed, &g.target) != 3;
    else if (!strncmp(line, "part ", 5)) {
      if ((bad = g.nparts == PARTS)) break;
      part *p = &g.parts[g.nparts++];
      bad = sscanf(line, "part %f %f %f %63[^\n]", &p->from, &p->to, &p->amount, p->label) != 4 || !(p->to > p->from), p->speed = 100;
    } else if (!strncmp(line, "slow ", 5)) {
      if ((bad = !g.nparts || mode != GROW)) break;
      part *p = &g.parts[g.nparts - 1];
      bad = sscanf(line, "slow %f", &p->speed) != 1 || !(p->speed >= 50 && p->speed <= 100), p->slow = 1;
    } else if (!strncmp(line, "bar ", 4)) {
      if (g.nbars < BARS) bad = sscanf(line, "bar %f %d", &g.bars[g.nbars].t, &g.bars[g.nbars].number) != 2, g.nbars++;
    } else if (!strncmp(line, "n ", 2)) {
      if ((bad = g.nnotes == NOTES)) break;
      plan_note *n = &g.notes[g.nnotes++];
      bad = sscanf(line, "n %f %f %d", &n->t, &n->rank, &n->prev) != 3 || n->prev >= g.nnotes || (g.nnotes > 1 && n->t < n[-1].t);
    } else bad = 1;
  }
  fclose(f);
  if (bad || !ended || !g.nparts || !g.nnotes || (mode == LOOP && !(g.speed >= 25 && g.target >= g.speed && g.target <= 200))) {
    g.mode = OFF;
    return refuse("the plan can't be read");
  }
  if (mode == GROW) {
    snprintf(path, sizeof path, "%s/plans/%s.amounts", assistant_dir, name);
    if ((f = fopen(path, "r"))) {
      for (int k = 0; k < g.nparts && fgets(line, sizeof line, f); k++) {
        float a, s = 0;
        if (sscanf(line, "%f %f", &a, &s) >= 1 && a > 0 && a <= 1) g.parts[k].amount = a;
        if (g.parts[k].slow && s >= 50 && s <= 100) g.parts[k].speed = s;
      }
      fclose(f);
    }
  }
  for (int k = 0; k < c->niterations && k < PHRASES; k++) {
    const float a = c->iterations[k].start, b = k + 1 < c->niterations ? c->iterations[k + 1].start : 1e6f;
    for (int p = 0; p < g.nparts; p++) g.full[k] |= a < g.parts[p].to - 0.01f && b > g.parts[p].from + 0.01f;
  }
  for (int k = 0; k < g.nparts; k++) enough(&g.parts[k]);
  if (mode == GROW) g.speed = 100;
  g.mode = mode, g.floor = g.speed;
  start_pass();
  return 0;
}
static void keep_amounts(void) {
  char path[1300], tmp[1310];
  snprintf(path, sizeof path, "%s/plans/%s.amounts", assistant_dir, g.name);
  snprintf(tmp, sizeof tmp, "%s.new", path);
  FILE *f = fopen(tmp, "w");
  if (!f) return;
  for (int k = 0; k < g.nparts; k++) fprintf(f, "%.2f %.0f\n", g.parts[k].amount, g.parts[k].speed);
  if (fclose(f) || rename(tmp, path)) unlink(tmp);
}
static void keep_pass(const part *p, float speed, float amount) {  // speed, amount: as it was played; p, g: what is next
  char path[1300];
  snprintf(path, sizeof path, "%s/progress/%s.jsonl", assistant_dir, g.name);
  FILE *f = fopen(path, "a");
  if (!f) return;
  fprintf(f, "{\"when\":%ld,\"mode\":\"%s\",\"label\":", (long)time(NULL), g.mode == LOOP ? "loop" : "grow"), assistant_json(f, p->label);
  fprintf(f, ",\"from\":%.3f,\"to\":%.3f,\"speed\":%g,\"amount\":%.2f,\"hits\":%d,\"n\":%d,\"next_speed\":%g,\"next_amount\":%.2f}\n",
          p->from, p->to, speed, amount, p->hits, p->n, g.mode == LOOP ? g.speed : p->speed, p->amount);
  fclose(f);
}

// --- as the notes come ----------------------------------------------------------------------------------------------
static int on_spawn(rc_live *n, void *user) {
  (void)user;
  if (g.mode == OFF || n->player || n->kind == RC_LIVE_BEAT) return RC_NOTE_KEEP;
  const int p = part_at(n->note.time);
  if (p < 0) return g.mode == LOOP ? RC_NOTE_LEAVE_OUT : RC_NOTE_KEEP;
  const int k = note_at(n->note.time);
  if (k < 0) return RC_NOTE_KEEP;  // a change of the player's own
  if (!is_there(k, g.parts[p].amount)) return RC_NOTE_LEAVE_OUT;
  const uint32_t from_last = RC_CHART_HAMMER_ON | RC_CHART_PULL_OFF;
  if (n->kind == RC_LIVE_NOTE && n->note.mask & from_last && g.notes[k].prev >= 0 && !is_there(g.notes[k].prev, g.parts[p].amount)) {
    n->note.mask &= ~from_last;  // nothing is there to hammer on from
    return RC_NOTE_CHANGED;
  }
  return RC_NOTE_KEEP;
}
static int on_level(int player, int phrase, int level, int most, void *user) {
  (void)user;
  return g.mode != OFF && !player && phrase >= 0 && phrase < PHRASES && g.full[phrase] ? most : level;
}

static void judged(const rc_judged *j) {
  if (g.mode == OFF || j->player || !j->counted) return;
  const int k = part_at(j->note.time);
  if (k < 0) return;
  g.parts[k].n++, g.parts[k].hits += j->hit != 0;
  int b = -1;
  for (int i = 0; i < g.nbars && g.bars[i].t <= j->note.time + 0.01f; i++) b = i;
  if (b >= 0) g.bars[b].n++, g.bars[b].misses += !j->hit;
  // A string that still rings is heard as the same note at once, before it is played again: only another says when
  int same = 0;
  for (int s = 0; s < RC_NOTE_STRINGS; s++) same |= j->note.frets[s] >= 0 && j->note.frets[s] == g.last[s];
  if (j->hit && !same && g.last_t > 0 && j->note.time > g.last_t && g.ntimed < TIMED) {
    const float s = rc_play_speed_now();
    g.timed[g.ntimed].t = j->note.time, g.timed[g.ntimed++].ms = (j->hit_time - j->note.time) * 1000 * 100 / (s > 0 ? s : 100);
  }
  g.last_t = j->note.time, memcpy(g.last, j->note.frets, sizeof g.last);
}

static int by_value(const void *a, const void *b) { return (*(const float *)a > *(const float *)b) - (*(const float *)a < *(const float *)b); }
static int middle(float from, float to, float *out) {  // the median of the hits' timing there: how many they are
  float v[TIMED];
  int n = 0;
  for (int k = 0; k < g.ntimed; k++) if (g.timed[k].t >= from && g.timed[k].t < to) v[n++] = g.timed[k].ms;
  if (n) qsort(v, (size_t)n, sizeof *v, by_value), *out = v[n / 2];
  return n;
}
static void hint(const part *p, char *out, size_t n) {  // one thing to mind, or nothing
  int worst = -1;
  *out = 0;
  for (int k = 0; k < g.nbars; k++) {
    if (g.bars[k].t < p->from - 0.01f || g.bars[k].t >= p->to || g.bars[k].misses < 2 || 2 * g.bars[k].misses < g.bars[k].n) continue;
    if (worst < 0 || g.bars[k].misses > g.bars[worst].misses) worst = k;
  }
  float a, b;
  const float half = (p->from + p->to) / 2;
  if (worst >= 0) snprintf(out, n, "\nMind bar %d.", g.bars[worst].number);
  else if (middle(p->from, half, &a) >= 6 && middle(half, p->to, &b) >= 6 && fabsf(b - a) >= 35)
    snprintf(out, n, b < a ? "\nYou speed up towards the end." : "\nYou slow down towards the end.");
}

static void show_status(void) {
  char s[128] = "";
  if (g.mode == LOOP)
    snprintf(s, sizeof s, "%s   pass %d   %.0f%% of the notes   %.0f%% speed", g.parts[0].label, g.pass + 1, 100 * g.parts[0].amount, g.speed);
  else if (g.mode == GROW) {
    const int k = part_at(g_time);
    if (k >= 0 && g.parts[k].slow && g.parts[k].amount >= 1) snprintf(s, sizeof s, "%s   %.0f%% speed", g.parts[k].label, g.parts[k].speed);
    else if (k >= 0) snprintf(s, sizeof s, "%s   %.0f%% of the notes", g.parts[k].label, 100 * g.parts[k].amount);
  }
  show(s);
}
static void stop(int full_speed) {
  if (g.mode == LOOP) {
    rc_play_loop(0, 0);
    if (full_speed) rc_play_speed(100);
  } else if (g.mode == GROW && g.speed != 100 && full_speed) rc_play_speed(100);
  g.mode = OFF;
  show("");
}

static void loop_pass(void) {
  part *p = &g.parts[0];
  char text[160], more[60];
  const int want = expected(p);
  if (!p->whole || p->n * 10 < want * 6) return;  // (it began in the middle, or was left)
  const float acc = (float)p->hits / (float)p->n, speed = g.speed, amount = p->amount;
  hint(p, more, sizeof more);
  g.pass++;
  if (!p->hits) {
    tell("None of it was heard. Is the guitar on?", 6);
    keep_pass(p, speed, amount);
    return;
  }
  if (acc >= CLEAN) {
    g.poor = 0;
    if (amount < 1) {
      p->amount = step(amount, 1);
      snprintf(text, sizeof text, p->amount < 1 ? "%.0f%%. More notes now." : "%.0f%%. Now every note.", 100 * acc);
    } else if (speed < g.target) {
      g.speed = fminf(speed + 5, g.target);
      snprintf(text, sizeof text, "%.0f%%. A little faster.", 100 * acc);
      rc_play_speed(g.speed);
    } else {
      snprintf(text, sizeof text, "%.0f%%. You have it!", 100 * acc);
      keep_pass(p, speed, amount);
      tell(text, 8);
      stop(1);
      return;
    }
  } else if (acc < POOR && ++g.poor >= 2) {
    g.poor = 0;
    if (amount >= 1 && speed > g.floor) g.speed = fmaxf(speed - 5, g.floor);
    else if (amount > 0.4f) p->amount = step(amount, 0), enough(p);
    else g.speed = fmaxf(speed - 10, fminf(speed, 50));
    if (g.speed != speed) rc_play_speed(g.speed);
    snprintf(text, sizeof text, "%.0f%%. %s", 100 * acc, g.speed != speed ? "A little slower." : p->amount != amount ? "Fewer notes now." : "Again.");
  } else {
    if (acc >= POOR) g.poor = 0;
    snprintf(text, sizeof text, "%.0f%%. Again.", 100 * acc);
  }
  keep_pass(p, speed, amount);
  strlcat(text, more, sizeof text);
  tell(text, 6);
}
// The song's speed in a plan to grow, eased a step at a time: down before a hard section, up again after it
static void ease(float now, int free) {
  float want = g.most > 0 ? g.most : 100;
  for (int k = 0; k < g.nparts && free; k++) {
    const part *p = &g.parts[k];
    if (p->speed < 100 && now >= p->from - 1.5f - (100 - p->speed) / 5 * (float)EASE && now < p->to + 0.1f) want = fminf(want, p->speed);
  }
  if (want == g.speed || clock_now() - g_eased < EASE) return;
  const float next = want < g.speed ? fmaxf(want, g.speed - 5) : fminf(want, g.speed + 5);
  g_eased = clock_now();
  if (!rc_play_speed(next)) g.speed = next;
}
static void grow_section(part *p) {
  char text[160], more[60];
  if (!p->whole || p->n < FEWEST || p->n * 10 < expected(p) * 6) return;
  const float acc = (float)p->hits / (float)p->n, amount = p->amount, speed = p->speed;
  if (!p->hits) return;
  hint(p, more, sizeof more);
  if (acc >= CLEAN && amount < 1) p->amount = step(amount, 1), snprintf(text, sizeof text, "%s: %.0f%%. More notes next time.", p->label, 100 * acc);
  else if (acc >= CLEAN && speed < 100) p->speed = fminf(speed + 5, 100), snprintf(text, sizeof text, "%s: %.0f%%. %s next time.", p->label, 100 * acc, p->speed < 100 ? "A little faster" : "Full speed");
  else if (acc >= CLEAN) snprintf(text, sizeof text, "%s: %.0f%%, with every note.", p->label, 100 * acc);
  else if (acc < POOR && p->slow && speed > 50) p->speed = fmaxf(speed - 10, 50), snprintf(text, sizeof text, "%s: %.0f%%. Slower next time.", p->label, 100 * acc);
  else if (acc < POOR && amount > 0.2f) p->amount = step(amount, 0), enough(p), snprintf(text, sizeof text, "%s: %.0f%%. %s", p->label, 100 * acc, p->amount < amount ? "Fewer notes next time." : "Again.");
  else snprintf(text, sizeof text, "%s: %.0f%%.", p->label, 100 * acc);
  keep_pass(p, speed, amount);
  if (p->amount != amount || p->speed != speed) keep_amounts();
  strlcat(text, more, sizeof text);
  tell(text, 5);
}

static void on_game(const rc_game_event *e, void *user) {
  (void)user;
  if (!assistant_on()) return;
  if (e->kind == RC_GAME_NOTE) { judged(e->note); return; }
  if (e->kind == RC_GAME_SONG_END) {
    if (g.mode == LOOP) stop(0);  // (the app has put the speed and the loop back)
    g_time = -1, g_seen = NULL, g_notes_old = 1, g_nnotes = 0;   // what grows is looked for again as the song starts
    g.mode = OFF;
    show("");
    return;
  }
  if (e->time < 0) return;
  const rc_chart *c = g_seen && g.mode != OFF && !g_notes_old ? NULL : rc_chart_of(0);
  if (c && (g_notes_old || c->name != g_seen)) load_notes(c);
  for (int k = 0; k < g_nnotes; k++)
    if (g_time < g_notes[k].t && e->time >= g_notes[k].t && e->time < g_notes[k].t + 1) coach_say(g_notes[k].text, g_notes[k].seconds);
  if (c && c->name != g_seen) {
    g_seen = c->name;
    if (g.mode == OFF && load(c, GROW) < 0) SAY("coach: %s\n", g_why);
  }
  if (g.mode == LOOP && strstr(e->menu, "RiffRepeater")) stop(1);  // which has the speed and a loop of its own
  if (g.mode == OFF) { g_time = (float)e->time; return; }
  const float was = g_time, now = g_time = (float)e->time;
  if (now < was - 0.5f || now > was + 3) start_pass();
  if (g.mode == GROW) ease(now, !strstr(e->menu, "RiffRepeater"));  // which has a speed of its own
  for (int k = 0; k < g.nparts && g.mode != OFF; k++) {
    part *p = &g.parts[k];
    if (!(was < p->to + TAIL - 0.1f && now >= p->to + TAIL - 0.1f && now < p->to + 3)) continue;
    if (g.mode == LOOP) loop_pass();
    else grow_section(p);
    p->n = p->hits = p->whole = 0;
  }
  show_status();
}

int coach_command(const char *what) {
  g_why[0] = 0;
  if (!strcmp(what, "off")) {
    stop(1);
    return 0;
  }
  const int mode = !strcmp(what, "loop") ? LOOP : !strcmp(what, "grow") ? GROW : OFF;
  const rc_chart *c = rc_chart_of(0);
  if (mode == OFF) return refuse("no such command");
  if (!c) return refuse("no song is on");
  if (g.mode != OFF) stop(1);
  const int r = load(c, mode);
  if (r) return r > 0 ? refuse("there is no plan for this song") : -1;
  g_seen = c->name;
  if (mode == LOOP) {
    const part *p = &g.parts[0];
    const float from = fmaxf(0, p->from - g.lead);
    if (rc_play_speed(g.speed) || rc_play_loop(from, p->to + TAIL) || rc_game_seek(from)) {
      stop(1);
      return refuse("the song has to be playing, not paused");
    }
    g_time = from, start_pass();
    char text[160];
    snprintf(text, sizeof text, "%s: here we go.", p->label);
    tell(text, 4);
  }
  show_status();
  return 0;
}
void coach_state(FILE *f) {
  char message[sizeof g_message];
  pthread_mutex_lock(&g_text_lock);
  memcpy(message, g_message, sizeof message);
  pthread_mutex_unlock(&g_text_lock);
  fprintf(f, "{\"mode\":\"%s\",\"pass\":%d,\"speed\":%g,\"why\":", g.mode == LOOP ? "loop" : g.mode == GROW ? "grow" : "off", g.pass, g.speed);
  assistant_json(f, g_why);
  fprintf(f, ",\"said\":"), assistant_json(f, message);
  fprintf(f, ",\"parts\":[");
  for (int k = 0; g.mode != OFF && k < g.nparts && k < 12; k++) {
    fprintf(f, "%s{\"label\":", k ? "," : ""), assistant_json(f, g.parts[k].label);
    fprintf(f, ",\"amount\":%.2f,\"speed\":%g}", g.parts[k].amount, g.parts[k].speed);
  }
  fprintf(f, "]}");
}

void coach_quiet(void) {
  stop(1);
  g_seen = NULL, g_nnotes = 0, g_notes_old = 1;
  pthread_mutex_lock(&g_text_lock);
  g_status[0] = g_message[0] = 0, g_until = 0;
  pthread_mutex_unlock(&g_text_lock);
}

int coach_init(void) {
  if (rc_note_on_spawn(on_spawn, NULL) || rc_play_on_level(on_level, NULL)) return -1;
  rc_game_on(RC_GAME_FRAME | RC_GAME_SONG_END | RC_GAME_NOTE, on_game, NULL);
  rs_overlay_register(on_draw, NULL);
  return 0;
}
