"""No candidate discovery from PATH or the directory under review."""
import io
import json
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
from test_inquiry import FILES, UNAPPROVED_MODES, check_common_hold, install_pr92_responses, pull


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

    def test_reports_resolved_setting_location(self):
        redirected = self.local / "LocalCache" / "ShogiAT" / "python.txt"
        with patch.object(Path, "resolve", return_value=redirected):
            code, output = self.configure("y")
        self.assertEqual(code, 0)
        self.assertIn(str(redirected), output)

    def test_show_python_can_diagnose_redirection_without_saving(self):
        redirected = self.local / "LocalCache" / "ShogiAT" / "python.txt"
        with patch.dict(os.environ, SHOGI_AT_PYTHON=str(self.python)), \
                patch.object(Path, "resolve", return_value=redirected), \
                redirect_stdout(io.StringIO()) as output:
            self.assertEqual(python_setup.configure(False), 0)
        self.assertIn(str(redirected), output.getvalue())
        self.assertFalse(self.path.parent.exists())

    def test_show_python_distinguishes_missing_and_unreadable_setting(self):
        for error, expected in ((FileNotFoundError, "ファイルなし"), (PermissionError, "確認できません")):
            with self.subTest(error=error), patch.object(Path, "resolve", side_effect=error), \
                    redirect_stdout(io.StringIO()) as output:
                self.assertEqual(python_setup.configure(False), 0)
                self.assertIn(str(self.path), output.getvalue())
                self.assertIn(expected, output.getvalue())
                self.assertFalse(self.path.parent.exists())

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

    def test_failed_save_shows_python_location_before_retry(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"old")
        private = self.local / "LocalCache" / "ShogiAT" / "python.txt"
        with patch.object(Path, "replace", side_effect=PermissionError), \
                patch.object(Path, "resolve", return_value=private):
            code, output = self.configure("y")
        self.assertEqual(code, 7)
        self.assertIn(str(private), output)
        self.assertIn("設定保存失敗", output)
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


