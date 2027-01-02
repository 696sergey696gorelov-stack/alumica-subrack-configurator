# Audited source repositories

Research snapshot: 2027-01-01. The skill does **not** copy code from these
repositories; it unifies their capabilities behind one canonical MCP contract
so adapters can be swapped without changing the agent side.

Verified from public GitHub HEAD snapshots: **647 declared MCP tools** across
the seven repositories below (565 unique raw names, 63 shared verbatim across
repos). Full per-tool inventory and domain map are in `registry/`.

## Ranked MCP servers (by tool count)

| Repository | Claimed / extracted | License | What it contributed | Status here |
|---|---:|---|---|---|
| `andrewbartels1/SolidworksMCP-python` | 228 / 229 | MIT | Widest operation coverage, assembly/drawing/simulation/VBA categories | Catalogued in `registry/`; verb backlog |
| `aryesil/SolidworksMCP` | 178 / 178 | NOASSERTION | `run_transaction` (save-copy checkpoint, invariants, rollback), 501 tests, `execute_cad_plan` | **Transaction design adopted** (`sw.transaction.*`); no code copied |
| `wzyn20051216/solidworks-automation-skill` | 72 / 70 | MIT | `capabilities.yaml` levels, 3-tool discovery gate hiding 72 native tools, neutral document + evidence graph | **Architectural basis** of this skill |
| `AvishakeAdhikary/solidworks-mcp-server` | 58 / 58 | MIT | 58 tools + 54 YAML DSL operations, one-call YAML CAD plans | Structured `sw.job.run` instead of a bespoke DSL |
| `lildebil0/solidworks-mcp` | 57 / 57 | MIT | 51 SW COM tools (reported unverified), PNG visual feedback, tiered exposure | Catalogued as `reference_only` until accepted on live SW |
| `rdolan5/solidworks-mcp-2` | ≈40 / 27 + `TOOL_OPS` | MIT | Grouped tools (~122 ops), SOLIDWORKS CAM/G-code, type-library introspection | CAM/manufacturing domain in `registry/` |
| `aiforyouself/solidworks-mcp-server` | 27 / 28 | MIT | Sheet metal / flat-pattern DXF, mm-native arguments, single-file auditability | Argument units convention |

Non-MCP ecosystem projects noted in the ranking (no MCP tool catalog, so not
counted): `eskd-part-generator` (ESKD/GOST part & drawing generator),
`GOST-SOLIDWORKS-Settings` (macros, templates, ESD font).

## Earlier architectural references (stars)

| Repository | Stars | Language / License | Contribution |
|---|---:|---|---|
| `eyfel/mcp-server-solidworks` | 553 | Python+C# / AGPL-3.0 | IR compiler idea; interop DLL must come from the installed SW. **Excluded** — archived, commercial closed beta, AGPL-3.0 |
| `Cai-aa/CAD-Agent-Hub` | 289 | Python / MIT | Multi-CAD MCP hub → canonical verb router |
| `alisamsam/Solidworks-MCP` | 275 | Python / MIT | Part/sketch/feature granularity |
| `Haruhi764/OmniSolidWorks-Skill` | 198 | Python / MIT | Parametric parts, assemblies, exploded views (roadmap) |
| `andrewbartels1/SolidworksMCP-python` | 173 | Python / MIT | Part/assembly/drawing lifecycle |
| `hjbaard/SolidWorks-MCP` | 107 | Python / MIT | Build → measure → verify loop (`sw.model.inspect`) |
| `vespo92/SolidworksMCP-TS` | 264 | TypeScript / MIT | MCP as the cross-ecosystem boundary |
| `xarial/codestack` | 417 | C# / freeware (not MIT) | SolidWorks API call-sequence reference |

## Adapter and transport decisions

- **COM (`com_windows`)** — late-bound `pywin32`, survives version changes
  better than a pinned PIA and needs no build toolchain on Windows.
- **Headless (`headless_occt`)** — reserved, `not_implemented`. There is no
  official headless SolidWorks server; silent-mode SolidWorks is still COM.
  Headless output must never be labelled as a SolidWorks model.
- **Transports** — stdio default (all agents on Windows, no ports/tokens),
  Streamable HTTP optional (agents that only work through a bridge). Same
  dispatcher and verb schemas on both.

## License note

Everything authored in this repository is MIT-oriented original code. No code
was copied from AGPL, NOASSERTION or closed/commercial sources.
