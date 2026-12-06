"""Minimal RCON client, used to drive a running Minecraft server from scripts.

Used by the world-generation test: the server is started headless, this sends
`forceload`/`save-all`/`stop`, and tools/read_world.py then measures the terrain
it actually produced.

Protocol: little-endian packets of (length, request_id, type, payload, two NUL
bytes). Types: 3 = login, 2 = command, 0 = response.

Usage:
    python tools/rcon.py --password terrain "save-all flush"
"""

from __future__ import annotations

import argparse
import socket
import struct
import sys
import time

LOGIN, COMMAND, RESPONSE = 3, 2, 0


class Rcon:
    def __init__(self, host: str, port: int, password: str, timeout: float = 30.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.rid = 0
        self._send(LOGIN, password)
        rid, typ, _ = self._recv()
        if rid == -1:
            raise PermissionError("rcon authentication failed")

    def _send(self, typ: int, payload: str) -> int:
        self.rid += 1
        body = struct.pack("<ii", self.rid, typ) + payload.encode("utf-8") + b"\x00\x00"
        self.sock.sendall(struct.pack("<i", len(body)) + body)
        return self.rid

    def _recv(self) -> tuple[int, int, str]:
        raw = self._read_exact(4)
        (length,) = struct.unpack("<i", raw)
        body = self._read_exact(length)
        rid, typ = struct.unpack("<ii", body[:8])
        return rid, typ, body[8:-2].decode("utf-8", "replace")

    def _read_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("rcon connection closed")
            buf += chunk
        return buf

    def command(self, cmd: str) -> str:
        self._send(COMMAND, cmd)
        rid, _, payload = self._recv()
        return payload

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=25575)
    ap.add_argument("--password", default="terrain")
    ap.add_argument("--retries", type=int, default=90,
                    help="seconds to keep retrying the initial connect")
    ap.add_argument("commands", nargs="+")
    args = ap.parse_args()

    rc = None
    last = None
    for _ in range(args.retries):
        try:
            rc = Rcon(args.host, args.port, args.password)
            break
        except (OSError, ConnectionError) as exc:
            last = exc
            time.sleep(1)
    if rc is None:
        print(f"could not connect to rcon: {last}", file=sys.stderr)
        return 1

    for cmd in args.commands:
        print(f"> {cmd}")
        try:
            out = rc.command(cmd)
        except socket.timeout:
            print("  (no response within timeout; command may still be running)")
            continue
        if out.strip():
            print(out)
    rc.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
