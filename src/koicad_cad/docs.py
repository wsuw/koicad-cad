"""Single-source live SDK & Text-to-CAD specification generator for ``koicad_cad``."""

from __future__ import annotations

from typing import Any

from ._version import __version__
from .materials import MATERIAL_TABLE
from .sandbox import ALLOWED_IMPORTS

__all__ = ["format_sdk_reference_markdown", "get_sdk_reference"]


def get_sdk_reference() -> dict[str, Any]:
    """Return machine-readable API contract for Text-to-CAD LLMs and CLI."""
    return {
        "package": "koicad-cad",
        "version": __version__,
        "coordinate_system": "CAD millimeters (+Z up, grounded at Z=0)",
        "allowed_imports": sorted(ALLOWED_IMPORTS),
        "materials": sorted(MATERIAL_TABLE.keys()),
        "cots_parts": ["iso_bolt", "iso_nut", "flat_washer", "cabinet_handle", "furniture_leg"],
        "export_formats": ["step", "glb", "stl", "dxf", "bom"],
        "script_contract": {
            "imports": ["import build123d as bd", "import koicad_cad as kc"],
            "param_decl": 'W = kc.param("width", 120.0, min=40.0, max=400.0, unit="mm", desc="Part width")',
            "entrypoint": '@kc.model(name="my_part", domain="part")\ndef build() -> kc.Assembly:',
            "rules": [
                "No top-level build123d geometry calls outside functions (keep geometry inside @kc.model).",
                "All part and parameter names must be snake_case matching ^[a-z][a-z0-9_]*$.",
                "Units are millimeters; ground assemblies on Z=0 so grounding inspection passes.",
                "Ensure zero volumetric overlap (>1 mm^3) between distinct parts.",
            ],
        },
    }


def format_sdk_reference_markdown(ref: dict[str, Any] | None = None) -> str:
    """Format live ``koicad-cad`` Text-to-CAD rules as compact Markdown."""
    data = ref if ref is not None else get_sdk_reference()
    mats = ", ".join(f"`{m}`" for m in data["materials"])
    cots = ", ".join(f"`kc.cots.{c}()`" for c in data["cots_parts"])
    imps = ", ".join(f"`{m}`" for m in data["allowed_imports"])
    lines = [
        f"# `koicad-cad` v{data['version']} Text-to-CAD SDK Reference",
        "",
        f"- **Coordinates**: {data['coordinate_system']}",
        f"- **Allowed Imports**: {imps}",
        f"- **Export Formats**: `{'`, `'.join(data['export_formats'])}`",
        f"- **Built-in PBR Materials**: {mats}",
        f"- **Parametric COTS Parts**: {cots}",
        "",
        "## Minimal Parametric Script Template",
        "```python",
        "import build123d as bd",
        "import koicad_cad as kc",
        "",
        'WIDTH = kc.param("width", 100.0, min=40.0, max=300.0, unit="mm", desc="Plate width")',
        'THICK = kc.param("thickness", 6.0, min=2.0, max=20.0, unit="mm", desc="Wall thickness")',
        "",
        '@kc.model(name="mounting_plate", domain="part")',
        "def build() -> kc.Assembly:",
        '    asm = kc.Assembly("mounting_plate")',
        "    plate = bd.Pos(0, 0, THICK / 2) * bd.Box(WIDTH, 60.0, THICK)",
        "    hole = bd.Pos(0, 0, THICK / 2) * bd.Cylinder(8.0, THICK + 2.0)",
        '    asm.add_part(plate - hole, name="base_plate", material="brushed_aluminum")',
        "    return asm",
        "```",
        "",
        "## Physical Inspection Rules",
    ]
    for rule in data["script_contract"]["rules"]:
        lines.append(f"- {rule}")
    return "\n".join(lines) + "\n"
