---
name: solidworks
description: Control a licensed SolidWorks instance through canonical, model-agnostic MCP tools. Use for parametric parts, sketches, features, dimensions, configurations, inspection and export. Works with any agent and any LLM.
---

# SolidWorks skill

This skill is **transport-agnostic and model-agnostic**. It exposes canonical
verbs over MCP; the agent does not need to know whether it is talking to a
local Windows process (stdio) or a bridge (HTTP).

## Non-negotiable rules

1. **Call MCP tools only.** Never generate SolidWorks VBA/C#/Python COM code and
   ask the user to run it. The contract accepts structured arguments, not code.
2. **All lengths are millimetres** in canonical arguments (radius, depth,
   coordinates, dimension values). Adapters convert to SOLIDWORKS API metres.
3. **Check `sw.session.info` first.** It reports the active adapter, transport,
   contract version, enabled packs and verification level of every verb. `pilot`
   means implemented but not yet accepted on the target Windows machine.
3b. **Discover before improvising.** `sw.capabilities.query` is the single
   discovery entry point: pass `query`, `domain`, `pack` or `level`. It returns
   canonical verb schemas plus matching tools from the 647-tool registry of
   seven upstream SolidWorks MCP repositories, with source repo, license and
   cross-repo overlap. Catalogue matches are **not executable** until promoted
   to a canonical verb; `sw.ops.invoke` is `reference_only`.
4. **Respect `reference_only` and `not_implemented`.** Never claim a verb
   succeeded if the response has `ok: false` or `VERB_UNAVAILABLE`.
5. **Never present mock output as a SolidWorks model.** Mock responses carry
   `simulated: true` and write no real CAD files. Only `com_windows` produces
   native `SLDPRT`/`SLDASM`/`SLDDRW`.
6. **Use `document_id: "active"`** for single-document flows and `sw.job.run`
   when several steps must be sent as one structured batch. For multi-document
   work, use the `document_id` returned by `sw.document.create` / `open`.

## Typical parametric part flow

```
sw.session.info
sw.document.create          {kind: "part", units: "mm"}
sw.sketch.open              {document_id: "active", plane: "Front Plane"}
sw.sketch.add_entities      {document_id: "active", entities: [{type: "rectangle", ...}]}
sw.sketch.add_constraints   {document_id: "active", constraints: [{type: "dimension", ...}]}
sw.sketch.close             {document_id: "active"}
sw.feature.extrude          {document_id: "active", depth: 10, end_condition: "blind"}
sw.dimension.set            {document_id: "active", name: "D1@Boss-Extrude1", value: 12}
sw.configuration.create     {document_id: "active", name: "Thick"}
sw.model.inspect            {document_id: "active"}
sw.document.save            {document_id: "active", path: "C:\\...\\part.sldprt"}
sw.export                   {document_id: "active", format: "step", path: "C:\\...\\part.step"}
```

## Response envelope

Every tool call returns JSON:

```json
{
  "ok": true,
  "verb": "sw.feature.extrude",
  "adapter": "com_windows",
  "contract_version": "1.0.0",
  "level": "pilot",
  "data": { "...": "..." }
}
```

On failure: `ok: false` plus `error: {code, message, hint?}`. Surface `hint`
to the user before retrying.

## Error recovery

| code | meaning | action |
|---|---|---|
| `COM_BUSY` | another agent holds the SolidWorks lock | wait and retry once; do not bypass the lock |
| `COM_CONNECT_FAILED` | SolidWorks not running / licensed | ask the user to launch SolidWorks 2026 in an interactive Windows session |
| `TEMPLATE_NOT_FOUND` | no default template | pass `template` or set `SOLIDWORKS_TEMPLATE_PART` |
| `DOCUMENT_NOT_FOUND` | wrong id or document closed | call `sw.session.info` / `sw.document.create` |
| `VERB_UNAVAILABLE` | verb is `reference_only` / `not_implemented` | stop; do not substitute raw COM calls |

## Optional packs and transactions

Only `core` and `discovery` verbs are visible in `tools/list` by default. The
server can enable extra packs with `SOLIDWORKS_SKILL_PACKS=transactions,...`.
With `transactions` enabled:

```
sw.transaction.begin   {document_id: "active", label: "..."}
... mutating steps ...
sw.transaction.commit  {transaction_id: "..."}   # or sw.transaction.rollback
```

On `com_windows` a checkpoint is a saved copy of the current document;
`rollback` closes without saving and reopens the copy. The document must be
saved before `begin`.

## Further reading

- `capabilities.yaml` — authoritative verb levels, packs, adapters and transports.
- `contracts/tools.json` — JSON Schemas of every canonical verb.
- `registry/` — 647-tool inventory, domain map and promotion rules.
- `docs/unification-plan.md` — how the seven upstream projects are unified.
- `README.md` — installation and agent configuration.
