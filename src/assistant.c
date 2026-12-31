// Song Assistant (SongAssistant = on): what an AI assistant beside the game needs of it, to explain a song, change it by
// request and coach (../assistant). Not an RSMods feature. Files do most of it, so nothing has to listen while the player
// plays. Off, it does nothing: no file is written, no song changed, and a command is refused. In
// <home>/mods-data/rearmed-mods/assistant/:
//   charts/NAME.json   each arrangement as it is loaded, before this mod's changes
//   edits/NAME.edit    the changes to make to it, read as it is loaded (the format is at edit_chart)
//   edits/NAME.done    what came of them
//   runs/TIME-SONG.jsonl   every note judged, for player 1, and each note the game heard
//   songs/NAME.json        what the song's archive says of the arrangement: its tones, its tuning
//   harmony/SONG.json      its key and its chords, from Nashville Numbers (mod_nashville.c), whether that shows them or not
// And <home>/assistant.sock, for the player's own account, answers a line of text with a line of JSON:
//   state | seek S | loop FROM TO | loop off | speed PERCENT | coach loop | coach grow | coach off   (coach.c)
//   pause | resume | leave | play | again | front   the song and the game's window (rc_game.h, newer than 1.25.0's first)
//   hearing TEXT | heard TEXT   what the player says, so far and in all (listen): a command (assistant_talk.c), or a
//   question for asks.jsonl | asks   the assistant waits for one | listening   the microphone is on
//   say SECONDS TEXT   over the game, a tab before its second line | notes   plans/NAME.notes was changed
//   key CODE CHAR   any key, in a test game alone (RS_ASSISTANT_DEVELOPER=1) | press NAME   a key of the game's, for its tuner before a song: "west" (Delete) or "confirm" (Return)
#include <errno.h>
#include <math.h>
#include <spawn.h>
#include <strings.h>
#include <sys/wait.h>
#include <poll.h>
#include <pthread.h>
#include <stdarg.h>
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#include "assistant.h"
#include "rsmods.h"
#include "song_sng.h"
#ifdef __APPLE__
#include <mach-o/dyld.h>
#endif

#ifndef ASSISTANT_LINKED
assistant_calls assistant_rc;
#endif
char assistant_dir[900];
static _Atomic int g_on;  // the switch
#define g_dir assistant_dir

void assistant_json(FILE *f, const char *s) {
  fputc('"', f);
  for (; *s; s++) {
    const unsigned char b = (unsigned char)*s;
    if (b == '"' || b == '\\') fputc('\\', f), fputc(b, f);
    else if (b < 0x20 || b == 0x7f) fprintf(f, "\\u%04x", b);
    else if (b < 0x80) fputc(b, f);
    else {  // UTF-8 as it is; a letter that was cut, or is none, as a question mark
      const int more = b >= 0xc2 && b < 0xe0 ? 1 : b >= 0xe0 && b < 0xf0 ? 2 : b >= 0xf0 && b < 0xf5 ? 3 : 0;
      const unsigned char c = (unsigned char)s[1];
      int k = 0;
      while (k < more && ((unsigned char)s[k + 1] & 0xc0) == 0x80) k++;
      if (!more || k < more || (b == 0xe0 && c < 0xa0) || (b == 0xed && c > 0x9f) || (b == 0xf0 && c < 0x90) || (b == 0xf4 && c > 0x8f)) { fputc('?', f), s += k; continue; }
      fwrite(s, 1, (size_t)more + 1, f), s += more;
    }
  }
  fputc('"', f);
}
// A chart's or a song's name as a file's: the game's are plain, a custom song's may not be
void assistant_file_name(char *out, size_t n, const char *s) {
  size_t k = 0;
  for (; *s && k + 1 < n; s++) {
    unsigned char b = (unsigned char)*s;
    out[k++] = (b >= '0' && b <= '9') || (b >= 'a' && b <= 'z') || (b >= 'A' && b <= 'Z') || b == '-' || b == '_' ? (char)b : '_';
  }
  out[k] = 0;
}

