// Song Assistant: what the player says in a song, once it is text (../assistant/listen hears it). A plain command is done
// here, in the game's next frame and with no AI: "stop", "slower", "seventy percent", "loop this", "go to the second
// chorus", "back ten seconds". The whole of what was said has to be one, so a question that has "stop" in it is none; it is
// kept for the assistant (assistant.c). Nothing here goes further than the game.
#include <ctype.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "assistant.h"

enum { WORDS = 24 };
typedef struct { char w[WORDS][16]; int n, at; } words;

static int number_word(const char *w) {  // -1: none
  static const char *const small[] = {"zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
                                      "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"};
  static const char *const tens[] = {"twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"};
  if (isdigit((unsigned char)*w)) { char *end; const long v = strtol(w, &end, 10); return *end || v > 999 ? -1 : (int)v; }
  for (int k = 0; k < 20; k++) if (!strcmp(w, small[k])) return k;
  for (int k = 0; k < 8; k++) if (!strcmp(w, tens[k])) return 20 + 10 * k;
  return !strcmp(w, "hundred") ? 100 : -1;
}
static int ordinal(const char *w) {  // 0: none
  static const char *const names[] = {"first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"};
  for (int k = 0; k < 10; k++) if (!strcmp(w, names[k])) return k + 1;
  char *end;
  const long v = strtol(w, &end, 10);
  return v > 0 && v < 100 && (!strcmp(end, "st") || !strcmp(end, "nd") || !strcmp(end, "rd") || !strcmp(end, "th")) ? (int)v : 0;
}

// The words, small, without the ones that say nothing, and with what the recognizer often hears in place of one
static void split(words *o, const char *text) {
  static const char *const idle[] = {"the", "a", "an", "please", "can", "could", "you", "me", "to", "at", "now", "ok", "okay", "hey", "just", "it", "let's", "lets",
                                     "us", "of", "with", "in", "song", "and", "then", "thanks", "um", "uh", NULL};
  static const char *const heard[][2] = {{"paws", "pause"}, {"pores", "pause"}, {"loupe", "loop"}, {"loops", "loop"}, {"looping", "loop"}, {"lube", "loop"}, {"corus", "chorus"},
                                         {"%", "percent"}, {"practising", "practice"}, {"practicing", "practice"}, {"practise", "practice"}, {"repeating", "repeat"}, {"last", "last"},
                                         {"measure", "bar"}, {"measures", "bars"}, {"part", "section"}, {"prior", "previous"}, {"for", "four"}, {"too", "two"}, {NULL, NULL}};
  memset(o, 0, sizeof *o);
  while (*text && o->n < WORDS) {
    char w[16];
    size_t k = 0;
    while (*text && !isalnum((unsigned char)*text) && *text != '%') text++;
    if (*text == '%') w[k++] = *text++;
    else while (isalnum((unsigned char)*text) || *text == '\'') { if (k + 1 < sizeof w) w[k++] = (char)tolower((unsigned char)*text); text++; }
    w[k] = 0;
    if (!k) break;
    int skip = 0;
    for (int i = 0; idle[i] && !skip; i++) skip = !strcmp(w, idle[i]);
    if (skip) continue;
    for (int i = 0; heard[i][0]; i++) if (!strcmp(w, heard[i][0])) { snprintf(w, sizeof w, "%s", heard[i][1]); break; }
    if (o->n && !strcmp(w, "low") && !strcmp(o->w[o->n - 1], "so")) { strcpy(o->w[o->n - 1], "solo"); continue; }
    if (o->n && !strcmp(w, "chorus") && !strcmp(o->w[o->n - 1], "pre")) { strcpy(o->w[o->n - 1], "prechorus"); continue; }
    strcpy(o->w[o->n++], w);
  }
}
static int left(const words *o) { return o->n - o->at; }
static int is(words *o, const char *phrase) {  // takes the phrase's words when they come next
  int k = o->at;
  while (*phrase) {
    const size_t n = strcspn(phrase, " ");
    if (k >= o->n || strlen(o->w[k]) != n || strncmp(o->w[k], phrase, n)) return 0;
    k++, phrase += n + (phrase[n] == ' ');
  }
  o->at = k;
  return 1;
}
static int all(words *o, const char *const *phrases) {  // one of these, and no more
  const int was = o->at;
  for (; *phrases; phrases++) {
    if (is(o, *phrases) && !left(o)) return 1;
    o->at = was;
  }
  return 0;
}
static int number(words *o) {  // -1: none comes next
  if (!left(o)) return -1;
  int v = number_word(o->w[o->at]);
  if (v < 0) return -1;
  o->at++;
  if (left(o) && v >= 20 && v < 100 && v % 10 == 0) {
    const int unit = number_word(o->w[o->at]);
    if (unit > 0 && unit < 10 && isalpha((unsigned char)*o->w[o->at])) v += unit, o->at++;
  }
  if (left(o) && v == 1 && !strcmp(o->w[o->at], "hundred")) v = 100, o->at++;
  return v;
}

