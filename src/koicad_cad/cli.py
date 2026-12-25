"""Minimal stdlib CLI for ``koicad-cad`` (``build``, ``check``, ``params``, ``doc``)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
from pathlib import Path
import sys

from ._version import __version__
from .docs import format_sdk_reference_markdown, get_sdk_reference
from .exporter import build_script
from .params import ParamValidationError, extract_params
from .runner import CadExecutionError
from .sandbox import SandboxViolationError

__all__ = ["main"]


def _read_script(path_str: str) -> str:
    if path_str == "-":
        return sys.stdin.read()
    p = Path(path_str)
    if not p.is_file():
        raise FileNotFoundError(f"Script file not found: {p}")
    return p.read_text(encoding="utf-8")


def _parse_params_json(raw: str) -> dict[str, float | int]:
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError("--params must decode to a JSON object")
    out: dict[str, float | int] = {}
    for k, v in obj.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"Parameter {k!r} must be numeric, got {type(v).__name__}")
        out[str(k)] = v
    return out


def _cmd_build(args: argparse.Namespace) -> int:
    try:
        source = _read_script(args.script)
        params = _parse_params_json(args.params)
        formats = [f.strip() for f in args.formats.split(",") if f.strip()]
        result = build_script(
            source,
            out_dir=args.out_dir,
            params=params,
            formats=formats,
            inspect=not bool(args.no_check),
            render=bool(args.render),
        )
    except (FileNotFoundError, ValueError, SandboxViolationError, ParamValidationError, CadExecutionError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "error_type": type(exc).__name__, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.strict and not result["ok"]:
        return 1
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    try:
        source = _read_script(args.script)
        params = _parse_params_json(args.params)
        result = build_script(source, out_dir=None, params=params, inspect=True)
    except (FileNotFoundError, ValueError, SandboxViolationError, ParamValidationError, CadExecutionError) as exc:
        print(json.dumps({"ok": False, "error_type": type(exc).__name__, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["ok"] else 1


def _cmd_params(args: argparse.Namespace) -> int:
    try:
        source = _read_script(args.script)
        defs = extract_params(source)
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps([d.model_dump() for d in defs], indent=2, ensure_ascii=False))
    return 0


def _cmd_doc(args: argparse.Namespace) -> int:
    ref = get_sdk_reference()
    if args.format == "json":
        print(json.dumps(ref, indent=2, ensure_ascii=False))
    else:
        print(format_sdk_reference_markdown(ref), end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="koicad-cad",
        description="Zero-bloat parametric Build123d B-Rep Text-to-CAD compiler, inspector, and exporter.",
    )
    parser.add_argument("--version", action="version", version=f"koicad-cad {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="Build, inspect, and export a Build123d script.")
    p_build.add_argument("script", help="Path to Python model script (or '-' for stdin).")
    p_build.add_argument("--out-dir", default="out", help="Output directory (default: out).")
    p_build.add_argument("--params", default="{}", help="JSON object of parameter overrides.")
    p_build.add_argument("--formats", default="step,glb,bom", help="Comma-separated formats: step,glb,stl,dxf,bom.")
    p_build.add_argument("--no-check", action="store_true", help="Skip B-Rep interference/grounding inspection.")
    p_build.add_argument("--strict", action="store_true", help="Exit non-zero if physical inspection fails.")
    p_build.add_argument("--render", action="store_true", help="Render 4-view PNG (requires koicad-cad[render]).")
    p_build.set_defaults(func=_cmd_build)

    p_check = sub.add_parser("check", help="Validate AST sandbox, build B-Rep, and run physical inspection.")
    p_check.add_argument("script", help="Path to Python model script (or '-' for stdin).")
    p_check.add_argument("--params", default="{}", help="JSON object of parameter overrides.")
    p_check.set_defaults(func=_cmd_check)

    p_params = sub.add_parser("params", help="Extract declared param(...) metadata as JSON.")
    p_params.add_argument("script", help="Path to Python model script (or '-' for stdin).")
    p_params.set_defaults(func=_cmd_params)

    p_doc = sub.add_parser("doc", help="Emit live Text-to-CAD SDK specification.")
    p_doc.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_doc.set_defaults(func=_cmd_doc)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
