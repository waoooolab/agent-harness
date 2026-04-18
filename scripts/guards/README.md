Status: active
Owner: docs-governance

# agent-harness guard entrypoints

This directory stores local guard entrypoints used by `agent-harness` CI jobs.

Current guards:

1. `check_harness_governance_baseline.py`
   - verifies governance baseline binding files:
     - `AGENTS.md`
     - `governance/baselines/approval-policy.yaml`
     - `scripts/guards/README.md`
   - verifies `governance_profile` exists in approval-policy and uses an allowed value.
