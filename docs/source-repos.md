# Audited source repositories

Research snapshot: 2027-01-01. The skill does **not** copy code from these
repositories; it unifies their capabilities behind one canonical MCP contract
so adapters can be swapped without changing the agent side.

| Repository | Stars | Language / License | What it contributed to the design | Status here |
|---|---:|---|---|---|
| `wzyn20051216/solidworks-automation-skill` | 3793 | Python / MIT | `capabilities.yaml` as single source of truth, verification levels (`verified/pilot/reference_only/not_implemented`), one job envelope across Skill/CLI/MCP, explicit headless vs COM boundary | Architectural reference |
| `eyfel/mcp-server-solidworks` | 553 | Python+C# / AGPL-3.0 | C# COM executor + IR compiler idea; insight that interop DLLs must come from the installed SolidWorks | **Excluded** — archived, moved to commercial closed beta, AGPL-3.0 incompatible with permissive reuse |
| `Cai-aa/CAD-Agent-Hub` | 289 | Python / MIT | Multi-CAD MCP hub pattern → canonical verb router with pluggable adapters | Architectural reference |
| `alisamsam/Solidworks-MCP` | 275 | Python / MIT | Part/sketch/feature verb granularity | Contract design |
| `andrewbartels1/SolidworksMCP-python` | 173 | Python / MIT | Part/assembly/drawing lifecycle verbs | Contract design |
| `Haruhi764/OmniSolidWorks-Skill` | 198 | Python / MIT | Parametric parts, assemblies, exploded views | Roadmap |
| `hjbaard/SolidWorks-MCP` | 107 | Python / MIT | Build → measure → verify loop (`sw.model.inspect`) | Contract design |
| `vespo92/SolidworksMCP-TS` | 264 | TypeScript / MIT | Confirms MCP is the interoperable boundary across language ecosystems | Transport choice |
| `xarial/codestack` | 417 | C# / freeware (not MIT) | SolidWorks API reference for COM call sequences | Documentation reference only |

## Adapter and transport decisions

- **COM (`com_windows`)** — late-bound `pywin32`, because it survives version
  changes better than a pinned PIA and needs no build toolchain on Windows.
- **Headless (`headless_occt`)** — reserved, `not_implemented`. There is no
  official headless SolidWorks server; silent-mode SolidWorks is still COM.
  Headless output must never be labelled as a SolidWorks model.
- **Transports** — stdio default (all agents on Windows, no ports/tokens),
  Streamable HTTP optional (agents that only work through a bridge). Same
  dispatcher and verb schemas on both.

## License note

Everything authored in this repository is MIT-oriented original code. No code
was copied from AGPL or closed/commercial sources.
