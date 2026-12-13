#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .cache

download() {
    local url="$1" path="$2" checksum="$3"
    if [[ -f "$path" ]] && echo "$checksum  $path" | sha256sum --check --status; then
        return
    fi
    curl --fail --location --silent --show-error --retry 2 --connect-timeout 15 \
        "$url" -o "$path.part"
    echo "$checksum  $path.part" | sha256sum --check
    mv "$path.part" "$path"
}

game="https://github.com/Anuken/Mindustry/releases/download/v160.8"
download "$game/Mindustry.jar" .cache/Mindustry.jar 6dd6da921d5021a84823456e05b477ee8de8511990d40de850b37dd0905152f2
download "$game/server-release.jar" .cache/server-release.jar faeaf247a8b622de940181a96cb21cb20692d3c3da4e8ac3f79cb4af5059aa6c

if [[ -n "${JDK_HOME:-}" ]]; then
    "$JDK_HOME/bin/javac" -version
elif [[ ! -x .cache/jdk/bin/javac ]] && ! javac -version 2>/dev/null | rg -q '^javac 17\.'; then
    if [[ "$(uname -s)/$(uname -m)" != "Linux/x86_64" ]]; then
        echo 'Set JDK_HOME to a JDK 17 installation for this platform.' >&2
        exit 1
    fi
    download https://cdn.azul.com/zulu/bin/zulu17.66.19-ca-jdk17.0.19-linux_x64.tar.gz \
        .cache/jdk.tar.gz ad319aabe659c18fa63fadb446026a7c7f5260f02a6159f51195735d20e7aa1c
    stage="$(mktemp -d .cache/jdk.XXXXXX)"
    trap 'rm -rf "$stage"' EXIT
    tar -xzf .cache/jdk.tar.gz -C "$stage" --strip-components=1
    mv -T "$stage" .cache/jdk
fi

exec bash scripts/build.sh
