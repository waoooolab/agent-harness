#!/usr/bin/env python3
"""Verify agent-harness governance baseline binding."""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]

REQUIRED_FILES = (
    ROOT / "AGENTS.md",
    ROOT / "governance" / "baselines" / "approval-policy.yaml",
    ROOT / "scripts" / "guards" / "README.md",
)

PROFILE_RE = re.compile(r"^\s*governance_profile:\s*([A-Za-z0-9._-]+)\s*$", re.MULTILINE)
ALLOWED_PROFILES = {"mvp", "standard", "large-project", "large_project"}


def main() -> int:
    failures: list[str] = []

    for path in REQUIRED_FILES:
        if not path.exists():
            failures.append(f"missing required file: {path.relative_to(ROOT)}")

    approval_policy = ROOT / "governance" / "baselines" / "approval-policy.yaml"
    if approval_policy.exists():
        raw = approval_policy.read_text(encoding="utf-8")
        match = PROFILE_RE.search(raw)
        if not match:
            failures.append("approval-policy.yaml missing governance_profile")
        else:
            profile = match.group(1).strip()
            if profile not in ALLOWED_PROFILES:
                failures.append(
                    f"approval-policy.yaml governance_profile unsupported: {profile} "
                    f"(allowed: {', '.join(sorted(ALLOWED_PROFILES))})"
                )

    if failures:
        for item in failures:
            print(f"FAIL {item}")
        print(f"harness-governance-baseline summary: checks={len(REQUIRED_FILES) + 1} failures={len(failures)}")
        return 1

    print(f"harness-governance-baseline summary: checks={len(REQUIRED_FILES) + 1} failures=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
