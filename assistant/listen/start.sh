#!/bin/bash
# Starts Song Assistant's listener with RS Re-ARMed's network guard. The mod runs this when the talk key is first pressed:
# start.sh SOCKET GAME_PID MICROPHONE LANGUAGE
d=$(cd "$(dirname "$0")" && pwd)
guard="$d/../libnetguard.dylib"
[ -e "$guard" ] || { echo "no network guard at $guard: the listener isn't started" >&2; exit 1; }
exec open -n -g --env DYLD_INSERT_LIBRARIES="$guard" --env RS_NETGUARD_LOG="$d/netguard.log" \
  --stdout "$d/listen.log" --stderr "$d/listen.log" "$d/Song Assistant.app" --args --socket "$1" --pid "$2" --mic "$3" --language "$4"