// --- the chart out --------------------------------------------------------------------------------------------------
static double finite_(double x) { return isfinite(x) ? x : 0; }  // (JSON has no other number)
static void write_chart(const rc_chart *c, const char *name) {
  char path[1200], tmp[1210];
  snprintf(path, sizeof path, "%s/charts/%s.json", g_dir, name);
  snprintf(tmp, sizeof tmp, "%s.new", path);
  FILE *f = fopen(tmp, "w");
  if (!f) { SAY("no %s: %s\n", tmp, strerror(errno)); return; }
  fprintf(f, "{\"format\":1,\"name\":"), assistant_json(f, c->name);
  fprintf(f, ",\"id\":"), assistant_json(f, c->id);
  fprintf(f, ",\"length\":%.3f,\"capo\":%d,\"tuning\":[", finite_(c->song_length), c->capo);
  for (int s = 0; s < 6 || (s < c->strings && s < 16); s++) fprintf(f, "%s%d", s ? "," : "", c->tuning[s]);
  fprintf(f, "],\n\"phrases\":[");
  for (int k = 0; k < c->nphrases; k++) {
    fprintf(f, "%s{\"name\":", k ? "," : ""), assistant_json(f, c->phrases[k].name);
    fprintf(f, ",\"most\":%d,\"solo\":%d}", c->phrases[k].max_difficulty, c->phrases[k].solo);
  }
  fprintf(f, "],\n\"iterations\":[");
  for (int k = 0; k < c->niterations; k++)
    fprintf(f, "%s[%d,%.3f,%.3f]", k ? "," : "", c->iterations[k].phrase, finite_(c->iterations[k].start), finite_(c->iterations[k].end));
  fprintf(f, "],\n\"sections\":[");
  for (int k = 0; k < c->nsections; k++) {
    const rc_chart_section *s = &c->sections[k];
    fprintf(f, "%s{\"name\":", k ? "," : ""), assistant_json(f, s->name);
    fprintf(f, ",\"number\":%d,\"start\":%.3f,\"end\":%.3f}", s->number, finite_(s->start), finite_(s->end));
  }
  fprintf(f, "],\n\"beats\":[");
  for (int k = 0; k < c->nbeats; k++) fprintf(f, "%s[%.3f,%d,%d]", k ? "," : "", finite_(c->beats[k].time), c->beats[k].bar, c->beats[k].beat);
  fprintf(f, "],\n\"chords\":[");
  for (int k = 0; k < c->nchords; k++) {
    const rc_chart_chord *h = &c->chords[k];
    fprintf(f, "%s{\"name\":", k ? "," : ""), assistant_json(f, h->name);
    fprintf(f, ",\"frets\":[");
    for (int s = 0; s < 6; s++) fprintf(f, "%s%d", s ? "," : "", h->frets[s]);
    fprintf(f, "],\"fingers\":[");
    for (int s = 0; s < 6; s++) fprintf(f, "%s%d", s ? "," : "", h->fingers[s]);
    fprintf(f, "]}");
  }
  // a note: time, sustain, mask, string, fret, chord, slide to, unpitched slide to, finger, most bend, phrase, iteration
  fprintf(f, "],\n\"levels\":[");
  for (int l = 0; l < c->nlevels; l++) {
    fprintf(f, "%s\n[", l ? "," : "");
    for (int k = 0; k < c->levels[l].nnotes; k++) {
      const rc_chart_note *n = &c->levels[l].notes[k];
      fprintf(f, "%s[%.4f,%.3f,%u,%d,%d,%d,%d,%d,%d,%.2f,%d,%d]", k ? "," : "", finite_(n->time), finite_(n->sustain), n->mask, n->string, n->fret,
              n->chord, n->slide_to, n->slide_unpitched_to, n->finger, finite_(n->max_bend), n->phrase, n->iteration);
    }
    fputc(']', f);
  }
  fprintf(f, "],\n\"tones\":[");  // a change: time, and which of the arrangement's tones, 0 to 3 for A to D
  for (int k = 0; k < c->ntones; k++) fprintf(f, "%s[%.3f,%d]", k ? "," : "", finite_(c->tones[k].time), c->tones[k].id);
  fprintf(f, "],\n\"hands\":[");  // the hand's places, by level: from, to, fret, how many frets
  for (int l = 0; l < c->nlevels; l++) {
    fprintf(f, "%s\n[", l ? "," : "");
    for (int k = 0; k < c->levels[l].nanchors; k++) {
      const rc_chart_anchor *a = &c->levels[l].anchors[k];
      fprintf(f, "%s[%.3f,%.3f,%d,%d]", k ? "," : "", finite_(a->start), finite_(a->end), a->fret, a->width);
    }
    fputc(']', f);
  }
  fprintf(f, "]}\n");
  int bad = ferror(f);
  if (fclose(f) || bad || rename(tmp, path)) SAY("%s isn't written: %s\n", path, strerror(errno)), unlink(tmp);
}

// --- the changes in -------------------------------------------------------------------------------------------------
// Techniques a note loses with these bits of its mask
static void strip(rc_chart *c, rc_chart_note *n, uint32_t bits) {
  if (bits & RC_CHART_BEND) rc_chart_note_bend(c, n, NULL, 0);
  if (bits & RC_CHART_SLIDE) n->slide_to = -1;
  if (bits & RC_CHART_SLIDE_UNPITCHED) n->slide_unpitched_to = -1;
  if (bits & RC_CHART_VIBRATO) n->vibrato = 0;
  if (bits & RC_CHART_SUSTAIN) n->sustain = 0;
  if (bits & RC_CHART_TAP) n->tap = -1;
  if (bits & RC_CHART_SLAP) n->slap = -1;
  if (bits & RC_CHART_PLUCK) n->pluck = -1;
  n->mask &= ~bits;
}
// The hand's place from `from` to `to`, on a level: what was there is cut
static int hand(rc_chart *c, rc_chart_level *l, float from, float to, int fret, int width) {
  for (int k = l->nanchors; k--;) {
    rc_chart_anchor a = l->anchors[k];
    if (a.end <= from || a.start >= to) continue;
    if (a.start >= from && a.end <= to) { RC_CHART_REMOVE(l, anchors, k); continue; }
    if (a.start < from && a.end > to) {
      rc_chart_anchor *b = RC_CHART_ADD(c, l, anchors, k + 1);
      if (!b) return -1;
      *b = a, b->start = to;
    }
    if (a.start < from) l->anchors[k].end = from;
    else l->anchors[k].start = to;
  }
  int at = 0;
  while (at < l->nanchors && l->anchors[at].start < from) at++;
  rc_chart_anchor *n = RC_CHART_ADD(c, l, anchors, at);
  if (!n) return -1;
  n->start = from, n->end = to, n->fret = fret, n->width = width;
  return 0;
}

// The file's lines; L is a level, I a note's place in it and T its time, which must agree or nothing is done:
//   assistant-edit 1 NOTES            first: how many notes all the levels have
//   d L I T                       drop the note
//   r L I T                       a chord: its lowest note alone
//   s L I T MASK                  take these techniques away (RC_CHART_ bits, in decimal)
//   f L I T STRING FRET           play it there
//   a L T STRING FRET SUSTAIN     add a note
//   n L T STRING FRET SUSTAIN MASK SLIDE BEND   add one with techniques: a fret to slide to (-1), semitones to bend (0)
//   k FRETS FINGERS PITCHES NAME  add a chord's shape, six of each: its number is the next after the chart's own
//   b L T CHORD SUSTAIN MASK      add that chord
//   H CHORD FROM TO               the hand holds its shape, at every level
//   y L I T TO L2 SUSTAIN MASK MASK   add a copy of a note at another time in level L2, without these techniques and with those
//   h FROM TO                     no hand shapes that start there, on any level
//   p FROM TO FRET WIDTH          the hand's place, on every level
//   full                          all of the chart, whatever level the player is at
//   end                           last: without it the file isn't whole
// Places are those of the chart as it is before any of it, whatever the order.
static int refuse(char *why, size_t n, const char *fmt, ...) {
  va_list v;
  va_start(v, fmt), vsnprintf(why, n, fmt, v), va_end(v);
  return -1;
}
// A chord whose notes are drawn (RC_CHART_STRUM) needs its open strings told, or the game stands some of them on end across
// the highway. Every one of the game's own has such a record. -> its number, -2 for a shape with none open, -3 no memory
static int open_strings(rc_chart *c, int chord) {
  int any = 0;
  for (int s = 0; s < 6; s++) any |= c->chords[chord].frets[s] == 0;
  if (!any) return -2;
  rc_chart_chord_notes *n = RC_CHART_ADD(c, c, chord_notes, -1);
  if (!n) return -3;
  for (int s = 0; s < RC_CHART_STRINGS; s++) n->slide_to[s] = n->slide_unpitched_to[s] = -1;
  for (int s = 0; s < 6; s++) if (c->chords[chord].frets[s] == 0) n->mask[s] = RC_CHART_OPEN;
  return c->nchord_notes - 1;
}

