"""RCON sender tuned for slow commands in a tall world container.

tools/rcon.py uses a 30 s socket timeout, which is fine for `say` but not for
`forceload` / `save-all flush`: with a 2048-block-tall container a single
save takes 1-2 minutes, the reply is late, and the response stream falls out of
sync (later reads return the previous command's payload).

This variant opens a fresh connection per command and allows a much longer
timeout, which keeps the request/reply pairing intact.

Usage:
    python tools/rcon_long.py "forceload add 3056 -3088 3311 -2833" "save-all flush"
"""

from __future__ import annotations

import argparse
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from rcon import Rcon  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=25575)
    ap.add_argument("--password", default="terrain")
    ap.add_argument("--timeout", type=float, default=1800.0)
    ap.add_argument("--retries", type=int, default=180,
                    help="seconds to keep retrying the initial connect")
    ap.add_argument("commands", nargs="+")
    args = ap.parse_args()

    for cmd in args.commands:
        rc = None
        last = None
        for _ in range(args.retries):
            try:
                rc = Rcon(args.host, args.port, args.password, timeout=args.timeout)
                break
            except (OSError, ConnectionError) as exc:
                last = exc
                time.sleep(1)
        if rc is None:
            print(f"could not connect to rcon: {last}", file=sys.stderr)
            return 1

        print(f"> {cmd}")
        started = time.time()
        try:
            out = rc.command(cmd)
        except Exception as exc:  # noqa: BLE001 - report and keep going
            print(f"  error after {time.time() - started:.1f}s: {exc}")
        else:
            elapsed = time.time() - started
            if out.strip():
                print(f"  {out.strip()}")
            print(f"  ({elapsed:.1f}s)")
        finally:
            rc.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
