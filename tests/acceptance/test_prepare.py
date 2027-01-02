"""Real offline clone/fetch, synthetic PR metadata. Never use the real review area."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_inquiry import SECRET, USER, github, inquiry, pull, reviews
import children
import copy_check
import listeners
import locations
import prepare


def git(folder, *args):
    program = copy_check.executable()
    env = children.environment(folder, program)
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.org",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.org")
    return subprocess.check_output([program, "-c", "core.autocrlf=false",
                                    "-c", "maintenance.auto=false", "-c", "gc.auto=0", *args],
                                   cwd=folder, env=env).decode().strip()


def fixture(folder, materials=None):
    folder.mkdir()
    git(folder, "init", "-q", "--template=", "-b", "integration")
    for name in ("消す.txt", "旧 名", "tracked"):
        (folder / name).write_bytes(name.encode())
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "ancestor")
    git(folder, "switch", "-qc", "feature")
    (folder / "旧 名").rename(folder / "新 名")
    (folder / "消す.txt").unlink()
    (folder / "tracked").write_bytes(b"changed")
    files = [{"filename": "新 名", "previous_filename": "旧 名", "status": "renamed"},
             {"filename": "消す.txt", "status": "removed"},
             {"filename": "tracked", "status": "modified"}]
    for name, content in (("backend/.env.example", "DB=example"),
                          ("backend/tests/fixtures/yaneuraou_book_sample.db", "sample"),
                          (".gitignore", ".env\nignored/\n.venv/\nnode_modules/\n"), (".gitattributes", "tracked filter=trap\n"),
                          ("scripts/acceptance/__main__.py", "raise SystemExit(99)")):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(content.encode())
        files.append({"filename": name, "status": "added"})
    for name, blob in (materials or {}).items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(blob)
        files.append({"filename": name, "status": "added"})
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "feature")
    git(folder, "update-ref", "refs/pull/92/head", "HEAD")
    head = git(folder, "rev-parse", "HEAD")
    tree = git(folder, "rev-parse", "HEAD^{tree}")
    git(folder, "switch", "-q", "integration")
    (folder / "base-only").touch()
    git(folder, "add", ".")
    git(folder, "commit", "-qm", "base moves independently")
    base = git(folder, "rev-parse", "HEAD")
    pr = pull(head, base, changed_files=len(files))
    pr["base"]["ref"] = "integration"
    return pr, tree, files


class ListenerJobTests(unittest.TestCase):
    def test_original_requires_direct_owner_and_job_membership(self):
        child = dict(pid=101, created_filetime=123)
        owner = dict(child, in_job=True)
        listeners.verify_job(owner, original=child)
        for change in (dict(pid=102, in_job=False), dict(pid=102), dict(created_filetime=456),
                       dict(in_job=False), dict(in_job=None)):
            with self.subTest(change=change), self.assertRaises(AssertionError):
                listeners.verify_job(dict(owner, **change), original=child)

    def test_replacement_requires_confirmed_non_membership(self):
        owner = dict(launcher=201, pid=202, in_job=False)
        listeners.verify_job(owner)
        for member in (True, None):
            with self.subTest(member=member), self.assertRaises(AssertionError):
                listeners.verify_job(dict(owner, in_job=member))


class Preparation(unittest.TestCase):
    option = "-PrepareOnly"
    materials = None

    def create_local(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="準備 AT ")
        self.addCleanup(self.temporary.cleanup)
        return Path(self.temporary.name).resolve()

    def make_origin(self):
        return fixture(self.origin, self.materials)

    def setUp(self):
        self.local = self.create_local()
        self.root = self.local / "ShogiAT"
        self.origin = self.local / "取得 元"
        self.normal = self.local / "通常 用"
        self.previous = self.local / "既存 受入"
        self.normal.mkdir()
        self.previous.mkdir()
        self.pr, self.tree, self.files = self.make_origin()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.local)))
        if os.name != "nt":
            self.enterContext(patch.object(reviews, "current_user", return_value=USER))
        self.enterContext(patch.object(github, "get", side_effect=self.get))
        # Only this process can accept fixture reviews and file:// transport.
        self.enterContext(patch.object(reviews, "SCHEMA", "fixture-review-v1"))
        self.enterContext(patch.object(copy_check, "REMOTE", self.origin.as_uri()))
        self.enterContext(patch.object(copy_check, "PROTOCOL", "file"))
        self.assertEqual(self.setup_folders(), 0)
        self.record = reviews.make_record(inquiry.inquire(92, self.root), reviews.current_user(), [])
        reviews.publish(self.root, 92, [], self.record)
        self.review = next(self.root.glob("reviews/*/92/*/*.json"))
        self.enterContext(patch("builtins.input", side_effect=AssertionError("unexpected prompt")))

    def setup_folders(self):
        with patch.object(sys.stdin, "isatty", return_value=True), \
                redirect_stdout(io.StringIO()), patch.object(sys.stdout, "isatty", return_value=True), \
                patch("builtins.input", side_effect=[str(self.normal), str(self.previous), "y"]):
            return locations.setup(self.root)

    def get(self, path):
        if path == "/pulls/92":
            return self.pr, ""
        if path.startswith("/git/commits/"):
            return {"sha": self.pr["head"]["sha"], "tree": {"sha": self.tree}}, ""
        if path == "/pulls/92/files?per_page=100&page=1":
            return self.files, ""
        if path.startswith("/compare/"):
            raise github.Unavailable("比較不能")
        self.fail(path)

    def run_prepare(self, expected, save=True):
        before = set(self.root.glob("runs/*"))
        env, cwd = dict(os.environ), Path.cwd()
        with redirect_stdout(io.StringIO()) as output:
            code = inquiry.main(["-PR", "92", self.option])
        text = output.getvalue()
        self.assertEqual(env, dict(os.environ))
        self.assertEqual(cwd, Path.cwd())
        self.assertEqual(code, expected, text)
        self.assertNotIn(SECRET, text)
        if self.option == "-RunCommon4":
            self.assertIn("共通5工程未完了／受入未判定", text)
        else:
            self.assertIn(prepare.UNTESTED, text)
        if not save:
            return text
        directory, = set(self.root.glob("runs/*")) - before
        data = json.loads((directory / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(data, json.loads((directory / "ledger.json").read_text(encoding="utf-8")))
        self.assertEqual(data["exit_code"], code)
        self.assertEqual(data["acceptance"], "未判定")
        if self.option != "-RunCommon4":
            self.assertFalse(data["automatic_tests"] or data["execution_allowed"])
        self.assertNotIn(SECRET, json.dumps(data))
        self.assertNotIn(reviews.current_user() or USER, json.dumps(data))
        md = (directory / "result.md").read_text(encoding="utf-8")
        for key in ("id", "reason", "decision", "next", "stop", "recording"):
            self.assertIn(data[key], md)
            self.assertIn(data[key], text)
        if code:
            self.assertNotIn(prepare.COMPLETE, text)
        return data

    def test_twice_real_git_independent_and_clean(self):
        before = self.review.read_bytes()
        env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "filter.trap.smudge",
               "GIT_CONFIG_VALUE_0": "exit 88", "GIT_DIR": str(self.normal),
               "GIT_OBJECT_DIRECTORY": str(self.previous), "GIT_WORK_TREE": str(self.normal)}
        with patch.dict(os.environ, env):
            first = self.run_prepare(0)
            second = self.run_prepare(0)
        self.assertEqual(self.review.read_bytes(), before)
        self.assertNotEqual(first["id"], second["id"])
        for data in (first, second):
            self.assertEqual(data["review_id"], self.record["review_id"])
            self.assertEqual(data["stop"], "終了確認済み")
            self.assertEqual(data["decision"], prepare.COMPLETE)
            self.assertTrue(data["local"]["clean"])
            self.assertNotEqual(data["local"]["merge_base"], data["local"]["base"])
            self.assertTrue(all(c["stopped"] for c in data["children"]))
            repo = self.root / data["work"] / "repo"
            self.assertEqual((repo / "tracked").read_bytes(), b"changed")
            self.assertEqual(git(repo, "rev-parse", "HEAD"), self.pr["head"]["sha"])
            self.assertEqual(git(repo, "branch", "--show-current"), "")
            self.assertFalse((repo / "base-only").exists())
            self.assertFalse((repo / ".git/objects/info/alternates").exists())
        self.assertFalse((self.root / first["work"] / "repo/tracked").samefile(
            self.root / second["work"] / "repo/tracked"))

    def test_no_approval_no_copy(self):
        self.review.unlink()
        with patch("subprocess.Popen") as launch:
            data = self.run_prepare(2)
            launch.assert_not_called()
        self.assertIn("-ReviewAndRun", data["next"])
        self.assertFalse(list((self.root / "work").iterdir()))

    def test_approval_requirements(self):
        from copy import deepcopy

        original = self.review.read_bytes()
        snapshot = deepcopy(self.pr)
        blocked = self.review.parents[1] / ".pending"
        duplicate = self.review.with_name("older.json")
        for reason in ("practice", "owner", "revoked", "duplicate", "pending", "prepare",
                       "definition", "mapping", "tree", "closed", "merged", "fork", "files"):
            with self.subTest(reason=reason), patch("subprocess.Popen") as launch:
                self.pr = deepcopy(snapshot)
                data = json.loads(original)
                if reason == "practice":
                    data["schema"] = "other-drill"
                elif reason == "owner":
                    data["user_id"] += "-other"
                elif reason == "revoked":
                    data["revoked_at"] = reviews.utc_now()
                elif reason == "duplicate":
                    duplicate.write_text(json.dumps(dict(data, review_id="older")), encoding="utf-8")
                elif reason == "pending":
                    blocked.mkdir()
                elif reason == "prepare":
                    data["scope"]["permissions"].remove("prepare")
                elif reason == "definition":
                    data["scope"]["definitions"] += "-old"
                elif reason == "mapping":
                    data["scope"]["mapping"] += "-old"
                elif reason == "tree":
                    data["target"]["tree"] = "1" * 40
                elif reason == "closed":
                    self.pr.update(state="closed")
                elif reason == "merged":
                    self.pr.update(state="closed", merged=True, merge_commit_sha="2" * 40)
                elif reason == "fork":
                    self.pr["head"]["repo"].update(id=111, full_name="test/test")
                else:
                    self.pr["changed_files"] += 1
                self.review.write_text(json.dumps(data), encoding="utf-8")
                self.run_prepare(2)
                launch.assert_not_called()
                if blocked.exists():
                    blocked.rmdir()
                duplicate.unlink(missing_ok=True)
        self.assertFalse(list((self.root / "work").iterdir()))

    def test_arguments_and_unchanged_modes(self):
        with patch("subprocess.Popen") as launch, redirect_stdout(io.StringIO()):
            for option in ("-ReviewAndRun", "-PlanOnly", "-RevokeReview", "-PrepareOnly", "-PrepareDependencies"):
                self.assertEqual(inquiry.main(["-PrepareOnly", "-PR", "92", option]), 2)
            for args in ([], ["-PlanOnly"], ["-ReviewAndRun"]):
                self.assertEqual(inquiry.main(["-PR", "92", *args]), 0)
            launch.assert_not_called()
        self.assertFalse(list((self.root / "work").iterdir()))

    def test_fetched_head_and_base_mismatch(self):
        for ref in ("refs/pull/92/head", "refs/heads/integration"):
            with self.subTest(ref=ref):
                old = git(self.origin, "rev-parse", ref)
                git(self.origin, "update-ref", ref, "integration^")
                data = self.run_prepare(2)
                self.assertIn("base", data["reason"])
                self.assertEqual(list((self.root / data["work"] / "repo").iterdir()),
                                 [self.root / data["work"] / "repo/.git"])
                git(self.origin, "update-ref", ref, old)

    def test_local_diff_must_match_including_previous_and_deleted(self):
        for row, key, name in ((0, "previous_filename", "別名"), (1, "filename", "別の削除")):
            with self.subTest(row=row), patch.dict(self.files[row], {key: name}):
                data = self.run_prepare(2)
                self.assertIn("全差分が不一致", data["reason"])
                self.assertNotIn("checkout", [c["command"] for c in data["children"]])

    def test_changes_after_fetch_block_checkout(self):
        fetch = copy_check.Copy.fetch
        for change in ("head", "base", "tree", "files", "revoke", "history", "offline"):
            def race(copy, target):
                fetch(copy, target)
                if change in ("head", "base"):
                    self.pr[change]["sha"] = "a" * 40
                elif change == "tree":
                    self.tree = "f" * 40
                elif change == "files":
                    self.files[0]["previous_filename"] = "更新"
                elif change == "offline":
                    github.get.side_effect = github.Unavailable("通信障害")
                else:
                    record = dict(self.record)
                    if change == "revoke":
                        record.update(revoked_at=reviews.utc_now())
                    else:
                        record.update(approved_at="2025-01-01T00:00:00Z")
                    self.review.write_text(json.dumps(record), encoding="utf-8")

            with self.subTest(change=change), patch.object(copy_check.Copy, "fetch", race):
                data = self.run_prepare(2)
                self.assertNotIn("checkout", [c["command"] for c in data["children"]])
                self.assertIn("head", data["local"])
                self.pr["head"]["sha"] = self.record["target"]["head"]
                self.pr["base"]["sha"] = self.record["target"]["base"]
                self.tree = self.record["target"]["tree"]
                self.files[0]["previous_filename"] = "旧 名"
                github.get.side_effect = self.get
                self.review.write_text(json.dumps(self.record), encoding="utf-8")

    def test_last_minute_revocation(self):
        verify = copy_check.Copy.verify

        def revoke(copy, target):
            verify(copy, target)
            if copy.run.data["stage"] == "最終照合":
                self.review.write_text(json.dumps(dict(self.record, revoked_at=reviews.utc_now())),
                                       encoding="utf-8")

        with patch.object(copy_check.Copy, "verify", revoke):
            data = self.run_prepare(2)
        self.assertEqual(data["approval"], "失効")
        self.assertTrue(data["local"]["clean"])

    def test_no_overwrite_before_checkout(self):
        original = copy_check.Copy.checkout

        def dirty(copy, target):
            (copy.repo / "tracked").write_bytes(b"keep")
            original(copy, target)

        with patch.object(copy_check.Copy, "checkout", dirty):
            data = self.run_prepare(3)
        self.assertEqual((self.root / data["work"] / "repo/tracked").read_bytes(), b"keep")

    def test_dirty_checkout(self):
        original = copy_check.Copy.checkout
        for kind in ("tracked", "index", "skip", "unknown", "ignored/data", "backend/.env",
                     ".venv", "node_modules", ".e2e", "db.sqlite", "hardlink", "alternates"):
            def dirty(copy, target):
                original(copy, target)
                path = copy.repo / kind
                if kind == "index":
                    git(copy.repo, "rm", "-q", "--cached", "tracked")
                elif kind == "skip":
                    git(copy.repo, "update-index", "--skip-worktree", "tracked")
                    (copy.repo / "tracked").write_bytes(b"hidden")
                elif kind in (".venv", "node_modules", ".e2e"):
                    path.mkdir()
                elif kind == "hardlink":
                    path.hardlink_to(copy.repo / "tracked")
                elif kind == "alternates":
                    (copy.meta / "objects/info/alternates").touch()
                else:
                    path.parent.mkdir(exist_ok=True)
                    path.write_bytes(b"unexpected")

            with self.subTest(kind=kind), patch.object(copy_check.Copy, "checkout", dirty):
                self.run_prepare(3)

    def test_reject_tracked_live_files_and_unsafe_names(self):
        for name in ("backend/.env", "frontend/.env.local", "frontend/.env.production",
                     "backend/data/shogi.db", "backend/data/next_move.db", "a/.venv/x",
                     "node_modules/x", ".e2e/db", "foo:stream", "../outside", ".GIT/config"):
            with self.subTest(name=name), self.assertRaises(copy_check.Failure):
                copy_check.check_file(name)

    def test_links_and_aliases(self):
        for a, b in ((self.normal, self.normal), (self.normal, self.root / "work"),
                     (self.local, self.previous), (locations.TOOL, self.previous)):
            with self.assertRaises(ValueError):
                locations.layout(self.root, a, b)
        alias = self.local / "alias"
        if os.name == "nt":
            subprocess.run([os.environ["ComSpec"], "/d", "/c", "mklink", "/J", str(alias),
                            str(self.normal)], check=True, capture_output=True)
        else:
            alias.symlink_to(self.normal, target_is_directory=True)
        with self.assertRaises(ValueError):
            locations.layout(self.root, alias, self.previous)
        work = self.root / "work"
        work.rmdir()
        alias.rename(work)
        with patch("subprocess.Popen") as launch:
            self.run_prepare(3)
            launch.assert_not_called()
        self.assertFalse(list(self.normal.iterdir()))

    def test_replaced_protected_folder_missing_setting_low_space(self):
        with patch("subprocess.Popen") as launch:
            self.previous.rename(self.local / "prior")
            self.previous.mkdir()
            self.run_prepare(3)
            self.assertEqual(self.setup_folders(), 0)
            usage = shutil.disk_usage(self.root)._replace(free=1)
            with patch.object(shutil, "disk_usage", return_value=usage):
                self.assertIn("容量", self.run_prepare(3)["reason"])
            (self.root / locations.SETTING).unlink()
            self.run_prepare(3)
            launch.assert_not_called()

    def test_exclusion_and_abnormal_previous_run(self):
        with patch("subprocess.Popen") as launch:
            with locations.exclusive():
                self.run_prepare(2, save=False)
            (self.root / ".preparing").mkdir()
            self.run_prepare(6)
            launch.assert_not_called()
        self.assertTrue((self.root / ".preparing").exists())

    def test_record_failure_before_children_and_during_publish(self):
        with patch.object(locations, "write", side_effect=OSError(SECRET)), \
                patch("subprocess.Popen") as launch:
            text = self.run_prepare(7, save=False)
            self.assertNotIn(prepare.COMPLETE, text)
            launch.assert_not_called()
        write = locations.write
        for name in ("result.md", "result.json", "ledger.json"):
            failed = False

            def fail(path, content):
                nonlocal failed
                if not failed and path.name == name and prepare.COMPLETE in content:
                    failed = True
                    raise OSError
                write(path, content)

            with self.subTest(name=name), patch.object(locations, "write", fail):
                self.assertIn("未確定", self.run_prepare(7)["recording"])

    def test_timeout_interrupt_and_stop_unknown(self):
        for error, code in ((subprocess.TimeoutExpired("git", 1), 3), (KeyboardInterrupt(), 5)):
            with patch.object(subprocess.Popen, "communicate", side_effect=error):
                self.assertEqual(self.run_prepare(code)["stop"], "終了確認済み")
        stop = children.stop

        def unknown(*args):
            stop(*args)
            return False

        with patch.object(children, "stop", unknown):
            self.assertEqual(self.run_prepare(6)["stop"], "停止未完了")

    def test_child_environment_allowlist(self):
        keys = ("SHOGI_DB_PATH", "NEXT_MOVE_DB_PATH", "SHOGI_CORS_ORIGINS", "VITE_API_BASE",
                "E2E_PORT", "PYTHONPATH", "PYTHONHOME", "NODE_OPTIONS", "GITHUB_TOKEN",
                "PLAYWRIGHT_CHROMIUM_EXECUTABLE", "GIT_ASKPASS", "GIT_SSH_COMMAND")
        with patch.dict(os.environ, {k: SECRET for k in keys}):
            env = children.environment(self.local, Path(sys.executable))
            raw = subprocess.check_output([sys.executable, "-I", "-S", "-B", "-c",
                                           "import os; print(any(k in os.environ for k in " + repr(keys) + "))"],
                                          cwd=self.local, env=env)
            self.assertEqual(raw.strip(), b"False")
            self.assertFalse((self.local / "%SystemDrive%").exists())

    def test_protection_and_listener_takeover(self):
        self.check_guards(inject_failures=True)

    def check_guards(self, *, inject_failures):
        with ExitStack() as stack:
            guards = []
            for folder in (self.normal, self.previous):
                git(folder, "init", "--template=", "-q")
                tracked = folder / "tracked"
                tracked.write_bytes(b"before")
                git(folder, "add", ".")
                git(folder, "commit", "-qm", "guard")
                tracked.write_bytes(folder.name.encode())
                (folder / "dummy.db").write_bytes(b"dummy " + folder.name.encode())
                guards.append(stack.enter_context(listeners.independent(self.local, folder.name + ".ready")))

            def snapshot():
                return [(git(folder, "diff", "--binary"), (folder / "dummy.db").read_bytes(),
                         listeners.evidence(*guard)) for folder, guard in zip(
                             (self.normal, self.previous), guards)]

            before = snapshot()
            data = self.run_prepare(0)
            self.assertEqual(before, snapshot())
            if inject_failures:
                with patch.object(subprocess.Popen, "communicate", side_effect=KeyboardInterrupt):
                    self.run_prepare(5)
                self.assertEqual(before, snapshot())
                with patch.object(copy_check.Copy, "fetch", side_effect=copy_check.Failure("失敗")):
                    self.run_prepare(3)
                self.assertEqual(before, snapshot())
                with patch.object(locations, "write", side_effect=OSError):
                    self.run_prepare(7, save=False)
                self.assertEqual(before, snapshot())
            proof = listeners.takeover(self.local, data["id"])
            self.assertEqual(before, snapshot())
            proof["guards_unchanged"] = True
            proof["guards"] = [item[2] for item in before]
            path = self.root / "runs" / data["id"] / "listeners.json"
            path.write_text(prepare.encode(proof), encoding="utf-8")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), proof)
            return data, proof

    def test_git_transport_failure(self):
        with patch.object(copy_check, "REMOTE", (self.local / "absent").as_uri()):
            data = self.run_prepare(2)
        self.assertIn("clone", data["reason"])
        self.assertEqual(data["stop"], "終了確認済み")
        self.assertEqual(data["stages"]["承認版展開"]["state"], "未実施")

    def test_real_timeout_on_private_child(self):
        entry = {}
        with listeners.original_listener(self.local, entry) as child:
            # Leave stdin open so the live listener needs the managed stop.
            with self.assertRaises(subprocess.TimeoutExpired):
                child.wait(timeout=0.1)
        self.assertTrue(entry["stopped"])
        self.assertNotIn(child.returncode, (None, 0))

    def test_revoke_during_final_save(self):
        write = locations.write

        def revoke(path, content):
            write(path, content)
            if path.name == "result.json" and prepare.COMPLETE in content:
                self.review.write_text(json.dumps(dict(self.record, revoked_at=reviews.utc_now())),
                                       encoding="utf-8")

        with patch.object(locations, "write", revoke):
            data = self.run_prepare(2)
        self.assertIn("結果保存中", data["reason"])

    def test_first_error_kept_on_report_failure(self):
        write = locations.write

        def fail_once(path, content):
            if path.name == "result.json" and "未確定" not in content:
                raise OSError
            write(path, content)

        with patch.object(locations, "write", fail_once), \
                patch.object(copy_check.Copy, "clone", side_effect=copy_check.Failure("初因")):
            data = self.run_prepare(7)
        self.assertEqual(data["reason"], "初因")

    def test_work_dir_not_reused_or_replaced(self):
        work = self.root / "work" / "previous"
        work.mkdir()
        marker = work / "keep"
        marker.write_bytes(b"before")
        original = copy_check.Copy.clone

        def replace(copy, target):
            original(copy, target)
            copy.repo.rename(copy.work / "old")
            copy.repo.mkdir()

        with patch.object(copy_check.Copy, "clone", replace):
            self.run_prepare(3)
        self.assertEqual(marker.read_bytes(), b"before")

    def test_no_external_git_metadata_or_config(self):
        clone = copy_check.Copy.clone
        for kind in ("commondir", "config", "gitdir", "objects/info/http-alternates"):
            def inject(copy, target):
                clone(copy, target)
                (copy.meta / kind).write_bytes(b"external")

            with self.subTest(kind=kind), patch.object(copy_check.Copy, "clone", inject):
                data = self.run_prepare(3)
                self.assertNotIn("fetch", [c["command"] for c in data["children"]])

    def test_last_minute_pr_change(self):
        verify = copy_check.Copy.verify

        def update(copy, target):
            verify(copy, target)
            if copy.run.data["stage"] == "最終照合":
                self.pr["base"]["sha"] = "d" * 40

        with patch.object(copy_check.Copy, "verify", update):
            data = self.run_prepare(2)
        self.assertEqual(data["final_snapshot"]["base"], "d" * 40)
        self.assertNotEqual(data["expected"]["base"], "d" * 40)

    def check_change_during_final_pull(self, name):
        verify = copy_check.Copy.verify
        pull = github.pull
        checked_repo = None
        changed = False

        def verified(copy, target):
            nonlocal checked_repo
            verify(copy, target)
            if copy.run.data["stage"] == "最終照合":
                checked_repo = copy.repo

        def change_before_reply(pr):
            nonlocal changed
            response = pull(pr)
            if checked_repo is not None and not changed:
                (checked_repo / name).write_bytes(b"late change\n")
                changed = True
            return response

        with patch.object(copy_check.Copy, "verify", verified), \
                patch.object(github, "pull", change_before_reply):
            data = self.run_prepare(3)
        self.assertTrue(changed)
        self.assertFalse(data["local"]["clean"])
        self.assertIn("追跡差分・未追跡・無視ファイル", data["reason"])
        self.assertEqual(data["stages"]["最終照合"]["state"], "中止")
        self.assertEqual((checked_repo / name).read_bytes(), b"late change\n")

    def test_tracked_change_during_final_pull(self):
        self.check_change_during_final_pull("tracked")

    def test_ignored_env_during_final_pull(self):
        self.check_change_during_final_pull(".env")

    def check_protected_runs(self, protected):
        runs = self.root / "runs"
        self.assertFalse(runs.exists())
        (protected / "marker").write_bytes(b"original")
        (protected / "sub").mkdir()
        (protected / "sub" / "dummy.db").write_bytes(b"dummy")
        protected.rename(runs)
        protected.mkdir()

        def snapshot():
            return {path.relative_to(runs): None if path.is_dir() else path.read_bytes()
                    for path in runs.rglob("*")}

        before = snapshot()
        with patch("subprocess.Popen") as launch, \
                patch.object(locations, "write", wraps=locations.write) as write:
            text = self.run_prepare(7, save=False)
            launch.assert_not_called()
            write.assert_not_called()
        self.assertEqual(snapshot(), before)
        self.assertFalse(list(protected.iterdir()))
        self.assertFalse((self.root / ".preparing").exists())
        self.assertNotIn(prepare.COMPLETE, text)
        for message in ("保護対象が重複", "保存できません", "runs", "folders.json"):
            self.assertIn(message, text)

    def test_normal_moved_to_runs_before_reservation(self):
        self.check_protected_runs(self.normal)

    def test_previous_moved_to_runs_before_reservation(self):
        self.check_protected_runs(self.previous)
