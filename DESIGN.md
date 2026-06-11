# MetricGate — Design Document (Draft v0.1)

> Name: **MetricGate** — metrics go through the gate, or they don't go at all.
> (PyPI `metricgate` verified available 2026-06-11; no conflicting GitHub project.)

A **metric guardrail layer for LLM data agents**: a vendor-neutral, embeddable Python
library (+ MCP server) that makes an AI agent answer business-data questions **only**
through governed metric definitions — and refuse loudly otherwise.

---

## 1. Problem

Text-to-SQL accuracy on real enterprise schemas is ~10–65% (Spider 2.0 baseline 10–21%;
practitioner-cited SOTA ~64%), versus 86%+ on academic benchmarks. The 2026 dbt benchmark
shows semantic-layer-mediated answering at 98–100% vs 64.5% for raw text-to-SQL. But the
deeper problem is the *failure mode*, not the rate:

> Text-to-SQL fails with a **plausible wrong answer**. A governed layer fails **loudly**
> ("I can't answer that") — never silently.

A wrong number delivered confidently to an executive is the single most feared failure
mode in this space (consistent across HN practitioner threads, vendor post-mortems, and
analyst writing 2025–2026). Yet as of mid-2026, **no open-source project ships the full
guardrail loop**:

| Capability | State of the art (OSS) |
|---|---|
| 1. Metric whitelist as a hard **execution gate** (not few-shot hints) | Pockets only: SuperSonic, Cube Core, MCP Toolbox. Every general text-to-SQL agent (Vanna†, WrenAI, DB-GPT, SQLBot…) treats curated knowledge as *prompt influence*, not a gate |
| 2. **Trust tiers** on metric definitions (draft → verified lifecycle) | Essentially absent. Only real implementation (Dataherald) is abandoned; WrenAI has it on roadmap only |
| 3. **Golden replay** — continuous question→expected-number regression against the *live* agent | Only offline benchmark harnesses (defog sql-eval, dbt-llm-sl-bench). No productized drift radar |
| 4. **Permission ceiling** — parse intent first, then cap by the user's data scope, refuse explicitly | Execution-time RLS exists (Cube, WrenAI EE); intent-first-then-cap with refusal semantics is documented nowhere |

† Vanna archived 2026-03. Guardrails frameworks (Guardrails AI, NeMo, LlamaFirewall…) are
content-safety only — the sum total of SQL awareness across all of them is three thin
validators from early 2024. The cloud vendors ship pieces of this proprietarily (Snowflake
Cortex Verified Query Repository, Databricks Genie Trusted Assets, Cube D3) — which
validates demand and leaves the open, vendor-neutral slot empty.

**MetricGate is that slot: capabilities 1–4 in one small, framework-agnostic package.**

## 2. What MetricGate is NOT (non-goals)

- **Not another semantic layer.** It does not model joins, dimensions, or pre-aggregations.
  It *gates*. Pair it with whatever computes SQL: hand-written SQL, Boring Semantic Layer,
  MetricFlow, Ibis, or a plain string template.
- **Not an agent framework.** No chat loop, no LLM calls inside the core. It is the layer
  an agent calls *through*. (A reference agent lives in `examples/`.)
- **Not a BI tool.** No charts, no UI beyond a minimal registry review page (stretch goal).
- **Not a content-safety guardrail.** Compose with NeMo/Guardrails AI if you need that.

## 3. Core concepts

### 3.1 MetricSpec — the unit of governance

```yaml
# metrics/revenue_confirmed.yaml
name: revenue_confirmed
title: Confirmed revenue
description: >
  Sum of order amounts where the order has passed finance review.
  Excludes drafts, refunds, and test accounts.
trust: verified            # draft | verified | deprecated
owner: finance-team
verified_by: alice@example.com
verified_at: 2026-05-02
aliases: ["revenue", "confirmed sales", "营收"]
params:
  - name: date_range
    type: daterange
    required: true
  - name: region
    type: enum
    values: [EMEA, APAC, AMER]
scope_dimension: region     # the dimension permission ceilings apply to
resolver:
  kind: sql                 # sql | python  (v0.2: semantic_layer)
  template: |
    SELECT SUM(amount) AS value
    FROM orders
    WHERE status = 'confirmed'
      AND order_date BETWEEN :date_range_start AND :date_range_end
      AND (:region IS NULL OR region = :region)
golden:
  - question: "What was confirmed revenue in March 2026?"
    params: {date_range: ["2026-03-01", "2026-03-31"]}
    expect: {value: 1_234_567.00, tolerance: 0.001}
```

