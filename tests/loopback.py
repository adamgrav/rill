"""Short loopback integration tests for the client and optional TLS layer."""
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time

DATA = bytes(range(251)) * 2173 + b"\0end"


def fixture(directory, *, include_ip=False):
    """Ephemeral CA and server certificate. No changes to any trust store."""
    def run(*args):
        subprocess.run(["openssl", *args], cwd=directory, check=True, capture_output=True, timeout=15)

    directory = Path(directory)
    run("req", "-new", "-x509", "-nodes", "-newkey", "rsa:2048", "-days", "1",
        "-subj", "/CN=Rill Local Tests", "-keyout", "ca.key", "-out", "ca.pem",
        "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    run("req", "-new", "-nodes", "-newkey", "rsa:2048", "-subj", "/CN=localhost",
        "-keyout", "leaf.key", "-out", "leaf.csr")
    extra = ",IP:127.0.0.1" if include_ip else ""
    (directory / "ext").write_text(f"subjectAltName=DNS:localhost{extra}\nbasicConstraints=critical,CA:FALSE\n"
                                   "keyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n")
    run("x509", "-req", "-in", "leaf.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial",
        "-days", "1", "-out", "leaf.pem", "-extfile", "ext")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(directory / "leaf.pem", directory / "leaf.key")
    return ctx, str(directory / "ca.pem")


@contextlib.contextmanager
def serve(tls=None, destination=None):
    seen = []
    failures = []
    stop = threading.Event()

    class Server(ThreadingHTTPServer):
        request_queue_size = 128

        def handle_error(self, request, client_address):
            failures.append(str(sys.exc_info()[1]))

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def __init__(self, request, address, server):
            with contextlib.suppress(ConnectionAbortedError, ConnectionResetError, BrokenPipeError, ssl.SSLError):
                request.settimeout(4)
                request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                if tls is None:
                    super().__init__(request, address, server)
                else:
                    with tls.wrap_socket(request, server_side=True) as channel:
                        super().__init__(channel, address, server)

        def log_message(self, *_):
            pass

        def do_GET(self):
            assert self.headers["Host"] == f"localhost:{self.server.server_port}"
            assert self.headers.get("Accept-Encoding") == "identity"
            seen.append((self.client_address[1], self.path))
            if self.path in ("/steps", "/steps-chunked"):
                # The origin cannot progress until the sink has consumed
                # each tiny payload. A size-only batching policy deadlocks.
                pieces = (b"A", b"tiny", b"tail", b"!")
                chunks = self.path.endswith("-chunked")
                if chunks:
                    self.wfile.write(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n")
                else:
                    self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\n")
                pos = (len(seen) - 1) * 10
                for index, piece in enumerate(pieces):
                    if chunks:
                        # End each burst halfway through a framing delimiter.
                        self.wfile.write((b"\n" if index else b"") +
                                         f"{len(piece):x}\r\n".encode() + piece + b"\r")
                    else:
                        self.wfile.write(piece)
                    pos += len(piece)
                    if index == len(pieces)-1:
                        break
                    until = time.monotonic() + 1
                    while destination.stat().st_size != pos:
                        assert time.monotonic() < until, ("payload blocked", self.path, pos)
                        time.sleep(.002)
                if chunks:
                    self.wfile.write(b"\n0\r\n\r\n")
                return
            if self.path == "/unsatisfied":
                assert self.headers["Range"] == "bytes=17291-"
                self.wfile.write(b"HTTP/1.1 416 Range\r\nContent-Range: bytes */3\r\nContent-Length: 0\r\n\r\n")
                return
            if self.path == "/silent":
                stop.wait(3)
                return
            if self.path == "/later":
                self.wfile.write(b"HTTP/1.1 429 Later\r\nRetry-After: 34\r\nContent-Length: 42\r\n\r\n")
                stop.wait(3)
                return
            if self.path == "/trickle":
                self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 25\r\n\r\n")
                for _ in range(25):
                    if stop.wait(.03):
                        return
                    self.wfile.write(b"x")
                return
            if self.path == "/cut":
                self.close_connection = True
                self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\npartial")
                return
            if self.path == "/closed":
                self.close_connection = True
                self.wfile.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n" + DATA)
                return
            if self.path == "/stale":
                self.close_connection = True
                self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
                return
            if self.path == "/none":
                self.wfile.write(b"HTTP/1.1 204 No Content\r\n\r\n")
                return
            if self.path == "/ambiguous":
                self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\nTransfer-Encoding: chunked\r\n\r\n")
                return
            if self.path == "/chunk":
                self.wfile.write(b"HTTP/1.1 103 Hints\r\n\r\nHTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n")
                for i in range(0, len(DATA), 8191):
                    chunk = DATA[i:i+8191]
                    self.wfile.write(f"{len(chunk):x};x=ok\r\n".encode() + chunk + b"\r\n")
                self.wfile.write(b"0\r\nX-End: yes\r\n\r\n")
                return
            if self.path == "/fragment":
                for byte in b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok":
                    self.wfile.write(bytes([byte]))
                    time.sleep(.001)
                return
            payload = DATA
            if self.path.startswith("/range"):
                assert self.headers.get("Range") == "bytes=17291-"
                assert self.headers.get("If-Range") == '"one"'
                self.send_response(206)
                pos = 17292 if self.path == "/range-shift" else 17291
                self.send_header("Content-Range", f"bytes {pos}-{len(DATA)-1}/{len(DATA)}")
                self.send_header("ETag", '"two"' if self.path == "/range-tag" else '"one"')
                payload = DATA[pos:]
            else:
                self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with Server(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01})
        thread.start()
        try:
            yield server.server_port, seen
        finally:
            stop.set()
            server.shutdown()
            thread.join()
    assert not failures, failures


