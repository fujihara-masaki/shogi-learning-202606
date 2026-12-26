import sys

if sys.version_info < (3, 12):
    print("Python 3.12 or later is required.", file=sys.stderr)
    sys.exit(3)

# Redirected output on Windows can use a legacy encoding. Keep the files UTF-8.
sys.stdout.reconfigure(errors="backslashreplace")

from inquiry import main

sys.exit(main(sys.argv[1:]))
