#!/usr/bin/env bash
# WASM-PROVISION — runs ON the seat. Puts a real WASI runtime there, and says which one it got.
#
#   bash wasm-provision.sh            # prints the runtime path on stdout
#
# Order of preference is the method's own: WasmEdge where the platform supports it, wasm3 as the
# fallback that exists everywhere we have a compiler or a build. The script never fails the session
# for a missing download; it reports what it could not do so the caller can decide.
#
# Platform support, as of 0.18.1:
#   Linux   official installer script          -> ~/.wasmedge/bin/wasmedge
#   Darwin  WasmEdge-*-darwin_<arch>.tar.gz    -> ~/.wasmedge/bin/wasmedge
#   Windows WasmEdge-*-windows-msvc.zip        -> <dir>/wasmedge.exe
set -u
: "${HOME:=$(getent passwd "$(id -u)" 2>/dev/null | cut -d: -f6)}"; : "${HOME:=/root}"
VER=${WASMEDGE_VERSION:-0.18.1}
REL="https://github.com/WasmEdge/WasmEdge/releases/download/$VER"
ROOT="${1:-$PWD/.wasm-rt}"
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$ROOT" 2>/dev/null

have() { [ -x "$1" ] && "$1" --version >/dev/null 2>&1; }

# already installed?
for cand in "$HOME/.wasmedge/bin/wasmedge" "$HOME/.wasmedge/bin/wasmedge.exe"; do
    if have "$cand"; then echo "$cand"; exit 0; fi
done

OS=$(uname -s 2>/dev/null || echo unknown)
ARCH=$(uname -m 2>/dev/null || echo unknown)

case "$OS" in
  Linux)
    # the official installer understands -p (install dir) and --no-modify-shell-profile
    if command -v curl >/dev/null 2>&1; then
        curl -sSfL https://raw.githubusercontent.com/WasmEdge/WasmEdge/master/utils/install.sh \
          | bash -s -- --version "$VER" -p "$HOME/.wasmedge" --no-modify-shell-profile >/dev/null 2>&1
        have "$HOME/.wasmedge/bin/wasmedge" && { echo "$HOME/.wasmedge/bin/wasmedge"; exit 0; }
    fi
    ;;
  Darwin)
    case "$ARCH" in
      arm64|aarch64) A=arm64 ;;
      *)             A=x86_64 ;;
    esac
    if command -v curl >/dev/null 2>&1 && command -v tar >/dev/null 2>&1; then
        curl -sSfL "$REL/WasmEdge-$VER-darwin_$A.tar.gz" | tar xz -C "$ROOT" >/dev/null 2>&1
        WE=$(find "$ROOT" -name wasmedge -type f 2>/dev/null | head -1)
        if [ -n "$WE" ]; then
            chmod +x "$WE" 2>/dev/null
            # a zip-extracted wasmedge.exe needs the MSVC runtime beside it; if it will not run, say so
            # rather than letting it fail the case table and look like a scorer disagreement.
            if have "$WE"; then echo "$WE"; exit 0; fi
            echo "WASM-PROVISION: wasmedge.exe will not run (likely missing msvcp140/vcruntime140)" >&2
        fi
    fi
    ;;
  MINGW*|MSYS*|CYGWIN*)
    if command -v curl >/dev/null 2>&1 && command -v unzip >/dev/null 2>&1; then
        curl -sSfL -o "$ROOT/we.zip" "$REL/WasmEdge-$VER-windows-msvc.zip" >/dev/null 2>&1 &&
        unzip -q -o "$ROOT/we.zip" -d "$ROOT/wasmedge" >/dev/null 2>&1
        WE=$(find "$ROOT/wasmedge" -name 'wasmedge.exe' 2>/dev/null | head -1)
        if [ -n "$WE" ]; then
            chmod +x "$WE" 2>/dev/null
            # a zip-extracted wasmedge.exe needs the MSVC runtime beside it; if it will not run, say so
            # rather than letting it fail the case table and look like a scorer disagreement.
            if have "$WE"; then echo "$WE"; exit 0; fi
            echo "WASM-PROVISION: wasmedge.exe will not run (likely missing msvcp140/vcruntime140)" >&2
        fi
    fi
    ;;
esac

# Node ships WASI in core: a machine with Node and nothing else can still run the instrument, and a
# browser reaches the same place through a WASI shim. This is the fallback that covers environments
# no native runtime is built for.
if command -v node >/dev/null 2>&1; then
    for cand in "$HERE/wasm/wasirun-node" "$PWD/kit/wasm/wasirun-node"; do
        [ -x "$cand" ] && { echo "$cand"; exit 0; }
    done
fi

# fall back to the wasm3 build shipped with the kit, if it is here
for cand in "$ROOT"/wasm3-* "$ROOT"/wasm3 "$ROOT"/wasm3.exe; do
    [ -f "$cand" ] || continue
    chmod +x "$cand" 2>/dev/null
    if have "$cand"; then echo "$cand"; exit 0; fi
done

echo "WASM-PROVISION: no runtime could be provisioned on $OS/$ARCH" >&2
exit 1