def verify(binary, tls=None, ca="-", *, buffered=False):
    timings = {}
    count = 0

    def case(target, want=DATA, repeat=1, *, error=None, idle=2500, total=8000, cancel=0, offset="-",
             host="localhost", trust=ca, prior=0):
        nonlocal count
        count += 1
        with tempfile.TemporaryDirectory() as work, serve(tls, Path(work) / "download") as (port, seen):
            out = Path(work) / "download"
            args = [binary, port, target, out, repeat, idle, total, cancel, offset, host, trust]
            if buffered:
                args.append("buffered")
            started = time.monotonic()
            p = subprocess.run(list(map(str, args)), capture_output=True, timeout=6)
            ms = (time.monotonic() - started) * 1000
            if error:
                assert p.returncode == 1 and any(x.encode() in p.stderr for x in error.split("|")), (target, p)
                if error.startswith("status 416"):
                    assert b"status 416 wait 0" in p.stderr and out.stat().st_size == 0
                elif error.startswith("status"):
                    assert b"status 429 wait 34" in p.stderr and ms < 1000
                if error in ("canceled", "timeout"):
                    deadline = cancel or min(idle, total)
                    assert deadline-6 < ms < deadline+350, ms
                    timings[target+":"+error] = round(ms, 1)
                if error in ("range", "protocol", "trust", "request"):
                    assert not out.exists() or out.stat().st_size == prior
                if error in ("trust", "request"):
                    assert not seen
                if target == "/stale":
                    assert len(seen) == 1 and out.read_bytes() == b"OK"
            else:
                assert p.returncode == 0, (target, p)
                received = out.read_bytes()
                assert received == want * repeat, (target, len(received), p)
                assert p.stdout.split()[:2] == [b"ok", str(len(received)).encode()]
                assert len(seen) == repeat and len({port for port, _ in seen}) == 1, seen
                assert p.stdout.split()[4] == (b"false" if target == "/closed" else b"true")

    case("/file?x=1", repeat=16)
    case("/none", b"", 3)
    case("/chunk", repeat=8)
    case("/fragment", b"ok")
    case("/steps", b"Atinytail!", 3)
    case("/steps-chunked", b"Atinytail!", 3)
    case("/range", DATA[17291:], repeat=2, offset=17291)
    case("/range-shift", error="range", offset=17291)
    case("/range-tag", error="range", offset=17291)
    case("/ignored", error="range", offset=17291)
    case("/unsatisfied", error="status 416", offset=17291)
    case("/ambiguous", error="protocol")
    case("/cut", error="truncated|transfer")
    case("/stale", repeat=2, error="truncated|transfer|closed")
    case("/silent", error="timeout", idle=130)
    case("/silent", error="canceled", cancel=125)
    case("/trickle", error="canceled", cancel=130)
    case("/trickle", error="timeout", idle=200, total=310)
    case("/later", error="status")
    case("/file\r\nOops: yes", error="request")
    if tls:
        case("/file", host="wrong.invalid", error="trust")
        case("/file", host="127.0.0.1", error="trust")
        case("/file", trust="", error="trust")
    else:
        case("/closed")
        # A plain-only build must not send a cleartext request if asked for TLS.
        case("/file", trust="should-reject", error="trust")
    print(("TLS" if tls else "TCP"), "buffered" if buffered else "slices", count, "passed, total process ms", timings, flush=True)


if __name__ == "__main__":
    for buffered in (False, True):
        verify(sys.argv[1], buffered=buffered)
    if len(sys.argv) > 2:
        with tempfile.TemporaryDirectory() as tmp:
            session = fixture(tmp)
            for buffered in (False, True):
                verify(sys.argv[2], *session, buffered=buffered)
