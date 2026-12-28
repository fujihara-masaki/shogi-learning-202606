"""No candidate discovery from PATH or the directory under review."""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS / "acceptance"))
import python_setup


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.local = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="設定 テスト ")))
        self.path = self.local / "ShogiAT" / "python.txt"
        self.python = self.local / "既存 環境" / "backend" / ".venv" / "Scripts" / "python.exe"
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.local),
                                     atPython=str(self.python)))
        self.enterContext(patch.object(sys, "executable", str(self.python)))

    def configure(self, choice, tty=True):
        stream = io.StringIO()
        with redirect_stdout(stream), patch.object(stream, "isatty", return_value=tty), \
                patch.object(sys, "stdin", stream), patch("builtins.input", return_value=choice):
            code = python_setup.configure(True)
        return code, stream.getvalue()

    def test_keeps_exact_venv_even_with_store_base(self):
        alias = self.local / "WindowsApps" / "python.exe"
        with patch.object(sys, "_base_executable", str(alias)):
            code, output = self.configure("y")
        self.assertEqual(code, 0)
        self.assertIn(str(self.python), output)
        self.assertIn(sys.version.split()[0], output)
        self.assertEqual(self.path.read_text(encoding="utf-8").strip(), str(self.python))
        self.assertFalse((self.path.parent / "reviews").exists())

    def test_invalid_missing_and_alias(self):
        alias = self.local / "WindowsApps" / "python.exe"
        alias.parent.mkdir()
        alias.touch()
        for path in (alias, self.local / "missing.exe", Path("python.exe")):
            with patch.dict(os.environ, atPython=str(path)), patch.object(sys, "executable", str(path)):
                code, text = self.configure("y")
                self.assertEqual(code, 3)
                self.assertIn("-SetupPython", text)
        self.assertFalse(self.path.exists())

    def test_cancel_pipe_and_failed_replace_keep_setting(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"old")
        for choice, tty in (("", True), ("n", True), ("y", False)):
            self.assertEqual(self.configure(choice, tty)[0], 2)
        with patch.object(Path, "replace", side_effect=PermissionError):
            self.assertEqual(self.configure("y")[0], 7)
        self.assertEqual(self.path.read_bytes(), b"old")


@unittest.skipUnless(os.name == "nt", "Windows launcher required")
class WindowsSettingsTests(unittest.TestCase):
    def test_windows_cmd_saved_and_override(self):
        self.check_settings("cmd")

    def test_windows_ps1_saved_and_override(self):
        self.check_settings("ps1")

    def check_settings(self, kind):
        local = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="設定 テスト ")))
        scripts = local / "管理 用" / "scripts"
        shutil.copytree(SCRIPTS, scripts,
                        ignore=shutil.ignore_patterns("*.ps1") if kind == "cmd" else None)
        setting = local / "ShogiAT" / "python.txt"
        # Simulate just the save confirmation in a disposable tool copy. The
        # launcher still has to list, select, probe and persist the interpreter.
        program = scripts / "acceptance" / "__main__.py"
        program.write_text(
            "import sys, builtins\n"
            "if sys.argv[1:] == ['-SetupPython']:\n"
            "    sys.stdin.isatty = sys.stdout.isatty = lambda: True\n"
            "    builtins.input = lambda _: 'y'\n"
            + program.read_text(encoding="utf-8"), encoding="utf-8")
        env = dict(os.environ, LOCALAPPDATA=str(local))
        env.pop("SHOGI_AT_PYTHON", None)
        entry = ([os.environ["ComSpec"], "/d", "/c", str(scripts / "acceptance.cmd")]
                 if kind == "cmd" else ["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                                        str(scripts / "acceptance.ps1")])

        def run(expected, *args, choice=b""):
            proc = subprocess.run(entry + list(args), cwd=local, env=env, input=choice,
                                  capture_output=True, timeout=20)
            self.assertEqual(proc.returncode, expected, (proc.stdout, proc.stderr))

        run(3, "-ShowPython")
        env["SHOGI_AT_PYTHON"] = sys.executable
        run(0, "-SetupPython", choice=b"1\r\n")
        self.assertEqual(Path(setting.read_text(encoding="utf-8").strip()), Path(sys.executable))
        env.pop("SHOGI_AT_PYTHON")
        run(0, "-ShowPython")
        run(2, "-SetupPython", "-PR", "92")
        for bad in ("WindowsApps", "missing"):
            env["SHOGI_AT_PYTHON"] = str(local / bad / "python.exe")
            run(3, "-ShowPython")
        setting.write_text(env.pop("SHOGI_AT_PYTHON"), encoding="utf-8")
        run(3, "-ShowPython")
        env["SHOGI_AT_PYTHON"] = sys.executable
        run(0, "-ShowPython")
