#!/usr/bin/env python
"""Minimal RCON client for the promo dev server.

The dev client gets a random player name on every launch, so ops.json cannot
grant it permission ahead of time. This script logs in over RCON and runs the
commands the capture director needs (op, gamemode, gamerules, time).

Usage:
    python rcon.py --password promo "op Player123" "gamemode spectator Player123"
    python rcon.py --password promo --quiet "gamerule doDaylightCycle false"

Environment overrides: PROMO_RCON_PORT, PROMO_RCON_PASSWORD.
"""

import argparse
import os
import socket
import struct
import sys

TYPE_LOGIN = 3
TYPE_COMMAND = 2


class Rcon:
    def __init__(self, host, port, password, timeout=5.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self._send(1, TYPE_LOGIN, password)
        _, kind, _ = self._recv()
        if kind == -1:
            raise RuntimeError("rcon authentication failed")
        # Vanilla ends a response by simply stopping, so a short read timeout is
        # how the end of a reply is detected and the next command can be sent.
        self.sock.settimeout(0.4)

    def _send(self, request_id, kind, payload):
        body = struct.pack("<ii", request_id, kind) + payload.encode("utf-8") + b"\0\0"
        self.sock.sendall(struct.pack("<i", len(body)) + body)

    def _read_exact(self, count):
        chunks = []
        remaining = count
        while remaining:
            chunk = self.sock.recv(remaining)
            if not chunk:
                raise RuntimeError("rcon connection closed")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _recv(self):
        (length,) = struct.unpack("<i", self._read_exact(4))
        body = self._read_exact(length)
        request_id, kind = struct.unpack("<ii", body[:8])
        return request_id, kind, body[8:-2].decode("utf-8", "replace")

    def command(self, command):
        self._send(2, TYPE_COMMAND, command)
        parts = []
        while True:
            try:
                _, _, payload = self._recv()
            except socket.timeout:
                break
            if not payload:
                break
            parts.append(payload)
        return "".join(parts)

    def close(self):
        self.sock.close()


def main(argv):
    parser = argparse.ArgumentParser(description="Run commands on the promo dev server over RCON.")
    parser.add_argument("commands", nargs="+", help="commands to execute, in order")
    parser.add_argument("--host", default=os.environ.get("PROMO_RCON_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PROMO_RCON_PORT", "25575")))
    parser.add_argument("--password", default=os.environ.get("PROMO_RCON_PASSWORD", "promo"))
    parser.add_argument("--quiet", action="store_true", help="only print failures")
    parser.add_argument("--raw", action="store_true", help="print only command result")
    args = parser.parse_args(argv)

    client = Rcon(args.host, args.port, args.password)
    try:
        failures = 0
        for command in args.commands:
            result = client.command(command).strip()
            if result and ("Unknown" in result or "error" in result.lower()):
                failures += 1
                print(f"FAIL {command}: {result}", file=sys.stderr)
                if args.raw:
                    print(result)
            elif args.raw:
                print(result)
            elif not args.quiet:
                print(f"OK {command}" + (f": {result}" if result else ""))
        return 1 if failures else 0
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
