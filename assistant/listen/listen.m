// Song Assistant's ears: turns what the player says into text on this Mac, while they play. The mod (src/assistant.c)
// starts it when the talk key is first pressed, and posts a notification for each press after that. It listens until the
// player stops talking, hands the text to the game over its socket, and turns the microphone off again. The game does the
// plain commands and keeps the rest for the assistant.
//
// Recognition is on the device or not at all, and the program shuts itself off from the network before anything else
// (offline), so no sound and no text can leave the Mac from here. The sound isn't written to disk. It is signed with the
// hardened runtime, so no other program can put code into it and listen with its permission, and it talks to the game of
// its own RS Re-ARMed alone (ours).
//
//   rs-listen --socket PATH --pid GAME [--mic NAME] [--language en-US]
//   rs-listen --file WAV [--language en-US]     prints what it hears in a file (tests)
#import <AVFoundation/AVFoundation.h>
#import <AppKit/AppKit.h>
#import <Speech/Speech.h>
#include <fcntl.h>
#include <libproc.h>
#include <netinet/in.h>
#include <notify.h>
#include <sandbox.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/un.h>

static NSString *g_socket, *g_mic, *g_language = @"en-US", *g_file;
static pid_t g_game;

// No network for this program from here on, by the system itself: the game's socket is all that is left. (macOS 27 ends a program that asks for the named
// profile, kSBXProfileNoInternet.) Tried, too
static int offline(void) {
  char *why = NULL;
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
  NSMutableString *rules = [NSMutableString stringWithString:@"(version 1)(allow default)(deny network*)"];
  char real[PATH_MAX];
  if (g_socket && realpath(g_socket.fileSystemRepresentation, real))
    [rules appendFormat:@"(allow network-outbound (remote unix-socket (path-literal \"%@\")))",
                        [[@(real) stringByReplacingOccurrencesOfString:@"\\" withString:@"\\\\"] stringByReplacingOccurrencesOfString:@"\"" withString:@"\\\""]];
  if (sandbox_init(rules.UTF8String, 0, &why)) return fprintf(stderr, "%s\n", why ? why : "no sandbox"), 0;
#pragma clang diagnostic pop
  struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons(9), .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
  const int s = socket(AF_INET, SOCK_STREAM, 0);
  const int refused = s < 0 || (connect(s, (struct sockaddr *)&a, sizeof a) && errno == EPERM);
  if (s >= 0) close(s);
  return refused;
}
// The socket is the one of the RS Re-ARMed this app is in (<home>/assistant/), or of its Learn & Play, and the process is the game
static int ours(void) {
  NSString *home = NSBundle.mainBundle.bundlePath.stringByDeletingLastPathComponent.stringByDeletingLastPathComponent.stringByResolvingSymlinksInPath;
  NSString *at = g_socket.stringByStandardizingPath.stringByResolvingSymlinksInPath;
  char path[PROC_PIDPATHINFO_MAXSIZE] = "";
  proc_pidpath(g_game, path, sizeof path);
  NSString *program = @(path).lastPathComponent;
  return ([at isEqualToString:[home stringByAppendingPathComponent:@"assistant.sock"]] || [at isEqualToString:[home stringByAppendingPathComponent:@"learn-play/assistant.sock"]]) &&
         ([program isEqualToString:@"Rocksmith2014"] || [program isEqualToString:@"rs2014_lp"]);
}
static int game_at(int s) {  // that very process is at the other end
  pid_t pid = 0;
  return !getsockopt(s, SOL_LOCAL, LOCAL_PEERPID, &pid, &(socklen_t){sizeof pid}) && pid == g_game;
}

