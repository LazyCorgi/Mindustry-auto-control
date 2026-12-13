#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
jdk="${JDK_HOME:-$PWD/.cache/jdk}"
if [[ ! -x "$jdk/bin/javac" ]]; then
    javac_path="$(command -v javac)" || { echo 'JDK 17 is required. Run scripts/bootstrap.sh.' >&2; exit 1; }
    jdk="$(dirname "$(dirname "$(readlink -f "$javac_path")")")"
fi
mkdir -p build/classes
"$jdk/bin/javac" --release 17 -cp .cache/Mindustry.jar:.cache/server-release.jar -d build/classes game/src/autocontrol/*.java
"$jdk/bin/jar" --create --file build/autocontrol.jar -C build/classes autocontrol -C game mod.json
