---
name: koicad-cad
description: Use when generating, validating, inspecting, or exporting parametric Build123d B-Rep mechanical parts and assemblies (Text-to-CAD) with koicad-cad.
---

# `koicad-cad` Text-to-CAD Agent Playbook

Use `koicad-cad` to write clean, parametric Build123d B-Rep scripts that pass real OpenCASCADE interference and grounding checks and export industrial STEP, 2D DXF, PBR GLB, STL, and BOM artifacts.

## Workflow

1. **Read Live Spec First**: Call `koicad_cad_docs` (or `koicad-cad doc --format markdown`) for allowed imports, PBR materials, and COTS parts.
2. **Write Parametric Scripts**:
   - Declare all key dimensions at top-level with `kc.param("snake_name", default, min=..., max=..., unit="mm", desc="...")`.
   - Keep all `build123d` geometry construction inside a single `@kc.model(name="...", domain="part"|"furniture")` function (top-level `bd.*` calls are blocked by the AST sandbox).
   - Ground every assembly on `Z = 0` and maintain zero volumetric overlap (`<= 1 mm³`) between distinct parts.
3. **Validate & Build**:
   - Run `koicad_cad_build` (or `koicad-cad build script.py --out-dir out --strict`).
   - Inspect `inspection.passed`, `inspection.interferences`, `inspection.floating_parts`, and `inspection.invalid_parts`.
   - Fix any reported interference or floating gap before claiming success.
