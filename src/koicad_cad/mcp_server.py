"""Optional Model Context Protocol (MCP) server for Text-to-CAD with ``koicad-cad``.

Install optional dependency::

    pip install "koicad-cad[mcp]"
    # or run directly with uvx:
    uvx --from "koicad-cad[mcp]" koicad-cad-mcp

Exposes four Text-to-CAD tools over stdio (default), streamable-http, or sse:
  - ``koicad_cad_docs``: Fetch the live Build123d Text-to-CAD API contract.
  - ``koicad_cad_validate``: Instant AST sandbox & parameter pre-flight check.
  - ``koicad_cad_extract_params``: Extract declared ``param(...)`` specifications.
  - ``koicad_cad_build``: Execute script, run real OCCT B-Rep interference & grounding
    inspection, and export STEP / GLB / STL / DXF / BOM (+ optional 4-view PNG).
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
from typing import Any

from ._version import __version__
from .docs import format_sdk_reference_markdown, get_sdk_reference
from .exporter import build_script
from .params import ParamValidationError, extract_params
from .runner import CadExecutionError
from .sandbox import SandboxViolationError, validate_script_ast

__all__ = [
    "create_mcp_server",
    "main",
    "tool_build",
    "tool_docs",
    "tool_extract_params",
    "tool_validate",
]

_SERVER_INSTRUCTIONS = (
    "Use koicad_cad_docs first to inspect the koicad-cad Text-to-CAD contract and allowed imports, "
    "optionally call koicad_cad_validate for instant sandbox checks, then call koicad_cad_build to "
    "compile Build123d scripts into STEP/GLB/STL/DXF/BOM with real OCCT interference and grounding inspection. "
    "Always inspect the returned inspection.passed, interferences, and floating_parts fields."
)


def tool_docs(format: str = "markdown") -> str:
    """Return the live koicad-cad Text-to-CAD SDK reference in Markdown or JSON."""
    ref = get_sdk_reference()
    if str(format).strip().lower() == "json":
        return json.dumps(ref, indent=2)
    return format_sdk_reference_markdown(ref)


def tool_validate(script: str) -> dict[str, Any]:
    """Validate a koicad-cad Python script against the AST sandbox whitelist."""
    try:
        validate_script_ast(script)
        defs = extract_params(script)
    except (SandboxViolationError, SyntaxError, ValueError) as exc:
        return {"valid": False, "error_type": type(exc).__name__, "error": str(exc)}
    return {"valid": True, "params_count": len(defs)}


def tool_extract_params(script: str) -> dict[str, Any]:
    """Extract all declared ``param(...)`` definitions from a model script."""
    try:
        defs = extract_params(script)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "params": [d.model_dump() for d in defs]}


def tool_build(
    script: str,
    out_dir: str | None = None,
    *,
    params_json: str = "{}",
    formats: str = "step,glb,bom",
    inspect: bool = True,
    render: bool = False,
) -> dict[str, Any]:
    """Execute a Build123d script, run OCCT B-Rep inspection, and export requested formats."""
    try:
        raw = json.loads(params_json)
        if not isinstance(raw, dict):
            raise ValueError("params_json must decode to a JSON object")
        params = {str(k): v for k, v in raw.items()}
        fmt_list = [f.strip() for f in formats.split(",") if f.strip()]
        return build_script(
            script,
            out_dir=out_dir,
            params=params,
            formats=fmt_list,
            inspect=inspect,
            render=render,
        )
    except (ValueError, json.JSONDecodeError, SandboxViolationError, ParamValidationError, CadExecutionError, RuntimeError) as exc:
        return {"ok": False, "error_type": type(exc).__name__, "error": str(exc)}


def create_mcp_server(*, host: str = "127.0.0.1", port: int = 8000) -> Any:
    """Create a FastMCP server exposing koicad-cad Text-to-CAD tools."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError(
            'Optional dependency "mcp" is required. Install with: pip install "koicad-cad[mcp]"'
        ) from exc

    server = FastMCP(
        name=f"koicad-cad {__version__}",
        instructions=_SERVER_INSTRUCTIONS,
        host=host,
        port=port,
    )
    server.tool(name="koicad_cad_docs")(tool_docs)
    server.tool(name="koicad_cad_validate")(tool_validate)
    server.tool(name="koicad_cad_extract_params")(tool_extract_params)
    server.tool(name="koicad_cad_build")(tool_build)
    return server


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="koicad-cad-mcp", description="Run the koicad-cad Text-to-CAD MCP server.")
    parser.add_argument("--transport", choices=("stdio", "streamable-http", "sse"), default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    server = create_mcp_server(host=args.host, port=args.port)
    server.run(transport=args.transport)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
