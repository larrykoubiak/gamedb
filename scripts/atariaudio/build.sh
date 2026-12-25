#!/bin/sh
# Run in the source directory of AtariAudio c05942fb90723ad20df5eff523e8e2a76df27ea1
# with bind.cpp alongside src/ and Emscripten 4.0.21 on PATH.
# Only the SNDH player, the ST hardware and its CPU emulator are linked.
set -eu
em++ -Os -flto -DNDEBUG -std=c++17 -fno-exceptions -fno-rtti \
    -sEXPORTED_FUNCTIONS=_malloc,_free,_load,_first,_select_tune,_render,_skip \
    --no-entry -sSTANDALONE_WASM -sFILESYSTEM=0 -sINITIAL_MEMORY=16777216 \
    bind.cpp src/AtariAudioRenderer.cpp src/AtariMachine.cpp src/Blitter.cpp src/Mk68901.cpp \
    src/SndhRenderer.cpp src/SteDac.cpp src/timedb.cpp src/ym2149c.cpp src/external/ice_24.cpp src/external/Musashi/*.cpp -o sndh.wasm