// --- places -----------------------------------------------------------------------------------------------------------
static void label(const rc_chart *c, int s, char *out, size_t n) {
  int of = 0, all_ = 0;
  for (int k = 0; k < c->nsections; k++) if (!strcmp(c->sections[k].name, c->sections[s].name)) all_++, of += k <= s;
  if (all_ > 1) snprintf(out, n, "%s %d", c->sections[s].name, of);
  else snprintf(out, n, "%s", c->sections[s].name);
}
static int section_at(const rc_chart *c, double t) {
  int at = 0;
  for (int k = 0; k < c->nsections; k++) if (c->sections[k].start <= t + 0.05) at = k;
  return at;
}
static int same_name(const char *said, const char *name) {
  char plural[20];
  snprintf(plural, sizeof plural, "%ss", name);
  return !strcasecmp(said, name) || !strcasecmp(said, plural) || (!strcmp(said, "ending") && !strcasecmp(name, "outro")) || (!strcmp(said, "introduction") && !strcasecmp(name, "intro"));
}
// "chorus", "chorus 2", "second chorus", "last chorus", "next chorus": the section, -1 when none comes next in what was
// said, -2 when this song has no such
static int section(words *o, const rc_chart *c, double now) {
  static const char *const known[] = {"intro", "introduction", "outro", "ending", "verse", "chorus", "bridge", "solo", "riff", "breakdown", "interlude", "prechorus", "postchorus",
                                      "preverse", "transition", "hook", "vamp", "fadein", "fadeout", "buildup", "variation", "ambient", "head", "modchorus", "modverse", "modbridge",
                                      "melody", "tapping", "silence", NULL};
  const int was = o->at;
  int want = 0, last = 0, next = 0;
  if (is(o, "last") || is(o, "final")) last = 1;
  else if (is(o, "next")) next = 1;
  else if (left(o) && (want = ordinal(o->w[o->at]))) o->at++;
  if (!left(o)) { o->at = was; return -1; }
  const char *name = o->w[o->at];
  int there = 0;
  for (int k = 0; k < c->nsections; k++) there |= same_name(name, c->sections[k].name);
  for (int k = 0; known[k] && !there; k++) if (same_name(name, known[k])) { o->at = o->n; return -2; }
  if (!there) { o->at = was; return -1; }
  o->at++;
  if (!want && !last && !next) { const int v = number(o); if (v > 0) want = v; }
  int first = -1, coming = -1, end = -1, count = 0;
  for (int k = 0; k < c->nsections; k++) {
    if (!same_name(name, c->sections[k].name)) continue;
    if (++count == want) return k;
    if (first < 0) first = k;
    if (coming < 0 && c->sections[k].start > now + 0.5) coming = k;
    end = k;
  }
  return want ? -2 : last ? end : coming >= 0 ? coming : first;
}
// Bars as they are told to players, from 1: the chart counts from 0
static double bar_time(const rc_chart *c, int bar) {  // -1: none
  for (int k = 0; k < c->nbeats; k++) if (c->beats[k].bar + 1 == bar && c->beats[k].beat == 0) return c->beats[k].time;
  return -1;
}
static int bar_at(const rc_chart *c, double t) {
  int bar = 1;
  for (int k = 0; k < c->nbeats && c->beats[k].time <= t + 0.05; k++) if (c->beats[k].bar >= 0) bar = c->beats[k].bar + 1;
  return bar;
}
static int go(double t) { return rc_game_seek(t > 0 ? t : 0); }
// A jump lands a moment before its section: said there, "this" is that section already
static double g_aim;
static int go_section(const rc_chart *c, int k) { g_aim = c->sections[k].start; return go(g_aim - 1.5); }
static int here(const rc_chart *c, double now) { return section_at(c, g_aim > now && g_aim - now < 1.8 ? g_aim : now); }

