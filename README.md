# SolidWorks skill

One canonical tool contract for controlling a licensed **SolidWorks 2026** from
**any agent and any LLM** — Claude Code, Cursor, Codex, OpenClaw, or a custom
client. Instead of merging incompatible repositories, this skill unifies them
behind a stable set of domain verbs and a small adapter layer.

```
[any agent + LLM]
      │  MCP (stdio locally, or Streamable HTTP for bridge-only agents)
      ▼
[canonical contract: capabilities.yaml + contracts/tools.json]
      ▼
[dispatcher + single-instance COM lock]
      ▼
[com_windows (pywin32, late binding)] ──► SolidWorks 2026
```

## Why this design

- **Agent-agnostic:** only standard MCP. No agent-specific plugins or private APIs.
- **Any transport, same contract:** `--transport stdio` for local agents on
  Windows; `--transport http` for agents that can only talk to a bridge.
  Adding an HTTP bridge later is a flag, not a rewrite.
- **No generated code:** agents pass structured JSON arguments, never COM/VBA
  snippets. One lock (`com_lock`) serializes the single STA SolidWorks instance
  across all agents and transports.
- **Honest capability levels:** `verified` / `pilot` / `reference_only` /
  `not_implemented` live in `capabilities.yaml` and are reported by
  `sw.session.info`.

## Status

| Adapter | State | Output |
|---|---|---|
| `com_windows` | **pilot** — implemented, needs acceptance on the Windows + SW 2026 machine | real parametric `SLDPRT`/`SLDASM`/`SLDDRW`, STEP/STL/DXF/PDF |
| `mock` | **verified** by 12 contract tests, runs on Linux | in-memory simulation only, never real CAD |
| `headless_occt` | `not_implemented` (reserved) | would emit neutral formats only, never native SW |

## Install on the Windows machine

```powershell
python -m pip install pywin32
python tools\com_probe.py        # verify COM + templates before connecting an agent
```

Then configure whichever agent you use.

### Claude Code (`%USERPROFILE%\.claude.json` or project `.mcp.json`)

```json
{
  "mcpServers": {
    "solidworks": {
      "command": "python",
      "args": ["-m", "solidworks_skill", "--adapter", "com_windows", "--transport", "stdio"],
      "env": { "PYTHONPATH": "C:\\path\\to\\this\\repo\\src" }
    }
  }
}
```

### Cursor / Codex / other MCP clients

Same command and arguments — each client has its own config file, but the
`command` / `args` are identical. Point `PYTHONPATH` at `src` or install the
package with `python -m pip install -e .`.

### Bridge-only agents (HTTP / Streamable MCP)

```powershell
python -m solidworks_skill --adapter com_windows --transport http --host 127.0.0.1 --port 8765 --token YOUR_TOKEN
```

Client URL: `http://127.0.0.1:8765/mcp`, header
`Authorization: Bearer YOUR_TOKEN`. For a remote agent, publish the bridge over
Tailscale or Cloudflare Tunnel — never expose COM to the public internet without
a token. Keep `SKILL.md` as the agent's instruction file; it is identical for
stdio and HTTP.

### Offline development (no SolidWorks)

```bash
PYTHONPATH=src python -m solidworks_skill --adapter mock --transport stdio
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Optional environment variables

| Variable | Meaning |
|---|---|
| `SOLIDWORKS_TEMPLATE_PART` / `_ASSEMBLY` / `_DRAWING` | Override SolidWorks default templates |
| `SOLIDWORKS_SKILL_LOCK` | Path to the cross-process lock file |
| `SOLIDWORKS_SKILL_TOKEN` | Bearer token for HTTP transport |
| `SOLIDWORKS_SKILL_MOCK_WRITE=1` | Write `.mock.json` sidecars during mock save/export |

## Repository layout

```
SKILL.md                  agent-agnostic instructions
capabilities.yaml         single source of truth: adapters, transports, verb levels
contracts/tools.json      JSON Schemas for all canonical verbs
src/solidworks_skill/     contract loader, dispatcher, MCP server, adapters
tools/com_probe.py        Windows diagnostic for COM + SolidWorks 2026
examples/part_job.json    runnable structured job example
tests/test_skill.py       contract, workflow, MCP stdio/HTTP and lock tests
```

## Acceptance checklist on Windows (before promoting `pilot` → `verified`)

1. `python tools\com_probe.py` reports SolidWorks 2026 and all 3 templates.
2. Create a part → rectangle sketch → blind extrude → `sw.model.inspect`
   returns the expected bounding box and mass properties.
3. `sw.dimension.set` rebuilds and changes the bounding box.
4. `sw.configuration.create` + `activate` + configuration-specific dimension.
5. `sw.document.save` produces a reopenable `.sldprt`; `sw.export` produces STEP.
6. Two agents running concurrently are serialized by `com_lock` with `COM_BUSY`
   rather than corrupting the document.
