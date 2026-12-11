"""Download Minecraft's client asset objects.

Loom's own asset download hangs on this network: the index JSON stops partway
and the whole run then sits forever on `:downloadAssets`.

The reliable primitive here turned out to be a plain `curl` invocation per
object -- Python's urllib and curl's `-K`/`--parallel` config mode both stall,
because the CDN requests a TLS renegotiation that the Windows schannel backend
handles badly inside long-lived or multiplexed connections. A one-shot curl per
file returns 200 with the right byte count in about a second, every time.

So: hand every object to its own short-lived curl process, a bounded number at a
time, then verify SHA-1 locally. Re-running only fetches what is still missing.

Usage:
    python tools/fetch_assets.py [--threads 8]
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time

import _javaenv

MC_VERSION = "1.21.4"
INDEX_NAME = "1.21.4-19.json"
INDEX_URL = (
    "https://piston-meta.mojang.com/v1/packages/"
    "f6ee695bcac41d3b13e0e3f4f597c259d6e06c1f/19.json"
)

# bmclapi redirects (302) but serves ~8x faster than Mojang's CDN here; `-L`
# is required or curl writes a zero-byte file.
MIRRORS = [
    "https://bmclapi2.bangbang93.com/assets/{aa}/{h}",
    "https://resources.download.minecraft.net/{aa}/{h}",
]

CACHE = _javaenv.PROJECT / ".gradle-home/caches/fabric-loom"
ASSETS = CACHE / "assets"
OBJECTS = ASSETS / "objects"


def file_ok(path: pathlib.Path, size: int, sha1: str) -> bool:
    if not path.exists() or path.stat().st_size != size:
        return False
    h = hashlib.sha1()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest() == sha1


def ensure_index() -> dict:
    path = ASSETS / "indexes" / INDEX_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 1000:
        return json.loads(path.read_text(encoding="utf-8"))
    print(f"downloading asset index ({INDEX_NAME})", flush=True)
    for attempt in range(1, 6):
        r = subprocess.run(
            ["curl", "-sL", "--max-time", "90", INDEX_URL],
            capture_output=True,
        )
        if r.returncode == 0 and len(r.stdout) > 1000:
            json.loads(r.stdout)  # validate
            path.write_bytes(r.stdout)
            print(f"index written: {len(r.stdout)} bytes", flush=True)
            return json.loads(r.stdout)
        time.sleep(2 * attempt)
    raise SystemExit("could not download asset index")


def fetch_one(item: tuple[str, dict]) -> tuple[str, bool, str]:
    name, spec = item
    h, size = spec["hash"], spec["size"]
    dest = OBJECTS / h[:2] / h
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".curl")

    for tmpl in MIRRORS:
        url = tmpl.format(aa=h[:2], h=h)
        if tmp.exists():
            tmp.unlink()
        r = subprocess.run(
            ["curl", "-sL", "--max-time", "40", "--retry", "2",
             "--retry-delay", "1", "-o", str(tmp), url],
            capture_output=True,
        )
        if r.returncode == 0 and tmp.exists() and tmp.stat().st_size == size:
            tmp.replace(dest)
            return (name, True, "")
        if tmp.exists():
            tmp.unlink()
    return (name, False, "all mirrors failed")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=8)
    args = ap.parse_args()

    index = ensure_index()
    objects = index["objects"]
    total = len(objects)

    pending = []
    for name, spec in objects.items():
        h = spec["hash"]
        if not file_ok(OBJECTS / h[:2] / h, spec["size"], h):
            pending.append((name, spec))

    print(f"objects: {total} total, {len(pending)} missing, {total - len(pending)} already good", flush=True)
    if not pending:
        print("nothing to do", flush=True)
        return 0

    # Smallest first: median asset is <10 KB, so the tail finishes quickly and
    # the client becomes runnable sooner.
    pending.sort(key=lambda t: t[1]["size"])

    done = 0
    failed: list[str] = []
    started = time.time()
    with cf.ThreadPoolExecutor(max_workers=args.threads) as ex:
        futures = [ex.submit(fetch_one, it) for it in pending]
        for fut in cf.as_completed(futures):
            name, ok, err = fut.result()
            done += 1
            if not ok:
                failed.append(f"{name}: {err}")
            if done % 100 == 0 or done == len(pending):
                el = time.time() - started
                print(f"  {done}/{len(pending)}  failed={len(failed)}  {done/max(el,1):.1f}/s", flush=True)

    print(f"finished: {len(pending) - len(failed)} ok, {len(failed)} failed", flush=True)
    for f in failed[:10]:
        print("  FAILED " + f, flush=True)
    if failed:
        print("re-run to retry only the failures", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