// --- a command ----------------------------------------------------------------------------------------------------------
static int last_bars(words *o, int *n) {  // "loop the last two bars"; "loop the last chorus" is a section's
  if (!is(o, "loop last") && !is(o, "repeat last") && !is(o, "practice last")) return 0;
  if ((*n = number(o)) < 1) *n = 1;
  return (is(o, "bars") || is(o, "bar")) && !left(o);
}
#define ONE_OF(...) ((const char *const[]){__VA_ARGS__, NULL})
static int speed_to(float want, char *said, size_t n) {
  want = fminf(fmaxf(roundf(want), 25), 100);
  const int r = rc_play_speed(want);
  if (!r) coach_speed(want), snprintf(said, n, want == 100 ? "Full speed" : "Speed %.0f%%", want);
  return r;
}

int talk_do(const char *text, char *said, size_t n) {
  words o;
  split(&o, text);
  *said = 0;
  rc_game_state s = {.size = sizeof s};
  if (!o.n || rc_game_get(&s) || !s.playing) return 0;
  const rc_chart *c = rc_chart_of(0);
  const double now = s.time;
  const float speed = rc_play_speed_now();
  double from, to;
  int r = 0, v, k;
  char name[64];

  if (all(&o, ONE_OF("stop", "stop that", "stop this", "stop loop", "stop practice", "stop repeat", "enough", "cancel", "that's enough", "stop section"))) {
    if (assistant_looping() || coach_busy()) {
      coach_command("off"), assistant_loop(0, 0), rc_play_speed(100);
      snprintf(said, n, "Stopped: the song goes on");
    } else if (!(r = assistant_control("pause"))) snprintf(said, n, "Paused");
  } else if (all(&o, ONE_OF("pause", "wait", "hold on", "pause that", "pause this"))) {
    if (!(r = assistant_control("pause"))) snprintf(said, n, "Paused");
  } else if (all(&o, ONE_OF("go on", "continue", "resume", "play", "carry on", "keep going", "unpause", "go"))) {
    if (!(r = assistant_control("resume"))) snprintf(said, n, "Here we go");
  } else if (all(&o, ONE_OF("full speed", "normal speed", "original speed", "real speed", "regular speed"))) {
    r = speed_to(100, said, n);
  } else if (all(&o, ONE_OF("slower", "slow down", "slow down bit", "bit slower", "slow", "too fast", "that's too fast", "go slower", "play slower"))) {
    r = speed_to(speed - 10, said, n);
  } else if (all(&o, ONE_OF("much slower", "lot slower", "way slower", "way too fast"))) {
    r = speed_to(speed - 20, said, n);
  } else if (all(&o, ONE_OF("little slower", "little bit slower", "slightly slower"))) {
    r = speed_to(speed - 5, said, n);
  } else if (all(&o, ONE_OF("faster", "speed up", "bit faster", "too slow", "that's too slow", "go faster", "play faster"))) {
    r = speed_to(speed + 10, said, n);
  } else if (all(&o, ONE_OF("much faster", "lot faster", "way faster"))) {
    r = speed_to(speed + 20, said, n);
  } else if (all(&o, ONE_OF("little faster", "little bit faster", "slightly faster"))) {
    r = speed_to(speed + 5, said, n);
  } else if (!c || !c->nsections || !c->nbeats) {
    return 0;
  } else if (all(&o, ONE_OF("again", "repeat", "repeat that", "one more time", "once more", "play again", "play that again", "from top section", "try again"))) {
    if (assistant_looping() || coach_from() >= 0) r = go(coach_from() >= 0 ? coach_from() : assistant_loop_from()), snprintf(said, n, "Again");
    else {
      k = here(c, now);
      if (k && now - c->sections[k].start < 3) k--;
      if (!(r = go_section(c, k))) label(c, k, name, sizeof name), snprintf(said, n, "Again from %s", name);
    }
  } else if (all(&o, ONE_OF("start over", "from beginning", "go beginning", "beginning", "from start", "go start", "from top", "top"))) {
    if (!(r = go(c->sections[0].start - 2))) snprintf(said, n, "From the beginning");
  } else if (all(&o, ONE_OF("next section", "next", "skip", "skip this", "skip section", "skip this section", "go next section"))) {
    k = here(c, now) + 1;
    if (k >= c->nsections) snprintf(said, n, "This is the last section");
    else if (!(r = go_section(c, k))) label(c, k, name, sizeof name), snprintf(said, n, "%s", name);
  } else if (all(&o, ONE_OF("previous section", "previous", "go previous section", "section before", "last section"))) {
    k = here(c, now), k -= k > 0;
    if (!(r = go_section(c, k))) label(c, k, name, sizeof name), snprintf(said, n, "%s", name);
  } else if (all(&o, ONE_OF("back", "go back", "go back bit", "back bit", "rewind"))) {
    if (!(r = go(now - 8))) snprintf(said, n, "Back a bit");
  } else if (all(&o, ONE_OF("loop", "loop this", "loop this section", "loop section", "loop that", "repeat this", "repeat this section", "practice this", "practice this section"))) {
    k = here(c, now);
    if (!(r = assistant_loop(c->sections[k].start - 1.5, c->sections[k].end))) label(c, k, name, sizeof name), snprintf(said, n, "Over and over: %s", name);
  } else if (o.at = 0, last_bars(&o, &v)) {
    k = bar_at(c, now), from = bar_time(c, k - v > 1 ? k - v : 1), to = bar_time(c, k);
    if (from < 0 || to < from + 1) return 0;
    if (!(r = assistant_loop(from - 0.5, to))) snprintf(said, n, v == 1 ? "Over and over: the last bar" : "Over and over: the last %d bars", v);
  } else if (o.at = 0, is(&o, "loop") || is(&o, "repeat") || is(&o, "practice")) {
    if (is(&o, "bars") || is(&o, "bar")) {
      const int a = number(&o), b = left(&o) ? is(&o, "through") || is(&o, "until") || is(&o, "two") ? number(&o) : number(&o) : a;
      if (a < 1 || b < a || left(&o)) return 0;
      from = bar_time(c, a), to = bar_time(c, b + 1);
      if (from < 0) { snprintf(said, n, "There is no bar %d", a); return 1; }
      if (to < 0) to = fmax(c->song_length, from + 2);
      if (!(r = assistant_loop(from - 0.5, to))) snprintf(said, n, a == b ? "Over and over: bar %d" : "Over and over: bars %d to %d", a, b);
    } else {
      k = section(&o, c, now);
      if (k == -1 || left(&o)) return 0;
      if (k == -2) { snprintf(said, n, "This song has no such section"); return 1; }
      if (!(r = assistant_loop(c->sections[k].start - 1.5, c->sections[k].end))) label(c, k, name, sizeof name), snprintf(said, n, "Over and over: %s", name);
    }
  } else if (o.at = 0, is(&o, "go back") || is(&o, "back") || is(&o, "rewind") || is(&o, "forward") || is(&o, "go forward")) {
    const int ahead = !strcmp(o.w[o.at - 1], "forward");
    if ((v = number(&o)) < 1) return 0;
    if (is(&o, "bars") || is(&o, "bar")) {
      k = bar_at(c, now) + (ahead ? v : -v), from = bar_time(c, k > 1 ? k : 1);
      if (left(&o) || from < 0) return 0;
    } else if (is(&o, "seconds") || is(&o, "second")) from = now + (ahead ? v : -v);
    else return 0;
    if (left(&o)) return 0;
    if (!(r = go(from))) snprintf(said, n, ahead ? "Ahead" : "Back");
  } else {
    // "70 percent", "speed 70": then a place, which a word to go there may begin
    o.at = 0;
    if (is(&o, "speed") || is(&o, "set speed") || is(&o, "play") || is(&o, "go")) {}
    const int began = o.at;
    v = number(&o);
    if (v >= 0 && (is(&o, "percent speed") || is(&o, "percent") || (began && !strcmp(o.w[began - 1], "speed"))) && !left(&o)) {
      if (v < 25 || v > 100) { snprintf(said, n, "The speed can be 25 to 100%%"); return 1; }
      r = speed_to((float)v, said, n);
    } else {
      o.at = 0;
      if (is(&o, "go") || is(&o, "play") || is(&o, "start") || is(&o, "jump") || is(&o, "skip")) {}
      if (is(&o, "from")) {}
      if (is(&o, "bar")) {
        if ((v = number(&o)) < 1 || left(&o)) return 0;
        if ((from = bar_time(c, v)) < 0) { snprintf(said, n, "There is no bar %d", v); return 1; }
        if (!(r = go(from - 1))) snprintf(said, n, "Bar %d", v);
      } else {
        k = section(&o, c, now);
        if (k == -1 || left(&o)) return 0;
        if (k == -2) { snprintf(said, n, "This song has no such section"); return 1; }
        if (!(r = go_section(c, k))) label(c, k, name, sizeof name), snprintf(said, n, "%s", name);
      }
    }
  }
  if (r) snprintf(said, n, r == -4 ? "This RS Re-ARMed can't pause songs for a mod yet" : s.paused ? "Not while the song is paused" : "The game didn't take it");
  return 1;
}