static NSString *tell(NSString *line) {  // the game's answer, or nil
  struct sockaddr_un a = {.sun_family = AF_UNIX};
  if (!g_socket || strlcpy(a.sun_path, g_socket.fileSystemRepresentation, sizeof a.sun_path) >= sizeof a.sun_path) return nil;
  int s = socket(AF_UNIX, SOCK_STREAM, 0);
  if (s < 0) return nil;
  setsockopt(s, SOL_SOCKET, SO_NOSIGPIPE, &(int){1}, sizeof(int));
  setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &(struct timeval){.tv_sec = 4}, sizeof(struct timeval));
  NSMutableData *got = NSMutableData.data;
  NSData *d = [[line stringByAppendingString:@"\n"] dataUsingEncoding:NSUTF8StringEncoding];
  if (!connect(s, (struct sockaddr *)&a, sizeof a) && game_at(s) && send(s, d.bytes, d.length, 0) == (ssize_t)d.length) {
    char b[4096];
    for (ssize_t n; (n = recv(s, b, sizeof b, 0)) > 0;) [got appendBytes:b length:(NSUInteger)n];
  }
  close(s);
  return [[NSString alloc] initWithData:got encoding:NSUTF8StringEncoding];
}
static void show(NSString *text) { NSLog(@"%@", text); tell([@"say 6 " stringByAppendingString:text]); }

