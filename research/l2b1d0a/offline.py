"""Run only with F's Debian 13 Linux isolation prerequisites. No host CLI invocation."""
import argparse
import importlib.util
from pathlib import Path
import shutil
import subprocess
import tempfile

from catalog_validator import SOURCE, digest, require

HERE = Path(__file__).resolve().parent
F = HERE.parent / "l2b1d0"
F_RUNNER = "cbb9a1eb64ee6612a22054a5f0837c02a1ade935acfc8a0a5221b1185ef6f185"
F_PROBE = "e2fbbf672ff10fcb2765e5d8efb93cedc5c118580a68ba5e0869780bc3cc183e"
CASES = ("dup_on", "dup_off", "selector_bad", "hash_changed", "config_changed",
         "prefix", "synthetic", "thread_override",
         "feature_override", "dynamic", "turn_input", "turn_owner", "resume_denied",
         "w_reply", "clean", "locked", "search_off")
MOUNTS = """
mount --bind "$1/home/locked" "$1/home/locked"
for file in case/locked.json home/locked/config.toml case; do
    mount --bind "$1/$file" "$1/$file"
    mount -o remount,bind,ro "$1/$file"
done
"""


def run(binary, models):
    require(digest((F / "offline.py").read_bytes()) == F_RUNNER, "F runner")
    spec = importlib.util.spec_from_file_location("fixed_runner", F / "offline.py")
    fixed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixed)
    script = fixed.ISOLATE.replace("/case/probe.py", "/case/experiment.py")
    with tempfile.TemporaryDirectory(prefix="offline-") as directory:
        base = Path(directory)
        runtime = base / "runtime"
        for name in ["bin", "etc", "home", "tmp", "dev", "case", "empty", "proc/self"]:
            (runtime / name).mkdir(parents=True, exist_ok=True)
        fixed.copy_runtime(runtime)
        (runtime / "proc/self/exe").symlink_to("/bin/codex")
        for dev in ("null", "urandom", "random", "zero"):
            (runtime / "dev" / dev).touch()
        (runtime / "etc/hosts").write_text("127.0.0.1 localhost\n::1 localhost\n")
        (runtime / "etc/passwd").write_text("nobody:x:65534:65534:fixture:/home:/bin/sh\n")
        (runtime / "etc/group").write_text("nogroup:x:65534:\n")
        for path, dest, expected in [(binary, "bin/codex", fixed.BINARY),
                                     (models, "case/models.json", SOURCE),
                                     (F / "probe.py", "case/probe.py", F_PROBE)]:
            shutil.copy(path, runtime / dest)
            require(digest((runtime / dest).read_bytes()) == expected, "pinned input")
        for name in ("experiment.py", "catalog_validator.py", "rpc_validator.py"):
            shutil.copyfile(HERE / name, runtime / "case" / name)
        for case in CASES:
            with tempfile.TemporaryDirectory(dir=base) as temp:
                root = Path(temp)
                shutil.copytree(runtime, root, symlinks=True, dirs_exist_ok=True)
                # Prepare F fixtures in a separate unprivileged chroot, before sealing the files.
                for phase, setup in [("stage-", script), ("", script.replace("cd ", MOUNTS + "cd ", 1))]:
                    subprocess.run(["unshare", "-Unmpf", "--keep-caps", "sh", "-ec", setup,
                                    "fixture", str(root), phase + case], check=True, timeout=55,
                                   stdin=subprocess.DEVNULL, close_fds=True, cwd=root,
                                   env={"PATH": "/usr/sbin:/usr/bin:/bin", "LANG": "C.UTF-8",
                                        "HOME": "/home", "CODEX_HOME": "/home/locked"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("models", type=Path)
    args = parser.parse_args()
    run(args.binary, args.models)
