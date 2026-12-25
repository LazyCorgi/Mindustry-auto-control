#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
name="${1:?run name required}"
[[ "$name" =~ ^[A-Za-z0-9_-]+$ ]] || exit 2
bash scripts/bootstrap.sh
mkdir -p runs
mkdir "runs/$name"
dest="runs/$name/code"
mkdir -p "$dest"/{build,.cache}
cp -r game_bridge flight "$dest/"
cp build/autocontrol.jar "$dest/build/"
ln -s "$PWD/.cache/server-release.jar" "$dest/.cache/"
if [[ -d .cache/jdk ]]; then ln -s "$PWD/.cache/jdk" "$dest/.cache/"; fi
cd "$dest"
sha256sum build/* flight/*.py game_bridge/*.py .cache/server-release.jar > ../sha256sum
