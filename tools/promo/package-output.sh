#!/usr/bin/env bash
# Package promo capture outputs and docs for manual download from the cloud host.
#
#   bash tools/promo/package-output.sh
#   bash tools/promo/package-output.sh --out VedioRecord/exports/my-shoot.tar.gz
#
# The archive lands under VedioRecord/exports/ by default (gitignored) and
# excludes BGM audio, raw staging folders, caches and previous archives.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/env.sh"

OUT=""

usage() {
    cat <<'EOF'
Usage: bash tools/promo/package-output.sh [options]

Options:
  --out PATH   Output archive path (default: VedioRecord/exports/ispark-promo-<UTC>.tar.gz)
  --help       Show this help
EOF
}

die() {
    echo "ERROR: $*" >&2
    exit 1
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --out)
            [[ $# -ge 2 ]] || die "--out needs a path"
            OUT="$2"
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

TAR_BIN="$(command -v tar 2>/dev/null || true)"
SHA256_BIN="$(command -v sha256sum 2>/dev/null || true)"
promo_require_cmd "$TAR_BIN" "tar" "install tar" || exit 1
promo_require_cmd "$SHA256_BIN" "sha256sum" "install coreutils" || exit 1

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEFAULT_NAME="ispark-promo-${STAMP}.tar.gz"
if [[ -z "$OUT" ]]; then
    OUT="$REPO_ROOT/VedioRecord/exports/$DEFAULT_NAME"
elif [[ "$OUT" != /* ]]; then
    OUT="$REPO_ROOT/$OUT"
fi
if [[ -d "$OUT" ]]; then
    OUT="$OUT/$DEFAULT_NAME"
fi

case "$OUT" in
    "$REPO_ROOT"/promo/clips/*|"$REPO_ROOT"/promo/stills/*)
        die "refusing to write the archive inside promo/clips or promo/stills: $OUT"
        ;;
esac

mkdir -p "$(dirname "$OUT")"

paths=()
for rel in \
    promo/clips \
    promo/stills \
    promo/manifest.json \
    promo/edit \
    promo/capture \
    promo/shots.json \
    promo/sites.json \
    promo/assets.lock.json \
    promo/music/beats.json; do
    if [[ -e "$REPO_ROOT/$rel" ]]; then
        paths+=("$rel")
    fi
done

shopt -s nullglob
for file in "$REPO_ROOT"/promo/IsparkTerrain-*.mp4; do
    paths+=("${file#"$REPO_ROOT"/}")
done
for file in "$REPO_ROOT"/VedioRecord/*.md; do
    paths+=("${file#"$REPO_ROOT"/}")
done
shopt -u nullglob

if [[ ${#paths[@]} -eq 0 ]]; then
    die "nothing to package under $REPO_ROOT"
fi
if [[ ! -d "$REPO_ROOT/promo/clips" && ! -d "$REPO_ROOT/promo/stills" ]]; then
    echo "WARN: neither promo/clips nor promo/stills exists yet" >&2
fi

echo "packaging ${#paths[@]} paths -> $OUT"
"$TAR_BIN" -czf "$OUT" -C "$REPO_ROOT" "${paths[@]}"

size="$(du -h "$OUT" | awk '{print $1}')"
sha256="$("$SHA256_BIN" "$OUT" | awk '{print $1}')"
entries="$("$TAR_BIN" -tzf "$OUT" | wc -l | tr -d ' ')"

echo ""
echo "archive: $OUT"
echo "size   : $size"
echo "entries: $entries"
echo "sha256 : $sha256"
