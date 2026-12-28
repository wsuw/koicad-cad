# `koicad-cad`

Zero-bloat parametric **Build123d B-Rep Text-to-CAD** kernel: AST-sandboxed execution, real OpenCASCADE volumetric interference & grounding inspection, industrial STEP / 2D DXF / PBR GLB / STL / BOM export, stdlib CLI, and optional MCP server.

Part of the modular **KOICAD** ecosystem:
- **`koicad-cad`** — Precision Build123d / OCCT B-Rep Text-to-CAD kernel (this repo)
- **`koicad-sdf`** — Organic Signed Distance Field & watertight `manifold3d` mesh engine
- **`koicad-rig`** — Black-box parameter prober, AST formula engine & 60fps `CompiledRig` / `KHR_interactivity`

> **Documentation**: [完整中文用户指南（docs/USER_GUIDE.md）](docs/USER_GUIDE.md)

## Installation & Quickstart

```bash
# Development setup with uv
uv sync --extra dev
uv run pytest -v

# Emit live Text-to-CAD SDK specification for LLMs / Agents
uv run koicad-cad doc --format markdown

# Build, inspect (interference + grounding), and export STEP + GLB + BOM
uv run koicad-cad build examples/01_l_bracket.py --out-dir out/bracket --strict

# Check with parameter overrides (no file export)
uv run koicad-cad check examples/01_l_bracket.py --params '{"width": 120, "thickness": 8}'
```

## Minimal Parametric Script

```python
import build123d as bd
import koicad_cad as kc

WIDTH = kc.param("width", 90.0, min=40.0, max=250.0, unit="mm", desc="Bracket width")
THICK = kc.param("thickness", 6.0, min=3.0, max=16.0, unit="mm", desc="Plate thickness")

@kc.model(name="l_bracket", domain="part")
def build() -> kc.Assembly:
    asm = kc.Assembly("l_bracket")
    base = bd.Pos(0, 0, THICK / 2) * bd.Box(WIDTH, 50.0, THICK)
    wall = bd.Pos(0, -25.0 + THICK / 2, 35.0) * bd.Box(WIDTH, THICK, 70.0)
    bracket = base.fuse(wall)
    hole = bd.Pos(0, 10.0, THICK / 2) * bd.Cylinder(5.0, THICK + 2.0)
    asm.add_part(bracket - hole, name="bracket_body", material="brushed_aluminum")
    return asm
```

## Use with AI Agents (Text-to-CAD MCP Server)

```json
{
  "mcpServers": {
    "koicad-cad": {
      "command": "uvx",
      "args": ["--from", "koicad-cad[mcp]", "koicad-cad-mcp"]
    }
  }
}
```

Tools exposed:
- `koicad_cad_docs` — Live Text-to-CAD API contract, materials, COTS hardware, and rules
- `koicad_cad_validate` — Instant AST sandbox & parameter check
- `koicad_cad_extract_params` — Parse `param(...)` declarations
- `koicad_cad_build` — Run script, execute real OCCT volumetric interference & grounding checks, and export STEP / GLB / STL / DXF / BOM

## Zero-Bloat Isolation Contract

- Core dependencies: `build123d`, `pydantic`, `numpy`, `trimesh`, `ezdxf`.
- Optional extras: `[render]` (`matplotlib`, `pillow`), `[mcp]` (`mcp`), `[dev]` (`pytest`), `[docs]` (`mkdocs-material`).
- Zero imports from `koicad`, `koicad_sdk`, `koicad_sdf`, `koicad_rig`, `manifold3d`, `fastapi`, `uvicorn`, `google`, or `typer`.
