#!/usr/bin/env python3
"""fake_resp_server.py - a tiny RESP server for the olredis tests. Standard library only.

Answers GET with a 32-byte bulk string and SET with +OK, each DELAY ms after
the request arrives (replies on one connection stay in order). Optional stall:
from STALL_AT seconds after the first connection until STALL_AT + STALL_FOR,
no reply is sent (requests that arrive then wait for the stall to end), which
is what a server pause looks like to a client.

usage: fake_resp_server.py PORT_FILE --delay-ms 5 [--stall-at S --stall-for S]
Writes the port it bound (127.0.0.1, ephemeral) to PORT_FILE once listening.
"""
import argparse
import asyncio
import time

ap = argparse.ArgumentParser()
ap.add_argument("port_file")
ap.add_argument("--delay-ms", type=float, default=5.0)
ap.add_argument("--stall-at", type=float, default=-1.0)
ap.add_argument("--stall-for", type=float, default=0.0)
ap.add_argument("--byte-at-a-time", action="store_true", help="write each reply one byte at a time")
ap.add_argument("--miss-every", type=int, default=0, help="every Nth GET returns $-1 (a miss)")
ap.add_argument("--err-at", type=int, default=0, help="the Nth request (counted over all connections) gets -ERR")
ap.add_argument("--service-ms", type=float, default=0.0, help="serialised service time per request: capacity is 1000/service-ms req/s")
args = ap.parse_args()
first = [None]
state = {"n": 0, "gets": 0, "free": 0.0}


async def read_command(r):
    """One RESP array of bulk strings -> list of bytes, or None at EOF."""
    line = await r.readline()
    if not line:
        return None
    assert line[:1] == b"*", line
    out = []
    for _ in range(int(line[1:])):
        hdr = await r.readline()
        n = int(hdr[1:])
        out.append((await r.readexactly(n + 2))[:-2])
    return out


async def handle(r, w):
    if first[0] is None:
        first[0] = time.monotonic()
    q = asyncio.Queue()

    async def writer():
        while True:
            item = await q.get()
            if item is None:
                return
            due, data = item
            now = time.monotonic()
            if due > now:
                await asyncio.sleep(due - now)
            if args.byte_at_a_time:
                for k in range(len(data)):
                    w.write(data[k:k + 1])
                    await w.drain()
            else:
                w.write(data)
                await w.drain()

    wt = asyncio.ensure_future(writer())
    try:
        while True:
            cmd = await read_command(r)
            if cmd is None:
                break
            due = time.monotonic() + args.delay_ms / 1000.0
            if args.stall_at >= 0 and first[0] is not None:
                s0 = first[0] + args.stall_at
                s1 = s0 + args.stall_for
                if s0 <= time.monotonic() < s1:
                    due = max(due, s1)
            state["n"] += 1
            if args.service_ms > 0:
                due = max(due, state["free"])
                state["free"] = due + args.service_ms / 1000.0
            if args.err_at and state["n"] == args.err_at:
                data = b"-ERR fake error\r\n"
            elif cmd[0].upper() == b"SET":
                data = b"+OK\r\n"
            else:
                state["gets"] += 1
                if args.miss_every and state["gets"] % args.miss_every == 0:
                    data = b"$-1\r\n"
                else:
                    data = b"$32\r\n" + b"x" * 32 + b"\r\n"
            await q.put((due, data))
    finally:
        await q.put(None)
        await wt
        w.close()


async def main():
    srv = await asyncio.start_server(handle, "127.0.0.1", 0)
    with open(args.port_file, "w") as fh:
        fh.write(str(srv.sockets[0].getsockname()[1]))
    async with srv:
        await srv.serve_forever()

asyncio.run(main())