int assistant_edit(rc_chart *c, FILE *f, char *why, size_t size) {  // how many changes, or -1
  enum { LEVELS = 64 };
  uint8_t *drop[LEVELS] = {0};
  struct add { int l; float bend; rc_chart_note n; } *adds = NULL;
  int nadds = 0, done = 0, full = 0, ended = 0, notes = 0, rows = 0, r = 0;
  char line[200];
  if (c->nlevels > LEVELS) return refuse(why, size, "%d levels", c->nlevels);
  for (int l = 0; l < c->nlevels; l++) rows += c->levels[l].nnotes;
  if (!fgets(line, sizeof line, f) || sscanf(line, "assistant-edit 1 %d", &notes) != 1) return refuse(why, size, "not an edit file");
  if (notes != rows) return refuse(why, size, "it is for a chart of %d notes, this has %d", notes, rows);
  // RS Re-ARMed looks a chart over only after this, and what follows goes by these numbers
  for (int l = 0; l < c->nlevels; l++)
    for (int k = 0; k < c->levels[l].nnotes; k++)
      if (c->levels[l].notes[k].chord >= c->nchords || c->levels[l].notes[k].chord_notes >= c->nchord_notes) return refuse(why, size, "the song has a note of a chord it doesn't have");
  for (int l = 0; l < c->nlevels; l++) if (!(drop[l] = calloc((size_t)c->levels[l].nnotes + 1, 1))) r = refuse(why, size, "no memory");
  for (int at = 2; !r && fgets(line, sizeof line, f); at++) {
    int l, i, a, b;
    unsigned m;
    float t, u;
    if (!strncmp(line, "end", 3)) { ended = 1; break; }
    if (!strncmp(line, "full", 4)) { full = 1, done++; continue; }
    if (strchr("drsf", line[0]) && line[1] == ' ') {
      if (sscanf(line + 1, "%d %d %f", &l, &i, &t) != 3 || l < 0 || l >= c->nlevels || i < 0 || i >= c->levels[l].nnotes) {
        r = refuse(why, size, "line %d: no such note", at);
        break;
      }
      rc_chart_note *n = &c->levels[l].notes[i];
      if (n->time - t > 0.002f || t - n->time > 0.002f) { r = refuse(why, size, "line %d: the note is at %.3f", at, n->time); break; }
      if (line[0] == 'd') drop[l][i] = 1;
      else if (line[0] == 'r') rc_chart_lowest(c, n);
      else if (line[0] == 's' && sscanf(line + 1, "%*d %*d %*f %u", &m) == 1) strip(c, n, m);
      else if (line[0] == 'f' && sscanf(line + 1, "%*d %*d %*f %d %d", &a, &b) == 2 && n->string >= 0) n->string = (int8_t)a, n->fret = (int8_t)b, n->finger = -1;
      else r = refuse(why, size, "line %d can't be read", at);
    } else if (strchr("anby", line[0]) && line[1] == ' ') {  // a new note: plain, with techniques, a chord, a copy of one
      struct add *more = realloc(adds, sizeof *adds * (size_t)(nadds + 1));
      if (!more) { r = refuse(why, size, "no memory"); break; }
      adds = more;
      struct add *q = &adds[nadds++];
      float bend = 0;
      int slide = -1, ok = 0;
      m = 0;
      if (line[0] == 'a' || line[0] == 'n') {
        ok = sscanf(line + 1, "%d %f %d %d %f %u %d %f", &l, &t, &a, &b, &u, &m, &slide, &bend) == (line[0] == 'a' ? 5 : 8);
        if (ok) rc_chart_note_init(&q->n, t, a, b), q->n.mask |= m, q->n.slide_to = (int8_t)slide;
        if (ok && m & RC_CHART_VIBRATO) q->n.vibrato = 80;
      } else if (line[0] == 'b') {
        ok = sscanf(line + 1, "%d %f %d %f %u", &l, &t, &a, &u, &m) == 5 && a >= 0 && a < c->nchords;
        if (ok) rc_chart_note_init(&q->n, t, -1, -1), q->n.mask |= m, q->n.chord = a, q->n.chord_notes = -1;
      } else {
        float from;
        int level;
        unsigned with = 0;
        ok = sscanf(line + 1, "%d %d %f %f %d %f %u %u", &level, &i, &from, &t, &l, &u, &m, &with) == 8 && level >= 0 && level < c->nlevels && i >= 0 &&
             i < c->levels[level].nnotes && c->levels[level].notes[i].time - from < 0.002f && from - c->levels[level].notes[i].time < 0.002f;
        if (ok) {
          q->n = c->levels[level].notes[i];
          bend = q->n.max_bend;
          q->n.time = t, q->n.hash = 0, q->n.nbends = 0, q->n.bends = NULL, q->n.max_bend = 0, q->n.mask = (q->n.mask & ~m) | with;
        }
      }
      if (!ok || l < 0 || l >= c->nlevels) { r = refuse(why, size, "line %d can't be read", at); break; }
      q->l = l, q->bend = bend, q->n.sustain = u;
    } else if (line[0] == 'k') {  // a chord's shape: frets, fingers, the notes it sounds, its name. It is numbered after those before it
      rc_chart_chord h = {0};
      int v[18], used = 0;
      for (int k = 0, n = 1; k < 18; k++, n += used) if (sscanf(line + n, "%d%n", &v[k], &used) != 1) { r = refuse(why, size, "line %d can't be read", at); break; } else if (k == 17) i = n + used;
      if (r) break;
      for (int k = 0; k < RC_CHART_STRINGS; k++) h.frets[k] = h.fingers[k] = -1;
      for (int k = 0; k < 6; k++) h.frets[k] = (int8_t)v[k], h.fingers[k] = (int8_t)v[6 + k], h.midi[k] = v[12 + k];
      line[strcspn(line, "\n")] = 0;
      snprintf(h.name, 32, "%s", line[i] == ' ' ? line + i + 1 : "");
      rc_chart_chord *to = RC_CHART_ADD(c, c, chords, -1);
      if (!to) { r = refuse(why, size, "no memory"); break; }
      *to = h;
    } else if (line[0] == 'H' && sscanf(line + 1, "%d %f %f", &a, &t, &u) == 3 && a >= 0 && a < c->nchords) {  // the hand holds it
      for (l = 0; l < c->nlevels && !r; l++) {
        rc_chart_shape *h = RC_CHART_ADD(c, &c->levels[l], shapes, -1);
        if (!h) r = refuse(why, size, "no memory");
        else h->chord = a, h->start = t, h->end = u;
      }
    } else if (line[0] == 'h' && sscanf(line + 1, "%f %f", &t, &u) == 2) {
      for (l = 0; l < c->nlevels; l++) {
        for (int k = c->levels[l].nshapes; k--;) if (c->levels[l].shapes[k].start >= t && c->levels[l].shapes[k].start < u) RC_CHART_REMOVE(&c->levels[l], shapes, k);
        for (int k = c->levels[l].narpeggios; k--;) if (c->levels[l].arpeggios[k].start >= t && c->levels[l].arpeggios[k].start < u) RC_CHART_REMOVE(&c->levels[l], arpeggios, k);
      }
    } else if (line[0] == 'p' && sscanf(line + 1, "%f %f %d %d", &t, &u, &a, &b) == 4 && u > t) {
      for (l = 0; l < c->nlevels && !r; l++) if (hand(c, &c->levels[l], t, u, a, b)) r = refuse(why, size, "no memory");
    } else {
      r = refuse(why, size, "line %d can't be read", at);
    }
    done++;
  }
  if (!r && !ended) r = refuse(why, size, "it has no end");
  for (int l = 0; l < c->nlevels && !r; l++)
    for (int i = c->levels[l].nnotes; i--;) if (drop[l][i]) rc_chart_note_remove(&c->levels[l], i);
  int *open = r || !nadds ? NULL : malloc((size_t)(c->nchords + 1) * sizeof *open);  // each shape's record of its open strings
  for (int k = 0; open && k < c->nchords; k++) open[k] = -1;
  for (int k = 0; k < nadds && !r; k++) {
    rc_chart_note *n = &adds[k].n;
    if (n->chord >= 0 && n->chord_notes < 0 && n->mask & (uint32_t)RC_CHART_STRUM) {
      if (!open) { r = refuse(why, size, "no memory"); break; }
      if (open[n->chord] == -1) open[n->chord] = open_strings(c, n->chord);
      if (open[n->chord] == -3) { r = refuse(why, size, "no memory"); break; }
      if (open[n->chord] >= 0) n->chord_notes = open[n->chord];
    }
    rc_chart_level *l = &c->levels[adds[k].l];
    const int at = rc_chart_note_add(c, l, &adds[k].n);
    if (at < 0) { r = refuse(why, size, "no memory"); break; }
    const float t = adds[k].n.time, u = adds[k].n.sustain;
    const rc_chart_bend up[2] = {{.time = t, .step = 0}, {.time = t + (u > 0.3f ? 0.15f : u / 2), .step = adds[k].bend}};
    if (adds[k].bend > 0 && adds[k].n.string >= 0 && rc_chart_note_bend(c, &l->notes[at], up, 2)) r = refuse(why, size, "a bend can't be made");
  }
  if (!r && full && rc_chart_keep_level(c, RC_CHART_FULL) < 0) r = refuse(why, size, "the full level can't be made");
  for (int l = 0; l < LEVELS; l++) free(drop[l]);
  free(adds), free(open);
  return r ? -1 : done;
}

