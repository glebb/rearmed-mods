// Song Assistant's mod (src/assistant.c) against a song and a caller that mean it harm, with a stand-in for the game
#include "../src/assistant.c"

static char home[300], menu[64] = "LearnASong_Game";
static int keys, bad;
static double now = 1;
static rc_chart chart;
uint64_t rc_slide;
const int rc_guest_ptr_size = 8;
const char *const RSM_SONG_MODES[] = {0};
uint64_t rc_addr(const char *n) { (void)n; return 0; }
int64_t rc_off(const char *n) { (void)n; return INT64_MIN; }
void *rc_chart_insert(rc_chart *c, void *list, int32_t *count, size_t each, int at) { (void)c, (void)list, (void)count, (void)each, (void)at; return NULL; }
int rc_chart_remove(void *list, int32_t *count, size_t each, int at) { (void)list, (void)count, (void)each, (void)at; return 0; }
int rc_chart_keep(void) { return 0; }
int rc_chart_keep_level(rc_chart *c, int l) { (void)c, (void)l; return 1; }
int rc_chart_lowest(rc_chart *c, rc_chart_note *n) { (void)c, (void)n; return 0; }
int rc_chart_note_add(rc_chart *c, rc_chart_level *l, const rc_chart_note *n) { (void)c, (void)l, (void)n; return 0; }
int rc_chart_note_bend(rc_chart *c, rc_chart_note *n, const rc_chart_bend *b, int k) { (void)c, (void)n, (void)b, (void)k; return 0; }
void rc_chart_note_init(rc_chart_note *n, float t, int s, int f) { memset(n, 0, sizeof *n), n->time = t, n->string = (int8_t)s, n->fret = (int8_t)f, n->chord = n->chord_notes = -1; }
int rc_chart_note_remove(rc_chart_level *l, int at) { (void)l, (void)at; return 0; }
const rc_chart *rc_chart_of(int p) { (void)p; return &chart; }
int rc_chart_on_load(rc_chart_fn f, void *u, int o) { (void)f, (void)u, (void)o; return 0; }
int rc_game_get(rc_game_state *s) { snprintf(s->menu, sizeof s->menu, "%s", menu); return 0; }
int rc_game_on(uint32_t k, rc_game_fn f, void *u) { (void)k, (void)f, (void)u; return 0; }
int rc_game_seek(double s) { (void)s; return 0; }
int rc_mod_dir(char *o, size_t n) { return snprintf(o, n, "%s", home), 0; }
const char *rc_mods_home(void) { return home; }
int rc_note_on_spawn(rc_spawn_fn f, void *u) { (void)f, (void)u; return 0; }
int rc_play_altered(void) { return 0; }
int rc_play_can_time(void) { return 0; }
int rc_play_loop(double a, double b) { (void)a, (void)b; return 0; }
int rc_play_on_level(rc_level_fn f, void *u) { (void)f, (void)u; return 0; }
int rc_play_speed(float p) { (void)p; return 0; }
float rc_play_speed_now(void) { return 100; }
int rc_player_follow(void) { return 0; }
int rc_player_get(int k, rc_player *p) { (void)k, (void)p; return 0; }
static rs_overlay_fn draw;
static struct { char text[260]; float left, right, top, bottom; } drawn[8];
static int ndrawn;
int rs_overlay_text_size(rs_overlay_frame *f, const char *t, float s, float *w, float *h) { (void)f; *w = 0.55f * s * (float)strlen(t), *h = 1.2f * s; return 0; }
int rs_overlay_draw_text(rs_overlay_frame *f, const char *t, float x, float y, float s, int a, uint32_t c) {
  float w, h;
  (void)a, (void)c, rs_overlay_text_size(f, t, s, &w, &h);
  if (ndrawn < 8) snprintf(drawn[ndrawn].text, sizeof drawn->text, "%s", t), drawn[ndrawn].left = x - w, drawn[ndrawn].right = x, drawn[ndrawn].top = y, drawn[ndrawn++].bottom = y + s;
  return 0;
}
int rs_overlay_register(rs_overlay_fn f, void *u) { (void)u, draw = f; return 0; }
double rsm_now(void) { return now; }
int rsm_on(const char *k) { (void)k; return 1; }
const char *rsm_get(const char *a, const char *b) { (void)a; return b; }
void rsm_send_key(int k, uint16_t c) { (void)k, (void)c; keys++; }
int rsm_key(const char *k) { (void)k; return 0; }
int rsm_menu_in(const char *const *m) { (void)m; return 1; }
const char *rsm_song_key(void) { return ""; }
unsigned rsm_song_harmony(const char *s, unsigned h, char **j) { (void)s, (void)j; return h; }
void (*sng_manifest)(const char *, const char *);

