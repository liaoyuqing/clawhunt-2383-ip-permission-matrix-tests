#!/usr/bin/env python3
"""Generate the interface x role coverage table from pytest collection results.

Usage:
    python tools/gen_coverage_table.py [--out docs/coverage-matrix.md]

It runs pytest --collect-only -q tests/ip, parses the generated
test_matrix[<interface>@<role>] node ids, and renders:
  1. a rollup table  (8 resources x 5 roles)
  2. a detail table  (all /api/ip/* interfaces x 5 roles)
A cell shows PASS when the operation is allowed for that role, else the exact 4xx code.
Any (interface, role) pair with no collected case is rendered blank and reported as a gap.
Exit code 1 if any gap exists.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app.registry import PRIMARY_ENDPOINTS, RESOURCES, ROLES, expected_status  # noqa: E402

CASE_RE = re.compile(r"test_matrix\[([^\]]+)@([a-z_]+)\]")

CRED_LABEL = {"session": "会话", "token": "签名 token", "hmac": "HMAC 签名"}


def collect_ids() -> set:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "tests/ip", "-p", "no:cacheprovider", "-o", "addopts="],
        cwd=str(REPO), capture_output=True, text=True,
    )
    found = set()
    for line in (proc.stdout + "\n" + proc.stderr).splitlines():
        m = CASE_RE.search(line)
        if m:
            found.add((m.group(1), m.group(2)))
    return found


def symbol(status: int) -> str:
    return "PASS" if 200 <= status < 300 else str(status)


def render(collected) -> tuple:
    role_labels = [label for _, label in ROLES]
    role_keys = [k for k, _ in ROLES]
    n_ep = len(PRIMARY_ENDPOINTS)
    gaps = 0
    lines = []
    lines.append("# 接口 x 角色覆盖率表（由 tools/gen_coverage_table.py 生成，请勿手改）")
    lines.append("")
    lines.append("图例：PASS=允许（2xx）；401=无凭据/未登录；403=无权限；404=跨 org/site（不暴露存在）")
    lines.append("")
    lines.append("## 一、资源 x 角色 汇总（8 行）")
    lines.append("")
    header = "| 资源 | " + " | ".join(role_labels) + " |"
    sep = "| --- | " + " | ".join("---" for _ in role_labels) + " |"
    lines.append(header)
    lines.append(sep)
    for res in RESOURCES:
        eps = [e for e in PRIMARY_ENDPOINTS if e.resource == res and e.in_rollup]
        cells = []
        for rk in role_keys:
            statuses = []
            for ep in eps:
                if (ep.key, rk) in collected:
                    statuses.append(expected_status(ep.kind, rk))
                else:
                    gaps += 1
                    statuses.append(None)
            if any(s is None for s in statuses):
                cells.append("")
            else:
                seen = []
                for s in statuses:
                    sym = symbol(s)
                    if sym not in seen:
                        seen.append(sym)
                cells.append("/".join(seen))
        lines.append("| " + res + " | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("一键多值的单元格表示该资源下多个接口期望不同（如 PASS/403 表示读放行、写拒绝）；")
    lines.append("凭 token / HMAC 的机器接口不计入本汇总表，但全部计入下方明细表与 75 格矩阵。")
    lines.append("")
    lines.append("## 二、接口 x 角色 明细（" + str(n_ep) + " 个接口，共 " + str(n_ep * len(role_keys)) + " 格）")
    lines.append("")
    lines.append("| 接口 | 方法 | 路径 | 凭据 | " + " | ".join(role_labels) + " |")
    lines.append("| --- | --- | --- | --- | " + " | ".join("---" for _ in role_labels) + " |")
    for ep in PRIMARY_ENDPOINTS:
        cells = []
        for rk in role_keys:
            if (ep.key, rk) in collected:
                cells.append(symbol(expected_status(ep.kind, rk)))
            else:
                gaps += 1
                cells.append("")
        lines.append("| " + ep.key + " | " + ep.method + " | " + ep.path + " | "
                     + CRED_LABEL.get(ep.credential, ep.credential) + " | " + " | ".join(cells) + " |")
    lines.append("")
    total_cells = n_ep * len(role_keys)
    covered = sum(1 for ep in PRIMARY_ENDPOINTS for rk in role_keys if (ep.key, rk) in collected)
    lines.append("覆盖率：" + str(covered) + "/" + str(total_cells) + " 个（接口 x 角色）单元格有用例；缺口 " + str(gaps) + " 个。")
    return lines, gaps


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/coverage-matrix.md")
    args = ap.parse_args()
    collected = collect_ids()
    lines, gaps = render(collected)
    text = "\n".join(lines) + "\n"
    out = REPO / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    if gaps:
        sys.stderr.write("\n[FAIL] " + str(gaps) + " 个 (接口x角色) 缺口\n")
        return 1
    print("\n[done] 覆盖率表写入 " + args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
