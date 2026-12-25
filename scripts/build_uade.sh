#!/bin/sh
# Build the isolated replay helper and its Amiga players, without audio devices.
set -eu
prefix=${1:-/opt/uade}
source=$(realpath gamedb/vgm/uade_decode.c)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
fetch() {
    curl -fsSL --retry 3 "$1" -o source.tar.bz2
    echo "$2  source.tar.bz2" | sha256sum -c -
    tar xjf source.tar.bz2
}
fetch https://gitlab.com/hors/libzakalwe/-/archive/v1.0.0/libzakalwe-v1.0.0.tar.bz2 \
    cb503c557b04f34069654083963a056deb85a6dea25ba4b69aaaa2bbf7290a98
fetch https://gitlab.com/heikkiorsila/bencodetools/-/archive/v1.0.1/bencodetools-v1.0.1.tar.bz2 \
    e41ae682525cf335b5f5ec0ba9b954abfe7b448e8ed13e2aa2a44e49fce2ca12
fetch https://zakalwe.fi/uade/uade3/uade-3.05.tar.bz2 \
    1a2dd9fdf8cf47c4587dcc09df16f1bb49374a9e7f8f53cdb4816d50c87e4f4c

export PKG_CONFIG_PATH="$prefix/lib/pkgconfig" LD_LIBRARY_PATH="$prefix/lib"
mkdir -p "$prefix/lib"
(cd libzakalwe-v1.0.0 && ./configure --prefix="$prefix" && make install PREFIX="$prefix" CC=gcc)
(cd bencodetools-v1.0.1 && ./configure --prefix="$prefix" --without-python && make -j4 && make install)
(cd uade-3.05 && ./configure --prefix="$prefix" --libzakalwe-prefix="$prefix" \
    --without-uade123 --without-uadesimple --without-uadefs --without-write-audio --no-debug \
    && make -j4 && make install)
gcc -O2 -Wall -I"$prefix/include" "$source" -L"$prefix/lib" -luade -lbencodetools -lzakalwe -lm -o "$prefix/bin/gamedb-uade"
