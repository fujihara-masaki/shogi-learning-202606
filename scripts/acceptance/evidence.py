"""Durable, separate streams and machine-readable evidence for the four commands."""
import hashlib
import json
import os
import re
import threading
import xml.etree.ElementTree as ET
from contextlib import ExitStack, contextmanager
from pathlib import Path

import children
import resolution
import reviews
import storage
from copy_check import Failure, require


class RecordingError(Exception):
    pass


def pump(reader, sink, failed, digest):
    # Keep draining on ENOSPC so that the supervisor can stop the whole job.
    try:
        with reader:
            while chunk := reader.read(65536):
                if not failed.is_set():
                    try:
                        if sink.write(chunk) != len(chunk):
                            raise OSError
                        digest.update(chunk)
                    except OSError:
                        failed.set()
    except OSError:
        failed.set()


@contextmanager
def streams(logs, name, detail, failed):
    # Never hand the evidence files to the application. A direct file redirect
    # can silently discard a short write even if the tool reports success.
    with ExitStack() as stack:
        readers, writers = [], []
        try:
            storage.validate(logs)
            for channel in ("stdout", "stderr"):
                path = logs / (name + "." + channel)
                sink = stack.enter_context(path.open("xb", buffering=0))
                detail[channel] = "logs/" + path.name
                r, w = os.pipe()
                reader = os.fdopen(r, "rb", buffering=0)
                writer = stack.enter_context(os.fdopen(w, "wb", buffering=0))
                digest = hashlib.sha256()
                thread = threading.Thread(target=pump, args=(reader, sink, failed, digest), daemon=True)
                thread.start()
                readers.append((thread, sink, path, digest))
                writers.append(writer)
        except (OSError, ValueError):
            failed.set()
            raise RecordingError from None
        try:
            yield writers
        finally:
            with children.defer_interrupt():
                for writer in writers:
                    writer.close()
                for thread, sink, path, digest in readers:
                    try:
                        thread.join(children.STOP_SECONDS)
                        if thread.is_alive():
                            raise OSError
                        os.fsync(sink.fileno())
                        if resolution.digest(path) != digest.hexdigest():
                            raise OSError
                        detail.setdefault("sha256", {})[path.name] = digest.hexdigest()
                    except (OSError, ValueError):
                        failed.set()


def pytest_report(path):
    storage.validate(path, directory=False)
    root = ET.fromstring(path.read_bytes())
    suite, = root.findall("testsuite")
    cases = suite.findall("testcase")
    total, skipped, failed, errors = (int(suite.attrib[key]) for key in
                                      ("tests", "skipped", "failures", "errors"))
    if (root.tag != "testsuites" or len(cases) != total
            or len(suite.findall("testcase/skipped")) != skipped
            or len(suite.findall("testcase/failure")) != failed
            or len(suite.findall("testcase/error")) != errors):
        raise ValueError
    return total, skipped, failed + errors, [c.attrib["classname"] + "::" + c.attrib["name"] for c in cases]


def vitest_report(text, front):
    data = json.loads(text, object_pairs_hook=reviews.unique_keys)
    tests, states = [], []
    for suite in data["testResults"]:
        filename = Path(suite["name"]).relative_to(front).as_posix()
        for case in suite["assertionResults"]:
            states.append(case["status"])
            tests.append(filename + "::" + case["fullName"])
    counts = [data[k] for k in ("numTotalTests", "numPassedTests", "numFailedTests",
                                 "numPendingTests", "numTodoTests")]
    total, passed, failed, pending, todo = counts
    if (any(type(n) is not int or n < 0 for n in counts) or len(tests) != total
            or total != passed + failed + pending + todo or states.count("passed") != passed
            or states.count("failed") != failed or data["numPendingTestSuites"]):
        raise ValueError
    return total, pending + todo, failed or data["numFailedTestSuites"] or (data["success"] is not True), tests


def lint_report(text, front):
    banner, sep, items = text.partition("> eslint . --format json")
    if not sep or not banner.strip().endswith(" lint"):
        raise ValueError
    rows = json.loads(items, object_pairs_hook=reviews.unique_keys)
    names = [Path(row["filePath"]).relative_to(front).as_posix() for row in rows]
    if len(set(names)) != len(names) or not all((front / n).is_file() for n in names):
        raise ValueError
    return len(names), 0, any(row["errorCount"] or row["fatalErrorCount"] for row in rows), names


def build_report(text, front):
    if "> tsc -b && vite build" not in text or "dist/index.html" not in text or "built in " not in text:
        raise ValueError
    for project in ("app", "node"):
        if not resolution.read(front / f"node_modules/.tmp/tsconfig.{project}.tsbuildinfo")["version"]:
            raise ValueError
    index = (front / "dist/index.html").read_text(encoding="utf-8")
    assets = re.findall(r'(?:src|href)="/(assets/[\w.-]+\.(?:js|css))"', index)
    if not any(n.endswith(".js") for n in assets) or not all((front / "dist" / n).stat().st_size for n in assets):
        raise ValueError
    return 2, 0, 0, ["tsc -b", "vite build"]


def evaluate(detail, logs, front):
    name = detail["id"]
    try:
        if name == "pytest":
            values = pytest_report(logs / "pytest.xml")
            detail["sha256"]["pytest.xml"] = resolution.digest(logs / "pytest.xml")
        else:
            text = (logs / (name + ".stdout")).read_text(encoding="utf-8")
            values = {"Vitest": vitest_report, "lint": lint_report, "build": build_report}[name](text, front)
        count, skipped, failures, ids = values
    except (KeyError, OSError, TypeError, ValueError, IndexError, ET.ParseError):
        raise Failure(f"{name} 集計不能・必須証拠なし", 8) from None
    detail.update(count=count, skipped=skipped, failed=int(failures),
                  targets_sha256=hashlib.sha256(json.dumps(sorted(ids)).encode()).hexdigest())
    require(not failures, f"{name} 失敗の記録あり", 4)
    require(count > 0 and not skipped, f"{name} 0件または必須スキップ", 8)