@interface Ears : NSObject <AVCaptureAudioDataOutputSampleBufferDelegate>
@end
@implementation Ears {
  SFSpeechRecognizer *_recognizer;
  SFSpeechAudioBufferRecognitionRequest *_request;
  SFSpeechRecognitionTask *_task;
  AVCaptureSession *_session;
  dispatch_queue_t _audio;
  NSString *_text;
  int _turn;  // each press is one: what comes late from the one before is not for this one
}
- (instancetype)init {
  self = [super init];
  _audio = dispatch_queue_create("audio", DISPATCH_QUEUE_SERIAL);
  _recognizer = [[SFSpeechRecognizer alloc] initWithLocale:[NSLocale localeWithLocaleIdentifier:g_language]];
  return self;
}
- (NSString *)cant {  // why it can't listen, or nil
  if (!_recognizer) return [NSString stringWithFormat:@"This Mac doesn't know the language %@", g_language];
  if (!_recognizer.supportsOnDeviceRecognition) return @"Turn on Dictation in System Settings, Keyboard, so that this Mac can understand speech by itself";
  if (SFSpeechRecognizer.authorizationStatus != SFSpeechRecognizerAuthorizationStatusAuthorized) return @"Allow Song Assistant in System Settings, Privacy & Security, Speech Recognition";
  return nil;
}
- (AVCaptureDevice *)microphone {
  AVCaptureDeviceDiscoverySession *all = [AVCaptureDeviceDiscoverySession discoverySessionWithDeviceTypes:@[ AVCaptureDeviceTypeMicrophone ] mediaType:AVMediaTypeAudio position:AVCaptureDevicePositionUnspecified];
  if (g_mic.length)
    for (AVCaptureDevice *d in all.devices) if ([d.localizedName localizedCaseInsensitiveContainsString:g_mic]) return d;
  // the Mac's own before the default one: that is often the interface the guitar is in
  for (AVCaptureDevice *d in all.devices) if (d.transportType == kAudioDeviceTransportTypeBuiltIn) return d;
  return [AVCaptureDevice defaultDeviceWithMediaType:AVMediaTypeAudio];
}
- (SFSpeechAudioBufferRecognitionRequest *)request {
  SFSpeechAudioBufferRecognitionRequest *r = [SFSpeechAudioBufferRecognitionRequest new];
  r.requiresOnDeviceRecognition = YES;
  r.shouldReportPartialResults = YES;
  r.taskHint = SFSpeechRecognitionTaskHintSearch;
  r.contextualStrings = @[ @"slower", @"faster", @"loop this", @"stop", @"pause", @"riff", @"chorus", @"verse", @"solo", @"intro", @"outro", @"bridge", @"pre-chorus", @"interlude", @"bar", @"percent",
                           @"palm mute", @"hammer-on", @"pull-off", @"bend", @"power chord", @"strumming" ];
  return r;
}
- (void)press {
  if (_session) { [self end]; return; }  // a second press: done talking
  tell(@"here");
  [SFSpeechRecognizer requestAuthorization:^(SFSpeechRecognizerAuthorizationStatus status) {
    [AVCaptureDevice requestAccessForMediaType:AVMediaTypeAudio completionHandler:^(BOOL ok) {
      dispatch_async(dispatch_get_main_queue(), ^{
        NSString *why = [self cant] ?: ok ? nil : @"Allow Song Assistant in System Settings, Privacy & Security, Microphone";
        if (why) show(why);
        else [self listen];
      });
    }];
  }];
}
- (void)listen {
  if (_session) return;
  NSError *e = nil;
  AVCaptureDevice *mic = [self microphone];
  AVCaptureDeviceInput *in = mic ? [AVCaptureDeviceInput deviceInputWithDevice:mic error:&e] : nil;
  AVCaptureSession *s = [AVCaptureSession new];
  AVCaptureAudioDataOutput *out = [AVCaptureAudioDataOutput new];
  if (!in || ![s canAddInput:in] || ![s canAddOutput:out]) { show(@"No microphone to listen with"); return; }
  [s addInput:in], [s addOutput:out];
  [out setSampleBufferDelegate:self queue:_audio];
  const int turn = ++_turn;
  SFSpeechAudioBufferRecognitionRequest *r = [self request];
  _text = @"", _session = s;
  dispatch_sync(_audio, ^{ self->_request = r; });
  _task = [_recognizer recognitionTaskWithRequest:r resultHandler:^(SFSpeechRecognitionResult *got, NSError *bad) {
    dispatch_async(dispatch_get_main_queue(), ^{ [self heard:got error:bad turn:turn]; });
  }];
  dispatch_async(_audio, ^{ [s startRunning]; });
  tell(@"listening");
  NSLog(@"listens with %@", mic.localizedName);
  [self after:6 turn:turn if:@"" do:^{ [self give:@""]; }];   // nothing was said
  [self after:20 turn:turn if:nil do:^{ [self end]; }];
}
- (void)after:(double)seconds turn:(int)turn if:(NSString *)same do:(void (^)(void))what {
  dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(seconds * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
    if (turn == self->_turn && self->_session && (!same || [same isEqualToString:self->_text])) what();
  });
}
- (void)heard:(SFSpeechRecognitionResult *)got error:(NSError *)bad turn:(int)turn {
  if (turn != _turn || !_task) return;
  if (got) {
    NSString *text = got.bestTranscription.formattedString;
    if (got.isFinal) { [self give:text]; return; }
    if (![text isEqualToString:_text]) {
      _text = text;
      // "stop" is done at once, the rest when the player has stopped talking
      if ([tell([@"hearing " stringByAppendingString:text]) containsString:@"\"done\":1"]) { [self quiet]; return; }
      [self after:1.0 turn:turn if:text do:^{ [self end]; }];
    }
  }
  if (bad) { NSLog(@"%@", bad.localizedDescription); [self give:_text]; }
}
- (void)end {  // no more sound: the last of the text comes, or what there is after a second
  AVCaptureSession *s = _session;
  if (!s) return;
  const int turn = _turn;
  dispatch_async(_audio, ^{ [s stopRunning]; [self->_request endAudio]; self->_request = nil; });
  [self after:1.0 turn:turn if:nil do:^{ [self give:self->_text]; }];
}
- (void)give:(NSString *)text {
  [self quiet];
  tell([@"heard " stringByAppendingString:[text stringByReplacingOccurrencesOfString:@"\n" withString:@" "]]);
}
- (void)quiet {
  AVCaptureSession *s = _session;
  _session = nil, _turn++;
  [_task cancel], _task = nil;
  dispatch_async(_audio, ^{ self->_request = nil; if (s.running) [s stopRunning]; });
}
- (void)captureOutput:(AVCaptureOutput *)o didOutputSampleBuffer:(CMSampleBufferRef)b fromConnection:(AVCaptureConnection *)c {
  [_request appendAudioSampleBuffer:b];
}
- (void)file {  // a file in place of the microphone, for the tests
  [SFSpeechRecognizer requestAuthorization:^(SFSpeechRecognizerAuthorizationStatus status) {
    dispatch_async(dispatch_get_main_queue(), ^{
      NSString *why = [self cant];
      if (why) { fprintf(stderr, "%s\n", why.UTF8String); exit(2); }
      SFSpeechURLRecognitionRequest *r = [[SFSpeechURLRecognitionRequest alloc] initWithURL:[NSURL fileURLWithPath:g_file]];
      r.requiresOnDeviceRecognition = YES, r.contextualStrings = [self request].contextualStrings, r.taskHint = SFSpeechRecognitionTaskHintSearch;
      self->_task = [self->_recognizer recognitionTaskWithRequest:r resultHandler:^(SFSpeechRecognitionResult *got, NSError *bad) {
        if (got.isFinal) puts(got.bestTranscription.formattedString.UTF8String), exit(0);
        if (bad) fprintf(stderr, "%s\n", bad.localizedDescription.UTF8String), exit(1);
      }];
    });
  }];
}
@end