Design notes:
- YAML-on-disk, git-versioned. The registry **is** the repo — review/approval rides on
  pull requests, which teams already trust, instead of a custom approval UI.
- `trust` is enforced, not decorative: registry policy decides whether `draft` metrics are
  answerable (with a visible badge) or refused. `deprecated` always refuses with a
  pointer to the successor.
- Golden cases live **next to the definition** — the definition and its regression
  contract are one reviewable unit. (Export adapter to OSI format planned so definitions
  aren't locked in.)

### 3.2 The Gate — refuse-by-default resolution

```python
from metricgate import Gate, Policy, Registry

reg = Registry.from_dir("metrics/")
gate = Gate(reg, run_query=my_run_query, policy=Policy(allow_draft=True, badge_draft=True))

result = gate.resolve(
    "revenue_confirmed",                   # the LLM proposes; the gate disposes
    {"date_range": ("2026-01-01", "2026-03-31")},
    principal=user,                        # carries data scopes
)
# -> Resolved(value=..., metric=..., trust="verified", scope_applied="region=EMEA")
# or Refused(reason="no_governed_metric", suggestions=["revenue_confirmed", ...])
# or Refused(reason="scope_exceeded", ceiling="region in {EMEA}")
```

The contract: **the LLM never decides whether execution happens.** It proposes a metric
name + params (typically via the MCP tools below); the gate validates against the
registry, applies the ceiling, executes the resolver, and *computes aggregates in code* —
the LLM formats the answer but never produces the number.

Refusals are structured, so the agent can say *why* it can't answer and what it *could*
answer instead — the "fails loudly" property, made ergonomic.

### 3.3 Permission ceiling — intent first, then cap

The ordering is the point, and it is the part nobody documents:

1. Parse intent fully (which metric, which slice) — **before** consulting permissions.
2. Compare requested scope to the principal's allowed scope on `scope_dimension`.
3. Requested ⊆ allowed → execute. Requested unspecified → execute at allowed ceiling and
   *say so* ("showing EMEA only — your access level"). Requested ⊄ allowed → **refuse
   explicitly**, never silently shrink the answer (a silently-capped number is just
   another silent wrong number).

Scopes attach to a `Principal` via a pluggable provider (static YAML for the demo;
adapters for JWT claims / OIDC; interface for custom HR/CRM sync). Staleness is
first-class: scope snapshots carry `fetched_at`, and policy declares maximum acceptable
age per trust tier of the *request* (fresh / stale-degraded / refuse).

### 3.4 Golden replay — the drift radar

`metricgate replay` runs every golden case **end-to-end against the live gate** (and
optionally through the full agent via an HTTP adapter), compares numbers with tolerance,
and emits a report + non-zero exit code:

```
$ metricgate replay --against http://localhost:8000/ask --schedule-report out/
revenue_confirmed  ✓ 1,234,567.00  (expected 1,234,567.00 ±0.1%)
active_users_kr    ✗ 18,204        (expected 17,990 ±0.5%)  DRIFT +1.2%
2 metrics, 14 cases: 13 pass, 1 drift, 0 error
```

Three intended invocation modes: pre-merge CI gate (definitions changed → replay
affected metrics), nightly cron (upstream schema/data drift radar), and post-deploy
smoke. Pluggable comparators (absolute/relative tolerance, set-equality for top-N
lists). This is deliberately a thin harness — the research shows every team hand-rolls
exactly this ~200-line loop on top of promptfoo/DeepEval; MetricGate makes it a first-class
feature of the registry instead of an external test file.

### 3.5 MCP server

`metricgate serve --mcp` exposes the gate to any MCP client (Claude, Cursor, custom agents):

| Tool | Purpose |
|---|---|
| `list_metrics(query?)` | Discoverable surface — names, titles, trust badges, params |
| `describe_metric(name)` | Full definition incl. caveats; the agent's grounding context |
| `query_metric(name, params)` | The only execution path. Refusals return structured reason + suggestions |
| `suggest_metrics(query)` | Nearest governed metrics for a vague or failed ask |

Notably absent: any `execute_sql` tool. That absence is the product.

## 4. Architecture

```
                 ┌────────────────────────────────────────────┐
                 │                  Agent / LLM                │
                 │   (any framework, or any MCP client)       │
                 └────────────┬───────────────────────────────┘
                              │ propose (metric, params)
                 ┌────────────▼───────────────┐
                 │            GATE            │
                 │  match → trust policy →    │
                 │  ceiling → execute → sum   │
                 └──┬─────────┬──────────┬────┘
        ┌───────────▼──┐  ┌───▼──────┐  ┌▼─────────────┐
        │   REGISTRY   │  │ PRINCIPAL│  │  RESOLVERS   │
        │ MetricSpecs  │  │ provider │  │ sql | python │
        │ (YAML, git)  │  │ (scopes) │  │ | sem. layer │
        └───────┬──────┘  └──────────┘  └──────┬───────┘
                │ golden cases                 │
        ┌───────▼───────────────────────────────▼──────┐
        │              REPLAY HARNESS                  │
        │   CI gate · nightly drift radar · reports    │
        └──────────────────────────────────────────────┘
```

Package layout (single Python package, src-layout, `uv`-managed):

```
metricgate/
  registry.py     # MetricSpec, loading, validation, trust lifecycle
  gate.py         # resolve(), Refused/Resolved, policy
  ceiling.py      # Principal, ScopeProvider, intent-vs-scope comparison
  resolvers/      # sql.py (any DB-API/SQLAlchemy), python.py, bsl.py, metricflow.py
  replay/         # runner, comparators, CI/report output
  mcp/            # FastMCP server
  cli.py          # metricgate validate | replay | serve | new
examples/
  retail-demo/    # DuckDB + synthetic retail dataset, 12 metrics, 3 personas,
                  # a 50-line agent showing gate-vs-raw-SQL side by side
```

Dependency discipline: core depends on `pydantic` + `pyyaml` only; resolvers and MCP are
extras (`metricgate[sql]`, `metricgate[mcp]`, `metricgate[bsl]`). DuckDB demo runs with zero
external services — `pip install metricgate[demo] && metricgate demo` must work in under a
minute, because the quickstart *is* the marketing.

## 5. Positioning & ecosystem fit

- **Composes with, not against, semantic layers.** BSL/MetricFlow/Cube compute; MetricGate
  governs (trust, ceiling, replay, refusal). A `resolver.kind: semantic_layer` delegates
  computation while keeping governance. OSI export keeps definitions portable.
- **The eval frameworks** (promptfoo, DeepEval) are generic; MetricGate's replay is
  registry-native and numeric-first. Provide a promptfoo provider so both worlds connect.
- **The guardrails frameworks** don't touch this domain at all (verified across NeMo,
  Guardrails AI, LlamaFirewall, OpenAI Guardrails — content safety only).
