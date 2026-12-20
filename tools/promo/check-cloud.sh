#!/usr/bin/env bash
# Preflight checks for the cloud GPU Linux promo capture host.
#
#   bash tools/promo/check-cloud.sh
#   bash tools/promo/check-cloud.sh --allow-software --min-free-gb 20
#
# Writes a log to promo/capture/cloud-preflight.log and exits non-zero if any
# required check fails.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/env.sh"

ALLOW_SOFTWARE=0
MIN_FREE_GB=40
LOG_FILE="$PROMO_ROOT/capture/cloud-preflight.log"

usage() {
    cat <<'EOF'
Usage: bash tools/promo/check-cloud.sh [options]

Options:
  --allow-software     Allow llvmpipe/softpipe OpenGL (smoke tests only)
  --min-free-gb N      Minimum free disk space on the repo volume (default: 40)
  --log PATH           Preflight log path (default: promo/capture/cloud-preflight.log)
  --help               Show this help
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --allow-software)
            ALLOW_SOFTWARE=1
            shift
            ;;
        --min-free-gb)
            [[ $# -ge 2 ]] || { echo "ERROR: --min-free-gb needs a value" >&2; exit 2; }
            MIN_FREE_GB="$2"
            shift 2
            ;;
        --log)
            [[ $# -ge 2 ]] || { echo "ERROR: --log needs a path" >&2; exit 2; }
            LOG_FILE="$2"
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

if ! [[ "$MIN_FREE_GB" =~ ^[0-9]+$ ]]; then
    echo "ERROR: --min-free-gb must be an integer" >&2
    exit 2
fi

if [[ "$LOG_FILE" != /* ]]; then
    LOG_FILE="$REPO_ROOT/$LOG_FILE"
fi
mkdir -p "$(dirname "$LOG_FILE")"
: > "$LOG_FILE"

PASSED=0
FAILED=0

log() {
    printf '%s\n' "$*" | tee -a "$LOG_FILE"
}

ok() {
    PASSED=$((PASSED + 1))
    log "PASS  $*"
}

fail() {
    FAILED=$((FAILED + 1))
    log "FAIL  $*"
}

warn() {
    log "WARN  $*"
}

log "== IsparkTerrain cloud preflight =="
log "date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
log "repo: $REPO_ROOT"
log ""

# OS / architecture
if [[ "$(uname -s)" == "Linux" ]]; then
    ok "OS: Linux $(uname -r)"
else
    fail "OS: $(uname -s) (Linux required)"
fi
if [[ "$(uname -m)" == "x86_64" ]]; then
    ok "arch: x86_64"
else
    warn "arch: $(uname -m) (x86_64 is the tested target)"
fi

# NVIDIA GPU
if command -v nvidia-smi >/dev/null 2>&1; then
    gpu_info="$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>&1 || true)"
    if [[ -n "$gpu_info" && "$gpu_info" != *"NVIDIA-SMI has failed"* && "$gpu_info" != *"No devices were found"* ]]; then
        ok "NVIDIA GPU: $(printf '%s\n' "$gpu_info" | head -n 1)"
    elif [[ "$ALLOW_SOFTWARE" -eq 1 ]]; then
        warn "NVIDIA GPU: nvidia-smi failed — allowed by --allow-software"
    else
        fail "NVIDIA GPU: nvidia-smi failed: $(printf '%s\n' "$gpu_info" | head -n 1)"
    fi
elif [[ "$ALLOW_SOFTWARE" -eq 1 ]]; then
    warn "NVIDIA GPU: nvidia-smi not found — allowed by --allow-software"
else
    fail "NVIDIA GPU: nvidia-smi not found (install the NVIDIA driver or use a GPU instance)"
fi

# Xvfb + hardware OpenGL
if [[ -n "$XVFB_RUN_BIN" && -x "$XVFB_RUN_BIN" ]]; then
    ok "xvfb-run: $XVFB_RUN_BIN"
else
    fail "xvfb-run not found (apt-get install -y xvfb)"
fi

GLXINFO_BIN="$(command -v glxinfo 2>/dev/null || true)"
if [[ -n "$GLXINFO_BIN" && -x "$GLXINFO_BIN" ]]; then
    ok "glxinfo: $GLXINFO_BIN"
else
    fail "glxinfo not found (apt-get install -y mesa-utils)"
fi

if [[ -n "$XVFB_RUN_BIN" && -x "$XVFB_RUN_BIN" && -n "$GLXINFO_BIN" && -x "$GLXINFO_BIN" ]]; then
    glx_out="$("$XVFB_RUN_BIN" -a -s "-screen 0 1920x1080x24 +extension GLX +render -noreset" "$GLXINFO_BIN" -B 2>&1 || true)"
    renderer="$(printf '%s\n' "$glx_out" | sed -n 's/^OpenGL renderer string: //p' | head -n 1)"
    version="$(printf '%s\n' "$glx_out" | sed -n 's/^OpenGL version string: //p' | head -n 1)"
    if [[ -z "$renderer" ]]; then
        fail "OpenGL probe failed under Xvfb: $(printf '%s\n' "$glx_out" | tail -n 1)"
    elif [[ "$renderer" =~ (llvmpipe|softpipe|swrast|software) ]]; then
        if [[ "$ALLOW_SOFTWARE" -eq 1 ]]; then
            warn "OpenGL software renderer: $renderer ($version) — allowed by --allow-software"
        else
            fail "OpenGL software renderer: $renderer ($version); use an NVIDIA GPU host or --allow-software for smoke tests"
        fi
    else
        ok "OpenGL: $renderer ($version)"
    fi
fi

# Java 21
if [[ -n "$PROMO_JAVA_HOME" ]]; then
    ok "JDK 21: $PROMO_JAVA_HOME"
else
    if command -v java >/dev/null 2>&1; then
        fail "JDK 21 required; found: $(java -version 2>&1 | head -n 1)"
    else
        fail "JDK 21 not found (set JAVA_HOME to a JDK 21 installation)"
    fi
fi

# Python + numpy/Pillow
if [[ -n "$PYTHON_BIN" && -x "$PYTHON_BIN" ]] && "$PYTHON_BIN" -c 'import sys, numpy, PIL; assert sys.version_info[0] == 3' >/dev/null 2>&1; then
    ok "Python: $PYTHON_BIN (numpy + Pillow available)"
else
    fail "python3 with numpy + Pillow not found (install python3, numpy, Pillow)"
fi

# ffmpeg / ffprobe / libx264
if promo_require_cmd "$FFMPEG_BIN" "ffmpeg" "apt-get install -y ffmpeg" 2>/dev/null; then
    if "$FFMPEG_BIN" -hide_banner -encoders 2>/dev/null | grep -F 'libx264' >/dev/null; then
        ok "ffmpeg: $FFMPEG_BIN (libx264 available)"
    else
        fail "ffmpeg: $FFMPEG_BIN has no libx264 encoder"
    fi
else
    fail "ffmpeg not found (apt-get install -y ffmpeg)"
fi
if promo_require_cmd "$FFPROBE_BIN" "ffprobe" "apt-get install -y ffmpeg" 2>/dev/null; then
    ok "ffprobe: $FFPROBE_BIN"
else
    fail "ffprobe not found (apt-get install -y ffmpeg)"
fi

# Basic tools
for tool in curl sha512sum tar flock setsid; do
    tool_bin="$(command -v "$tool" 2>/dev/null || true)"
    if [[ -n "$tool_bin" ]]; then
        ok "tool: $tool ($tool_bin)"
    else
        fail "tool missing: $tool"
    fi
done

# Disk space
avail_kb="$(df -Pk "$REPO_ROOT" | awk 'NR == 2 {print $4}')"
if [[ -n "$avail_kb" ]]; then
    avail_gb=$((avail_kb / 1024 / 1024))
    if [[ "$avail_gb" -ge "$MIN_FREE_GB" ]]; then
        ok "free disk: ${avail_gb} GiB (>= ${MIN_FREE_GB} GiB)"
    else
        fail "free disk: ${avail_gb} GiB (< ${MIN_FREE_GB} GiB)"
    fi
else
    fail "could not determine free disk space for $REPO_ROOT"
fi

# Repo inputs
for rel in promo/shots.json promo/sites.json promo/assets.lock.json gradlew tools/promo/rcon.py tools/promo/manifest.py tools/promo/beat_grid.py tools/promo/make_cut.py; do
    if [[ -f "$REPO_ROOT/$rel" ]]; then
        ok "file: $rel"
    else
        fail "missing file: $rel"
    fi
done

if [[ -n "$PYTHON_BIN" && -x "$PYTHON_BIN" && -f "$REPO_ROOT/promo/shots.json" && -f "$REPO_ROOT/promo/assets.lock.json" ]]; then
    if shots_info="$("$PYTHON_BIN" - "$REPO_ROOT" <<'PY'
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
shots = json.loads((root / "promo/shots.json").read_text(encoding="utf-8-sig"))
lock = json.loads((root / "promo/assets.lock.json").read_text(encoding="utf-8-sig"))
shader = lock.get("shader") or {}
missing = [k for k in ("file", "url", "sha512") if not shader.get(k)]
if missing:
    raise SystemExit("assets.lock.json missing shader fields: " + ", ".join(missing))
shot_list = shots.get("shots") or []
stills = shots.get("stills") or []
passes = shots.get("passes") or {}
if not shot_list or not stills or not passes:
    raise SystemExit("shots.json is missing shots/stills/passes")
print(f"shots.json: shots={len(shot_list)} stills={len(stills)} passes={len(passes)} shader={shader.get('file')}")
PY
    )"; then
        ok "$shots_info"
    else
        fail "promo JSON validation failed (see log)"
    fi
fi

log ""
if [[ "$FAILED" -eq 0 ]]; then
    log "CLOUD PREFLIGHT: PASS (passed=$PASSED failed=$FAILED)"
    log "log: $LOG_FILE"
    exit 0
fi

log "CLOUD PREFLIGHT: FAIL (passed=$PASSED failed=$FAILED)"
log "log: $LOG_FILE"
exit 1