int main(int argc, char **argv) {
  @autoreleasepool {
    for (int k = 1; k + 1 < argc; k += 2) {
      NSString *v = @(argv[k + 1]);
      if (!strcmp(argv[k], "--socket")) g_socket = v;
      else if (!strcmp(argv[k], "--pid")) g_game = v.intValue;
      else if (!strcmp(argv[k], "--mic")) g_mic = v;
      else if (!strcmp(argv[k], "--language") && v.length) g_language = v;
      else if (!strcmp(argv[k], "--file")) g_file = v;
    }
    if (!offline()) return fprintf(stderr, "the network can't be shut off: not listening\n"), 3;
    [NSApplication sharedApplication];
    Ears *ears = [Ears new];
    if (g_file) { [ears file]; [NSApp run]; }
    if (!g_socket || g_game <= 1) return fprintf(stderr, "rs-listen --socket PATH --pid GAME\n"), 2;
    if (!ours()) return fprintf(stderr, "that isn't the game of this RS Re-ARMed: not listening\n"), 3;
    // one for each game: two would do everything that is said twice. The lock goes with the program
    const int lock = open([NSTemporaryDirectory() stringByAppendingFormat:@"rearmed-mods.assistant.%d", g_game].fileSystemRepresentation, O_CREAT | O_RDWR | O_CLOEXEC, 0600);
    const char *name = [NSString stringWithFormat:@"user.uid.%d.rearmed-mods.assistant.talk.%d", getuid(), g_game].UTF8String;
    if (lock < 0) return fprintf(stderr, "no lock: %s\n", strerror(errno)), 4;
    if (flock(lock, LOCK_EX | LOCK_NB)) {  // the game took it for ended: the press that started this one is for that one
      notify_post(name);
      return fprintf(stderr, "another listener has this game: it is told of the press\n"), 0;
    }
    int token;
    notify_register_dispatch(name, &token, dispatch_get_main_queue(), ^(int t) { [ears press]; });
    int off;
    notify_register_dispatch([NSString stringWithFormat:@"user.uid.%d.rearmed-mods.assistant.off.%d", getuid(), g_game].UTF8String, &off, dispatch_get_main_queue(), ^(int t) { exit(0); });
    dispatch_source_t over = dispatch_source_create(DISPATCH_SOURCE_TYPE_PROC, (uintptr_t)g_game, DISPATCH_PROC_EXIT, dispatch_get_main_queue());
    dispatch_source_set_event_handler(over, ^{ exit(0); });
    dispatch_resume(over);
    if (kill(g_game, 0)) return 0;
    [ears press];  // it was started by the first one
    [NSApp run];
  }
  return 0;
}