- **The proprietary analogues** (Snowflake VQR, Databricks Trusted Assets, Cube D3) prove
  the pattern at cloud scale; MetricGate is the version you can run against Postgres/MySQL/
  DuckDB on a laptop, with the trust lifecycle and drift radar they don't ship.

Risks, stated honestly: dbt/Fivetran's "Agents Schema" and the OSI consortium are moving
toward governed-context standards — the *definition format* may commoditize (mitigated by
OSI export; MetricGate's value is the gate/tiers/replay/ceiling runtime, not the format).
WrenAI's roadmap lists approval workflow + golden eval runner — first-mover window on
trust tiers + replay is real but should be treated as ~6–12 months.

## 6. MVP cut (v0.1, ~4–6 weekends)

1. Registry + MetricSpec validation (`metricgate validate`) — incl. trust tiers
2. Gate with SQL resolver (SQLAlchemy), code-side aggregation, structured refusals
3. Permission ceiling with static YAML scope provider
4. Golden replay CLI with tolerance comparators + GitHub Action recipe
5. MCP server (4 tools)
6. `retail-demo` + README with side-by-side "raw text-to-SQL vs gated" demo gif

Deferred: review web UI, OIDC scope provider, BSL/MetricFlow resolvers, OSI export,
promptfoo provider, drift alerting webhooks.

## 7. Launch notes

- License: MIT. Language: English everywhere (code, docs, commits).
- Launch artifact = repo + one essay: *"Your AI analyst shouldn't free-style SQL: metric
  guardrails from a year of running a data agent in production"* — the practitioner
  story (anonymized, pattern-level, zero employer specifics) is the distribution.
- Targets: HN Show HN, r/dataengineering, dbt/MCP community Slacks, Locally Optimistic.
- Success metric for the *real* goal (portfolio): a stranger can run the demo in 1
  minute, read the design in 10, and a hiring manager can see system thinking in both.
