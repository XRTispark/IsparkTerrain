#!/usr/bin/env bash
# Run one capture pass on a Linux/cloud GPU host under Xvfb.
#
#   bash tools/promo/run-pass.sh --pass 16x9
#   bash tools/promo/run-pass.sh --pass still16x9 --vanilla
#   bash tools/promo/run-pass.sh --pass 9x16 --local --skip-build
#   bash tools/promo/run-pass.sh --pass 16x9 --server 127.0.0.1:25565
#
# --server skips the local dev server and joins an already-running one (for the
# split cloud-server / local-GPU-client setup). Outputs still land in the local
# promo/clips/<pass>/ and promo/stills/<pass>/.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/env.sh"

PASS="16x9"
SHOTS_FILE=""
VANILLA=0
LOCAL=0
SKIP_BUILD=0
TIMEOUT_MIN=120
REMOTE_SERVER=""
RCON_HOST="${PROMO_RCON_HOST:-}"
RCON_PORT="${PROMO_RCON_PORT:-25575}"
RCON_PASSWORD="${PROMO_RCON_PASSWORD:-promo}"

usage() {
    cat <<'EOF'
Usage: bash tools/promo/run-pass.sh [options]

Options:
  --pass NAME         16x9 | 9x16 | still16x9 | still9x16 (default: 16x9)
  --shots PATH        Shot list path (default: promo/shots.json)
  --vanilla           Force the vanilla renderer even when Iris is installed
  --local             Use the copied singleplayer world instead of a dev server
  --server HOST:PORT  Join an already-running server (skip starting one)
  --rcon-host HOST    RCON host for --server mode (default: host from --server)
  --rcon-port PORT    RCON port (default: 25575)
  --rcon-password PW  RCON password (default: promo)
  --skip-build        Skip the Gradle build before capture
  --timeout MINUTES   Capture timeout (default: 120)
  --help              Show this help
EOF
}

