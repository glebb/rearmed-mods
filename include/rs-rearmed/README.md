# RS Re-ARMed runtime headers

From [RS Re-ARMed](https://github.com/bbelgg/rs-rearmed) 1.5.1 (`tools/ws7/recomp/runtime/rc.h`, `rc_rt.h`, `rc_call.h`,
`rc_hook.h`, `rc_abi.h`, `rc_cc.h`, `rc_mod.h`, `rc_mid.h` from the release that adds edits and mid points, and `rc_file.h` from 1.14.0, whose `rc_file.c` is in `tests/` for the tests, `rc_asset.h` from the release after 1.24.0, and `rc_button.h` from its `controller-buttons` branch, not released yet; `tools/ws7/recomp/overrides/rc_ov.h`; `shims/include/rs_overlay.h`, and `rs_render.h` from the release after it), MIT
licensed (LICENSE here). They declare the runtime that the game executable exports and the mods library calls: the guest
context, calls into translated code, hook points, game names, 2D drawing over the frame. The runtime headers were brought up to RS Re-ARMed's `four-players` branch (the release after 1.23.0) together with the mods' change for a third and a fourth player. `rc_asset.h`, `rc_file.h`, `rc_hook.h`, `rc_mid.h`, `rc_mod.h`, `rs_overlay.h` and `rs_render.h` are RS Re-ARMed's `main` at c16742f3 (for 1.25.0); the others are the same there. Update them together with the RS Re-ARMed version the mods need.
