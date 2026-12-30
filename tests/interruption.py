"""Interrupt a synthetic body, then verify every byte, validator and offset."""
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time

from loopback import fixture

MIB = 1024**2
SLICE = bytes(range(251)) * 263
TAG = '"sample-7"'


def content(amount):
    # A slipped or repeated chunk must not yield the same digest. Include
    # position information instead of repeating an identical 64 KiB block.
    data = bytearray()
    for i in range((amount+len(SLICE)-1)//len(SLICE)):
        data.extend(i.to_bytes(8, "little"))
        data.extend(SLICE[8:])
    return bytes(data[:amount])


@contextlib.contextmanager
def serve(tls, data, cut, delay=0, mode="normal", rate=0):
    requests = []
    failures = []
    lock = threading.Lock()
    total = len(data)

    class Server(ThreadingHTTPServer):
        request_queue_size = 24
        daemon_threads = False

        def handle_error(self, request, client_address):
            failures.append(str(sys.exc_info()[1]))

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def __init__(self, request, address, server):
            request.settimeout(8)
            request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            if tls is None:
                super().__init__(request, address, server)
            else:
                with tls.wrap_socket(request, server_side=True) as channel:
                    super().__init__(channel, address, server)

        def log_message(self, *_):
            pass

        def do_GET(self):
            assert self.path == "/data" and self.request_version == "HTTP/1.1"
            self.close_connection = True
            span = self.headers.get("Range")
            tag = self.headers.get("If-Range")
            offset = 0
            end = total
            value = TAG
            if span:
                assert cut and span == f"bytes={cut}-" and tag == TAG, (span, cut, tag)
                offset = cut
                if mode == "shifted":
                    offset += 1
                elif mode == "version":
                    value = '"other"'
                elif mode == "replaced":
                    offset = 0
                    value = '"other"'
                elif mode == "repeat":
                    end -= 73
            else:
                assert tag is None
                if mode == "weak":
                    value = "W/" + TAG
                end = cut or total
            if delay:
                time.sleep(delay / 1000)
            self.send_response(206 if offset else 200)
            if offset:
                self.send_header("Content-Range", f"bytes {offset}-{total-1}/{total}")
            self.send_header("Content-Length", str(total-offset))
            if mode != "missing":
                self.send_header("ETag", value)
            self.send_header("Connection", "close")
            self.end_headers()
            if span and mode in ("version", "replaced", "shifted"):
                # Rejected headers are definitive. Do not rely on an EOF
                # or a full body to trigger the client decision.
                with lock:
                    requests.append((offset, 0))
                return
            if not rate:
                self.wfile.write(memoryview(data)[offset:end])
            else:
                start = time.monotonic()
                for pos in range(offset, end, MIB//4):
                    last = min(pos + MIB//4, end)
                    wait = start + (last-offset)/rate - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
                    self.wfile.write(memoryview(data)[pos:last])
            with lock:
                requests.append((offset, end-offset))

    with Server(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01})
        thread.start()
        try:
            yield server.server_port, requests
        finally:
            server.shutdown()
            thread.join()
    assert not failures, failures


def probe(binary, port, dest, ca):
    return [binary, str(port), "/data", dest, "1", "2000", "8000", "0", "recover", "localhost", ca]


def test(binary, ctx=None, ca="-", *, buffered=False):
    cut = MIB + 23017
    data = content(2*MIB+93)
    for mode in ["normal", "missing", "weak", "shifted", "version", "replaced", "repeat"]:
        with tempfile.TemporaryDirectory() as work, serve(ctx, data, cut, mode=mode) as (port, seen):
            out = Path(work) / "prefix"
            command = probe(binary, port, out, ca)
            if buffered:
                command.append("buffered")
            run = subprocess.run(command, timeout=12, capture_output=True)
            saved = out.read_bytes()
        assert (0, cut) in seen, seen
        if mode == "normal":
            assert run.returncode == 0 and not run.stderr and saved == data, (mode, run)
            assert run.stdout.split()[4] == str(cut).encode() and sorted(seen) == [(0,cut),(cut,len(data)-cut)]
        elif mode in ("shifted", "version", "replaced"):
            assert run.returncode == 1 and run.stderr.strip() == b"range" and len(seen) == 2, (mode, run, seen)
            assert saved == data[:cut]
        else:
            assert run.returncode == 1 and run.stderr.strip() in [b"truncated", b"transfer"], (mode, run)
            if mode == "repeat":
                assert len(seen) == 2 and saved == data[:-73]
            else:
                assert len(seen) == 1 and saved == data[:cut]
    print(("TLS" if ctx else "TCP"), "buffered" if buffered else "slices", "7 interrupted downloads passed, including weak and changed ETags")


if __name__ == "__main__":
    for buffered in (False, True):
        test(sys.argv[1], buffered=buffered)
    if len(sys.argv) > 2:
        with tempfile.TemporaryDirectory() as tmp:
            session = fixture(tmp)
            for buffered in (False, True):
                test(sys.argv[2], *session, buffered=buffered)
