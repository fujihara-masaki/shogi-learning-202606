"""Only the explicitly selected interpreter reaches this step."""
import os
import sys
import tempfile
from pathlib import Path


def configure(save):
    # Preserve the exact launcher path even if Windows redirects a venv to a Store runtime.
    selected = Path(os.environ.get("atPython", sys.executable))
    if not (selected.is_absolute() and selected.is_file()
            and "windowsapps" not in (p.lower() for p in selected.parts)
            and os.path.samefile(selected, sys.executable)):
        print(r"Python の実体を確認できません。.\scripts\acceptance.cmd -SetupPython で再設定")
        return 3
    print(f"Python {sys.version.split()[0]}  {selected}")
    if not save:
        return 0
    if os.environ.get("SHOGI_AT_PYTHON"):
        print("SHOGI_AT_PYTHON の明示指定がある間は保存値より優先されます。")
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    root = local / "ShogiAT"
    path = root / "python.txt"
    try:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            print("対話端末で設定してください。保存値は変更しません。")
            return 2
        if input("この Python を両入口に保存しますか [y/Enter 取消] ") != "y":
            print("設定取消。保存値は変更しません。")
            return 2
        if not local.is_absolute() or not local.is_dir():
            raise OSError
        root.mkdir(exist_ok=True)
        if any(p.is_symlink() or p.is_junction() for p in (local, root, path)):
            raise OSError
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as fp:
            temp = Path(fp.name)
            fp.write((str(selected) + "\n").encode("utf-8"))
            fp.flush()
            os.fsync(fp.fileno())
        temp.replace(path)
    except (EOFError, KeyboardInterrupt):
        print("設定中断。-ShowPython で確認してください。")
        return 5
    except OSError:
        print(r"設定保存失敗。保存先と権限を確認し .\scripts\acceptance.cmd -SetupPython で再設定")
        return 7
    print("保存しました。新しい端末で -ShowPython を確認してください。")
    return 0