// RS Re-ARMed looks a changed chart over after on_chart, and uses the song's own when something is wrong with it. So whether
// it took the changes shows only in the chart the player gets: one that is as it was before them is a refusal.
static uint64_t mix(uint64_t h, const void *p, size_t n) {
  for (const unsigned char *b = p; n--; b++) h = (h ^ *b) * 0x100000001b3ull;
  return h;
}
static uint64_t looks(const rc_chart *c) {
  uint64_t h = 0xcbf29ce484222325ull;
  for (int l = 0; l < c->nlevels; l++) {
    h = mix(h, &c->levels[l].nnotes, sizeof(int32_t)), h = mix(h, &c->levels[l].nanchors, sizeof(int32_t));
    for (int k = 0; k < c->levels[l].nnotes; k++) {
      const rc_chart_note *n = &c->levels[l].notes[k];
      h = mix(h, &n->time, sizeof n->time), h = mix(h, &n->mask, sizeof n->mask), h = mix(h, &n->sustain, sizeof n->sustain);
      h = mix(h, &n->string, sizeof n->string), h = mix(h, &n->fret, sizeof n->fret), h = mix(h, &n->chord, sizeof n->chord);
    }
    for (int k = 0; k < c->levels[l].nanchors; k++) h = mix(h, &c->levels[l].anchors[k].fret, sizeof(int32_t)), h = mix(h, &c->levels[l].anchors[k].start, sizeof(float));
  }
  for (int k = 0; k < c->nphrases; k++) h = mix(h, &c->phrases[k].max_difficulty, sizeof c->phrases[k].max_difficulty);
  return h;
}
static pthread_mutex_t g_asked_lock = PTHREAD_MUTEX_INITIALIZER;
static struct { char name[200]; uint64_t before; int n; } g_changed[16];  // the charts changed last, as they were
static void keep_done(const char *name, int n, const char *why) {
  char path[1200];
  snprintf(path, sizeof path, "%s/edits/%s.done", g_dir, name);
  FILE *f = fopen(path, "w");
  if (f) fprintf(f, "%ld %d %s\n", (long)time(NULL), n, why), fclose(f);
}
static void changed(const char *name, uint64_t before, int n) {  // n: 0 when it isn't changed now
  static int at;
  pthread_mutex_lock(&g_asked_lock);
  int k = 0;
  while (k < 16 && strcmp(g_changed[k].name, name)) k++;
  if (k == 16 && n) k = at, at = (at + 1) % 16;
  if (k < 16) snprintf(g_changed[k].name, sizeof g_changed[k].name, "%s", n ? name : ""), g_changed[k].before = before, g_changed[k].n = n;
  pthread_mutex_unlock(&g_asked_lock);
}
static void see_whether_taken(const rc_chart *c) {  // the chart that is played: once for each song
  char name[200];
  int n = 0;
  uint64_t before = 0;
  assistant_file_name(name, sizeof name, c->name);
  pthread_mutex_lock(&g_asked_lock);
  for (int k = 0; k < 16; k++) if (!strcmp(g_changed[k].name, name)) n = g_changed[k].n, before = g_changed[k].before, g_changed[k].name[0] = 0;
  pthread_mutex_unlock(&g_asked_lock);
  if (!n) return;
  if (looks(c) != before) { keep_done(name, n, ""); return; }
  SAY("%s: RS Re-ARMed refused the changes\n", c->name);
  keep_done(name, -1, "RS Re-ARMed found a mistake in the changed song and plays it as it was; its log says which");
}

