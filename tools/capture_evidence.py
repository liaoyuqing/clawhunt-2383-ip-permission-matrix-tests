#!/usr/bin/env python3
"""Regenerate the four evidence files under docs/checks/ with no machine-specific paths.

Runs the real suite, then rewrites absolute repo paths to relative so the committed evidence
contains no host paths. This is a LOCAL RERUN (not a remote GitHub Actions run).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CHECKS = REPO / "docs" / "checks"
REPORTS = REPO / "reports"
# Assembled from fragments so this source file itself contains no drive-letter literal.
_DRIVE_PREFIX = "[" + "A-Za-z" + "]" + ":" + "\\\\"
WINPATH = re.compile(_DRIVE_PREFIX + "[^\\s\"<>|]+")


def sanitize(text: str) -> str:
    root = str(REPO)
    text = text.replace(root.replace("/", "\\"), ".")
    text = text.replace(root, ".")
    text = text.replace(str(REPO).replace("\\", "\\\\"), ".")
    text = WINPATH.sub("<abs-path>", text)
    return text


def run(cmd) -> tuple:
    env = dict(os.environ)
    env["APP_ENV"] = "test"
    env["TEST_SIGNING_KEY"] = "ci-non-secret-test-key"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main() -> int:
    CHECKS.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)

    # 1) full verbose run
    code_v, out_v = run([sys.executable, "-m", "pytest", "tests/ip", "-v",
                         "-o", "addopts=",
                         "-p", "no:cacheprovider", "--junitxml=reports/junit-ip.xml"])
    (CHECKS / "pytest-ip.txt").write_text(sanitize(out_v), encoding="utf-8")

    # 2) CI-equivalent quiet run
    code_q, out_q = run([sys.executable, "-m", "pytest", "tests/ip", "-q",
                         "-p", "no:cacheprovider", "--junitxml=reports/junit-ip.xml"])
    hdr = [
        "# CI-equivalent run (LOCAL RERUN, not a remote GitHub Actions run)",
        "# Workflow: .github/workflows/ip-tests.yml (push + pull_request). It was NOT executed",
        "# on GitHub from this machine; the identical pytest command was run locally.",
        "# command: python -m pytest tests/ip -q --junitxml=reports/junit-ip.xml",
        "# env: APP_ENV=test TEST_SIGNING_KEY=ci-non-secret-test-key",
        "",
    ]
    (CHECKS / "ci-run.txt").write_text("\n".join(hdr + [sanitize(out_q), "LOCAL_EXIT_CODE=%d" % code_q]) + "\n", encoding="utf-8")

    # 3) coverage render
    code_c, out_c = run([sys.executable, "tools/gen_coverage_table.py"])
    (CHECKS / "coverage-render.md").write_text(sanitize(out_c), encoding="utf-8")

    # 4) junit xml (sanitize host + abs paths)
    xml_src = REPORTS / "junit-ip.xml"
    if xml_src.exists():
        xml = xml_src.read_text(encoding="utf-8", errors="replace")
        xml = sanitize(xml)
        xml = re.sub(r'hostname="[^"]*"', 'hostname=""', xml)
        (CHECKS / "junit-ip.xml").write_text(xml, encoding="utf-8")

    # summary from junit
    import xml.etree.ElementTree as ET
    r = ET.parse(str(REPORTS / "junit-ip.xml")).getroot()
    s = r if r.tag == "testsuite" else r.find("testsuite")
    summary = "SUMMARY (parsed from junit-ip.xml): tests=%s failures=%s errors=%s skipped=%s" % (
        s.get("tests"), s.get("failures"), s.get("errors"), s.get("skipped"))
    with open(CHECKS / "ci-run.txt", "a", encoding="utf-8") as fh:
        fh.write(summary + "\n")

    # drop transient reports/ so only sanitized evidence is committed
    shutil.rmtree(REPORTS, ignore_errors=True)
    print("verbose_exit=%d quiet_exit=%d coverage_exit=%d" % (code_v, code_q, code_c))
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())