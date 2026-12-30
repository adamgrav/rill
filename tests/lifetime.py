"""Long-lived keep-alive and silent TLS handshake checks. Loopback only."""
import contextlib
import hashlib
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

from loopback import fixture

COUNT = 8192


def counters(pid):
    """Sample our own child while the response is deliberately withheld."""
    if sys.platform == "darwin":
        rss = subprocess.check_output(["/bin/ps", "-p", str(pid), "-o", "rss="], timeout=5)
        files = subprocess.check_output(["/usr/sbin/lsof", "-a", "-nP", "-p", str(pid), "-Ff"],
                                        timeout=5, stderr=subprocess.DEVNULL)
        return int(rss), sum(l.startswith(b"f") and l[1:].isdigit() for l in files.splitlines())
    root = Path("/proc") / str(pid)
    rss = next(line for line in (root / "status").read_text().splitlines() if line.startswith("VmRSS:"))
    return int(rss.split()[1]), len(list((root / "fd").iterdir()))


@contextlib.contextmanager
def child(binary, output, ca, count, idle, cancel, buffered=False):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.settimeout(8)
        listener.listen(2)
        port = listener.getsockname()[1]
        args = [binary, port, "/next", output, count, idle, 25000, cancel, "-", "localhost", ca]
        if buffered:
            args.append("buffered")
        with subprocess.Popen(list(map(str, args)), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
            try:
                conn, _ = listener.accept()
                with conn:
                    conn.settimeout(8)
                    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    yield p, conn
            finally:
                if p.poll() is None:
                    p.kill()
                p.wait(timeout=5)


def session(binary, tls=None, ca="-", *, buffered=False):
    samples = []
    expected = hashlib.sha256()
    total = 0
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "received"
        with child(binary, output, ca, COUNT, 15000, 0, buffered) as (proc, conn), contextlib.ExitStack() as stack:
            if tls:
                conn = stack.enter_context(tls.wrap_socket(conn, server_side=True))
            stream = stack.enter_context(conn.makefile("rb"))
            for n in range(1, COUNT + 1):
                assert stream.readline(8192) == b"GET /next HTTP/1.1\r\n", n
                for _ in range(12):
                    line = stream.readline(8192)
                    assert line.endswith(b"\r\n"), n
                    if line == b"\r\n":
                        break
                else:
                    raise AssertionError("unexpected request length")
                if n == 512 or n % 1024 == 0:
                    samples.append(counters(proc.pid))
                body = n.to_bytes(4, "big") * (1 + n % 4096)
                interim = b"HTTP/1.1 103 Early\r\nX-Info: yes\r\n\r\n" if n % 7 == 0 else b""
                if n % 19 == 0:
                    body = b""
                    reply = b"HTTP/1.1 204 Empty\r\n\r\n"
                elif n % 2:
                    reply = (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n" +
                             b"%x;i=1\r\n" % len(body) + body + b"\r\n0\r\nX-End: yes\r\n\r\n")
                else:
                    reply = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body
                conn.sendall(interim + reply)
                expected.update(body)
                total += len(body)
            stdout, stderr = proc.communicate(timeout=10)
            assert proc.returncode == 0 and not stderr, (proc.returncode, stderr)
            fields = stdout.split()
            assert fields[:2] == [b"ok", str(total).encode()] and fields[4] == b"true", fields
            assert output.stat().st_size == total
            with output.open("rb") as f:
                assert hashlib.file_digest(f, "sha256").digest() == expected.digest()
        rss, descriptors = zip(*samples)
        label = "TLS" if tls else "TCP"
        print(label, "buffered" if buffered else "slices", "one connection", COUNT, "responses", total, "bytes", "RSS KiB / descriptors", samples)
        assert len(samples) == 9 and min(descriptors) > 0 and len(set(descriptors)) == 1
        # A guard against retaining prior bodies, not an allocator microbenchmark.
        assert max(rss) - min(rss) < 4096


def silent(binary, ca):
    for delay, cancel, expected in [(175, 0, b"timeout"), (4000, 130, b"canceled")]:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "never"
            start = time.monotonic()
            with child(binary, output, ca, 1, delay, cancel) as (proc, conn):
                conn.settimeout(2)
                assert conn.recv(1) == b"\x16"  # the client started TLS
                stdout, stderr = proc.communicate(timeout=2)
                ms = (time.monotonic() - start) * 1000
                assert proc.returncode == 1 and not stdout and stderr.strip() == expected, stderr
                assert not output.stat().st_size
                assert (cancel or delay)-6 < ms < (cancel or delay)+420, ms
                print("TLS handshake", expected.decode(), "total process ms", round(ms, 1))


if __name__ == "__main__":
    session(sys.argv[1])
    session(sys.argv[1], buffered=True)
    if len(sys.argv) > 2:
        with tempfile.TemporaryDirectory() as tmp:
            context, root = fixture(tmp)
            silent(sys.argv[2], root)
            session(sys.argv[2], context, root)
            session(sys.argv[2], context, root, buffered=True)
