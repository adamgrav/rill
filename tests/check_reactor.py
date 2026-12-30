"""Exercise the actual optional upstream control on generated loopback content."""
from pathlib import Path
import subprocess
import sys
import tempfile

import bench
import loopback


def exercise(binary):
    def fetch(port, path, ca, count=1):
        return subprocess.run([binary, str(port), "/data", path, str(count), ca],
                              capture_output=True, timeout=15)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        local, ca = loopback.fixture(root, include_ip=True)
        for label, tls, trust in [("plain", None, "-"), ("secure", local, ca)]:
            with bench.serve(len(bench.BLOCK), 0, True, tls) as (port, seen):
                output = root / label
                p = fetch(port, output, trust, 3)
                assert p.returncode == 0 and output.read_bytes() == bench.BLOCK * 3, p
                assert list(seen.values()) == [3]
        other = root / "other"
        other.mkdir()
        dns_only, other_ca = loopback.fixture(other)
        # One correct name under a different issuer, one trusted issuer
        # without the requested IP address. Neither can reach the HTTP server.
        for label, tls in [("issuer", local), ("name", dns_only)]:
            with loopback.serve(tls) as (port, seen):
                output = root / label
                p = fetch(port, output, other_ca)
                assert p.returncode == 4 and not seen and not output.read_bytes(), p
    print("Blood reactor HTTP and HTTPS reuse, private CA and peer identity checks passed")


if __name__ == "__main__":
    exercise(sys.argv[1])
