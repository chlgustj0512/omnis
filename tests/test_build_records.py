"""Negative controls for application checks and record comparison in build-check.ps1."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

import check_apps
from check_build_records import compare, load, RECORDS


class ApplicationChecks(unittest.TestCase):
    def test_report_failure_before_waiting_for_peer_cleanup(self):
        reported, cleaned = Event(), Event()

        class Errors(StringIO):
            def flush(self):
                if "E_SECOND" in self.getvalue():
                    reported.set()
                super().flush()

        def run(name, exe):
            if name == "first":
                # This check cannot finish until the second failure is visible.
                self.assertTrue(reported.wait(10))
                cleaned.set()
                return CompletedProcess(name, 0, "first\n")
            self.assertEqual(name, "second", "no new checks after failure")
            return CompletedProcess(name, 7, "wrong answer at line 3\n")

        errors = Errors()
        with patch.object(check_apps, "CHECKS", ("first", "second", "third")), \
                patch.object(check_apps, "check", run), redirect_stderr(errors), redirect_stdout(StringIO()):
            self.assertFalse(check_apps.run(Path("unused"), 2))
            self.assertTrue(cleaned.is_set())
        self.assertIn("check_second.py (exit 7)", errors.getvalue())
        self.assertIn("wrong answer at line 3", errors.getvalue())


class Records(unittest.TestCase):
    def test_categories_and_runner_binding(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ref = folder / "references"
            ref.mkdir()
            exe = folder / "runner"
            exe.write_bytes(b"v2")
            digest = sha256(b"v2").hexdigest()
            for name, field in RECORDS.items():
                raw = json.dumps({field: digest, "sources": {"a": "1"}, "binaries": {}, "changes": [1, 2]})
                (folder / name).write_text(raw)
                (ref / name).write_text(raw)
            self.assertEqual(compare(folder, exe, ref), [])
            for name, field in RECORDS.items():
                original = load(ref / name)
                (ref / name).write_text(json.dumps({**original, field: sha256(b"v1").hexdigest()}))
            issues = compare(folder, exe, ref)
            self.assertEqual(len(issues), 3)
            self.assertTrue(all(s.startswith("E_RECORD_RUNNER ") for s in issues))
            # An old runner and a changed result must both be reported.
            path = folder / "REFACTOR-CHECK.json"
            path.write_text(json.dumps({**load(path), "sources": {}, "binaries": {"b": "2"},
                                        "changes": [True, 2]}))
            issues = compare(folder, exe, ref)
            self.assertEqual(len(issues), 6)
            self.assertIn("E_RECORD_RESULT REFACTOR-CHECK.json/changes/0", issues)
            self.assertIn("E_RECORD_SOURCE REFACTOR-CHECK.json/sources/a", issues)
            self.assertIn("E_RECORD_BINARY REFACTOR-CHECK.json/binaries/b", issues)
            exe.write_bytes(b"v3")
            self.assertEqual(sum(s.startswith("E_RECORD_CAPTURE ") for s in compare(folder, exe, ref)), 3)
            path.write_text('{"a":0,"a":1}')
            with self.assertRaisesRegex(ValueError, "E_RECORD_DUPLICATE"):
                compare(folder, exe, ref)
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                compare(folder, exe, ref)


if __name__ == "__main__":
    unittest.main()
