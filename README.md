# MetricGate

> Metric guardrails for LLM data agents. Your AI analyst answers **only** through
> governed metric definitions — and refuses loudly when it can't.

[![PyPI](https://img.shields.io/pypi/v/metricgate)](https://pypi.org/project/metricgate/) [![CI](https://img.shields.io/github/actions/workflow/status/summerhdxx-dev/metricgate/ci.yml)](https://github.com/summerhdxx-dev/metricgate/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

---

**The problem:** text-to-SQL agents fail with *plausible wrong answers*. On real
enterprise schemas, raw text-to-SQL lands at 10–65% accuracy — and the failures are
silent: a confident, wrong number in front of an executive. The fix the industry
converged on (Snowflake Verified Queries, Databricks Trusted Assets, dbt Semantic Layer)
is to stop letting the LLM free-style SQL. But those are proprietary cloud features.

**MetricGate is the open, vendor-neutral version of that idea** — a small Python library
and MCP server that adds four things no OSS data agent ships today:

1. 🚧 **Execution gate** — a whitelist of governed metric definitions is the *only* path
   to your data. No `execute_sql` tool exists. Unknown question → structured refusal
   with suggestions, never a guess.
2. 🏷️ **Trust tiers** — every metric is `draft`, `verified`, or `deprecated`. Drafts
   answer with a visible badge (or not at all — your policy). Verification rides on git
   review, not a bespoke approval UI.
3. 📡 **Golden replay** — each metric carries question→expected-number cases. `metricgate
   replay` re-runs them against your *live* system in CI or nightly cron and fails on
   numeric drift. A regression radar for your numbers.
4. 🔒 **Permission ceiling** — intent is parsed *first*, then capped by the user's data
   scope. Out-of-scope asks get an explicit refusal — never a silently shrunken number.

## Quickstart (60 seconds, zero services)

```bash
pip install "metricgate[demo]"      # not yet on PyPI — until then: pip install -e ".[demo]" from source
metricgate demo                     # DuckDB retail dataset + a tour of every gate behaviour
```

Or wire it yourself:

```yaml
# metrics/revenue_confirmed.yaml
name: revenue_confirmed
trust: verified
verified_by: alice@example.com
params:
  - {name: date_range, type: daterange, required: true}
  - {name: region, type: enum, values: [EMEA, APAC, AMER]}
scope_dimension: region
resolver:
  kind: sql
  template: |
    SELECT SUM(amount) AS value FROM orders
    WHERE status = 'confirmed'
      AND order_date BETWEEN :date_range_start AND :date_range_end
      AND (:region IS NULL OR region = :region)
golden:
  - question: "Confirmed revenue, March 2026?"
    params: {date_range: ["2026-03-01", "2026-03-31"]}
    expect: {value: 1234567.00, tolerance: 0.001}
```

```python
from metricgate import Gate, Principal, Registry

gate = Gate(Registry.from_dir("metrics/"), run_query=my_run_query)  # bring your own DB
user = Principal(id="emea-manager", scopes={"region": {"EMEA"}})

r = gate.resolve("revenue_confirmed",
                 {"date_range": ("2026-03-01", "2026-03-31")},
                 principal=user)
print(r)  # Resolved(value=1234567.0, trust=verified, scope_applied='region=EMEA (your access level)')
```

```bash
metricgate validate metrics/                    # lint the registry
metricgate replay metrics/ --duckdb my.duckdb   # golden cases vs live system → pass/drift report
metricgate serve metrics/ --duckdb my.duckdb    # expose the gate to any MCP client
```

<!-- demo.gif: side-by-side — raw text-to-SQL agent confidently wrong vs MetricGate agent
     answering verified metrics and refusing the trap question -->

## How it works

The LLM **proposes**; the gate **disposes**. Your agent (any framework, or any MCP
client like Claude) sees four tools — `list_metrics`, `describe_metric`, `query_metric`,
`suggest_metrics` — and zero raw-SQL surface. The gate validates the proposal against
the registry, applies the principal's scope ceiling, executes the resolver, and computes
aggregates **in code**. The LLM words the answer; it never produces the number.

```
Agent ──propose(metric, params)──▶ GATE ──▶ registry ✓ trust ✓ ceiling ✓ ──▶ resolver ──▶ number
                                     │
                                     └──▶ Refused(reason, suggestions)   # the feature
```

## What MetricGate is not

- **Not a semantic layer** — no join modeling, no pre-aggregation. Pair it with
  [Boring Semantic Layer](https://github.com/boringdata/boring-semantic-layer),
  MetricFlow, hand-written SQL, or Python resolvers; MetricGate governs whatever computes.
- **Not an agent framework** — no chat loop, no LLM calls in core. Bring your own agent.
- **Not a content-safety guardrail** — compose with NeMo Guardrails / Guardrails AI.

## Comparison

| | MetricGate | WrenAI / Vanna / DB-GPT | Cube / MetricFlow | Snowflake VQR / Genie |
|---|---|---|---|---|
| Hard execution gate (refuse-by-default) | ✅ | ❌ prompt hints only | ⚠️ schema-scoped | ⚠️ advisory |
| Trust tiers on definitions | ✅ | ❌ (roadmaps) | ❌ | ⚠️ verified flag |
| Live golden replay / drift CI | ✅ | ❌ | ❌ | ❌ |
| Intent-first permission ceiling | ✅ | ⚠️ exec-time RLS | ⚠️ exec-time RLS | ✅ closed |
| Runs on a laptop, MIT, BYO database | ✅ | partly | partly | ❌ cloud |

## Docs

- [Design document](./DESIGN.md) — concepts, architecture, and the research behind the gap
- Guides (coming with v0.2): writing MetricSpecs · permission ceilings · golden replay in CI · MCP server

## Status

`v0.1` — early but real: the patterns here ran for a year inside a production enterprise
data agent (600+ daily users) before being re-built openly from scratch. API may move
before `v1.0`. Issues and war stories welcome — especially "my agent told the CEO a
wrong number" stories.

## License

MIT
