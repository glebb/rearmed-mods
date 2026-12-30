#!/bin/bash
# Starts Song Assistant's listener, which shuts itself off from the network. The mod runs this when the talk key is first pressed:
# start.sh SOCKET GAME_PID MICROPHONE LANGUAGE
d=$(cd "$(dirname "$0")" && pwd)
exec open -n -g --stdout "$d/listen.log" --stderr "$d/listen.log" "$d/Song Assistant.app" \
  --args --socket "$1" --pid "$2" --mic "$3" --language "$4"
