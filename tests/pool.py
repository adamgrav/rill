"""One-origin pool behavior on generated HTTP/1.1 and HTTPS responses."""
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time

from lifetime import counters
from loopback import fixture


def run(binary, name, ctx=None, ca="-"):
    records, errors, sockets, samples = [], [], [], []
    resumed = threading.Event()
    spawned = threading.Event()

    intervals = (192, 768, 1536, 2304, 3072)

    def synchronized():
        if len(records) in intervals:
            assert spawned.wait(3)
            samples.append(counters(process.pid))
        # The reader must wait for whichever socket becomes ready.
        if len(records) % 48 == 0:
            time.sleep(.002)

    barrier = threading.Barrier(3, action=synchronized, timeout=4)

    class Origin(ThreadingHTTPServer):
        daemon_threads = False

        def handle_error(self, request, address):
            errors.append(repr(sys.exc_info()[1]))

        def finish_request(self, sock, address):
            sock.settimeout(7)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            if ctx is None:
                super().finish_request(sock, address)
            else:
                with ctx.wrap_socket(sock, server_side=True) as tls:
                    super().finish_request(tls, address)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def setup(self):
            super().setup()
            self.serial = len(sockets) + 1
            sockets.append(self.serial)

        def log_message(self, *_):
            pass

        def header(self, status, count, close=False):
            self.send_response(status)
            self.send_header("Content-Length", str(count))
            if close:
                self.send_header("Connection", "close")
            if status == 503:
                self.send_header("Retry-After", "70")
            self.end_headers()

        def do_GET(self):
            assert self.headers["Host"] == f"localhost:{self.server.server_port}"
            assert self.headers["Accept-Encoding"] == "identity"
            path = self.path
            records.append((path, self.serial))
            if path in ("/range", "/wrong"):
                assert self.headers.get("Range") == "bytes=3-7"
                assert self.headers.get("If-Range") == '"one"'
                self.send_response(206)
                self.send_header("Content-Range", "bytes 3-7/10")
                self.send_header("ETag", '"one"' if path == "/range" else '"two"')
                self.send_header("Content-Length", "5")
                self.end_headers()
                self.wfile.write(b"34567")
                if path == "/range":
                    resumed.set()
                else:
                    self.close_connection = True
                return
            assert "Range" not in self.headers
            if path == "/header":
                self.wfile.write(b"HTTP/1.1 103 Early Hints\r\nLink: </a>\r\n\r\n"
                                 b"HTTP/1.1 200 OK\r\nContent-Length: ")
                assert resumed.wait(4), "an incomplete header blocked the other client"
                self.wfile.write(b"5\r\n\r\nfirst")
            elif path == "/middle":
                self.wfile.write(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
                                 b"2\r\nfi\r\n3\r")
                assert resumed.wait(4), "a partial chunk blocked the other client"
                self.wfile.write(b"\nrst\r\n0\r\n\r\n")
            elif path == "/wait":
                assert resumed.wait(4), "start waited for response headers"
                self.header(200, 5)
                self.wfile.write(b"first")
            elif path == "/signal":
                self.header(200, 2)
                self.wfile.write(b"ok")
                resumed.set()
            elif path == "/no-header":
                self.close_connection = True
                with contextlib.suppress(ConnectionResetError, ssl.SSLEOFError):
                    assert self.rfile.read(1) == b""
            elif path in ("/hold", "/keep"):
                self.header(200, 5)
                if path == "/hold":
                    assert resumed.wait(4), "head blocked the other client"
                self.wfile.write(b"first")
            elif path == "/chunk":
                self.wfile.write(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
                                 b"2\r\nse\r\n4\r\ncond\r\n0\r\n\r\n")
            elif path in ("/ok", "/last", "/close", "/next", "/stale"):
                if name == "events":
                    barrier.wait()
                if name == "churn" and len(records) in intervals:
                    # The origin withholds the third response until the
                    # sampler has counted all three active descriptors.
                    assert path == "/last" and spawned.wait(3)
                    samples.append(counters(process.pid))
                body = b"ok" if path in ("/ok", "/close", "/stale") else path[1:].encode()
                self.header(200, len(body), path == "/close")
                self.wfile.write(body)
                if path == "/stale":
                    # Close without advertising this in the header. No
                    # subsequent request may be replayed automatically.
                    self.close_connection = True
            elif path == "/truncated":
                self.header(200, 5)
                self.wfile.write(b"cut")
                self.close_connection = True
            else:
                assert path in ("/refusal", "/cancel", "/timeout", "/undrained", "/open")
                self.header(503 if path == "/refusal" else 200, 12)
                self.close_connection = True
                # These deliberately unfinished bodies must be closed by
                # the caller. They must never receive another request.
                with contextlib.suppress(ConnectionResetError, ssl.SSLEOFError):
                    assert self.rfile.read(1) == b""

    with Origin(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .005})
        worker.start()
        start = time.monotonic()
        try:
            cmd = [binary, "pool", str(server.server_port), ca, name]
            with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as process:
                spawned.set()
                try:
                    output, err = process.communicate(timeout=28)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()
                    raise
            duration = time.monotonic() - start
        finally:
            server.shutdown()
            worker.join()
    assert process.returncode == 0 and not err and output == f"ok {name}\n".encode(), (
        name, process.returncode, output, err, records[-5:], errors)
    assert not errors, (name, errors)
    if name == "overlap":
        assert records == [("/hold", 1), ("/chunk", 2), ("/range", 2)]
    elif name in ("wait", "hold", "header", "middle"):
        ids = dict(records)
        assert len(records) == 3 and ids["/chunk"] == ids["/signal"] != ids["/" + name]
        assert len(sockets) == 2
    elif name.startswith("notify-"):
        ids = dict(records)
        slow = {"notify-cut": "/truncated", "notify-busy": "/refusal"}.get(name, "/no-header")
        assert len(records) == 3 and ids["/ok"] == ids["/last"] != ids[slow]
        assert len(sockets) == 2
        if name == "notify-time":
            assert .273 < duration < 2
        if name == "notify-stop":
            assert .088 < duration < 2
    elif name == "scoped":
        assert records == [("/ok", 1), ("/chunk", 2)]
    elif name == "delayed":
        ids = dict(records)
        assert sorted(ids) == ["/last", "/no-header", "/signal", "/wait"] and len(records) == 4
        assert ids["/signal"] != ids["/wait"] and ids["/last"] != ids["/no-header"]
        assert len(sockets) == 2
    elif name == "expire":
        assert records == [("/keep", 1), ("/ok", 2), ("/next", 3), ("/last", 4)]
    elif name == "wrong":
        assert records == [("/ok", 1), ("/wrong", 1), ("/last", 2)]
    elif name == "stale":
        assert records == [("/stale", 1), ("/last", 2)]
    elif name == "close":
        assert records == [("/open", 1), ("/open", 2)]
    elif name in ("churn", "events"):
        assert len(records) == 3072 and len(sockets) == 66
        retired = set()
        for i in range(0, len(records), 3):
            group = records[i:i + 3]
            retiring = i // 3 % 16 == 15
            expected = ["/ok", "/close" if retiring else "/ok", "/last"]
            assert sorted(r[0] for r in group) == sorted(expected)
            used = {r[1] for r in group}
            assert len(used) == 3 and not retired.intersection(used)
            if retiring:
                retired.add(next(serial for path, serial in group if path == "/close"))
        assert len(retired) == 64 and len(samples) == 5
        rss, descriptors = zip(*samples)
        assert len(set(descriptors)) == 1 and min(descriptors) > 0
        assert max(rss) - min(rss) < 4096
    else:
        assert records == [("/" + name, 1), ("/ok", 2), ("/last", 2)]
    if name == "cancel":
        assert .088 < duration < 2
    if name == "timeout":
        assert .273 < duration < 2
    assert len(sockets) == len(set(r[1] for r in records))
    detail = f" RSS KiB / descriptors {samples}" if samples else ""
    print("TLS" if ctx else "TCP", name, len(records), "requests", len(sockets), "sockets",
          round(duration * 1000), "ms" + detail)


def check(program, ctx=None, ca="-"):
    for name in ("wait", "hold", "header", "middle", "notify-cut", "notify-busy", "notify-stop",
                 "notify-time", "scoped", "overlap", "delayed", "cancel", "timeout", "undrained", "refusal", "truncated",
                 "expire", "wrong", "stale", "close", "churn", "events"):
        run(program, name, ctx, ca)


if __name__ == "__main__":
    check(sys.argv[1])
    if len(sys.argv) > 2:
        with tempfile.TemporaryDirectory() as work:
            check(sys.argv[2], *fixture(work))
