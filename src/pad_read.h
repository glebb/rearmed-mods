// The controllers the Controller mod reads: pad_apple.c on the Mac. All of them together are one controller.
#ifndef RS_PAD_READ_H
#define RS_PAD_READ_H

#include "pad_core.h"

// 1 when this system's controllers can be read, 0 when no reader is written for it. From anywhere, before the rest
int pad_read_can(void);
// Starts looking for controllers: 0, or -1 when this system has none to give
int pad_read_start(void);
// What is pressed now, or was for a moment since the last call. 0, or -1 while the game isn't in front. From the
// game's thread, every frame
int pad_read(pad_state *s);

#endif
