"""Build the pinned first-party control in a separate workspace, never as a Rill dependency."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]
    output = root / ".work" / "control-blood"
    output.parent.mkdir(exist_ok=True)
    env = os.environ.copy()
    # Keep Blood's offline and toolchain preferences. Use the existing lock.
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp) / "control"
        shutil.copytree(root / "tests" / "upstream", cwd)
        subprocess.run(["blood", "pkg", "fetch"], cwd=cwd, env=env, check=True, timeout=160)
        subprocess.run(["blood", "check", "--frozen"], cwd=cwd, env=env, check=True, timeout=160)
        subprocess.run(["blood", "lint"], cwd=cwd, env=env, check=True, timeout=160)
        subprocess.run(["blood", "build", "upstream.main", "--release", "-o", output],
                       cwd=cwd, env=env, check=True, timeout=160)
        assert (cwd / "package.lock").read_bytes() == (root / "tests/upstream/package.lock").read_bytes()


if __name__ == "__main__":
    main()
