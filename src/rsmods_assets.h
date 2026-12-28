// The library's edits of the game's own files, through RS Re-ARMed's rc_asset_edit (include/rs-rearmed/rc_asset.h): it
// puts the edits of every mod together, so another mod may change the same archive or movie.
#ifndef RS_RSMODS_ASSETS_H
#define RS_RSMODS_ASSETS_H

#include "rc_asset.h"

// Registers the edit of the file `name`, in a constructor. 0, or -1 when this RS Re-ARMed can't edit files (the log
// says so once, for every mod that needs it) or refuses the edit (RS Re-ARMed's log line).
int rsm_asset_edit(const char *name, rc_asset_fn fn, void *user);
// The file's new version, from an edit
void rsm_asset_set(rc_asset_out *out, const void *data, size_t n);

#endif
