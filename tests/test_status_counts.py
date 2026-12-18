"""The status writer must never publish numbers that cannot be true: passed + failed == total."""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def run(tmp_path, junit_tests, junit_failures, e2e_line):
    junit = tmp_path / "junit.xml"
    junit.write_text(
        f'<?xml version="1.0"?><testsuites><testsuite name="pytest" tests="{junit_tests}" '
        f'failures="{junit_failures}" errors="0" skipped="0"></testsuite></testsuites>'
    )
    e2e = tmp_path / "e2e.log"
    e2e.write_text(e2e_line + "\n")
    out = tmp_path / "status.json"
    subprocess.run(
        [sys.executable, str(HERE / "scripts" / "status_report.py"), "--junit", str(junit),
         "--e2e", str(e2e), "--out", str(out), "--drill", str(tmp_path / "none.json")],
        check=True, capture_output=True,
    )
    return json.loads(out.read_text())


def test_counts_add_up_when_everything_passes(tmp_path):
    status = run(tmp_path, 14, 0, "RESULT: 18 passed, 0 failed")
    t = status["tests"]
    assert (t["passed"], t["failed"], t["total"]) == (32, 0, 32)


def test_counts_add_up_when_a_test_fails(tmp_path):
    status = run(tmp_path, 14, 0, "RESULT: 18 passed, 1 failed")
    t = status["tests"]
    assert t["passed"] == 32 and t["failed"] == 1
    assert t["total"] == t["passed"] + t["failed"], "a status file may never claim more passes than it counted"


def test_counts_add_up_when_the_unit_suite_fails(tmp_path):
    status = run(tmp_path, 15, 2, "RESULT: 10 passed, 0 failed")
    t = status["tests"]
    assert t["total"] == t["passed"] + t["failed"] == 25
