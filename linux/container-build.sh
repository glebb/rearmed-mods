#!/bin/sh
# The packaged Linux edition built in a container of an old system (linux/Containerfile), so that it runs on that
# system and on everything newer:
#   linux/container-build.sh         -> build/linux/rearmed-mods.so, build/linux/Re-ARMed_Mods-<version>-x86_64.AppImage
#   linux/container-build.sh --test  the same after ./test.sh in the container, on a virtual display (Xvfb) so that the
#                                    settings app's window is tested too, and fails if it can't be made
#                                    (RSM_WINDOW_TESTS=1; the workflows' way)
# It needs podman 3.2 or newer or Docker 20.10 or newer (CONTAINER_ENGINE names another), and the network for the
# first run: the base image, its packages, and appimagetool (linux/appimage.sh, kept in build/linux/appimagetool from
# one run to the next). The source tree is the one this script is in, used as it is. At the end it says which C
# library the result asks for.
set -eu
test=0
case "${1:-}" in
  --test) test=1 ;;
  "") ;;
  *) echo "usage: $0 [--test]" >&2; exit 2 ;;
esac
root=$(cd "$(dirname "$0")/.." && pwd)
engine=${CONTAINER_ENGINE:-$(command -v podman >/dev/null 2>&1 && echo podman || echo docker)}
image=rearmed-mods-linux-build
# An x86-64 container on any machine, as RS Re-ARMed's Linux edition and the AppImage are x86-64's (podman or Docker
# on an Apple Silicon Mac emulates it).
"$engine" build --platform linux/amd64 -t "$image" -f "$root/linux/Containerfile" "$root/linux"
# The files the build makes are the caller's. Where the container's root is the caller already (podman, rootless
# Docker), the tree is root's in the container and the build runs as root; where it is the real root (Docker), the
# tree is the caller's there, and the build runs as the caller.
# (label=disable: a system with SELinux lets the container read the tree without relabelling it)
owner=$("$engine" run --rm --platform linux/amd64 --security-opt label=disable -v "$root":/src "$image" stat -c %u /src)
as_caller=
[ "$owner" = 0 ] || as_caller="--user $(id -u):$(id -g) -e HOME=/tmp"
# Everything in build/linux is made again but appimagetool, which appimage.sh checks against its SHA-256.
"$engine" run --rm --platform linux/amd64 --security-opt label=disable $as_caller -v "$root":/src -w /src "$image" \
  sh -c '
    if [ "$1" = 1 ]; then RSM_WINDOW_TESTS=1 xvfb-run -a ./test.sh; fi &&
    { [ ! -d build/linux ] || find build/linux -mindepth 1 -maxdepth 1 ! -name appimagetool -exec rm -rf {} +; } &&
    linux/build.sh && linux/appimage.sh &&
    need=$(objdump -T build/linux/rearmed-mods.so | grep -o "GLIBC_[0-9.]*" | sort -uV | tail -1) &&
    echo "the library asks for $need at most; this system has $(ldd --version | head -1 | grep -o "[0-9.]*$")"' \
  sh "$test"
ls -l "$root"/build/linux/*.AppImage
