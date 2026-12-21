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
         "--e2e", str(e2e), "--integration", str(tmp_path / "integration.log"),
         "--out", str(out), "--drill", str(tmp_path / "none.json")],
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


def test_failures_are_counted_and_named(tmp_path):
    """A project with 3 failures must never publish "33 tests, 33 passing"."""
    cases = "".join('<testcase classname="tests.test_a" name="t%d"/>' % i for i in range(30))
    cases += "".join(
        '<testcase classname="tests.test_a" name="bad%d"><failure message="boom">x</failure></testcase>' % i
        for i in range(3)
    )
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<?xml version="1.0"?><testsuites><testsuite name="pytest" tests="33" failures="3" errors="0">'
        + cases + "</testsuite></testsuites>"
    )
    out = tmp_path / "status.json"
    subprocess.run(
        [sys.executable, str(HERE / "scripts" / "status_report.py"), "--junit", str(junit),
         "--e2e", str(tmp_path / "e2e.log"), "--integration", str(tmp_path / "integration.log"),
         "--out", str(out), "--drill", str(tmp_path / "none.json")],
        check=True, capture_output=True,
    )
    tests = json.loads(out.read_text())["tests"]
    assert tests["total"] == 33, tests
    assert tests["passed"] == 30, tests
    assert tests["failed"] == 3, tests
    assert tests["failedNamesTotal"] == 3, tests
    assert tests["failedNames"][0].endswith("::bad0"), tests


def test_the_integration_count_is_added_when_the_log_exists(tmp_path):
    (tmp_path / "integration.log").write_text("4 passed, 1 warning in 20.00s\n")
    t = run(tmp_path, 14, 0, "RESULT: 18 passed, 0 failed")["tests"]
    assert t["integration"] == 4, t
    # the total is every test the runners reported, so the sum still has to hold
    assert t["total"] == t["passed"] + t["failed"] == 36, t
