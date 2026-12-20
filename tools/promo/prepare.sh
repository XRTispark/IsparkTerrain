#!/usr/bin/env bash
# One-time Linux/cloud preparation for the promo capture pipeline.
#
#   bash tools/promo/prepare.sh
#   bash tools/promo/prepare.sh --force
#
# Writes dev server/client config under run-server/ and run-client/ (both are
# gitignored), generates ops.json for the random Loom dev usernames, and
# downloads the pinned Lumenite shaderpack from promo/assets.lock.json.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/env.sh"

FORCE=0
SKIP_SHADER=0

usage() {
    cat <<'EOF'
Usage: bash tools/promo/prepare.sh [options]

Options:
  --force        Overwrite existing generated config files
  --skip-shader  Write iris.properties without downloading the shaderpack
  --help         Show this help
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --force)
            FORCE=1
            shift
            ;;
        --skip-shader)
            SKIP_SHADER=1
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

promo_require_cmd "$PYTHON_BIN" "python3" "install Python 3" || exit 1
if [[ "$SKIP_SHADER" -eq 0 ]]; then
    promo_require_cmd "$CURL_BIN" "curl" "apt-get install -y curl" || exit 1
    SHA512_BIN="$(command -v sha512sum 2>/dev/null || true)"
    promo_require_cmd "$SHA512_BIN" "sha512sum" "coreutils" || exit 1
fi

mkdir -p \
    "$RUN_SERVER_ROOT" \
    "$RUN_CLIENT_ROOT/config" \
    "$RUN_CLIENT_ROOT/shaderpacks" \
    "$PROMO_ROOT/capture" \
    "$PROMO_ROOT/music" \
    "$PROMO_ROOT/edit"

write_config() {
    local path="$1"
    mkdir -p "$(dirname "$path")"
    if [[ -f "$path" && "$FORCE" -ne 1 ]]; then
        echo "keep  $path"
        return 0
    fi
    cat > "$path"
    echo "wrote $path"
}

write_config "$RUN_SERVER_ROOT/eula.txt" <<'EOF'
eula=true
EOF

write_config "$RUN_SERVER_ROOT/server.properties" <<'EOF'
online-mode=false
enforce-secure-profile=false
level-name=promo
level-seed=12345
spawn-protection=0
allow-flight=true
view-distance=12
simulation-distance=10
max-tick-time=-1
sync-chunk-writes=false
max-players=2
motd=IsparkTerrain promo
enable-rcon=true
rcon.port=25575
rcon.password=promo
broadcast-rcon-to-ops=false
EOF

write_config "$RUN_CLIENT_ROOT/options.txt" <<'EOF'
version:3955
fullscreen:false
pauseOnLostFocus:false
onboardAccessibility:false
maxFps:120
renderDistance:12
simulationDistance:10
bobView:false
fov:0.0
guiScale:2
gamma:1.0
renderClouds:"true"
EOF

# Loom picks a random "Player###" dev username on every launch, so op all of them;
# the capture harness needs /gamemode, /time, /weather and /tp per shot.
if [[ ! -f "$RUN_SERVER_ROOT/ops.json" || "$FORCE" -eq 1 ]]; then
    "$PYTHON_BIN" - "$RUN_SERVER_ROOT/ops.json" <<'PY'
import hashlib
import json
import pathlib
import sys
import uuid


def offline_uuid(name: str) -> str:
    digest = bytearray(hashlib.md5(("OfflinePlayer:" + name).encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30
    digest[8] = (digest[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(digest)))


entries = [
    {
        "uuid": offline_uuid(f"Player{i:03d}"),
        "name": f"Player{i:03d}",
        "level": 4,
        "bypassesPlayerLimit": True,
    }
    for i in range(1000)
]
path = pathlib.Path(sys.argv[1])
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
PY
    echo "wrote $RUN_SERVER_ROOT/ops.json"
else
    echo "keep  $RUN_SERVER_ROOT/ops.json"
fi

LOCK_FILE="$PROMO_ROOT/assets.lock.json"
if [[ ! -f "$LOCK_FILE" ]]; then
    echo "ERROR: missing $LOCK_FILE; cannot resolve the pinned shaderpack" >&2
    exit 1
fi

shader_info="$("$PYTHON_BIN" - "$LOCK_FILE" <<'PY'
import json
import sys

data = json.load(open(sys.argv[1], encoding="utf-8-sig"))
shader = data.get("shader") or {}
missing = [key for key in ("file", "url", "sha512") if not shader.get(key)]
if missing:
    raise SystemExit("assets.lock.json missing shader fields: " + ", ".join(missing))
print(f"{shader['file']}\t{shader['url']}\t{shader['sha512']}")
PY
)" || {
    echo "ERROR: cannot read shader lock $LOCK_FILE" >&2
    exit 1
}
IFS=$'\t' read -r SHADER_FILE SHADER_URL SHADER_SHA <<< "$shader_info"

SHADER_PATH="$RUN_CLIENT_ROOT/shaderpacks/$SHADER_FILE"
tmp_file=""
cleanup_tmp() {
    [[ -n "$tmp_file" ]] && rm -f "$tmp_file" || true
}
trap cleanup_tmp EXIT

if [[ "$SKIP_SHADER" -eq 1 ]]; then
    echo "skip  shader download ($SHADER_FILE)"
else
    verify_shader() {
        [[ -f "$SHADER_PATH" ]] || return 1
        local actual
        actual="$(sha512sum "$SHADER_PATH" | awk '{print $1}')"
        [[ "${actual,,}" == "${SHADER_SHA,,}" ]]
    }

    if [[ "$FORCE" -ne 1 ]] && verify_shader; then
        echo "keep  $SHADER_PATH (sha512 ok)"
    else
        echo "fetch $SHADER_URL"
        tmp_file="$(mktemp "${TMPDIR:-/tmp}/lumenite.XXXXXX")"
        if ! "$CURL_BIN" -fL --retry 3 --connect-timeout 20 -o "$tmp_file" "$SHADER_URL"; then
            echo "ERROR: failed to download shaderpack from $SHADER_URL" >&2
            exit 1
        fi
        actual="$(sha512sum "$tmp_file" | awk '{print $1}')"
        if [[ "${actual,,}" != "${SHADER_SHA,,}" ]]; then
            echo "ERROR: shaderpack sha512 mismatch for $SHADER_FILE" >&2
            echo "  expected: $SHADER_SHA" >&2
            echo "  actual:   $actual" >&2
            exit 1
        fi
        mv -f "$tmp_file" "$SHADER_PATH"
        tmp_file=""
        echo "wrote $SHADER_PATH (sha512 ok)"
    fi
fi

write_config "$RUN_CLIENT_ROOT/config/iris.properties" <<EOF
shaderPack=$SHADER_FILE
enableShaders=true
EOF

echo ""
echo "prepare: OK"
echo "  repo   : $REPO_ROOT"
echo "  server : $RUN_SERVER_ROOT"
echo "  client : $RUN_CLIENT_ROOT"
echo "  shader : $SHADER_PATH"
echo "  ffmpeg : ${FFMPEG_BIN:-missing}"
echo "  python : $PYTHON_BIN"
