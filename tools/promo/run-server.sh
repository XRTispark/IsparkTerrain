#!/usr/bin/env bash
# Run only the dedicated dev server for split capture.
#
#   bash tools/promo/run-server.sh
#   bash tools/promo/run-server.sh --bind 127.0.0.1
#   bash tools/promo/run-server.sh --skip-build
#
# The server owns run-server/promo and listens for the capture client. A client
# on another machine uses:
#   bash tools/promo/run-pass.sh --server HOST:25565 --pass 16x9
#
# Keep this process alive (tmux/screen/nohup); Ctrl-C stops the server.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/env.sh"

BIND_HOST=""
SKIP_BUILD=0
SERVER_PORT=25565
RCON_PORT=25575
SERVER_LOG="$RUN_SERVER_ROOT/logs/latest.log"
SERVER_OUT="$RUN_SERVER_ROOT/logs/promo-server.out"
SERVER_PID=""

usage() {
    cat <<'EOF'
Usage: bash tools/promo/run-server.sh [options]

Options:
  --bind HOST       Write server-ip=<HOST> to run-server/server.properties
                    (use 127.0.0.1 with an SSH tunnel; default: keep existing)
  --skip-build      Skip the Gradle build before starting the server
  --help            Show this help
EOF
}

die() {
    echo "ERROR: $*" >&2
    exit 1
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --bind)
            [[ $# -ge 2 ]] || die "--bind needs a value"
            BIND_HOST="$2"
            shift 2
            ;;
        --skip-build)
            SKIP_BUILD=1
            shift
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

promo_require_java21 || exit 1
promo_require_cmd "$PYTHON_BIN" "python3" "install Python 3" || exit 1
[[ -f "$GRADLEW" ]] || die "missing Gradle wrapper: $GRADLEW"
for tool in setsid; do
    command -v "$tool" >/dev/null 2>&1 || die "missing required tool: $tool"
done

mkdir -p "$RUN_SERVER_ROOT/logs" "$PROMO_ROOT/capture"
bash "$SCRIPT_DIR/prepare.sh" --skip-shader || die "prepare.sh failed"

if [[ -n "$BIND_HOST" ]]; then
    "$PYTHON_BIN" - "$RUN_SERVER_ROOT/server.properties" "$BIND_HOST" <<'PY'
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
bind = sys.argv[2]
lines = path.read_text(encoding="utf-8").splitlines()
out = []
found = False
for line in lines:
    if line.startswith("server-ip="):
        out.append("server-ip=" + bind)
        found = True
    else:
        out.append(line)
if not found:
    out.append("server-ip=" + bind)
path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
    echo "server-ip=$BIND_HOST"
fi

read_ports="$("$PYTHON_BIN" - "$RUN_SERVER_ROOT/server.properties" <<'PY'
import pathlib
import sys

values = {}
for line in pathlib.Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
print(values.get("server-port", "25565") + "\t" + values.get("rcon.port", "25575"))
PY
)" || die "cannot read ports from $RUN_SERVER_ROOT/server.properties"
read -r SERVER_PORT RCON_PORT <<< "$read_ports"
[[ "$SERVER_PORT" =~ ^[0-9]+$ && "$RCON_PORT" =~ ^[0-9]+$ ]] || die "invalid ports in server.properties"

if [[ "$SKIP_BUILD" -ne 1 ]]; then
    echo "building..."
    (cd "$REPO_ROOT" && sh "$GRADLEW" build --no-daemon --console=plain) || die "gradle build failed"
fi

cleanup() {
    local status=$?
    trap - EXIT INT TERM
    if [[ -n "$SERVER_PID" ]]; then
        echo "stopping server..."
        kill -TERM -- "-$SERVER_PID" 2>/dev/null || kill -TERM "$SERVER_PID" 2>/dev/null || true
        sleep 2
        kill -KILL -- "-$SERVER_PID" 2>/dev/null || kill -KILL "$SERVER_PID" 2>/dev/null || true
        wait "$SERVER_PID" 2>/dev/null || true
    fi
    exit "$status"
}
trap cleanup EXIT INT TERM

rm -f "$SERVER_LOG" "$SERVER_OUT"
echo "starting dev server..."
(
    cd "$REPO_ROOT"
    exec setsid sh "$GRADLEW" runServer --no-daemon --console=plain
) >"$SERVER_OUT" 2>&1 &
SERVER_PID=$!

rcon_port_open() {
    "$PYTHON_BIN" - "$RCON_PORT" <<'PY'
import socket
import sys

sock = socket.socket()
sock.settimeout(1.0)
try:
    sock.connect(("127.0.0.1", int(sys.argv[1])))
except OSError:
    sys.exit(1)
finally:
    sock.close()
PY
}

show_logs() {
    echo "--- server log ($SERVER_LOG) ---" >&2
    [[ -f "$SERVER_LOG" ]] && tail -n 40 "$SERVER_LOG" >&2 || true
    echo "--- server output ($SERVER_OUT) ---" >&2
    [[ -f "$SERVER_OUT" ]] && tail -n 40 "$SERVER_OUT" >&2 || true
}

wait_for_server() {
    local deadline=$((SECONDS + 300))
    while (( SECONDS < deadline )); do
        if [[ -f "$SERVER_LOG" ]] && grep -q 'Done (' "$SERVER_LOG" && rcon_port_open; then
            echo "server ready"
            return 0
        fi
        if ! kill -0 "$SERVER_PID" 2>/dev/null; then
            echo "ERROR: server process exited before becoming ready" >&2
            return 1
        fi
        sleep 3
    done
    echo "ERROR: server did not reach Done ( within 300s" >&2
    return 1
}

if ! wait_for_server; then
    show_logs
    exit 1
fi

echo "server ready: $RUN_SERVER_ROOT/promo"
echo "  Minecraft: ${SERVER_PORT} (bind=${BIND_HOST:-server.properties})"
echo "  RCON: 127.0.0.1:${RCON_PORT} (password in $RUN_SERVER_ROOT/server.properties)"
echo "  Client: bash tools/promo/run-pass.sh --server <host>:${SERVER_PORT} --pass 16x9"
echo "Keep this process running; press Ctrl-C to stop."

wait "$SERVER_PID"
status=$?
SERVER_PID=""
exit "$status"