// On the thread that loads
static int on_chart(rc_chart *c, void *user) {
  (void)user;
  if (!assistant_on() || !c->nlevels || !*c->name) return 0;  // (the last: the lyrics)
  char name[200], path[1200], why[200] = "";
  assistant_file_name(name, sizeof name, c->name);
  write_chart(c, name);
  snprintf(path, sizeof path, "%s/edits/%s.edit", g_dir, name);
  FILE *f = fopen(path, "r");
  SAY("chart %s is loaded%s\n", c->name, f ? ", with changes" : "");
  if (!f) { changed(name, 0, 0); return 0; }
  const uint64_t before = looks(c);
  int n = assistant_edit(c, f, why, sizeof why);
  fclose(f);
  if (n < 0) SAY("%s is not changed: %s\n", c->name, why);
  else SAY("%s: %d changes\n", c->name, n);
  keep_done(name, n, n > 0 ? "read" : why), changed(name, before, n > 0 ? n : 0);
  return n > 0;  // (all or nothing: 0 leaves the chart as it was)
}

// --- a run ----------------------------------------------------------------------------------------------------------
static FILE *g_run;
static const char *g_arrangement;  // as rc_chart_of gave it: kept by the app for good
static double g_last = -1;

// The note the game hears: rc_player_heard, or read as that does where the build is older
static int heard(void) {
  static int (*ask)(int), looked;
  if (!looked) looked = 1, ask = (int (*)(int))dlsym(RTLD_DEFAULT, "rc_player_heard");
  if (ask) return ask(0);
  if (!RC_ADDR(detection_service) || !RC_HAS_OFF(detection_service_detector) || !RC_HAS_OFF(detector_detection) || !RC_HAS_OFF(detection_note)) return -1;
  const char *at = rc_mod_ptr((const void *)(uintptr_t)RC_GA(detection_service));
  at = at ? rc_mod_ptr(at + RC_OFF(detection_service_detector)) : NULL;
  at = at ? rc_mod_ptr(at + RC_OFF(detector_detection)) : NULL;
  if (!at) return -1;
  const int bass = RC_LD(uint32_t, at + RC_OFF(detection_instrument)) == 2;
  const int note = RC_LD(int32_t, at + (bass ? RC_OFF(detection_note_bass) : RC_OFF(detection_note))) & 0xff;
  return note < 128 ? note : 0;
}

static void on_song(const rc_game_event *e, void *user) {
  (void)user;
  if (e->kind == RC_GAME_SONG_START && assistant_on()) {
    if (g_run) fclose(g_run);
    char name[160], path[1300], when[32];
    time_t now = time(NULL);
    struct tm tm;
    assistant_file_name(name, sizeof name, e->song);
    strftime(when, sizeof when, "%Y%m%d-%H%M%S", localtime_r(&now, &tm));
    snprintf(path, sizeof path, "%s/runs/%s-%s.jsonl", g_dir, when, name);
    g_run = fopen(path, "w"), g_arrangement = NULL, g_last = e->time;
    if (!g_run) { SAY("no %s: %s\n", path, strerror(errno)); return; }
    fprintf(g_run, "{\"k\":\"start\",\"format\":1,\"when\":%ld,\"song\":", (long)now), assistant_json(g_run, e->song);
    fprintf(g_run, ",\"menu\":"), assistant_json(g_run, e->menu), fprintf(g_run, "}\n");
  }
  if (!g_run) return;
  if (e->kind == RC_GAME_SONG_PAUSE) fprintf(g_run, "{\"k\":\"pause\",\"t\":%.3f}\n", e->time), fflush(g_run);
  if (e->kind == RC_GAME_FRAME && e->time >= 0) {
    if (e->time < g_last - 0.5 || e->time > g_last + 3) fprintf(g_run, "{\"k\":\"jump\",\"from\":%.3f,\"to\":%.3f}\n", g_last, e->time);
    g_last = e->time;
    static int was = -1;  // each change of it: a note that begins, or ends (0)
    const int now = heard();
    if (now != was && now >= 0) fprintf(g_run, "{\"k\":\"h\",\"t\":%.3f,\"m\":%d}\n", e->time, now);
    was = now;
  }
  if (e->kind == RC_GAME_NOTE && e->note->player == 0) {
    const rc_judged *j = e->note;
    const rc_chart *c = rc_chart_of(0);
    rc_player p = {.size = sizeof p};
    int known = !rc_player_get(0, &p) && p.playing;
    if (c && c->name != g_arrangement) {
      fprintf(g_run, "{\"k\":\"arrangement\",\"name\":"), assistant_json(g_run, g_arrangement = c->name);
      fprintf(g_run, ",\"altered\":%d}\n", rc_play_altered());
    }
    fprintf(g_run, "{\"k\":\"n\",\"t\":%.4f,\"p\":%.4f,\"hit\":%d,\"counted\":%d,\"s\":%d,\"f\":%d,\"m\":%u,\"sus\":%.3f,\"level\":%d,\"most\":%d,\"speed\":%g",
            j->note.time, j->hit_time, j->hit, j->counted, j->note.string, j->note.fret, j->note.mask, j->note.sustain,
            known ? p.level : -1, known ? p.most : -1, rc_play_speed_now());
    if (j->note.string < 0) {
      fprintf(g_run, ",\"chord\":"), assistant_json(g_run, j->note.chord);
      fprintf(g_run, ",\"frets\":[");
      for (int s = 0; s < 6; s++) fprintf(g_run, "%s%d", s ? "," : "", j->note.frets[s]);
      fputc(']', g_run);
    }
    fprintf(g_run, "}\n");
  }
  if (e->kind == RC_GAME_SONG_END) {
    fprintf(g_run, "{\"k\":\"end\",\"finished\":%d,\"hits\":%d,\"misses\":%d}\n", e->finished, e->hits, e->misses);
    fclose(g_run), g_run = NULL;
  }
}

// --- the socket -----------------------------------------------------------------------------------------------------
// Its thread takes a line and waits for the game's thread, which does it in its next frame and leaves the answer
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_answered = PTHREAD_COND_INITIALIZER;
static char g_ask[400], g_answer[4000];
static int g_asked;  // 1 asked, 2 answered
static float g_from, g_to;
static int g_listener;     // it has said that it is there
static double g_pressed;   // when it was last told of the talk key, until it answers

