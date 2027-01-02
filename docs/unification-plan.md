# Unification plan: 647 tools → one contract

## The problem with a flat union

The seven audited repositories declare 647 MCP tools (565 unique raw names,
63 names shared verbatim across repositories). Most are different spellings of
the same SolidWorks COM operations. Exposing all of them in one `tools/list`
would force every agent/LLM to choose among dozens of near-duplicates on every
turn, inflate token usage, and multiply contradictory semantics.

## The architecture

```
[any agent + LLM]
      │  tools/list = core (19) + discovery (1) + optional packs
      │  sw.capabilities.query → canonical verbs + 647-tool registry
      ▼
[canonical contract: capabilities.yaml + contracts/tools.json]
      ▼
[dispatcher + com_lock + pack gate + transaction checkpoints]
      ▼
[com_windows adapter] ──COM──► SolidWorks 2026
```

**Three layers, one contract:**

1. **Core (always exposed, 19 verbs)** — documents, sketches, basic features,
   dimensions, configurations, inspect, export, structured jobs.
2. **Discovery (always exposed, 1 verb)** — `sw.capabilities.query` searches
   canonical verbs, pack exposure, verification levels and the 647-tool
   upstream registry by keyword, domain, pack or level. Inspired by
   `wzyn20051216/solidworks-automation-skill` (`SW_MCP_DISCOVERY=search`,
   3 discovery tools hiding 72 native tools).
3. **Optional packs** — enabled via `SOLIDWORKS_SKILL_PACKS=transactions,assembly,...`:
   - `transactions` (implemented): `sw.transaction.begin / commit / rollback`,
     inspired by `aryesil/SolidworksMCP:run_transaction` (save-copy checkpoint,
     invariants, full rollback, 501 tests).
   - `extension` (reference only): `sw.ops.invoke` reserves the qualified-name
     bridge `repo:tool` without evaluating generated code.
   - `future`: assembly, drawing, sheet metal, CAM, simulation, analysis,
     VBA/macro — catalogued in `registry/`, promoted verb by verb.

## What was adopted from whom

| Source | Adopted as |
|---|---|
| `aryesil/SolidworksMCP` | transaction checkpoints + rollback (`sw.transaction.*`) |
| `wzyn20051216/solidworks-automation-skill` | progressive disclosure, `capabilities.yaml` levels, explicit headless/COM boundary |
| `andrewbartels1/SolidworksMCP-python` | verb coverage backlog (229 tools across ~30 categories) |
| `AvishakeAdhikary/solidworks-mcp-server` | structured job execution (`sw.job.run` instead of a bespoke YAML DSL) |
| `rdolan5/solidworks-mcp-2` | grouped operations pattern, CAM/manufacturing domain in registry |
| `lildebil0/solidworks-mcp` | tiered tool exposure, PNG preview ambition |
| `aiforyouself/solidworks-mcp-server` | millimetre-native arguments, compact auditability |

## Legal and verification rules

- **No source code is copied.** The registry indexes names and architectural
  facts; implementations are written fresh under this repository's permissive
  posture. `aryesil/SolidworksMCP` is `NOASSERTION` — do not copy its code.
- **No generated code execution.** Agents submit structured JSON arguments only.
- **Honest levels.** Upstream COM tools reported unverified on live SolidWorks
  (e.g. `lildebil0`'s 51 COM tools) are catalog entries, not `verified` verbs.
- **Promotion gate.** Every new verb needs a JSON Schema, a mock contract test,
  and Windows + SW 2026 acceptance before `pilot → verified`.

## Current state

Implemented and tested (18 tests green): 24 canonical verbs, 20 exposed by
default, 7-repo / 647-tool registry, domain + overlap index, discovery, pack
gating, and transactions (mock `verified`, COM `pilot`).