class ProjectVenvTests(unittest.TestCase):
    def setUp(self):
        import venv

        self.local = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="AT1b ")))
        self.project = self.local / "信頼済み プロジェクト"
        folder = self.project / "backend" / ".venv"
        venv.EnvBuilder(with_pip=False).create(folder)
        self.python = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        self.setting = self.local / "ShogiAT" / "python.txt"
        self.alias = self.local / "WindowsApps" / "python.exe"
        self.alias.parent.mkdir()
        self.alias.touch()
        self.env = dict(os.environ, LOCALAPPDATA=str(self.local))
        for name in ("SHOGI_AT_PYTHON", "atPython", "ATPYTHON", "VIRTUAL_ENV"):
            self.env.pop(name, None)
        self.tool = self.local / "scripts" / "acceptance"
        shutil.copytree(SCRIPTS / "acceptance", self.tool)
        # Only the child Python's confirmation and Store base are simulated.
        # The executable, venv, settings file and each process launch are real.
        program = self.tool / "__main__.py"
        program.write_text(
            "import sys, builtins\n"
            f"sys._base_executable = {str(self.alias)!r}\n"
            "sys.stdout.reconfigure(encoding='utf-8')\n"
            "if sys.argv[1:] == ['-SetupPython']:\n"
            "    sys.stdin.isatty = sys.stdout.isatty = lambda: True\n"
            "    builtins.input = lambda _: 'y'\n"
            + program.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertFalse(self.setting.exists())

    def launch(self, args, expected=0, **kwargs):
        proc = subprocess.run(args, env=self.env, cwd=self.local, capture_output=True,
                              timeout=30, **kwargs)
        self.assertEqual(proc.returncode, expected, (proc.stdout, proc.stderr))
        return proc

    def check_selected(self, proc):
        self.assertIn(f"Python {sys.version.split()[0]}  {self.python}".encode(), proc.stdout)
        self.assertIn(f"Python から見た保存先  {self.setting.resolve()}".encode(), proc.stdout)
        self.assertEqual(self.setting.read_text(encoding="utf-8").strip(), str(self.python))
        self.assertFalse((self.local / "ShogiAT" / "reviews").exists())

    def check_inquiries(self, entry):
        summaries = []
        runs = self.setting.parent / "runs"
        for options, code in UNAPPROVED_MODES:
            before = set(runs.glob("*"))
            self.launch([*entry, "-PR", "92", *options], expected=code, input=b"")
            added = set(runs.glob("*")) - before
            self.assertEqual(len(added), 1, options)
            directory, = added
            result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
            if options == ["-RunCommon4"]:
                check_common_hold(self, directory, result)
            self.assertEqual(result["exit_code"], code)
            self.assertEqual(result["decision"], "照会" if code == 0 else "保留")
            self.assertEqual(result["approval"], "未登録")
            self.assertEqual(result["stop"], "起動なし")
            self.assertEqual(result["acceptance"], "未判定")
            self.assertFalse(result["automatic_tests"] or result["execution_allowed"])
            summaries.append((result["mode"], result["decision"], result["reason"], result["next"]))
        self.assertFalse((self.setting.parent / "reviews").exists())
        self.assertFalse((self.setting.parent / "work").exists())
        return summaries

    def test_venv_python_save_and_fresh_process(self):
        # Portable Python-side check only. Windows tests below use the launchers.
        def run(executable, mode):
            return self.launch([executable, "-I", "-S", "-B", self.tool, mode])
        self.check_selected(run(self.python, "-SetupPython"))
        saved = self.setting.read_text(encoding="utf-8").strip()
        self.check_selected(run(saved, "-ShowPython"))

    def test_venv_python_all_modes_offline(self):
        self.check_selected(self.launch([self.python, "-I", "-S", "-B", self.tool, "-SetupPython"]))
        install_pr92_responses(self.tool / "__main__.py", pull(), FILES)
        saved = self.setting.read_text(encoding="utf-8").strip()
        self.check_inquiries([saved, "-I", "-S", "-B", self.tool])

    def setup_from_root(self, expected=0):
        shutil.copy2(SCRIPTS / "acceptance.cmd", self.tool.parent)
        # Two real SET /P prompts. Use a seekable CRLF file and an isolated
        # Japanese console so the caller's console code page never changes.
        answers = f"{self.project}\r\n1\r\n"
        (self.local / "answers.txt").write_bytes(answers.encode("cp932"))
        (self.local / "setup.cmd").write_bytes(
            b'@"%SystemRoot%\\System32\\chcp.com" 932 >nul || exit /b 90\r\n'
            b'@scripts\\acceptance.cmd -SetupPython <answers.txt\r\n')
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        # Make discovery independent of Python installations on the test PC.
        # The only python.exe on PATH is the unusable Store alias.
        with patch.dict(self.env, PROGRAMFILES=str(self.local / "Program Files"),
                        PATH=str(self.alias.parent)):
            entry = [os.environ["ComSpec"], "/d", "/c"]
            self.launch([*entry, r"scripts\acceptance.cmd", "-ShowPython"], expected=3)
            proc = self.launch([*entry, "setup.cmd"], expected, startupinfo=startup,
                               creationflags=subprocess.CREATE_NEW_CONSOLE)
        self.assertIn(b"No candidates found.", proc.stdout)
        return proc

    @unittest.skipUnless(os.name == "nt", "Windows cmd.exe required")
    def test_windows_cmd_trusted_root_then_fresh_cmd(self):
        self.check_selected(self.setup_from_root())
        entry = [os.environ["ComSpec"], "/d", "/c", r"scripts\acceptance.cmd"]
        proc = self.launch([*entry, "-ShowPython"])
        self.assertIn(b"Source: python.txt", proc.stdout)
        self.check_selected(proc)
        self.launch([*entry, "-SetupPython"], expected=2, input=b"\r\n")
        self.check_selected(self.launch([*entry, "-ShowPython"]))

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell 5.1 required")
    def test_windows_ps1_reuses_same_root_selection_as_cmd(self):
        self.check_selected(self.setup_from_root())
        shutil.copy2(SCRIPTS / "acceptance.ps1", self.tool.parent)
        install_pr92_responses(self.tool / "__main__.py", pull(), FILES)
        decisions = []
        for entry in ([os.environ["ComSpec"], "/d", "/c", r"scripts\acceptance.cmd"],
                      ["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                       r"scripts\acceptance.ps1"]):
            with patch.dict(self.env, SHOGI_AT_PYTHON=str(self.alias)):
                self.launch([*entry, "-ShowPython"], expected=3)
            proc = self.launch([*entry, "-ShowPython"])
            self.assertIn(b"Source: python.txt", proc.stdout)
            self.assertIn(b"Launcher file:", proc.stdout)
            self.check_selected(proc)
            decisions.append(self.check_inquiries(entry))
        self.assertEqual(decisions[0], decisions[1])

    @unittest.skipUnless(os.name == "nt", "Windows cmd.exe required")
    def test_windows_cmd_detects_redirected_store_setting(self):
        private = self.local / "LocalCache"
        private.mkdir()
        program = self.tool / "__main__.py"
        program.write_text(f"import os\nos.environ['LOCALAPPDATA'] = {str(private)!r}\n"
                           + program.read_text(encoding="utf-8"), encoding="utf-8")
        proc = self.setup_from_root(expected=7)
        self.assertIn(b"Launcher file:", proc.stderr)
        self.assertIn(b"Store redirection", proc.stderr)
        private_setting = private / "ShogiAT" / "python.txt"
        self.assertEqual(private_setting.read_text(encoding="utf-8").strip(), str(self.python))
        show = [os.environ["ComSpec"], "/d", "/c", r"scripts\acceptance.cmd", "-ShowPython"]
        missing = self.launch(show, expected=3)
        self.assertIn(b"-ShowPython", missing.stderr)
        with patch.dict(self.env, SHOGI_AT_PYTHON=str(self.python)):
            diagnostic = self.launch(show)
        self.assertIn(b"Source: SHOGI_AT_PYTHON", diagnostic.stdout)
        self.assertIn(b"Launcher file:", diagnostic.stdout)
        self.assertIn(str(private_setting.resolve()).encode(), diagnostic.stdout)
        self.assertFalse(self.setting.exists())
