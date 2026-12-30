import sys

if sys.version_info < (3, 12):
    print(r"Python 3.12+ required. Run .\scripts\acceptance.cmd -SetupPython.", file=sys.stderr)
    sys.exit(3)

# Redirected output on Windows can use a legacy encoding. Keep the files UTF-8.
sys.stdout.reconfigure(errors="backslashreplace")

if sys.argv[1:] in (["-SetupPython"], ["-ShowPython"]):
    from python_setup import configure

    sys.exit(configure(sys.argv[1] == "-SetupPython"))

if sys.argv[1:] == ["-SetupFolders"]:
    import os
    from pathlib import Path
    from locations import setup

    sys.exit(setup(Path(os.environ.get("LOCALAPPDATA", "")) / "ShogiAT"))

from inquiry import main

sys.exit(main(sys.argv[1:]))
