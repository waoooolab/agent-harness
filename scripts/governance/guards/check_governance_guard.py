#!/usr/bin/env python3
"""Governance guard runner for agent-harness governance guards."""

from __future__ import annotations

import argparse
import datetime as dt
import re
from pathlib import Path
from typing import Callable

import yaml


ROOT = Path(__file__).resolve().parents[3]
DOC_INDEX = ROOT / "governance/registry/governance-doc-index.yaml"
SLOT_BINDING = ROOT / "governance/baselines/contract-authority-slot-binding.yaml"
ROOT_README = ROOT / "AGENTS.md"

ALLOWED_STATES = {"draft", "active", "superseded", "archived"}

# Dual-axis naming rules: (base_dir, prefix, pattern)
# agent-harness uses simpler naming since it lacks execution boards.
DUAL_AXIS_NAMING_RULES: tuple[tuple[Path, str, re.Pattern[str]], ...] = ()


def _load_yaml(path: Path) -> dict:
    if not path.exists():
        raise RuntimeError(f"missing file: {path.relative_to(ROOT)}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"invalid YAML root object: {path.relative_to(ROOT)}")
    return data


def _header_fields(path: Path, max_lines: int = 80) -> dict[str, str]:
    fields: dict[str, str] = {}
    lines = path.read_text(encoding="utf-8").splitlines()
    for line in lines[:max_lines]:
        stripped = line.strip()
        if stripped.startswith("## "):
            break
        match = re.match(r"^([A-Za-z][A-Za-z0-9 _/\-]*):\s*(.+?)\s*$", line)
        if not match:
            continue
        key = match.group(1).strip().lower().replace("_", " ")
        key = re.sub(r"\s+", " ", key)
        fields[key] = match.group(2).strip()
    return fields


def _md_files(path: Path) -> list[Path]:
    if not path.exists():
        return []
    return sorted(p for p in path.rglob("*.md") if p.is_file())


def _collect_doc_index() -> list[dict]:
    payload = _load_yaml(DOC_INDEX)
    docs = payload.get("documents")
    if not isinstance(docs, list):
        raise RuntimeError("governance/registry/governance-doc-index.yaml missing 'documents' list")
    return [item for item in docs if isinstance(item, dict)]


def _check_registry_sync() -> list[str]:
    findings: list[str] = []
    try:
        docs = _collect_doc_index()
    except RuntimeError as e:
        return [str(e)]
    for item in docs:
        path = str(item.get("path", "")).strip()
        if not path:
            findings.append(f"{item.get('doc_id', '<unknown>')}: missing path field")
            continue
        if not (ROOT / path).exists():
            findings.append(f"registered doc not found on disk: {path}")
    return findings


def _check_report_file_naming() -> list[str]:
    findings: list[str] = []
    seen_paths: set[Path] = set()
    for base, prefix, pattern in DUAL_AXIS_NAMING_RULES:
        if not base.exists():
            continue
        for path in _md_files(base):
            if path in seen_paths:
                continue
            name = path.name
            if not name.startswith(prefix):
                continue
            seen_paths.add(path)
            if not pattern.fullmatch(name):
                findings.append(
                    f"{path.relative_to(ROOT)} violates dual-axis shard naming "
                    f"(expected date + part suffix like YYYY-MM-DD-<PART>)"
                )
    return findings


def _check_one_active_authority_per_domain() -> list[str]:
    findings: list[str] = []
    by_semantic_domain: dict[str, list[str]] = {}
    for item in _collect_doc_index():
        if str(item.get("doc_type", "")).lower() != "authority":
            continue
        if str(item.get("status", "")).lower() != "active":
            continue
        standard_id = str(item.get("standard_id", "")).strip()
        domain = str(item.get("domain", "")).strip() or "__missing_domain__"
        semantic_domain = standard_id or domain
        did = str(item.get("doc_id", item.get("path", "<unknown>")))
        by_semantic_domain.setdefault(semantic_domain, []).append(did)
    for semantic_domain, members in sorted(by_semantic_domain.items()):
        if len(members) > 1:
            findings.append(
                f"semantic domain '{semantic_domain}' has multiple active authority artifacts: {', '.join(members)}"
            )
    return findings


def _check_lifecycle_transition() -> list[str]:
    findings: list[str] = []
    for item in _collect_doc_index():
        did = str(item.get("doc_id", item.get("path", "<unknown>")))
        state = str(item.get("status", "")).strip().lower()
        if state not in ALLOWED_STATES:
            findings.append(f"{did}: invalid status '{state}'")
    return findings


def _check_execution_to_archive_expiry() -> list[str]:
    findings: list[str] = []
    # agent-harness has no execution boards — nothing to check
    return findings


def _check_supersede_link() -> list[str]:
    findings: list[str] = []
    keys = {"superseded by", "superseded_by", "replaced by", "replaced_by"}
    for item in _collect_doc_index():
        if str(item.get("status", "")).lower() != "superseded":
            continue
        rel = str(item.get("path", "")).strip()
        if not rel:
            findings.append(f"{item.get('doc_id', '<unknown>')}: missing path")
            continue
        file_path = ROOT / rel
        if not file_path.exists():
            findings.append(f"superseded artifact missing file: {rel}")
            continue
        header = _header_fields(file_path)
        if not any(key in header for key in keys):
            findings.append(f"{rel}: superseded artifact missing supersede link header")
    return findings


def _check_contract_source_trace() -> list[str]:
    findings: list[str] = []
    payload = _load_yaml(SLOT_BINDING)
    required = ("authority_mode", "authority_repo", "authority_paths", "domain_mapping", "sync_policy")
    for key in required:
        if key not in payload:
            findings.append(f"{SLOT_BINDING.relative_to(ROOT)} missing key '{key}'")
    mode = str(payload.get("authority_mode", "")).strip()
    if mode not in {"external_repo", "local_repo", "hybrid_mirror"}:
        findings.append(f"authority_mode must be external_repo|local_repo|hybrid_mirror: got '{mode}'")
    repo = str(payload.get("authority_repo", "")).strip()
    if not repo:
        findings.append("authority_repo must be non-empty")
    auth_paths = payload.get("authority_paths")
    if not isinstance(auth_paths, list) or not auth_paths:
        findings.append("authority_paths must be non-empty list")
    domain_mapping = payload.get("domain_mapping")
    if not isinstance(domain_mapping, dict):
        findings.append("domain_mapping must be object")
    else:
        for key in ("runtime", "control", "surfaces"):
            if key not in domain_mapping:
                findings.append(f"domain_mapping missing '{key}'")
    sync_policy = payload.get("sync_policy")
    if not isinstance(sync_policy, dict):
        findings.append("sync_policy must be object")
    else:
        sync_mode = str(sync_policy.get("sync_mode", "")).strip()
        if sync_mode not in {"ref", "snapshot", "hybrid_mirror"}:
            findings.append(f"sync_policy.sync_mode invalid: '{sync_mode}'")
        sla = sync_policy.get("sync_window_sla_hours")
        if not isinstance(sla, int) or sla <= 0:
            findings.append("sync_policy.sync_window_sla_hours must be positive integer")
    return findings


def _check_lifecycle_header_state_lint() -> list[str]:
    findings: list[str] = []
    for item in _collect_doc_index():
        rel = str(item.get("path", "")).strip()
        state = str(item.get("status", "")).strip().lower()
        did = str(item.get("doc_id", rel or "<unknown>"))
        if state not in ALLOWED_STATES:
            findings.append(f"{did}: invalid registry state '{state}'")
            continue
        if not rel:
            findings.append(f"{did}: missing path")
            continue
        file_path = ROOT / rel
        if not file_path.exists():
            findings.append(f"{did}: path not found {rel}")
            continue
        header = _header_fields(file_path)
        status = header.get("status", "").strip().lower()
        if status != state:
            findings.append(f"{rel}: header Status='{status or '<missing>'}' != registry state '{state}'")
    return findings


def _check_hybrid_mirror_sync_freshness() -> list[str]:
    findings: list[str] = []
    payload = _load_yaml(SLOT_BINDING)
    sync = payload.get("sync_policy", {})
    if not isinstance(sync, dict):
        return ["sync_policy must be object"]
    mode = str(sync.get("sync_mode", "")).strip()
    if mode not in {"ref", "snapshot", "hybrid_mirror"}:
        findings.append(f"invalid sync_mode: '{mode}'")
        return findings
    if mode == "ref":
        return findings

    mirrored_at = str(sync.get("mirrored_at", "")).strip()
    if not mirrored_at:
        findings.append("sync_policy.mirrored_at required for snapshot/hybrid_mirror mode")
        return findings
    try:
        when = dt.datetime.fromisoformat(mirrored_at.replace("Z", "+00:00"))
    except ValueError:
        findings.append("sync_policy.mirrored_at must be ISO 8601 datetime")
        return findings
    sla = sync.get("sync_window_sla_hours")
    if not isinstance(sla, int) or sla <= 0:
        findings.append("sync_policy.sync_window_sla_hours must be positive integer")
        return findings
    now = dt.datetime.now(dt.timezone.utc)
    age_hours = (now - when.astimezone(dt.timezone.utc)).total_seconds() / 3600.0
    if age_hours > float(sla):
        findings.append(f"mirror is stale: age_hours={age_hours:.2f} > SLA={sla}")
    return findings


def _check_authority_slot_binding() -> list[str]:
    findings: list[str] = []
    payload = _load_yaml(SLOT_BINDING)
    if payload.get("schema_version") != "contract_authority_slot_binding.v1":
        findings.append("schema_version must be contract_authority_slot_binding.v1")
    expected_path = "governance/baselines/contract-authority-slot-binding.yaml"
    if str(payload.get("binding_artifact_path", "")).strip() != expected_path:
        findings.append("binding_artifact_path must point to governance/baselines/contract-authority-slot-binding.yaml")
    mapping = payload.get("domain_mapping")
    if not isinstance(mapping, dict):
        findings.append("domain_mapping must be object")
        return findings
    for key in ("runtime", "control"):
        val = mapping.get(key)
        if val is None or (isinstance(val, dict) and not any(str(v).strip() for v in val.values())):
            findings.append(f"domain_mapping.{key} must be non-empty")
    surfaces = mapping.get("surfaces")
    if not isinstance(surfaces, dict):
        findings.append("domain_mapping.surfaces must be object")
    else:
        if not any(str(v).strip() for v in surfaces.values()):
            findings.append("domain_mapping.surfaces must contain at least one non-empty path")
    return findings


def _check_report_required_fields() -> list[str]:
    findings: list[str] = []
    # agent-harness has no execution reports — skip
    return findings


def _check_authority_reference_only() -> list[str]:
    findings: list[str] = []
    # agent-harness is not a normative authority repo — nothing to check
    return findings


def _check_readme_boundary() -> list[str]:
    findings: list[str] = []
    banned_tokens = ("draft -> active", "superseded -> archived", "guard.docs.")
    if ROOT_README.exists():
        text = ROOT_README.read_text(encoding="utf-8").lower()
        for token in banned_tokens:
            if token in text:
                findings.append(f"AGENTS.md contains governance-normative token '{token}'")
    return findings


def _check_cross_layer_coupling() -> list[str]:
    findings: list[str] = []
    for path in _md_files(ROOT / "governance"):
        name = path.name.upper()
        if "REPORT" in name or "LOG" in name:
            findings.append(f"governance should not hold execution/report artifacts: {path.relative_to(ROOT)}")
    for base in (ROOT / "governance",):
        for ext in ("*.py", "*.mjs", "*.sh", "*.ts"):
            for path in base.rglob(ext):
                # Exclude the guard script itself and governance adapter
                rel = path.relative_to(ROOT).as_posix()
                if rel.startswith("scripts/governance/guards/") or rel == "governance/adapter.py":
                    continue
                findings.append(f"non-executable layer contains script file: {rel}")
    return findings


CHECKS: dict[str, Callable[[], list[str]]] = {
    "guard.registry.sync": _check_registry_sync,
    "guard.docs.report-file-naming": _check_report_file_naming,
    "guard.docs.one-active-authority-per-domain": _check_one_active_authority_per_domain,
    "guard.docs.lifecycle-transition": _check_lifecycle_transition,
    "guard.docs.execution-to-archive-expiry": _check_execution_to_archive_expiry,
    "guard.docs.supersede-link": _check_supersede_link,
    "guard.contract.source-trace": _check_contract_source_trace,
    "guard.docs.lifecycle-header-state-lint": _check_lifecycle_header_state_lint,
    "guard.contract.hybrid-mirror-sync-freshness": _check_hybrid_mirror_sync_freshness,
    "guard.contract.authority-slot-binding": _check_authority_slot_binding,
    "guard.docs.report-required-fields": _check_report_required_fields,
    "guard.docs.authority-reference-only": _check_authority_reference_only,
    "guard.docs.readme-boundary": _check_readme_boundary,
    "guard.docs.cross-layer-coupling": _check_cross_layer_coupling,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one governance guard by guard_id")
    parser.add_argument("--guard-id", required=True, help="guard.<domain>.<slug>")
    args = parser.parse_args()

    fn = CHECKS.get(args.guard_id)
    if fn is None:
        print(f"UNKNOWN_GUARD_ID: {args.guard_id}")
        return 2

    findings = fn()
    if findings:
        for finding in findings:
            print(f"FAIL: {finding}")
        print(f"{args.guard_id}: fail ({len(findings)} finding(s))")
        return 1

    print(f"{args.guard_id}: pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
