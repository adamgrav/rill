"""Check a separate program without relying on the probe, TLS adapter or test packages."""
from pathlib import Path
import shutil
import subprocess
import tempfile

from loopback import DATA, serve


def main():
    root = Path(__file__).resolve().parents[1]
    license_text = (root / "LICENSE").read_bytes()
    for package in ("rill", "transport", "secure"):
        assert license_text and (root / "packages" / package / "LICENSE").read_bytes() == license_text
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp)
        for package in ("transport", "rill"):
            shutil.copytree(root / "packages" / package, app / "vendor" / package)
        shutil.copytree(root / "examples" / "count", app / "count")
        pin = (root / "workspace.blood").read_text().replace('["packages/*"]', '["count", "vendor/*"]')
        (app / "workspace.blood").write_text(pin)
        subprocess.run(["blood", "check", "--frozen"], cwd=app, check=True, timeout=60)
        subprocess.run(["blood", "build", "count.main", "--release", "--frozen", "-o", "example"],
                       cwd=app, check=True, timeout=120)
        with serve() as (port, seen):
            answer = subprocess.check_output(["./example", str(port)], cwd=app, timeout=8)
        assert answer == f"{len(DATA)*2}\n".encode(), answer
        assert [x[1] for x in seen] == ["/file", "/chunk"] and seen[0][0] == seen[1][0], seen
        with serve() as (port, seen):
            answer = subprocess.check_output(["./example", str(port), "--pooled"], cwd=app, timeout=8)
        assert answer == f"{len(DATA)*3}\n".encode(), answer
        assert len(seen) == 3 and sorted(path for _, path in seen[:2]) == ["/chunk", "/file"], seen
        assert seen[0][0] != seen[1][0] and seen[2][1] == "/file", seen
        assert seen[2][0] in {seen[0][0], seen[1][0]}, seen
        with serve() as (port, seen):
            answer = subprocess.check_output(["./example", str(port), "--events"], cwd=app, timeout=8)
        assert answer == f"{len(DATA)*2}\n".encode(), answer
        assert sorted(path for _, path in seen) == ["/chunk", "/file"], seen
        assert seen[0][0] != seen[1][0], seen
    print("Independent consumer passed for client, pool and ready responses")


if __name__ == "__main__":
    main()