// What the player does with a song (rc_game.h). By name, so the mod loads in a build without these too
static const char *const CONTROL[] = {"pause", "resume", "leave", "play", "front", NULL};
static int (*g_control[5])(void), (*g_in_front)(void);
static void find_control(void) {
  static const char *const names[] = {"rc_game_pause", "rc_game_resume", "rc_game_leave_song", "rc_game_play_song", "rc_game_to_front"};
  int (*can)(void) = (int (*)(void))dlsym(RTLD_DEFAULT, "rc_game_can_control");
  if (!can || can()) { SAY("the song can't be paused or started from outside in this build\n"); return; }
  for (int k = 0; k < 5; k++) g_control[k] = (int (*)(void))dlsym(RTLD_DEFAULT, names[k]);
  g_in_front = (int (*)(void))dlsym(RTLD_DEFAULT, "rc_game_in_front");
}
static int control(const char *ask) {  // -3: not one of these, -4: not in this build
  if (!strcmp(ask, "again")) return !g_control[2] || !g_control[3] ? -4 : g_control[2]() || g_control[3]() ? -1 : 0;
  for (int k = 0; CONTROL[k]; k++)
    if (!strcmp(ask, CONTROL[k])) return g_control[k] ? g_control[k]() : -4;
  return -3;
}
// `key`, for a test game alone: the settings app has no switch for it, and a player's game refuses it
static int developer(void) {
  const char *v = getenv("RS_ASSISTANT_DEVELOPER");
  return v && !strcmp(v, "1");
}
static int press(const char *name) {
  // the tuner's way out, and the question that follows it: no other menu is anybody's to answer from outside
  static double left = -1e9;
  rc_game_state s = {.size = sizeof s};
  if (rc_game_get(&s)) return -1;
  if (!strcmp(name, "west") && !strcmp(s.menu, "LearnASong_PreSongTuner")) left = rsm_now(), rsm_send_key(117, 0xf728);
  else if (!strcmp(name, "confirm") && !strcmp(s.menu, "SelectionListDialog") && rsm_now() - left < 30) rsm_send_key(36, '\r');
  else return -1;
  return 0;
}

int assistant_control(const char *what) { return control(what); }
int assistant_loop(double from, double to) {
  if (coach_busy()) coach_command("off");
  const int r = rc_play_loop(from > 0 ? from : 0, to);
  if (!r) g_from = (float)from, g_to = (float)to;
  return r;
}
int assistant_looping(void) { return g_to > 0; }
double assistant_loop_from(void) { return g_from; }

// --- what the player says (assistant/listen, a program of its own, hears it) ------------------------------------------
static double g_listened;  // when the assistant last asked for what was said
// What isn't a command is a question: a line in asks.jsonl, which the assistant reads
static void keep_ask(const char *text) {
  char path[1000], line[200];
  snprintf(path, sizeof path, "%s/asks.jsonl", g_dir);
  FILE *f = fopen(path, "a");
  if (!f) { coach_say("Your question couldn't be kept", 5); return; }
  rc_game_state s = {.size = sizeof s};
  const int known = !rc_game_get(&s) && s.playing;
  const rc_chart *c = known ? rc_chart_of(0) : NULL;
  fprintf(f, "{\"when\":%ld,\"song\":", (long)time(NULL)), assistant_json(f, known ? s.song : "");
  fprintf(f, ",\"arrangement\":"), assistant_json(f, c ? c->name : "");
  fprintf(f, ",\"time\":%.2f,\"text\":", known ? s.time : -1.0), assistant_json(f, text), fputs("}\n", f);
  fclose(f);
  snprintf(line, sizeof line, "%s\t\"%.120s\"", g_listened > 0 && rsm_now() - g_listened < 90 ? "Asked" : "Kept for when your assistant listens", text);
  coach_say(line, 5);
  SAY("a question is kept\n");
}
static int spoken(const char *text, int whole) {  // 1 when it was a command
  char said[160];
  while (*text == ' ') text++;
  // before the player has stopped talking, only what must be quick: more may come after "loop"
  if (!whole && strncasecmp(text, "stop", 4) && strncasecmp(text, "pause", 5)) return 0;
  if (!*text) { coach_say("Nothing was heard", 2); return 0; }
  if (talk_do(text, said, sizeof said)) { SAY("done as asked: %s\n", said); coach_say(said, 3); return 1; }
  if (whole) keep_ask(text);
  return 0;
}

#ifdef __APPLE__
extern int notify_post(const char *);
extern char **environ;
static void talk(void) {  // the talk key: the listener is started by the first press, and listens to the others
  static double started;
  char start[1100], sock[1100], pid[16], name[80];
  snprintf(start, sizeof start, "%s/assistant/start.sh", rc_mods_home());
  if (access(start, X_OK)) snprintf(start, sizeof start, "%s/../assistant/start.sh", rc_mods_home());  // Learn & Play's home is in the Mac edition's
  if (access(start, X_OK)) { SAY("the listener isn't installed\n"), coach_say("Talking needs its listener\tInstall it from Re-ARMed Mods", 6); return; }
  snprintf(name, sizeof name, "user.uid.%d.rearmed-mods.assistant.talk.%d", (int)getuid(), (int)getpid());  // (this account's alone)
  static pid_t opener;
  if (g_listener) { notify_post(name); if (!g_pressed) g_pressed = rsm_now(); return; }
  if (started > 0 && rsm_now() - started < 3) return;  // it is on its way, and listens as it comes
  if (opener) waitpid(opener, NULL, WNOHANG);
  started = rsm_now();
  const char *mic = rsm_get("Mod Settings", "AssistantMicrophone"), *language = rsm_get("Mod Settings", "AssistantLanguage");
  snprintf(sock, sizeof sock, "%s/assistant.sock", rc_mods_home()), snprintf(pid, sizeof pid, "%d", (int)getpid());
  char *argv[] = {"/bin/bash", start, sock, pid, (char *)(mic ? mic : ""), (char *)(language && *language ? language : "en-US"), NULL};
  const int e = posix_spawn(&opener, argv[0], NULL, NULL, argv, environ);
  SAY("starting the listener (%s)\n", e ? strerror(e) : "started");
}
static void talk_over(void) {
  char name[80];
  snprintf(name, sizeof name, "user.uid.%d.rearmed-mods.assistant.off.%d", (int)getuid(), (int)getpid());
  notify_post(name), g_listener = 0, g_pressed = 0;
}
static void talk_tick(void) {  // a press it doesn't answer: it has ended
  if (!g_pressed || rsm_now() - g_pressed < 2.5) return;
  g_listener = 0, g_pressed = 0;
  SAY("the listener doesn't answer\n");
  coach_say("The listener had stopped\tPress the key again", 5);
}
#else
static void talk(void) {}  // (the listener is a Mac program: the settings app shows the key as one that does nothing here)
static void talk_over(void) {}
static void talk_tick(void) {}
#endif

