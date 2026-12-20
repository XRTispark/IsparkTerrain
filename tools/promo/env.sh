#!/usr/bin/env bash
# Shared Linux/cloud environment for the promo capture pipeline.
# Source from other scripts:
#   . "$(dirname "$0")/env.sh"
#
# Resolves the repo root, JDK 21, Python 3, ffmpeg/ffprobe, xvfb-run and the
# Loom run directories. The Windows PowerShell flow in env.ps1 is unchanged.

if [[ -n "${BASH_SOURCE[0]:-}" ]]; then
    _PROMO_ENV_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
else
    _PROMO_ENV_DIR="$PWD/tools/promo"
fi

REPO_ROOT="$(cd "$_PROMO_ENV_DIR/../.." && pwd)"
PROMO_ROOT="$REPO_ROOT/promo"
RUN_CLIENT_ROOT="$REPO_ROOT/run-client"
RUN_SERVER_ROOT="$REPO_ROOT/run-server"
TOOL_ROOT="$REPO_ROOT/toolchain"
GRADLEW="$REPO_ROOT/gradlew"
GRADLE_ARGS=(--no-daemon --console=plain)

promo_java_major() {
    local java_bin="$1" line
    line="$("$java_bin" -version 2>&1 | head -n 1 || true)"
    if [[ "$line" =~ \"([0-9]+) ]]; then
        echo "${BASH_REMATCH[1]}"
    elif [[ "$line" =~ ([0-9]+)\. ]]; then
        echo "${BASH_REMATCH[1]}"
    else
        echo "0"
    fi
}

promo_resolve_java_home() {
    local candidate java_bin major
    local -a candidates=()

    [[ -n "${JAVA_HOME:-}" ]] && candidates+=("$JAVA_HOME")
    candidates+=("$TOOL_ROOT/java-runtime-delta")

    if [[ -d "$HOME/.local/share/mise/installs/java" ]]; then
        for candidate in "$HOME"/.local/share/mise/installs/java/21*; do
            [[ -d "$candidate" ]] && candidates+=("$candidate")
        done
    fi
    for candidate in /usr/lib/jvm/java-21-* /usr/lib/jvm/temurin-21-*; do
        [[ -d "$candidate" ]] && candidates+=("$candidate")
    done

    java_bin="$(command -v java 2>/dev/null || true)"
    if [[ -n "$java_bin" ]]; then
        candidate="$(readlink -f "$java_bin" 2>/dev/null || echo "$java_bin")"
        candidate="$(cd "$(dirname "$candidate")/.." && pwd)"
        candidates+=("$candidate")
    fi

    for candidate in "${candidates[@]}"; do
        [[ -x "$candidate/bin/java" ]] || continue
        major="$(promo_java_major "$candidate/bin/java")"
        if [[ "$major" == "21" ]]; then
            echo "$candidate"
            return 0
        fi
    done
    return 1
}

PROMO_JAVA_HOME="$(promo_resolve_java_home || true)"
if [[ -n "$PROMO_JAVA_HOME" ]]; then
    export JAVA_HOME="$PROMO_JAVA_HOME"
    export PATH="$JAVA_HOME/bin:$PATH"
fi

promo_resolve_bin() {
    local value="$1"
    if [[ -z "$value" ]]; then
        return 0
    fi
    if [[ "$value" == */* ]]; then
        printf '%s' "$value"
    else
        command -v "$value" 2>/dev/null || true
    fi
}

PYTHON_BIN="$(promo_resolve_bin "${PYTHON:-python3}")"
FFMPEG_BIN="$(promo_resolve_bin "${FFMPEG:-ffmpeg}")"
FFPROBE_BIN="$(promo_resolve_bin "${FFPROBE:-}")"
if [[ -z "$FFPROBE_BIN" ]]; then
    if [[ -n "$FFMPEG_BIN" && -x "$(dirname "$FFMPEG_BIN")/ffprobe" ]]; then
        FFPROBE_BIN="$(dirname "$FFMPEG_BIN")/ffprobe"
    else
        FFPROBE_BIN="$(command -v ffprobe 2>/dev/null || true)"
    fi
fi
XVFB_RUN_BIN="$(promo_resolve_bin "${XVFB_RUN:-xvfb-run}")"
CURL_BIN="$(promo_resolve_bin "${CURL:-curl}")"

promo_require_cmd() {
    local value="$1" label="$2" hint="${3:-}"
    if [[ -z "$value" || ! -x "$value" ]]; then
        echo "ERROR: missing $label${hint:+ ($hint)}" >&2
        return 1
    fi
    return 0
}

promo_require_java21() {
    if [[ -z "$PROMO_JAVA_HOME" ]]; then
        local line="not found"
        if command -v java >/dev/null 2>&1; then
            line="$(java -version 2>&1 | head -n 1)"
        fi
        echo "ERROR: JDK 21 not found (found: $line); set JAVA_HOME to a JDK 21 installation" >&2
        return 1
    fi
    return 0
}
