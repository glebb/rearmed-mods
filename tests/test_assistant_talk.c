// What the player says to Song Assistant (src/assistant_talk.c), with a song of its own making and a stand-in for the game
#define ASSISTANT_LINKED
#include "../src/assistant_talk.c"

static rc_chart chart;
static rc_chart_section sections[8];
static rc_chart_beat beats[400];
static double now, sought, from_, to_;
static float speed;
static int busy, paused;
int rc_game_get(rc_game_state *s) { s->playing = 1, s->time = now, s->paused = paused; return 0; }
int rc_game_seek(double s) { sought = s; return 0; }
const rc_chart *rc_chart_of(int p) { (void)p; return &chart; }
int rc_play_speed(float p) { speed = p; return 0; }
float rc_play_speed_now(void) { return speed; }
int coach_busy(void) { return busy; }
static double again_from = -1;
static float told_speed;
double coach_from(void) { return again_from; }
void coach_speed(float v) { told_speed = v; }
int coach_command(const char *w) { (void)w; busy = 0; return 0; }
int assistant_control(const char *w) { paused = !strcmp(w, "pause"); return 0; }
int assistant_loop(double a, double b) { from_ = a, to_ = b; return 0; }
int assistant_looping(void) { return to_ > 0; }
double assistant_loop_from(void) { return from_; }

static int bad;
static char said[160];
static void start(double t) { now = t, sought = from_ = to_ = -1, speed = 80, busy = paused = 0; to_ = 0; }
static int say_(const char *text, double t) { start(t); return talk_do(text, said, sizeof said); }
#define CHECK(text, t, what) do { const int did = say_(text, t); if (!(did && (what))) bad++, printf("FAILED \"%s\": %d \"%s\" sought %g loop %g %g speed %g\n", text, did, said, sought, from_, to_, speed); } while (0)
static void none(const char *text) { if (say_(text, 50)) bad++, printf("FAILED \"%s\" was taken: \"%s\"\n", text, said); }
static int near_(double a, double b) { return fabs(a - b) < 0.01; }

int main(void) {
  static const char *const names[] = {"intro", "verse", "chorus", "verse", "chorus", "solo", "chorus", "outro"};
  for (int k = 0; k < 8; k++) strcpy(sections[k].name, names[k]), sections[k].start = 10 + 20.f * (float)k, sections[k].end = 30 + 20.f * (float)k;
  for (int k = 0; k < 400; k++) beats[k].time = 10 + 0.5f * (float)k, beats[k].bar = (int16_t)(k / 4), beats[k].beat = (int16_t)(k % 4);  // a bar is 2 s
  chart.sections = sections, chart.nsections = 8, chart.beats = beats, chart.nbeats = 400;
  CHECK("Slower.", 50, speed == 70);
  CHECK("a bit slower please", 50, speed == 70);
  CHECK("much slower", 50, speed == 60);
  CHECK("Can you slow down?", 50, speed == 70);
  CHECK("faster", 50, speed == 90);
  CHECK("a lot faster", 50, speed == 100);
  CHECK("full speed", 50, speed == 100);
  CHECK("70%", 50, speed == 70);
  CHECK("seventy five percent", 50, speed == 75);
  CHECK("play it at 60 percent speed", 50, speed == 60);
  CHECK("one hundred percent", 50, speed == 100);
  CHECK("speed eighty", 50, speed == 80);
  CHECK("10 percent", 50, speed == 80 && *said);
  CHECK("Stop", 50, paused);
  CHECK("Pause the song", 50, paused);
  CHECK("go on", 50, !paused && speed == 80);
  CHECK("go to the solo", 50, near_(sought, 108.5));
  CHECK("Solo", 50, near_(sought, 108.5));
  CHECK("go to the so low", 50, near_(sought, 108.5));
  CHECK("play from the chorus", 60, near_(sought, 88.5));      // the next one from here
  CHECK("go to the second chorus", 60, near_(sought, 88.5));
  CHECK("chorus three", 60, near_(sought, 128.5));
  CHECK("the last chorus", 60, near_(sought, 128.5));
  CHECK("the first verse", 60, near_(sought, 28.5));
  CHECK("fifth chorus", 60, near_(sought, -1) && *said);       // there is none
  CHECK("go to the bridge", 60, near_(sought, -1) && *said);
  CHECK("again", 65, near_(sought, 48.5));
  CHECK("again", 51, near_(sought, 28.5));                      // it had only begun: the one before
  CHECK("start over", 65, near_(sought, 8));
  CHECK("next section", 65, near_(sought, 68.5));
  CHECK("previous section", 65, near_(sought, 28.5));
  CHECK("go back ten seconds", 65, near_(sought, 55));
  CHECK("back 2 bars", 65, near_(sought, 60));                  // bar 28 is on
  CHECK("bar twenty", 65, near_(sought, 47));
  CHECK("Loop this", 65, near_(from_, 48.5) && near_(to_, 70));
  CHECK("loop the solo", 65, near_(from_, 108.5) && near_(to_, 130));
  CHECK("loop bars 3 to 5", 65, near_(from_, 13.5) && near_(to_, 20));
  CHECK("loop bars three through five", 65, near_(from_, 13.5) && near_(to_, 20));
  CHECK("loop bar 4", 65, near_(from_, 15.5) && near_(to_, 18));
  CHECK("repeat the last four bars", 65, near_(from_, 55.5) && near_(to_, 64));
  start(65), to_ = 70, from_ = 48.5;
  if (!talk_do("stop", said, sizeof said) || paused || to_ > 0 || speed != 100) bad++, puts("FAILED stop in a loop");
  start(65), to_ = 70, from_ = 48.5;
  if (!talk_do("again", said, sizeof said) || !near_(sought, 48.5)) bad++, puts("FAILED again in a loop");
  start(65), again_from = 40, busy = 1;
  if (!talk_do("again", said, sizeof said) || !near_(sought, 40)) bad++, puts("FAILED again in the coach's passage");
  again_from = -1;
  CHECK("slower", 50, told_speed == 70);
  CHECK("loop the last chorus", 60, near_(from_, 128.5) && near_(to_, 150));
  start(48.6), g_aim = 50;  // just after a jump to the section at 50
  if (!talk_do("loop this", said, sizeof said) || !near_(from_, 48.5)) bad++, printf("FAILED loop this after a jump: %g\n", from_);
  g_aim = 0;
  none("why do I stop before the solo");
  none("what key is this in");
  none("which scale fits the solo");
  none("make the solo slower every time I miss it");
  none("is seventy percent a good speed for me");
  none("write me an easier chorus");
  none("");
  none("a very long sentence that goes on and on with many more words than there is any room for in the list of words that are kept of what was said by the player");
  if (bad) printf("%d failed\n", bad);
  else puts("what the player says: all passed");
  return bad != 0;
}
