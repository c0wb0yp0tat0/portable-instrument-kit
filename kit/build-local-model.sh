#!/usr/bin/env bash
# BUILD-LOCAL-MODEL — put a real (if tiny) instruct model on a seat, offline.
#
#   bash kit/build-local-model.sh                 # SmolLM2-135M-Instruct Q4_K_M
#   MODEL_URL=... MODEL_FILE=... bash kit/build-local-model.sh
#
# Why this shape: on armv7/riscv64 the vector units are either absent or a DRAFT extension
# (T-Head C906 implements RVV 0.7.1; standard vector code SIGILLs). So the build is scalar-forced
# and the runtime disables mmap/warmup/repacking — the same recipe that gets a transformer running
# inside iSH on an iPhone with every SIMD path disabled.
#
# Requires: gcc/g++, make, cmake, curl. No root: everything lands under $HOME.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$HERE")
WORK="${LOCAL_MODEL_DIR:-$HOME/models}"
BUILD="${LLAMA_BUILD_DIR:-$HOME/llama.cpp}"
MODEL_URL="${MODEL_URL:-https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/resolve/main/SmolLM2-135M-Instruct-Q4_K_M.gguf}"
MODEL_FILE="${MODEL_FILE:-SmolLM2-135M-Instruct-Q4_K_M.gguf}"
THREADS=$(nproc 2>/dev/null || echo 1)

say() { printf '%s\n' "$*"; }
for t in gcc g++ make cmake curl; do
    command -v "$t" >/dev/null 2>&1 || { say "MISSING TOOL: $t — install it first (this script never uses root)"; exit 2; }
done

mkdir -p "$WORK"
if [ ! -f "$WORK/$MODEL_FILE" ]; then
    say "== fetching $MODEL_FILE"
    curl -fL --retry 3 -o "$WORK/$MODEL_FILE.part" "$MODEL_URL"
    # a truncated download parses as a config of dimension 1 and generates nothing, silently
    got=$(stat -c%s "$WORK/$MODEL_FILE.part" 2>/dev/null || stat -f%z "$WORK/$MODEL_FILE.part")
    want=$(curl -sIL "$MODEL_URL" | awk 'tolower($1)=="content-length:"{v=$2} END{gsub(/\r/,"",v); print v}')
    [ -n "$want" ] && [ "$got" != "$want" ] && { say "FATAL: truncated download ($got of $want bytes)"; rm -f "$WORK/$MODEL_FILE.part"; exit 1; }
    mv "$WORK/$MODEL_FILE.part" "$WORK/$MODEL_FILE"
fi
say "model: $WORK/$MODEL_FILE ($(stat -c%s "$WORK/$MODEL_FILE" 2>/dev/null || stat -f%z "$WORK/$MODEL_FILE") bytes)"

if [ ! -x "$BUILD/build/bin/llama-cli" ]; then
    say "== building llama.cpp (scalar-forced, -j$THREADS)"
    [ -d "$BUILD" ] || git clone --depth 1 https://github.com/ggml-org/llama.cpp "$BUILD"
    cmake -S "$BUILD" -B "$BUILD/build" \
        -DCMAKE_BUILD_TYPE=Release \
        -DGGML_NATIVE=OFF \
        -DGGML_CPU_ALL_VARIANTS=OFF \
        -DGGML_OPENMP=OFF \
        -DLLAMA_CURL=OFF >/dev/null
    cmake --build "$BUILD/build" --target llama-cli -j "$THREADS"
fi

say "== smoke test (no mmap, no warmup, no repack)"
printf 'Reply with exactly: ACTION: none\n' | "$BUILD/build/bin/llama-cli" \
    -m "$WORK/$MODEL_FILE" -t "$THREADS" -n 24 -c 512 --temp 0 \
    --no-mmap --no-warmup --no-display-prompt 2>/dev/null | tail -3

say "READY: LLAMA_CLI=$BUILD/build/bin/llama-cli MODEL=$WORK/$MODEL_FILE"
