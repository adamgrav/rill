"""One process, three active HTTP/1.1 connections and three verified files.

Each program reuses the same three sockets for eight groups of three GETs.
All use the same local origin, platform flush and external process meter.
Run under the pinned bench shell, after just plain tls controls.
"""
import argparse
from collections import Counter
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import itertools
import json
from pathlib import Path
import socket
import statistics
import tempfile
import threading
import time

from bench import MIB, timed
from loopback import fixture

ACTIVE = ("start", "next", "multi")
WAITS = ("fixed", "hold-head", "hold-body", "paced")
DELAY = .080
COUNT = 8
PROGRAMS = ("get", "start", "multi")
PROFILES = ("fixed", "delay", "paced", "skew")
SIZE = MIB // 2
BLOCK = 65536
# File and group affect each block, so a response mix-up cannot pass.
PAYLOAD = {(i, j): hashlib.shake_128(f"pool/{i}/{j}".encode()).digest(SIZE)
           for i in range(COUNT) for j in range(3)}
EXPECTED = [hashlib.sha256(b"".join(PAYLOAD[i, j] for i in range(COUNT))).digest()
            for j in range(3)]


def measure(program, profile, trial, position, context=None, authority="-"):
    activity, errors = [], []
    mutex = threading.Lock()
    observations = {}

    def withhold(i):
        # Observe both other files just before releasing file zero.
        # These sizes track accepted writes. They do not promise sync.
        time.sleep(DELAY)
        snapshot = [(Path(work) / str(other)).stat().st_size - i * SIZE for other in (1, 2)]
        with mutex:
            assert i not in observations and all(0 <= n <= SIZE for n in snapshot)
            observations[i] = snapshot

    class Server(ThreadingHTTPServer):
        daemon_threads = False
        request_queue_size = 8

        def handle_error(self, request, address):
            import sys
            errors.append(repr(sys.exc_info()[1]))

        def finish_request(self, sock, address):
            sock.settimeout(8)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, BLOCK * 2)
            if context is None:
                super().finish_request(sock, address)
            else:
                with context.wrap_socket(sock, server_side=True) as tls:
                    assert tls.version() == "TLSv1.3"
                    super().finish_request(tls, address)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def do_GET(self):
            assert self.headers["Host"] == f"localhost:{self.server.server_port}"
            assert self.headers["Accept-Encoding"] == "identity"
            _, group, name = self.path.split("/")
            i, j = int(group), int(name)
            content = PAYLOAD[i, j]
            with mutex:
                activity.append((i, j, self.client_address[1], time.monotonic_ns()))
            if profile == "hold-head" and j == 0:
                withhold(i)
            if profile == "delay":
                time.sleep(.025)
            self.send_response(200)
            self.send_header("Content-Length", str(SIZE))
            self.end_headers()
            if profile == "hold-body" and j == 0:
                withhold(i)
            if profile == "skew" and j == 0:
                time.sleep(.035)
            due = time.monotonic()
            for at in range(0, SIZE, BLOCK):
                if profile == "paced" or (profile == "skew" and j != 0):
                    due += BLOCK / (16 * MIB)
                    left = due - time.monotonic()
                    if left > 0:
                        time.sleep(left)
                self.wfile.write(memoryview(content)[at:at + BLOCK])

    with tempfile.TemporaryDirectory() as work, Server(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .005})
        worker.start()
        try:
            binary = "multi" if program == "multi" else "secure" if context else "plain"
            cmd = [".work/measure", f".work/{binary}"]
            if program != "multi":
                cmd.append("waves")
            cmd.extend((server.server_port, work, COUNT, authority))
            if program != "multi":
                cmd.append(program)
            row = timed(binary, cmd)
        finally:
            server.shutdown()
            worker.join()
        assert not errors, errors
        assert sorted(path.name for path in Path(work).iterdir()) == ["0", "1", "2"]
        for j in range(3):
            with (Path(work) / str(j)).open("rb") as source:
                assert hashlib.file_digest(source, "sha256").digest() == EXPECTED[j]
    total = COUNT * 3 * SIZE
    assert row["size"] == total
    assert sorted((i, j) for i, j, _, _ in activity) == sorted(PAYLOAD)
    assert [i for i, _, _, _ in activity] == [i for i in range(COUNT) for _ in range(3)]
    sessions = Counter(port for _, _, port, _ in activity)
    assert len(sessions) == 3 and set(sessions.values()) == {COUNT}, sessions
    gaps = []
    for i in range(COUNT):
        batch = activity[i * 3:i * 3 + 3]
        assert len({r[2] for r in batch}) == 3
        gaps.append(round((batch[-1][3] - batch[0][3]) / 1e6, 4))
    wall = (row["finish"] - row["start"]) / 1e9
    result = dict(protocol="tls" if context else "plain", profile=profile, program=program,
                  trial=trial, position=position, files=3, connections=len(sessions),
                  requests=len(activity), bytes=total, wall_s=round(wall, 6),
                  mib_s=round(total / MIB / wall, 4), first_ms=round(row["first_ms"], 4),
                  client_ms=round(row["elapsed_ns"] / 1e6, 4),
                  rss_mib=round(row["rss_mib"], 4), opening_ms=gaps[0],
                  # Time between the first and last GET arriving at the
                  # origin in the seven groups after connection setup.
                  spread_ms=statistics.median(gaps[1:]), gaps_ms=gaps)
    if profile in ("hold-head", "hold-body"):
        sizes = [n for i in range(COUNT) for n in observations[i]]
        assert len(sizes) == 2 * COUNT
        result.update(progress=sizes, other_complete=sizes.count(SIZE), other_mib=sum(sizes) / MIB)
    for k in ("cpu_ms", "energy_mj", "wakeups", "footprint_mib"):
        if row[k] >= 0:
            result[k] = round(row[k], 4)
    print(json.dumps(result), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="one order per case")
    parser.add_argument("--events", action="store_true", help="compare waiting in turns with taking ready data")
    args = parser.parse_args()
    arrangements = list(itertools.permutations(ACTIVE if args.events else PROGRAMS))
    if args.smoke:
        arrangements = arrangements[:1]
    with tempfile.TemporaryDirectory() as folder:
        ctx, ca = fixture(folder)
        cases = [(p, secure) for p in (WAITS if args.events else PROFILES) for secure in (False, True)]
        for trial, order in enumerate(arrangements):
            for slot in range(len(cases)):
                profile, secure = cases[(trial + slot) % len(cases)]
                for position, program in enumerate(order):
                    measure(program, profile, trial + 1, position + 1,
                            ctx if secure else None, ca if secure else "-")


if __name__ == "__main__":
    main()