static void answer(const char *ask, char *out, size_t n) {
  float a, b;
  if (!assistant_on()) { snprintf(out, n, "{\"ok\":false,\"off\":true,\"error\":\"Song Assistant is switched off in Re-ARMed Mods\"}"); return; }
  int at = 0, done = 0, r = control(ask);
  if (r != -3) ;
  else if (r = -2, sscanf(ask, "loop %f %f", &a, &b) == 2) r = assistant_loop(a, b);
  else if (!strncmp(ask, "loop off", 8)) r = assistant_loop(0, 0);
  else if (sscanf(ask, "seek %f", &a) == 1) r = rc_game_seek(a);
  else if (sscanf(ask, "speed %f", &a) == 1) { if (!(r = rc_play_speed(a))) coach_speed(a); }
  else if (!strncmp(ask, "coach ", 6)) r = coach_command(ask + 6);
  else if (!strncmp(ask, "press ", 6)) r = press(ask + 6);
  else if (developer() && sscanf(ask, "key %d %d", &at, &done) == 2) rsm_send_key(at, (uint16_t)done), done = 0, r = 0;
  else if (sscanf(ask, "say %f %n", &a, &at) == 1 && at && ask[at]) coach_say(ask + at, a), r = 0;
  else if (!strncmp(ask, "notes", 5)) coach_notes(), r = 0;
  else if (!strncmp(ask, "here", 4)) g_listener = 1, g_pressed = 0, r = 0;
  else if (!strncmp(ask, "listening", 9)) g_listener = 1, g_pressed = 0, coach_say("Listening ...", 8), r = 0;
  // these answer a press too: the one that says "I'm done talking" gets no "here" or "listening"
  else if (!strncmp(ask, "hearing ", 8)) g_listener = 1, g_pressed = 0, done = spoken(ask + 8, 0), r = 0;
  else if (!strncmp(ask, "heard ", 6)) g_listener = 1, g_pressed = 0, done = spoken(ask + 6, 1), r = 0;
  else if (!strncmp(ask, "asks", 4)) g_listened = rsm_now(), r = 0;
  else if (!strncmp(ask, "state", 5)) r = 0;
  rc_game_state s = {.size = sizeof s};
  rc_player p = {.size = sizeof p};
  int known = !rc_game_get(&s), there = !rc_player_get(0, &p) && p.playing;
  const rc_chart *c = there ? rc_chart_of(0) : NULL;
  FILE *f = fmemopen(out, n, "w");
  if (!f) { snprintf(out, n, "{\"ok\":false}"); return; }
  fprintf(f, "{\"ok\":%s,\"done\":%d,\"known\":%s,\"menu\":", r ? "false" : "true", done, known ? "true" : "false"), assistant_json(f, s.menu);
  fprintf(f, ",\"song\":"), assistant_json(f, s.song);
  fprintf(f, ",\"selected\":"), assistant_json(f, s.selected);
  fprintf(f, ",\"arrangement\":"), assistant_json(f, c ? c->name : "");
  fprintf(f, ",\"playing\":%d,\"paused\":%d,\"time\":%.3f,\"hits\":%d,\"misses\":%d,\"level\":%d,\"most\":%d,\"speed\":%g,\"loop\":[%g,%g],\"altered\":%d,\"coach\":",
          s.playing, s.paused, s.time, s.hits, s.misses, there ? p.level : -1, there ? p.most : -1, rc_play_speed_now(), g_from, g_to, rc_play_altered());
  coach_state(f), fprintf(f, ",\"control\":%s,\"front\":%s,\"program\":", g_in_front ? "true" : "false", !g_in_front || g_in_front() ? "true" : "false");
  char program[1024] = "";
#ifdef __APPLE__
  if (_NSGetExecutablePath(program, &(uint32_t){sizeof program})) program[0] = 0;
#endif
  assistant_json(f, program);
  const char *pictures = developer() ? getenv("RS_GL_SNAPSHOT_DIR") : NULL;
  if (pictures) fprintf(f, ",\"snapshots\":"), assistant_json(f, pictures);
  fputc('}', f);
  const int whole = !fflush(f) && ftell(f) < (long)n - 1;
  fclose(f), out[n - 1] = 0;
  if (!whole) snprintf(out, n, "{\"ok\":false,\"error\":\"the answer is too long\"}");
  if (r == -2) snprintf(out, n, "{\"ok\":false,\"error\":\"no such command\"}");
  if (r == -4) snprintf(out, n, "{\"ok\":false,\"error\":\"this build of RS Re-ARMed can't pause or start songs for a mod yet; the player does it\"}");
}
static void on_frame(const rc_game_event *e, void *user) {
  (void)user;
  static const char *seen;
  if (e->kind == RC_GAME_SONG_END) g_from = g_to = 0, seen = NULL;
  if (e->kind == RC_GAME_FRAME && e->time >= 0 && !seen && g_on) {
    const rc_chart *c = rc_chart_of(0);
    if (c) seen = c->name, see_whether_taken(c);
  }
  pthread_mutex_lock(&g_lock);
  if (g_asked == 1) answer(g_ask, g_answer, sizeof g_answer), g_asked = 2, pthread_cond_signal(&g_answered);
  pthread_mutex_unlock(&g_lock);
}

