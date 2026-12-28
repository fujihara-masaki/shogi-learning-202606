"""Only the explicitly selected interpreter reaches this step."""
import os
import sys
import tempfile
from pathlib import Path

import storage


def show_location(path):
    # The Store runtime may resolve the launcher's path to a private LocalCache.
    if not path.is_absolute():
        print("Python から見た保存先は不明です。LOCALAPPDATA を確認してください。")
        return
    try:
        location = path.resolve(strict=True)
    except FileNotFoundError:
        location = f"{path}（ファイルなし）"
    except (OSError, RuntimeError, ValueError):
        location = f"{path}（実際の保存先を確認できません）"
    print(f"Python から見た保存先  {location}")


def configure(save):
    # Preserve the exact launcher path even if Windows redirects a venv to a Store runtime.
    selected = Path(os.environ.get("atPython", sys.executable))
    try:
        valid = (selected.is_absolute() and selected.is_file()
                 and "windowsapps" not in (p.lower() for p in selected.parts)
                 and os.path.samefile(selected, sys.executable))
    except OSError:
        valid = False
    if not valid:
        print(r"Python の実体を確認できません。.\scripts\acceptance.cmd -SetupPython で再設定")
        return 3
    print(f"Python {sys.version.split()[0]}  {selected}")
    root = Path(os.environ.get("LOCALAPPDATA", "")) / "ShogiAT"
    path = root / "python.txt"
    if not save:
        show_location(path)
        return 0
    if os.environ.get("SHOGI_AT_PYTHON"):
        print("SHOGI_AT_PYTHON の明示指定がある間は保存値より優先されます。")
    try:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            print("対話端末で設定してください。保存値は変更しません。")
            return 2
        if input("この Python を両入口に保存しますか [y/Enter 取消] ") != "y":
            print("設定取消。保存値は変更しません。")
            return 2
        storage.area(root, create=True)
        try:
            storage.validate(path, directory=False)
        except FileNotFoundError:
            pass
        with tempfile.NamedTemporaryFile(dir=root, delete_on_close=False) as fp:
            temp = Path(fp.name)
            fp.write((str(selected) + "\n").encode("utf-8"))
            fp.flush()
            os.fsync(fp.fileno())
            fp.close()
            storage.validate(temp, directory=False)
            temp.replace(path)
    except (EOFError, KeyboardInterrupt):
        print("設定中断。-ShowPython で確認してください。")
        return 5
    except (OSError, ValueError):
        show_location(path)
        print(r"設定保存失敗。入口と Python の保存先・権限・空き容量を確認してから "
              r".\scripts\acceptance.cmd -SetupPython で再設定してください。")
        return 7
    show_location(path)
    print("新しい端末で -ShowPython を確認してください。")
    return 0
