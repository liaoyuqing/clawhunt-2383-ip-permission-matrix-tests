"""Guards that keep the matrix honest.

* test_no_untested_ip_route  -- every /api/ip/* route in the live app must be registered in the
  registry, and vice versa. A new route added without a matrix case makes this fail (the single most
  valuable check for preventing future gaps).
* test_matrix_complete        -- every /api/ip/* interface has all 5 roles represented, and the
  matrix covers the full 15 x 5 = 75 cells (matrix complete).
* test_workflow_lint          -- actionlint the CI workflow when actionlint is installed; skip otherwise.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from app.main import create_app
from app.registry import (ALL_ENDPOINTS, PRIMARY_ENDPOINTS, RESOURCES, ROLE_KEYS,
                          expected_status)


def _ip_routes(app):
    pairs = set()
    for route in app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/ip/"):
            continue
        for method in getattr(route, "methods", set()) or set():
            if method in ("HEAD", "OPTIONS"):
                continue
            pairs.add((method, path))
    return pairs


def test_no_untested_ip_route():
    app = create_app()
    live = _ip_routes(app)
    registered = {(ep.method, ep.path) for ep in ALL_ENDPOINTS}
    untested = live - registered
    stale = registered - live
    assert not untested, f"/api/ip/* routes absent from the matrix registry: {sorted(untested)}"
    assert not stale, f"registry lists routes that do not exist in the app: {sorted(stale)}"


def test_matrix_complete():
    # every declared resource has an interface in the matrix
    by_resource = {r: 0 for r in RESOURCES}
    for ep in PRIMARY_ENDPOINTS:
        assert ep.resource in by_resource, f"unknown resource {ep.resource}"
        by_resource[ep.resource] += 1
    missing = [r for r, n in by_resource.items() if n == 0]
    assert not missing, f"resources without any matrix interface: {missing}"
    # every interface is testable for all 5 roles
    for ep in PRIMARY_ENDPOINTS:
        for role in ROLE_KEYS:
            status = expected_status(ep.kind, role)
            assert isinstance(status, int) and 200 <= status <= 404
    # the matrix is the full interface x role product: 15 x 5 = 75
    assert len(ALL_ENDPOINTS) == len(PRIMARY_ENDPOINTS)
    assert len({(ep.key, role) for ep in PRIMARY_ENDPOINTS for role in ROLE_KEYS}) == 75


def test_workflow_lint():
    actionlint = shutil.which("actionlint")
    wf = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ip-tests.yml"
    assert wf.exists(), f"workflow missing: {wf}"
    if not actionlint:
        pytest.skip("actionlint not installed; workflow file present but not linted locally")
    proc = subprocess.run([actionlint, str(wf)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
