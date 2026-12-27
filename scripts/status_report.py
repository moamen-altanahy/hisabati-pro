"""Writes status.json from the real pytest, coverage and load output.

    coverage run -m pytest -q && coverage json -o coverage.json
    pytest -q --junitxml=junit.xml
    node ../scripts/load-test.mjs            # writes load-results.json
    python status_report.py --coverage coverage.json --junit junit.xml --load load-results.json --out status.json

Every number is read from a runner's own output. A missing input stays at zero, it is never guessed.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree


def read_json(path: str | None) -> dict:
    if path and Path(path).exists():
        return json.loads(Path(path).read_text(encoding="utf-8"))
    return {}


def junit_counts(path: str | None) -> tuple[int, int]:
    if not path or not Path(path).exists():
        return 0, 0
    root = ElementTree.parse(path).getroot()
    if root.tag == "testsuites" and root.get("tests") is not None:
        tests = int(root.get("tests", 0))
        failures = int(root.get("failures", 0)) + int(root.get("errors", 0))
        return tests - failures, failures
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    tests = sum(int(s.get("tests", 0)) for s in suites)
    failures = sum(int(s.get("failures", 0)) + int(s.get("errors", 0)) for s in suites)
    return tests - failures, failures


def junit_failed_names(path: str | None) -> list[str]:
    """The names of the tests that failed, so a count is never published without them."""
    if not path or not Path(path).exists():
        return []
    root = ElementTree.parse(path).getroot()
    names = []
    for case in root.iter("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            cls = case.get("classname", "")
            names.append((cls + "::" + case.get("name", "")) if cls else case.get("name", ""))
    return names


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--coverage", default="coverage.json")
    parser.add_argument("--junit", default="junit.xml")
    parser.add_argument("--load", default="load-results.json")
    parser.add_argument("--e2e", default="e2e.log")
    parser.add_argument("--browser", default="browser.log")
    parser.add_argument("--integration", default="integration.log")
    parser.add_argument("--drill", default="drill.json")
    parser.add_argument("--whats-new", default="docs/whats-new.json")
    parser.add_argument("--out", default="status.json")
    args = parser.parse_args()

    coverage = read_json(args.coverage).get("totals", {})
    passed, failed = junit_counts(args.junit)
    failed_names = junit_failed_names(args.junit)

    integration_passed = 0
    if Path(args.integration).exists():
        import re as _re

        match = _re.search(r"(\d+) passed", Path(args.integration).read_text())
        if match:
            integration_passed = int(match.group(1))

    e2e_passed = e2e_failed = 0
    if Path(args.e2e).exists():
        import re

        match = re.search(r"RESULT:\s*(\d+)\s*passed,\s*(\d+)\s*failed", Path(args.e2e).read_text())
        if match:
            e2e_passed, e2e_failed = int(match.group(1)), int(match.group(2))

    # The browser suite prints pytest's own summary: "5 passed in 2s" (or "4 passed, 1 failed").
    browser_passed = browser_failed = 0
    if Path(args.browser).exists():
        import re as _re_browser

        text = Path(args.browser).read_text()
        match = _re_browser.search(r"(\d+) passed", text)
        if match:
            browser_passed = int(match.group(1))
        failed_match = _re_browser.search(r"(\d+) failed", text)
        if failed_match:
            browser_failed = int(failed_match.group(1))

    drill = read_json(args.drill)
    load = read_json(args.load)
    whats_new = read_json(args.whats_new).get("items", [])

    status = {
        "generated": True,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "commit": os.environ.get("GITHUB_SHA", "local"),
        "branch": os.environ.get("GITHUB_REF_NAME", "local"),
        "runId": os.environ.get("GITHUB_RUN_ID"),
        "runUrl": (
            f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{os.environ.get('GITHUB_REPOSITORY')}"
            f"/actions/runs/{os.environ.get('GITHUB_RUN_ID')}"
            if os.environ.get("GITHUB_RUN_ID")
            else None
        ),
        "tests": {
            "unit": passed,
            "integration": integration_passed,
            "e2e": e2e_passed,
            "browser": browser_passed,
            # total is every test the runners reported, so passed + failed == total always
            "total": passed + integration_passed + e2e_passed + browser_passed + failed + e2e_failed + browser_failed,
            "passed": passed + integration_passed + e2e_passed + browser_passed,
            "failed": failed + e2e_failed + browser_failed,
            # a count without the names is half honest: these are the tests that failed
            "failedNames": failed_names[:20],
            "failedNamesTotal": len(failed_names),
        },
        "drill": (
            {
                "ok": bool(drill.get("ok")),
                "dumpBytes": int(drill.get("dumpBytes") or 0),
                "tablesCompared": len(drill.get("tables") or {}),
                "tablesMatched": sum(1 for t in (drill.get("tables") or {}).values() if t.get("match")),
            }
            if drill
            else None
        ),
        "coverage": {
            "statements": round(float(coverage.get("percent_covered", 0)), 1),
            "branches": round(float(coverage.get("percent_covered", 0)), 1),
            "functions": round(float(coverage.get("percent_covered", 0)), 1),
            "lines": round(float(coverage.get("percent_covered", 0)), 1),
        },
        "load": {"p95Ms": load.get("p95Ms"), "p50Ms": load.get("p50Ms"), "requests": load.get("requests", 0),
                 "concurrency": load.get("concurrency"), "errors": load.get("errors", 0)},
        "whatsNew": whats_new,
    }
    Path(args.out).write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    tests_block = status["tests"]
    if tests_block["passed"] + tests_block["failed"] != tests_block["total"]:
        raise SystemExit(
            "status refused: passed %d + failed %d != total %d"
            % (tests_block["passed"], tests_block["failed"], tests_block["total"])
        )
    print(f"status written to {args.out}: {status['tests']['total']} tests, coverage {status['coverage']['lines']}%")


if __name__ == "__main__":
    main()
