#!/usr/bin/env bash
# SHIP-LOCAL-MODEL — put a prebuilt llama-cli + a GGUF on a seat and smoke-test it.
#
#   bash kit/ship-local-model.sh user@host [llama-cli] [model.gguf]
#
# The rig compiles; the seat only executes. Nothing is installed on the device, nothing needs root,
# and both artefacts are hash-verified ON THE SEAT before they are used — a truncated binary or a
# partial model is the class of defect that silently generates nothing.
set -eu
TARGET=${1:?usage: ship-local-model.sh user@host [llama-cli] [model.gguf]}
CLI=${2:-/root/build-armv7/bin/llama-cli}
MODEL=${3:-/root/models/SmolLM2-135M-Instruct-Q4_K_M.gguf}
HOST=${TARGET%%@*}

for f in "$CLI" "$MODEL"; do
    [ -f "$f" ] || { echo "MISSING LOCAL FILE: $f"; exit 2; }
done
CLI_SHA=$(sha256sum "$CLI" | cut -d' ' -f1)
MODEL_SHA=$(sha256sum "$MODEL" | cut -d' ' -f1)
echo "cli   $CLI_SHA  $(stat -c%s "$CLI") bytes"
echo "model $MODEL_SHA  $(stat -c%s "$MODEL") bytes"

sshpass -p "$HOST" ssh -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "$TARGET" \
    "mkdir -p ~/local-model"
sshpass -p "$HOST" scp -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    "$CLI" "$TARGET:~/local-model/llama-cli"
sshpass -p "$HOST" scp -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    "$MODEL" "$TARGET:~/local-model/model.gguf"

sshpass -p "$HOST" ssh -o ConnectTimeout=10 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "$TARGET" \
    "chmod +x ~/local-model/llama-cli
     [ \"\$(sha256sum ~/local-model/llama-cli | cut -d' ' -f1)\" = \"$CLI_SHA\" ] || { echo 'SEAT: cli sha mismatch'; exit 1; }
     [ \"\$(sha256sum ~/local-model/model.gguf | cut -d' ' -f1)\" = \"$MODEL_SHA\" ] || { echo 'SEAT: model sha mismatch'; exit 1; }
     echo 'SEAT: both artefacts verified'
     cd ~/local-model
     printf 'Reply with exactly: ACTION: none\n' | ./llama-cli -m model.gguf -n 24 -c 512 --temp 0 \
        --no-mmap --no-warmup --no-display-prompt -no-cnv 2>/dev/null | tail -3"
