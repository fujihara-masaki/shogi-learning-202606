"""Test-only entry for one managed seed. Observe the real bundled pip guard."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/acceptance"))
import python_child
sys.path.pop(0)


def watch_network(event, args):
    if event in ("socket.connect", "socket.getaddrinfo"):
        print("unexpected network access", file=sys.stderr, flush=True)
        raise RuntimeError("seed must be offline")


def observe_seed(args):
    # Only reached after the Job handshake, site check and bundled wheel selection.
    sys.addaudithook(watch_network)
    from pip._internal.commands import install
    from pip._internal.utils import misc

    guard = install.protect_pip_from_modification_on_windows
    original_main = sys.modules["__main__"]

    def observe(modifying_pip):
        module = sys.modules["__main__"]
        argv0 = Path(sys.argv[0])
        expected = Path(args[-1]) / "pip" / "__main__.py"
        print(f"guard pid={os.getpid()} modifying={modifying_pip} argv0={argv0.name} "
              f"wheel={argv0 == expected} module={getattr(module.__spec__, 'name', None)} "
              f"temporary={module is not original_main}", file=sys.stderr, flush=True)
        # Simulate only the platform check, never the decision or its exception.
        with patch.object(misc, "WINDOWS", True):
            return guard(modifying_pip=modifying_pip)

    with patch.object(install, "protect_pip_from_modification_on_windows", observe):
        try:
            run_pip(args)
        except SystemExit as exc:
            print(f"exit={exc.code} restored={sys.modules['__main__'] is original_main} "
                  f"argv0={sys.argv[0]}", file=sys.stderr)
            raise


if __name__ == "__main__":
    run_pip = python_child.run_pip
    python_child.run_pip = observe_seed
    python_child.run()
