"""Parallel, resumable downloader for the Minecraft client/server jars Loom needs.

Loom's own downloader (java.net.http, fixed content-length, 3 retries) fails on
this network because connections are dropped mid-transfer. This script splits
each jar into byte ranges, fetches them concurrently from a mirror, retries
individual ranges, and verifies the result against the SHA-1 that Mojang
publishes before placing it in Loom's cache.

Usage:
    python tools/fetch_mcjars.py [--threads N]
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import sys
import threading
import time
import urllib.error
import urllib.request

import _javaenv

# Filled in from .gradle-free source: the Mojang version manifest for 1.21.4.
# sha1/size are the authoritative values; any mismatch means a corrupt download.
JARS = {
    "minecraft-client.jar": {
        "sha1": "a7e5a6024bfd3cd614625aa05629adf760020304",
        "size": 28335587,
        # Mojang's CDN honours Range requests and scales with concurrency; the
        # bmclapi mirror rejects whole-file GETs with 403 and rate-limits ranges,
        # so it is kept only as a last-resort fallback.
        "urls": [
            "https://piston-data.mojang.com/v1/objects/"
            "a7e5a6024bfd3cd614625aa05629adf760020304/client.jar",
            "https://bmclapi2.bangbang93.com/version/1.21.4/client",
        ],
    },
    "minecraft-server.jar": {
        "sha1": "4707d00eb834b446575d89a61a11b5d548d8c001",
        "size": 56880250,
        "urls": [
            "https://piston-data.mojang.com/v1/objects/"
            "4707d00eb834b446575d89a61a11b5d548d8c001/server.jar",
            "https://bmclapi2.bangbang93.com/version/1.21.4/server",
        ],
    },
}

CACHE = _javaenv.PROJECT / ".gradle-home/caches/fabric-loom/1.21.4"

_print_lock = threading.Lock()


def log(msg: str) -> None:
    with _print_lock:
        print(msg, flush=True)


def sha1_of(path: pathlib.Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch_range(url: str, start: int, end: int, dest: pathlib.Path, tries: int = 8) -> None:
    """Download the inclusive byte range [start, end] into dest at offset start."""
    want = end - start + 1
    for attempt in range(1, tries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={"Range": f"bytes={start}-{end}", "User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
            if len(data) == want:
                with dest.open("r+b") as f:
                    f.seek(start)
                    f.write(data)
                return
            raise IOError(f"short read: got {len(data)} want {want}")
        except (urllib.error.URLError, IOError, OSError) as exc:
            if attempt == tries:
                raise
            # Rate limits and dropped connections are both transient here.
            time.sleep(min(2 ** (attempt - 1), 15))
    raise RuntimeError("unreachable")


def download(name: str, spec: dict, threads: int) -> pathlib.Path:
    target = CACHE / name
    size = spec["size"]

    if target.exists() and target.stat().st_size == size and sha1_of(target) == spec["sha1"]:
        log(f"{name}: already present and verified")
        return target

    CACHE.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + ".part")
    log(f"{name}: downloading {size / 1_048_576:.1f} MiB with {threads} threads")

    # Preallocate so threads can seek to their offsets.
    with part.open("wb") as f:
        f.truncate(size)

    chunk = size // threads + 1
    ranges = [(i, min(i + chunk - 1, size - 1)) for i in range(0, size, chunk)]
    errors: list[BaseException] = []

    def worker(bounds: tuple[int, int]) -> None:
        start, end = bounds
        try:
            for idx, url in enumerate(spec["urls"]):
                try:
                    fetch_range(url, start, end, part)
                    return
                except Exception as exc:  # try the next mirror
                    if idx == len(spec["urls"]) - 1:
                        raise
                    log(f"    mirror failed for {start}-{end}: {exc}")
        except BaseException as exc:
            errors.append(exc)

    workers = [threading.Thread(target=worker, args=(b,), daemon=True) for b in ranges]
    for w in workers:
        w.start()
    for w in workers:
        w.join()

    if errors:
        raise RuntimeError(f"{name}: {len(errors)} chunk(s) failed, first: {errors[0]}")

    actual = sha1_of(part)
    if actual != spec["sha1"]:
        raise RuntimeError(f"{name}: sha1 mismatch got {actual} want {spec['sha1']}")

    part.replace(target)
    log(f"{name}: verified sha1 and installed at {target}")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", type=int, default=8, help="concurrent range requests (default 8)")
    args = parser.parse_args()

    log(f"target cache: {CACHE}")
    failed = False
    for name, spec in JARS.items():
        try:
            download(name, spec, args.threads)
        except Exception as exc:
            log(f"{name}: FAILED - {exc}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
