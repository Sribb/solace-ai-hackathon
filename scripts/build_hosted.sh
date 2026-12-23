#!/usr/bin/env bash
# Assemble the public demo's backend (SOLACE_MODE=hosted) into a folder that
# `vercel deploy` can upload.
#
#   scripts/build_hosted.sh <models-dir> <output-dir>
#
# <models-dir> holds artifacts.pkl, conformal.pkl and lgbm_fold0..4.txt. The folds
# are 250 MB of text and Vercel's free plan takes a 100 MB upload, so they travel
# as .xz and services/triage_ml.py unpacks them in memory.
#
# Secrets are not in the bundle. Set these on the Vercel project:
#   SOLACE_MODE=hosted
#   SOLACE_CLINICIAN_AUTH_JSON={"JWT_SIGNING_KEY": "...", "DEMO_CLINICIANS": {...}}
set -euo pipefail

MODELS="${1:?models directory}"
OUT="${2:?output directory}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [ -e "$OUT" ] && [ ! -f "$OUT/.solace-hosted-build" ]; then
  echo "refusing to write into $OUT: it exists and this script did not make it" >&2
  exit 1
fi
mkdir -p "$OUT/models" "$OUT/native"
touch "$OUT/.solace-hosted-build"

# Tracked files only. An untracked .env or a scratch folder can never be uploaded.
(cd "$ROOT/backend" && git ls-files -- db lib routers services main.py) |
  rsync -a --delete-excluded --files-from=- "$ROOT/backend/" "$OUT/"
cp "$ROOT/hosted/index.py" "$ROOT/hosted/vercel.json" "$ROOT/hosted/requirements.txt" "$OUT/"
echo "3.12" > "$OUT/.python-version"

cp "$MODELS/artifacts.pkl" "$MODELS/conformal.pkl" "$OUT/models/"
for i in 0 1 2 3 4; do
  packed="$OUT/models/lgbm_fold$i.txt.xz"
  [ -s "$packed" ] || (xz -6 -T1 -c "$MODELS/lgbm_fold$i.txt" > "$packed.part" && mv "$packed.part" "$packed") &
done
wait

# scikit-learn's Linux wheel ships libgomp under a private name. Give a copy the
# name LightGBM asks for, so the library comes from a wheel we already pin.
if [ ! -s "$OUT/native/libgomp.so.1" ]; then
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  sk="$(grep '^scikit-learn==' "$ROOT/hosted/requirements.txt")"
  uv pip install -q --target "$tmp" --no-deps --only-binary :all: \
    --python-platform x86_64-manylinux_2_28 --python-version 3.12 "$sk"
  cp "$tmp"/scikit_learn.libs/libgomp-*.so.1.0.0 "$OUT/native/libgomp.so.1"
  uvx -q patchelf --set-soname libgomp.so.1 "$OUT/native/libgomp.so.1"
fi

du -sh "$OUT" | cut -f1
