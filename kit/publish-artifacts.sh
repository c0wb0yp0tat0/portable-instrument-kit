#!/usr/bin/env bash
# PUBLISH-ARTIFACTS — one release, one asset per architecture, named so a job can ask for its own.
#
#   bash kit/publish-artifacts.sh [tag]
#
# Assets are named llama-completion-<arch> and carry a .sha256 beside them, so a seat verifies the
# bytes it received before running them. The point of the naming is that no workflow has to know
# which host it is on beyond its own arch.
set -eu
TAG=${1:-local-model-v2}
REPO=c0wb0yp0tat0/hermes-agent
declare -A BUILDS=(
  [x86-64-v2]=/root/b-x64v2/bin/llama-completion
  [arm64]=/root/b-arm64/bin/llama-completion
  [armv7]=/root/b-armv7-scalar/bin/llama-completion
  [riscv64]=/root/b-rv64/bin/llama-completion
)
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
found=0
for arch in "${!BUILDS[@]}"; do
    src=${BUILDS[$arch]}
    if [ ! -f "$src" ]; then echo "skip $arch (not built)"; continue; fi
    cp "$src" "$STAGE/llama-completion-$arch"
    ( cd "$STAGE" && sha256sum "llama-completion-$arch" > "llama-completion-$arch.sha256" )
    printf '%-12s %s bytes  %s\n' "$arch" "$(stat -c%s "$src")" "$(cut -c1-16 "$STAGE/llama-completion-$arch.sha256")"
    found=$((found+1))
done
[ "$found" -gt 0 ] || { echo "nothing to publish"; exit 1; }
gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1 || \
    gh release create "$TAG" --repo "$REPO" --title "$TAG (per-architecture llama-completion)" \
        --notes "Static llama-completion per architecture, baseline flags: x86-64-v2, armv8-a, armv7 vfpv3-d16 (scalar), rv64gc (no V). Built with BUILD_SHARED_LIBS=OFF, GGML_OPENMP=OFF, tools on, app/ui/server/examples/tests off."
gh release upload "$TAG" "$STAGE"/* --repo "$REPO" --clobber
echo "published $found asset(s) to $TAG"