static void *serve(void *arg) {
  int l = (int)(intptr_t)arg;
  for (;;) {
    int s = accept(l, NULL, NULL);
    if (s < 0) {
      if (errno == EBADF || errno == EINVAL) return NULL;
      if (errno != EINTR) usleep(200000);  // (no file to be had just now)
      continue;
    }
#ifdef SO_NOSIGPIPE
    setsockopt(s, SOL_SOCKET, SO_NOSIGPIPE, &(int){1}, sizeof(int));
#endif
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &(struct timeval){.tv_sec = 5}, sizeof(struct timeval));  // one at a time
    char line[400], out[sizeof g_answer + 1];
    size_t n = 0;
    ssize_t k;
    const time_t began = time(NULL);
    while (n < sizeof line - 1 && time(NULL) - began < 6 && (k = read(s, line + n, sizeof line - 1 - n)) > 0) {
      n += (size_t)k;
      if (memchr(line, '\n', n)) break;
    }
    line[n] = 0;
    line[strcspn(line, "\r\n")] = 0;
    struct pollfd gone = {.fd = s};
    if (poll(&gone, 1, 0) > 0 && gone.revents & POLLHUP) { close(s); continue; }  // it waited in line for longer than it was waited for
    struct timespec until;
    clock_gettime(CLOCK_REALTIME, &until);
    until.tv_sec += 3;
    pthread_mutex_lock(&g_lock);
    snprintf(g_ask, sizeof g_ask, "%s", line);
    g_asked = 1;
    while (g_asked == 1 && !pthread_cond_timedwait(&g_answered, &g_lock, &until)) {}
    snprintf(out, sizeof out, "%s\n", g_asked == 2 ? g_answer : "{\"ok\":false,\"error\":\"the game draws no frames now\"}");
    g_asked = 0;
    pthread_mutex_unlock(&g_lock);
#ifndef MSG_NOSIGNAL
#define MSG_NOSIGNAL 0
#endif
    send(s, out, strlen(out), MSG_NOSIGNAL);
    close(s);
  }
}
static void open_socket(void) {
  struct sockaddr_un a = {.sun_family = AF_UNIX};
  if ((size_t)snprintf(a.sun_path, sizeof a.sun_path, "%s/assistant.sock", rc_mods_home()) >= sizeof a.sun_path) { SAY("the home's path is too long for a socket\n"); return; }
  int l = socket(AF_UNIX, SOCK_STREAM, 0);
  unlink(a.sun_path);
  // this account's alone, before it takes anyone (umask would be for the game's other threads as well)
  int bad = l < 0 || bind(l, (struct sockaddr *)&a, sizeof a) || chmod(a.sun_path, 0600) || listen(l, 4);
  pthread_t t;
  if (bad || pthread_create(&t, NULL, serve, (void *)(intptr_t)l)) { SAY("no socket: %s\n", strerror(errno)); if (l >= 0) close(l); return; }
  pthread_detach(t);
  SAY("listens at %s\n", a.sun_path);
}

static int g_ready, g_opened;
int assistant_on(void) { return g_on; }

// What the song says of an arrangement (its tones and their gear, its tuning, the song's name), as it is in its archive. On the
// thread that reads songs for Nashville Numbers
static void keep_manifest(const char *name, const char *json) {
  char plain[200], path[1300], tmp[1310];
  if (!g_on) return;
  assistant_file_name(plain, sizeof plain, name);
  snprintf(path, sizeof path, "%s/songs/%s.json", g_dir, plain), snprintf(tmp, sizeof tmp, "%s.new", path);
  FILE *f = fopen(tmp, "w");
  if (!f) return;
  const int bad = fputs(json, f) < 0;
  if (fclose(f) || bad || rename(tmp, path)) unlink(tmp);
}

// Each song's key and chords, once Nashville Numbers has them, and again when the player gives it another key
static void keep_harmony(void) {
  static unsigned had;
  char *json = NULL, name[160], path[1300], tmp[1310];
  const char *song = rsm_song_key();
  const unsigned now = *song ? rsm_song_harmony(song, had, &json) : had;
  if (!json) return;
  had = now;
  assistant_file_name(name, sizeof name, song);
  snprintf(path, sizeof path, "%s/harmony/%s.json", g_dir, name), snprintf(tmp, sizeof tmp, "%s.new", path);
  FILE *f = fopen(tmp, "w");
  if (f) {
    int bad = fputs(json, f) < 0;
    if (fclose(f) || bad || rename(tmp, path)) unlink(tmp);
  }
  free(json);
}

static void tick(void) {
  static int told;
  const int on = rsm_on("SongAssistant");
  if (!g_ready) {
    if (on && !told) told = 1, SAY("off: Song Assistant needs the RS Re-ARMed after 1.24.0\n");
    return;
  }
  if (on && !g_opened) {
    g_opened = 1;
    static const char *const sub[] = {"", "/charts", "/edits", "/runs", "/plans", "/progress", "/harmony", "/songs"};
    for (int k = 0; k < 8; k++) {
      char d[1000];
      snprintf(d, sizeof d, "%s%s", g_dir, sub[k]);
      if (mkdir(d, 0700) && errno != EEXIST) SAY("no %s: %s\n", d, strerror(errno));
      if (!k) chmod(d, 0700);  // what was played and said is this account's alone
    }
    find_control(), open_socket();
  }
  if (g_on && !on) {
    coach_quiet(), talk_over();
    if (g_from || g_to) rc_play_loop(0, 0), g_from = g_to = 0;
    if (rc_play_speed_now() != 100) rc_play_speed(100);
    if (g_run) fclose(g_run), g_run = NULL;
    SAY("switched off\n");
  }
  g_on = on;
  if (on) keep_harmony(), talk_tick();
}
static void key(const rsm_key_event *e) {
  if (e->down || !g_on || e->keycode != rsm_key("AssistantTalkKey") || !rsm_menu_in(RSM_SONG_MODES)) return;
  talk();
}
const rsm_mod rsm_mod_assistant = {"assistant", tick, key, NULL, NULL};

__attribute__((constructor)) static void init(void) {
#ifndef ASSISTANT_LINKED
#define X(name) if (!(*(void **)&assistant_rc.name##_ = dlsym(RTLD_DEFAULT, #name))) return;
  ASSISTANT_CALLS(X)
#undef X
#endif
  char own[800];
  if (rc_mod_dir(own, sizeof own)) return;
  snprintf(g_dir, sizeof g_dir, "%s/assistant", own);
  rc_chart_keep();
  rc_player_follow();
  rc_play_can_time();
  if (rc_chart_on_load(on_chart, NULL, 1000) || rc_game_on(RC_GAME_SONG_ANY | RC_GAME_NOTE | RC_GAME_FRAME, on_song, NULL) ||
      rc_game_on(RC_GAME_FRAME | RC_GAME_SONG_END, on_frame, NULL) || coach_init()) return;
  g_ready = 1;
  sng_manifest = keep_manifest;
}