die() {
    echo "ERROR: $*" >&2
    exit 1
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --pass)
            [[ $# -ge 2 ]] || die "--pass needs a value"
            PASS="$2"
            shift 2
            ;;
        --shots)
            [[ $# -ge 2 ]] || die "--shots needs a value"
            SHOTS_FILE="$2"
            shift 2
            ;;
        --vanilla)
            VANILLA=1
            shift
            ;;
        --local)
            LOCAL=1
            shift
            ;;
        --server)
            [[ $# -ge 2 ]] || die "--server needs a value"
            REMOTE_SERVER="$2"
            shift 2
            ;;
        --rcon-host)
            [[ $# -ge 2 ]] || die "--rcon-host needs a value"
            RCON_HOST="$2"
            shift 2
            ;;
        --rcon-port)
            [[ $# -ge 2 ]] || die "--rcon-port needs a value"
            RCON_PORT="$2"
            shift 2
            ;;
        --rcon-password)
            [[ $# -ge 2 ]] || die "--rcon-password needs a value"
            RCON_PASSWORD="$2"
            shift 2
            ;;
        --skip-build)
            SKIP_BUILD=1
            shift
            ;;
        --timeout)
            [[ $# -ge 2 ]] || die "--timeout needs a value"
            TIMEOUT_MIN="$2"
            shift 2
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        *)
            echo "ERROR: unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

case "$PASS" in
    16x9|9x16|still16x9|still9x16) ;;
    *) die "unknown pass '$PASS' (expected 16x9, 9x16, still16x9 or still9x16)" ;;
esac
if ! [[ "$TIMEOUT_MIN" =~ ^[0-9]+$ ]] || [[ "$TIMEOUT_MIN" -le 0 ]]; then
    die "--timeout must be a positive integer (minutes)"
fi
if [[ "$LOCAL" -eq 1 && -n "$REMOTE_SERVER" ]]; then
    die "--local cannot be combined with --server"
fi
if [[ -n "$REMOTE_SERVER" && ! "$REMOTE_SERVER" =~ ^.+:[0-9]+$ ]]; then
    die "--server must be HOST:PORT"
fi
if ! [[ "$RCON_PORT" =~ ^[0-9]+$ ]] || [[ "$RCON_PORT" -lt 1 || "$RCON_PORT" -gt 65535 ]]; then
    die "--rcon-port must be an integer between 1 and 65535"
fi
if [[ -z "$RCON_HOST" ]]; then
    if [[ -n "$REMOTE_SERVER" ]]; then
        RCON_HOST="${REMOTE_SERVER%:*}"
        RCON_HOST="${RCON_HOST#[}"
        RCON_HOST="${RCON_HOST%]}"
    else
        RCON_HOST="127.0.0.1"
    fi
fi

if [[ -z "$SHOTS_FILE" ]]; then
    SHOTS_FILE="$PROMO_ROOT/shots.json"
elif [[ "$SHOTS_FILE" != /* ]]; then
    SHOTS_FILE="$REPO_ROOT/$SHOTS_FILE"
fi
[[ -f "$SHOTS_FILE" ]] || die "shot list not found: $SHOTS_FILE"

promo_require_java21 || exit 1
promo_require_cmd "$PYTHON_BIN" "python3" "install Python 3" || exit 1
promo_require_cmd "$FFMPEG_BIN" "ffmpeg" "apt-get install -y ffmpeg" || exit 1
promo_require_cmd "$XVFB_RUN_BIN" "xvfb-run" "apt-get install -y xvfb" || exit 1
[[ -f "$GRADLEW" ]] || die "missing Gradle wrapper: $GRADLEW"
for tool in flock setsid; do
    command -v "$tool" >/dev/null 2>&1 || die "missing required tool: $tool"
done

RUN_SHOTS="$RUN_CLIENT_ROOT/promo-shots.json"
DONE_FLAG="$PROMO_ROOT/capture/done.flag"
READY_FLAG="$RUN_CLIENT_ROOT/promo-ready.flag"
SERVER_LOG="$RUN_SERVER_ROOT/logs/latest.log"
CLIENT_LOG="$RUN_CLIENT_ROOT/logs/latest.log"
SERVER_OUT="$RUN_SERVER_ROOT/logs/promo-server.out"
CLIENT_OUT="$RUN_CLIENT_ROOT/logs/promo-client.out"

mkdir -p "$REPO_ROOT/.tmp" "$RUN_CLIENT_ROOT/logs" "$RUN_SERVER_ROOT/logs" "$PROMO_ROOT/capture"

# Two passes share the dev server port and each kills its own process group.
# Use an atomic flock so concurrent runs cannot silently kill each other.
exec 9>"$REPO_ROOT/.tmp/run-pass.lock"
if ! flock -n 9; then
    die "another run-pass.sh is already running (lock: $REPO_ROOT/.tmp/run-pass.lock)"
fi

screen_info="$("$PYTHON_BIN" - "$SHOTS_FILE" "$PASS" <<'PY'
import json
import sys

data = json.load(open(sys.argv[1], encoding="utf-8-sig"))
passes = data.get("passes") or {}
item = passes.get(sys.argv[2])
if not item:
    raise SystemExit(f"pass {sys.argv[2]!r} missing from {sys.argv[1]}")
print(int(item["width"]), int(item["height"]))
PY
)" || die "cannot read pass '$PASS' from $SHOTS_FILE"
read -r SCREEN_W SCREEN_H <<< "$screen_info"
[[ "$SCREEN_W" =~ ^[0-9]+$ && "$SCREEN_H" =~ ^[0-9]+$ ]] || die "invalid pass dimensions in $SHOTS_FILE"

cp -f "$SHOTS_FILE" "$RUN_SHOTS" || die "cannot copy shot list to $RUN_SHOTS"
rm -f "$DONE_FLAG" "$READY_FLAG" "$SERVER_LOG" "$CLIENT_LOG" "$SERVER_OUT" "$CLIENT_OUT"

PROPS=(
    "-Dissparkterrain.capture=promo-shots.json"
    "-Dissparkterrain.capture.out=../promo"
    "-Dissparkterrain.capture.pass=$PASS"
)
if [[ "$LOCAL" -eq 1 ]]; then
    PROPS+=("-Dissparkterrain.capture.world=promo")
else
    PROPS+=("-Dissparkterrain.capture.server=${REMOTE_SERVER:-127.0.0.1:25565}")
fi
if [[ "$VANILLA" -eq 1 ]]; then
    PROPS+=("-Dissparkterrain.capture.vanilla=true")
fi
JAVA_PROPS="${PROPS[*]}"

CLIENT_PID=""
SERVER_PID=""

stop_group() {
    local pid="$1" sig="$2"
    [[ -n "$pid" ]] || return 0
    kill "-$sig" -- "-$pid" 2>/dev/null || kill "-$sig" "$pid" 2>/dev/null || true
}

cleanup() {
    local status=$?
    trap - EXIT INT TERM
    if [[ -n "$CLIENT_PID" || -n "$SERVER_PID" ]]; then
        echo "stopping capture processes..."
        stop_group "$CLIENT_PID" TERM
        stop_group "$SERVER_PID" TERM
        sleep 2
        stop_group "$CLIENT_PID" KILL
        stop_group "$SERVER_PID" KILL
        [[ -n "$CLIENT_PID" ]] && wait "$CLIENT_PID" 2>/dev/null || true
        [[ -n "$SERVER_PID" ]] && wait "$SERVER_PID" 2>/dev/null || true
    fi
    exit "$status"
}
trap cleanup EXIT INT TERM

if [[ "$SKIP_BUILD" -ne 1 ]]; then
    echo "building..."
    (cd "$REPO_ROOT" && sh "$GRADLEW" build --no-daemon --console=plain) || die "gradle build failed"
fi

start_server() {
    echo "starting dev server..."
    (
        cd "$REPO_ROOT"
        exec setsid sh "$GRADLEW" runServer --no-daemon --console=plain
    ) >"$SERVER_OUT" 2>&1 &
    SERVER_PID=$!
}

start_client() {
    echo "starting client under Xvfb (${SCREEN_W}x${SCREEN_H})..."
    (
        cd "$REPO_ROOT"
        export PATH="$(dirname "$FFMPEG_BIN"):$PATH"
        export JAVA_TOOL_OPTIONS="$JAVA_PROPS"
        exec setsid "$XVFB_RUN_BIN" -a -s "-screen 0 ${SCREEN_W}x${SCREEN_H}x24 +extension GLX +render -noreset" \
            sh "$GRADLEW" runClient --no-daemon --console=plain
    ) >"$CLIENT_OUT" 2>&1 &
    CLIENT_PID=$!
}

rcon_port_open() {
    "$PYTHON_BIN" - "$RCON_HOST" "$RCON_PORT" <<'PY'
import socket
import sys

sock = socket.socket()
sock.settimeout(1.0)
try:
    sock.connect((sys.argv[1], int(sys.argv[2])))
except OSError:
    sys.exit(1)
finally:
    sock.close()
PY
}

wait_for_server() {
    local deadline=$((SECONDS + 300))
    while (( SECONDS < deadline )); do
        if [[ -f "$SERVER_LOG" ]] && grep -q 'Done (' "$SERVER_LOG" && rcon_port_open; then
            echo "server ready"
            return 0
        fi
        if [[ -n "$SERVER_PID" ]] && ! kill -0 "$SERVER_PID" 2>/dev/null; then
            echo "ERROR: server process exited before becoming ready" >&2
            return 1
        fi
        sleep 3
    done
    echo "ERROR: server did not reach Done ( within 300s" >&2
    return 1
}

wait_for_player() {
    local deadline=$((SECONDS + 300)) line player
    while (( SECONDS < deadline )); do
        if [[ -f "$SERVER_LOG" ]]; then
            line="$(grep -Eo '[A-Za-z0-9_]+ joined the game' "$SERVER_LOG" 2>/dev/null | tail -n 1 || true)"
            if [[ -n "$line" ]]; then
                player="${line%% *}"
                echo "$player"
                return 0
            fi
        fi
        if [[ -n "$CLIENT_PID" ]] && ! kill -0 "$CLIENT_PID" 2>/dev/null; then
            echo "ERROR: client process exited before joining the server" >&2
            return 1
        fi
        sleep 2
    done
    echo "ERROR: no player joined the server within 300s" >&2
    return 1
}

remote_player_list() {
    "$PYTHON_BIN" "$REPO_ROOT/tools/promo/rcon.py" \
        --host "$RCON_HOST" --port "$RCON_PORT" --password "$RCON_PASSWORD" \
        --raw "list" 2>/dev/null || true
}

wait_for_remote_player() {
    local deadline=$((SECONDS + 300)) output player
    while (( SECONDS < deadline )); do
        output="$(remote_player_list)"
        player="$(printf '%s\n' "$output" | sed -n 's/.*online: *//p' | tr -d '\r' | awk '{print $1}')"
        if [[ -n "$player" ]]; then
            echo "$player"
            return 0
        fi
        if [[ -n "$CLIENT_PID" ]] && ! kill -0 "$CLIENT_PID" 2>/dev/null; then
            echo "ERROR: client process exited before joining the remote server" >&2
            return 1
        fi
        sleep 2
    done
    echo "ERROR: no player joined the remote server within 300s" >&2
    return 1
}

grant_operator() {
    local player="$1"
    echo "granting operator to $player (rcon ${RCON_HOST}:${RCON_PORT})"
    "$PYTHON_BIN" "$REPO_ROOT/tools/promo/rcon.py" \
        --host "$RCON_HOST" --port "$RCON_PORT" --password "$RCON_PASSWORD" \
        "op $player" \
        "gamemode spectator $player" \
        'gamerule doDaylightCycle false' \
        'gamerule doWeatherCycle false' \
        'gamerule doMobSpawning false' \
        'gamerule randomTickSpeed 0' \
        'gamerule doFireTick false' \
        'gamerule sendCommandFeedback false' \
        'weather clear' \
        'time set 0' || echo "WARN: some RCON commands failed" >&2
}

wait_for_done() {
    local deadline=$((SECONDS + TIMEOUT_MIN * 60))
    while (( SECONDS < deadline )); do
        if [[ -f "$DONE_FLAG" ]]; then
            echo "capture finished: $DONE_FLAG"
            return 0
        fi
        if [[ -n "$CLIENT_PID" ]] && ! kill -0 "$CLIENT_PID" 2>/dev/null; then
            echo "ERROR: client process exited before writing done.flag" >&2
            return 1
        fi
        sleep 3
    done
    echo "ERROR: capture timed out after ${TIMEOUT_MIN} minutes" >&2
    return 1
}

show_logs() {
    if [[ -z "$REMOTE_SERVER" ]]; then
        echo "--- server log ($SERVER_LOG) ---" >&2
        [[ -f "$SERVER_LOG" ]] && tail -n 30 "$SERVER_LOG" >&2 || true
    fi
    echo "--- client log ($CLIENT_LOG) ---" >&2
    [[ -f "$CLIENT_LOG" ]] && tail -n 30 "$CLIENT_LOG" >&2 || true
    echo "--- client output ($CLIENT_OUT) ---" >&2
    [[ -f "$CLIENT_OUT" ]] && tail -n 30 "$CLIENT_OUT" >&2 || true
}

echo "pass=$PASS shots=$SHOTS_FILE screen=${SCREEN_W}x${SCREEN_H} local=$LOCAL remote=${REMOTE_SERVER:-none} vanilla=$VANILLA"
echo "JAVA_TOOL_OPTIONS=$JAVA_PROPS"

if [[ -n "$REMOTE_SERVER" ]]; then
    start_client
    player="$(wait_for_remote_player)" || {
        show_logs
        exit 1
    }
    grant_operator "$player"
    touch "$READY_FLAG"
    if ! wait_for_done; then
        show_logs
        exit 1
    fi
elif [[ "$LOCAL" -eq 1 ]]; then
    if [[ ! -d "$RUN_SERVER_ROOT/promo" ]]; then
        die "missing $RUN_SERVER_ROOT/promo; run a server-mode pass first or omit --local"
    fi
    mkdir -p "$RUN_CLIENT_ROOT/saves/promo"
    cp -a "$RUN_SERVER_ROOT/promo/." "$RUN_CLIENT_ROOT/saves/promo/" || die "cannot copy world into run-client/saves/promo"
    rm -f "$RUN_CLIENT_ROOT/saves/promo/session.lock"
    start_client
    if ! wait_for_done; then
        show_logs
        exit 1
    fi
else
    start_server
    if ! wait_for_server; then
        show_logs
        exit 1
    fi
    start_client
    player="$(wait_for_player)" || {
        show_logs
        exit 1
    }
    grant_operator "$player"
    touch "$READY_FLAG"
    if ! wait_for_done; then
        show_logs
        exit 1
    fi
fi

echo "pass $PASS finished"
