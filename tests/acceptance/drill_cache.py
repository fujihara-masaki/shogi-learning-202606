"""Compare only cache metadata around an explicit Windows drill, outside its environment patches."""
import json
import os
import unittest

import cache_audit
import storage


def run(case, label):
    runner = unittest.TextTestRunner()
    if os.name != "nt":
        print(f"{label} 通常キャッシュ未測定（Windows 専用）", flush=True)
        result = runner.run(case)
        return result.wasSuccessful() and not result.skipped
    return monitored(case, label, runner)


def monitored(case, label, runner):
    # Preparation.setUp redirects LOCALAPPDATA. Use the original environment
    # before setUp and after unittest has run the case's cleanup callbacks.
    before = cache_audit.cache_snapshot()
    try:
        result = runner.run(case)
    finally:
        normal = cache_audit.comparison(before, cache_audit.cache_snapshot())
        print(f"{label} 通常キャッシュ前後比較", json.dumps(normal), flush=True)
        saved = False
        try:
            if hasattr(case, "local"):
                storage.validate(case.local)
                path = case.local / "cache-comparison.json"
                raw = json.dumps(dict(drill=label, normal=normal)).encode("ascii")
                with path.open("xb") as stream:
                    stream.write(raw)
                storage.validate(path, directory=False)
                saved = path.read_bytes() == raw
        except (OSError, ValueError):
            pass
        if not saved:
            print("通常キャッシュ比較の記録未完了", flush=True)
    return (result.wasSuccessful() and not result.skipped and saved
            and all(value == "unchanged" for value in normal.values()))
