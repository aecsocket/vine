#!/usr/bin/env bash
# Build the librw oracle harnesses without patching the reference clone.
#
#   ./build.sh          # build NULL parser oracle, and GL3 renderer if deps exist
#   ./build.sh dump     # build only the NULL-platform librw_dump oracle
#   ./build.sh render   # build only the GL3 offscreen render_capture oracle
#
# render_capture model metadata includes asset model/label, filtered/rendered
# atomics, geometry/triangle counts, TXD/missing dummy texture counts, bounds
# and preprocessing flags (no extra build dependency; still /tmp/opencode).
#
# Reference clone, headers and build outputs live outside this repository
# (default build dir /tmp/opencode/librw-oracle-build; override with
# LIBRW_ORACLE_BUILD or LIBRW_REF / SDL2_INCLUDE / SDL2_LIB).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"

find_ref() {
    if [ -n "${LIBRW_REF:-}" ]; then echo "$LIBRW_REF"; return; fi
    for d in \
        "$ROOT/vine-city/references/librw" \
        "$ROOT/../../../vine/vine-city/references/librw" \
        "/var/home/boris/Projects/vine/vine-city/references/librw"; do
        if [ -f "$d/rw.h" ]; then echo "$d"; return; fi
    done
    return 1
}

find_sdl2_include() {
    if [ -n "${SDL2_INCLUDE:-}" ]; then echo "$SDL2_INCLUDE"; return; fi
    for d in \
        "$ROOT/vine-city/references/reVC/vendor/sdl2/include" \
        "$ROOT/../../../vine/vine-city/references/reVC/vendor/sdl2/include" \
        "/var/home/boris/Projects/vine/vine-city/references/reVC/vendor/sdl2/include" \
        "/usr/include/SDL2" \
        "/usr/local/include/SDL2"; do
        if [ -f "$d/SDL.h" ]; then echo "$d"; return; fi
    done
    return 1
}

find_sdl2_lib() {
    if [ -n "${SDL2_LIB:-}" ]; then echo "$SDL2_LIB"; return; fi
    for f in \
        /lib64/libSDL2-2.0.so.0 \
        /usr/lib64/libSDL2-2.0.so.0 \
        /usr/lib/x86_64-linux-gnu/libSDL2-2.0.so.0 \
        /usr/lib/libSDL2-2.0.so.0; do
        if [ -e "$f" ]; then echo "$f"; return; fi
    done
    return 1
}

REF="$(find_ref || true)"
if [ -z "$REF" ]; then
    echo "error: librw reference clone not found. Set LIBRW_REF=/path/to/librw" >&2
    exit 1
fi
BUILD="${LIBRW_ORACLE_BUILD:-/tmp/opencode/librw-oracle-build}"
BIN="$BUILD/bin"
mkdir -p "$BIN"

build_dump() {
    echo "[build] REF=$REF"
    echo "[build] LIBRW_PLATFORM=NULL (RW_NULL) -> $BUILD/null"
    local obj="$BUILD/null/obj"
    rm -rf "$obj"; mkdir -p "$obj"
    while IFS= read -r f; do
        local o="$obj/$(echo "$f" | tr '/' '_').o"
        g++ -std=c++11 -O2 -DNDEBUG -DRW_NULL -DLODEPNG_NO_COMPILE_CPP \
            -isystem "$REF" -w -c "$REF/$f" -o "$o" || exit 1
    done < <(cd "$REF" && find src -name '*.cpp' | sort)
    ar rcs "$BUILD/null/librw_null.a" "$obj"/*.o
    g++ -std=c++11 -O2 -Wall -Wextra -Wno-unused-parameter -Wno-misleading-indentation \
        -DRW_NULL -DLODEPNG_NO_COMPILE_CPP \
        -isystem "$REF" "$HERE/src/librw_dump.cpp" "$BUILD/null/librw_null.a" \
        -lm -o "$BIN/librw_dump"
    echo "[build] $BIN/librw_dump"
}

build_render() {
    local sdlinc sdllib
    if ! sdlinc="$(find_sdl2_include)"; then
        echo "error: SDL2 headers not found (need SDL.h). Set SDL2_INCLUDE=..." >&2
        return 1
    fi
    if ! sdllib="$(find_sdl2_lib)"; then
        echo "error: libSDL2-2.0.so.0 not found. Set SDL2_LIB=..." >&2
        return 1
    fi
    echo "[build] LIBRW_PLATFORM=GL3 (RW_GL3, LIBRW_SDL2) -> $BUILD/gl3"
    echo "[build] SDL2 include=$sdlinc lib=$sdllib"
    local obj="$BUILD/gl3/obj"
    rm -rf "$obj"; mkdir -p "$obj"
    while IFS= read -r f; do
        local o="$obj/$(echo "$f" | tr '/' '_').o"
        g++ -std=c++11 -O2 -DNDEBUG -DRW_GL3 -DLIBRW_SDL2 -DLODEPNG_NO_COMPILE_CPP \
            -isystem "$REF" -isystem "$sdlinc" -w -c "$REF/$f" -o "$o" || exit 1
    done < <(cd "$REF" && find src -name '*.cpp' | sort)
    gcc -std=c11 -O2 -DNDEBUG -DRW_GL3 -DLIBRW_SDL2 -isystem "$REF" -isystem "$sdlinc" -w \
        -c "$REF/src/gl/glad/glad.c" -o "$obj/glad.o" || exit 1
    ar rcs "$BUILD/gl3/librw_gl3.a" "$obj"/*.o
    g++ -std=c++11 -O2 -Wall -Wextra -Wno-unused-parameter \
        -DRW_GL3 -DLIBRW_SDL2 -DLODEPNG_NO_COMPILE_CPP \
        -isystem "$REF" -isystem "$sdlinc" "$HERE/src/render_capture.cpp" \
        "$BUILD/gl3/librw_gl3.a" "$sdllib" -ldl -lpthread -lm \
        -o "$BIN/render_capture"
    echo "[build] $BIN/render_capture"
}

mode="${1:-all}"
case "$mode" in
    dump) build_dump ;;
    render) build_render ;;
    all)
        build_dump
        if ! build_render; then
            echo "[build] GL3 renderer not built (missing headers/lib above); NULL parser oracle is ready." >&2
        fi
        ;;
    *) echo "usage: $0 [all|dump|render]" >&2; exit 2 ;;
esac
echo "[build] BUILD_DIR=$BUILD"
