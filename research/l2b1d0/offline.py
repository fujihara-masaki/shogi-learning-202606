"""Reproduce the stock CLI mock on Debian 13 x86_64. Inputs are acquired separately."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

BINARY = "cdcb45aaa01d0f14e298985e09465aebccd47f64ecd298aea44814af7b62bbda"
CATALOG = "1384625c0b6b3e67d3c60da29becea2b017f2c283fc1e2d05b8edafb4698eb10"

# Namespace setup requires capabilities only inside the new user namespace.
# The mock and CLI run with an empty capability bounding set in the fixture root.
ISOLATE = """
set -eu
mount --make-rprivate /
ip link set lo up
test "$(ip -o link show | wc -l)" = 1
if ip route get 192.0.2.1 >/dev/null 2>&1; then exit 91; fi
if ip -6 route get 2001:db8::1 >/dev/null 2>&1; then exit 92; fi
for dev in null random urandom zero; do mount --bind "/dev/$dev" "$1/dev/$dev"; done
cd "$1"
exec /usr/sbin/chroot . /usr/bin/setpriv --no-new-privs --bounding-set=-all --inh-caps=-all --ambient-caps=-all /usr/bin/python3.13 -I -B /case/probe.py "$2"
"""


def copy_runtime(root):
    def copy(path):
        dest = root / path.relative_to("/")
        if not dest.exists():
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(path, dest)
            shutil.copymode(path, dest)

    stdlib = Path("/usr/lib/python3.13")
    shutil.copytree(stdlib, root / "usr/lib/python3.13",
                    ignore=shutil.ignore_patterns("__pycache__", "tests", "test"))
    for path in [Path("/usr/bin/python3.13"), Path("/usr/bin/setpriv"), Path("/bin/dash"),
                 *stdlib.joinpath("lib-dynload").glob("*.so")]:
        copy(path)
        deps = subprocess.check_output(["ldd", str(path)], text=True)
        for match in re.findall(r"(/[^ ()\n]+) \(", deps):
            copy(Path(match))
    (root / "bin/sh").symlink_to("dash")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("models", type=Path)
    args = parser.parse_args()
    for path, digest in [(args.binary, BINARY), (args.models, CATALOG)]:
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise SystemExit("pinned input digest mismatch")
    cases = ("bundled", "stock", "positive", "patch_off", "locked", "search_off", "malformed",
             "missing", "empty", "enum_bad", "no_file", "dup_on", "dup_off", "selector_bad",
             "thread_override", "feature_override", "prefix", "synthetic", "dynamic", "mcp_off",
             "file_change", "resume")
    with tempfile.TemporaryDirectory(prefix="codex-offline-") as directory:
        root = Path(directory)
        for name in ["bin", "etc", "home", "tmp", "dev", "case", "empty", "proc/self"]:
            (root / name).mkdir(parents=True, exist_ok=True)
        copy_runtime(root)
        shutil.copy2(args.binary, root / "bin/codex")
        shutil.copyfile(args.models, root / "case/models.json")
        shutil.copyfile(Path(__file__).with_name("probe.py"), root / "case/probe.py")
        # The static musl CLI needs current_exe(). No host procfs is mounted.
        (root / "proc/self/exe").symlink_to("/bin/codex")
        for dev in ("null", "urandom", "random", "zero"):
            (root / "dev" / dev).touch()
        (root / "etc/hosts").write_text("127.0.0.1 localhost\n::1 localhost\n")
        (root / "etc/passwd").write_text("nobody:x:65534:65534:fixture:/home:/bin/sh\n")
        (root / "etc/group").write_text("nogroup:x:65534:\n")
        for case in cases:
            subprocess.run(["unshare", "-Unmpf", "--keep-caps", "sh", "-ec", ISOLATE,
                            "fixture", str(root), case], check=True, timeout=55,
                           stdin=subprocess.DEVNULL, close_fds=True, cwd=root,
                           env={"PATH": "/usr/sbin:/usr/bin:/bin", "LANG": "C.UTF-8",
                                "HOME": "/home", "CODEX_HOME": "/home/codex"})


if __name__ == "__main__":
    main()
