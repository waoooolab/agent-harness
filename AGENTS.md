Status: active
Owner: docs-governance

# agent-harness AGENTS.md

## Service Description
Agent harness utility package that provides runtime adapter contracts, instance lifecycle helpers, and governance adapter seams for multi-provider agent execution.

## Entrypoints
- `src/agent_harness/interfaces.py` - core interface contracts for harness adapters.
- `src/agent_harness/instance.py` - agent instance lifecycle utilities.
- `src/agent_harness/collector.py` - result and event collection helpers.
- `governance/adapter.py` - governance adapter boundary.

## Key Modules
- `src/agent_harness/workspace.py` - workspace path and isolation handling.
- `src/agent_harness/interfaces.py` - transport and adapter protocol surfaces.
- `src/agent_harness/instance.py` - bootstrap and runtime instance identity.
- `governance/` - policy and baseline integration hooks.

## Common Commands
- `python3 -m pytest -q tests/test_harness_mvp.py`
- `python3 -m pytest -q`

## ACP Provider Playbook

### Claude Code (claude)
- Startup/Connection: Register provider id `claude` in harness config and load Anthropic credentials from managed runtime secrets.
- Best Practices: Keep prompt contracts deterministic and tool interfaces explicit at harness boundaries.
- Known Limitations/Notes: Long context windows increase latency and budget pressure; constrain payload size per run.
- Suitable Scenarios: Policy-heavy reasoning, rich planning tasks, and governance-sensitive decision flows.

### Codex
- Startup/Connection: Register provider id `codex` through OpenAI-compatible adapter settings in harness runtime config.
- Best Practices: Enforce strict structured output contracts and explicit stop conditions in adapter loops.
- Known Limitations/Notes: Broad tool descriptions can produce over-calling; keep allowlists narrow and explicit.
- Suitable Scenarios: Code-centric automation, guard/test drafting, and deterministic transformation tasks.

### Gemini
- Startup/Connection: Register provider id `gemini` and provide Google AI credentials via harness provider profile.
- Best Practices: Use sectioned instructions with explicit success criteria and schema targets.
- Known Limitations/Notes: Function-calling and strict JSON behavior vary by model variant and region.
- Suitable Scenarios: Long-context synthesis, classification pipelines, and cross-document reasoning.

### OpenCode / Droid
- Startup/Connection: Register provider id `droid` and connect through ACP transport with stable session and workspace metadata.
- Best Practices: Use least-privilege command policies, short-lived sessions, and timeout budgets.
- Known Limitations/Notes: Transport reconnect can reset interactive context; make retries idempotent.
- Suitable Scenarios: Tool-first workflows, terminal-oriented automation, and operator-in-the-loop orchestration.

### Other Mainstream ACP Providers
- Startup/Connection: Integrate through OpenAI-compatible adapters (for example Azure OpenAI, enterprise AI gateways, self-hosted inference).
- Best Practices: Normalize outputs to one internal contract and validate every adapter boundary.
- Known Limitations/Notes: Context limits and tool-call semantics differ across providers and versions.
- Suitable Scenarios: Multi-region failover, cost-tier routing, and compliance-constrained deployments.