#define CHECK(x) do { if (!(x)) bad++, printf("FAILED line %d: %s\n", __LINE__, #x); } while (0)
static int edit(const char *text) {
  char why[200] = "";
  FILE *f = fmemopen((void *)(uintptr_t)text, strlen(text), "r");
  const int r = assistant_edit(&chart, f, why, sizeof why);
  return fclose(f), r;
}
static int pressed(const char *in, const char *button) {
  char ask[40], out[4000];
  const int before = keys;
  snprintf(menu, sizeof menu, "%s", in), snprintf(ask, sizeof ask, "press %s", button), answer(ask, out, sizeof out);
  return keys - before;
}

int main(int argc, char **argv) {
  static rc_chart_level level;
  static rc_chart_note note;
  static rc_chart_chord chord;
  if (argc < 2) return 2;
  snprintf(home, sizeof home, "%s", argv[1]), snprintf(g_dir, sizeof g_dir, "%s", argv[1]), g_on = 1;
  chart.size = sizeof chart, chart.name = "testsong_lead", chart.levels = &level, chart.nlevels = 1, chart.chords = &chord, chart.nchords = 1, chart.strings = 6;
  level.notes = &note, level.nnotes = 1;
  // a note of a chord that isn't there: the change is refused before anything is read by its number
  static const char change[] = "assistant-edit 1 1\ny 0 0 1.0 2.0 0 0 0 2147483648\nend\n";
  rc_chart_note_init(&note, 1, -1, -1), note.chord = 40;
  CHECK(edit(change) == -1);
  note.chord = 0, note.chord_notes = 7;
  CHECK(edit(change) == -1);
  // buttons: the tuner's way out, then the question after it, and no other menu
  CHECK(!pressed("SelectionListDialog", "confirm"));
  CHECK(!pressed("MainMenu", "west"));
  CHECK(pressed("LearnASong_PreSongTuner", "west") == 1);
  CHECK(!pressed("MainMenu", "confirm"));
  CHECK(pressed("SelectionListDialog", "confirm") == 1);
  now += 60;
  CHECK(!pressed("SelectionListDialog", "confirm"));
  // the talk key: whatever the listener says answers a press, and one that nothing answers is given up on. A second press
  // ends the talking, and only what was heard comes of it
  static const char *const answers[] = {"here", "listening", "hearing what chord", "heard what chord is this", "heard "};
  for (int k = 0; k < 5; k++) {
    char got[4000];
    g_listener = 1, g_pressed = now, answer(answers[k], got, sizeof got);
    CHECK(strstr(got, "\"ok\":true"));
    now += 3, talk_tick();
    CHECK(g_listener);
  }
#ifdef __APPLE__  // (there is no listener on Linux)
  g_pressed = now, now += 3, talk_tick();
  CHECK(!g_listener && !g_pressed);
#endif
  // an answer with no room is an error, whole and ended
  char out[120];
  memset(out, 'Z', sizeof out), answer("state", out, 100);
  CHECK(memchr(out, 0, 100) && strstr(out, "too long") && out[100] == 'Z');
  // what is written on the screen: one line, clear of the phrases' bar, the lyrics and the tone the game switches to
  static const char *const said[] = {"75%. Again.\tMind bar 92.", "bridge: 100%. A little faster next time.",
    "A reminder of the player's own that goes on and on, as long as one can be, right across a screen that has no room for the half of it, and then some"};
  CHECK(!coach_init() && draw);
  for (int k = 0; k < 6; k++) {
    rs_overlay_frame frame = {.width = k & 1 ? 1680 : 2560, .height = k & 1 ? 1180 : 1440};
    coach_say(said[k / 2], 60), ndrawn = 0, draw(&frame, NULL);
    CHECK(ndrawn == (k < 2 ? 2 : 1));
    for (int i = 0; i < ndrawn; i++) {
      CHECK(drawn[i].top >= 0.125f * (float)frame.height && drawn[i].bottom <= 0.17f * (float)frame.height);
      CHECK(drawn[i].left >= 0 && drawn[i].right <= (float)frame.width);
      CHECK(!i || drawn[i].right < drawn[i - 1].left);
    }
  }
  // what was said isn't in the log
  char path[340], log[2000] = "";
  snprintf(path, sizeof path, "%s/log", argv[1]);
  if (!freopen(path, "w", stderr)) return 2;
  keep_ask("a private sentence");
  fflush(stderr);
  FILE *f = fopen(path, "r");
  if (f) log[fread(log, 1, sizeof log - 1, f)] = 0, fclose(f);
  CHECK(strstr(log, "[assistant]") && !strstr(log, "private"));
  printf(bad ? "%d failed\n" : "the assistant's mod: all passed\n", bad);
  return bad != 0;
}
