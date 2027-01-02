# Unified tool registry

Machine-readable inventory of the seven audited SolidWorks MCP repositories,
built from their public GitHub HEAD snapshots (2027-01-01).

| File | Contents |
|---|---|
| `tool_inventory.json` | 7 repositories, **647 declared MCP tools**, exact tool names, licenses, architecture, strengths, domain breakdown; plus 2 non-MCP ecosystem projects |
| `canonical_domains.json` | 17 semantic domains, 565 unique raw names, `tool_domains` / `tool_repos` indexes, 63 cross-repo shared names (dedup candidates) |

## Verified counts

| Repository | Claimed | Extracted | License |
|---|---:|---:|---|
| `andrewbartels1/SolidworksMCP-python` | 228 | 229 `@mcp.tool` | MIT |
| `aryesil/SolidworksMCP` | 178 | 178 `Tool(name=...)` | NOASSERTION |
| `wzyn20051216/solidworks-automation-skill` | 72 | 70 `@mcp.tool` + discovery | MIT |
| `AvishakeAdhikary/solidworks-mcp-server` | 58 | 58 documented | MIT |
| `lildebil0/solidworks-mcp` | 57 | 57 `@mcp.tool` | MIT |
| `rdolan5/solidworks-mcp-2` | ≈40 | 27 `@mcp.tool` (+ generated `TOOL_OPS`) | MIT |
| `aiforyouself/solidworks-mcp-server` | 27 | 28 `@mcp.tool` | MIT |

Small deltas are normal: decorators on helpers, dynamically generated tools, or
README counts differing from HEAD. Claims are preserved verbatim alongside
extracted counts.

## How agents use this

`sw.capabilities.query` is the single discovery entry point over **both**:
- canonical executable verbs (`capabilities.yaml`), with pack, exposure and level;
- the 647 upstream tools, with source repo, license, domain and cross-repo overlap.

Example: `{"query": "fillet", "include_registry": true}` returns our canonical
`sw.feature.fillet` (`reference_only`) plus every upstream fillet tool and which
repos share the name.

## Promoting a catalog tool into a canonical verb

1. Pick a candidate from `tool_inventory.json` (prefer names in
   `canonical_domains.json → shared_names`, i.e. already agreed upon by several repos).
2. Define a canonical `sw.<domain>.<action>` in `contracts/tools.json` with a
   strict JSON Schema, mm units, and `document_id` support.
3. Add its `level`, adapter levels and `pack` membership to `capabilities.yaml`.
4. Implement it in `com_windows` (and `mock` for contract tests) — **write a new
   implementation, do not copy code** from a differently licensed repository.
5. Advance `pilot → verified` only after acceptance on Windows + SolidWorks 2026.

`sw.ops.invoke` is reserved as a future bridge for repository-specific operations
that should not be generalised into the core contract. It is `reference_only`
today and rejects all calls.
