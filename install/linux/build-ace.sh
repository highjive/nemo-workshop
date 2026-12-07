#!/bin/sh
# Build the Composer's engine (acestep.cpp: ace-lm, ace-synth) for NemoIso, pinned:
# the Linux counterpart of install/acestep/build-ace.cmd. The project publishes no
# Linux build, so it is built here, as build-sd.sh builds sd-cli.
#
#   build-ace.sh [PREFIX]      installs PREFIX/acestep/bin (/opt/nemo)
#
# The commit and its ggml submodule's are nemo/composer.py's ENGINE_COMMIT and
# GGML_COMMIT (a test holds the files together); each is checked after the clone.
# threads.patch (install/acestep, or beside this script in the image) lets Nemo
# set the thread count (ACE_THREADS): the engine's own choice is half the logical
# CPUs, one thread on the AH531's two-core Pentium.
#
# Unlike build-llama.sh and build-sd.sh this does not switch every newer
# instruction off: GGML_CPU_ALL_VARIANTS builds one libggml-cpu-*.so per CPU
# generation and GGML_BACKEND_DL loads the best one the CPU has when it runs
# (sse42 on the B960, haswell/alderlake on the desktop). The common parts are
# built with GGML_NATIVE=OFF, so they hold nothing newer than the oldest variant.
# The start check below runs on the build machine; on a CPU without AVX it is
# checked under QEMU (tests/test_composer.py names how).
set -eu

# D313: one compile job per 2 GB free, never more than the cores: a job per core
# on 12 cores in WSL's 8 GB was killed for memory building sd-cli.
JOBS="${NEMO_JOBS:-$(awk -v n="$(nproc)" '/MemAvailable/ { j = int($2 / 2097152); if (j < 1) j = 1; if (j > n) j = n; print j }' /proc/meminfo)}"

COMMIT="973517be024ff8b6bbd50e0adc9e308ab2ed71b3"
GGML="ef4555b7aede4467a5de803b103615e0a5f30dd8"
PREFIX="/opt/nemo"
for arg in "$@"; do
    case "$arg" in
        -*) echo "unknown option $arg" >&2; exit 2 ;;
        *) PREFIX="$arg" ;;
    esac
done
HERE="$(cd "$(dirname "$0")" && pwd)"
PATCH=""
for p in "$HERE/threads.patch" "$HERE/../acestep/threads.patch" "$HERE/install/acestep/threads.patch"; do
    [ -f "$p" ] && PATCH="$p" && break
done
if [ -z "$PATCH" ]; then
    echo "threads.patch not found beside $0 or in ../acestep" >&2
    exit 1
fi

SRC="${NEMO_BUILD_DIR:-/var/tmp/nemo-acestep}"
rm -rf "$SRC"
git clone --quiet https://github.com/ServeurpersoCom/acestep.cpp "$SRC"
git -C "$SRC" checkout --quiet "$COMMIT"
git -C "$SRC" submodule update --init --quiet ggml
got="$(git -C "$SRC/ggml" rev-parse HEAD)"
if [ "$got" != "$GGML" ]; then
    echo "ggml is $got, not the pinned $GGML: not building it" >&2
    exit 1
fi
git -C "$SRC" apply "$PATCH"

# The programs find libggml*.so in their own folder ($ORIGIN): left to itself
# cmake points them at the build folder, which is deleted below.
cmake -S "$SRC" -B "$SRC/build" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_BUILD_RPATH='$ORIGIN' -DCMAKE_INSTALL_RPATH='$ORIGIN' \
    -DGGML_NATIVE=OFF -DGGML_CPU_ALL_VARIANTS=ON -DGGML_BACKEND_DL=ON
cmake --build "$SRC/build" -j "$JOBS"

OUT="$PREFIX/acestep/bin"
install -d "$OUT"
install -m 0755 "$SRC/build/ace-lm" "$SRC/build/ace-synth" "$OUT/"
# The ggml libraries: libggml*.so beside the programs (they look there first).
find "$SRC/build" -name 'libggml*.so*' -exec cp -P {} "$OUT/" \;
echo "$COMMIT" > "$OUT/build.txt"
rm -rf "$SRC"

# A binary that does not start is not installed quietly (--help exits 1). Run
# after the build folder is gone, so it proves the installed files stand alone.
for prog in ace-lm ace-synth; do
    if ! "$OUT/$prog" --help 2>&1 | grep -q Usage; then
        echo "$prog was built but does not start here" >&2
        exit 1
    fi
done
echo "acestep.cpp $COMMIT installed in $OUT"
