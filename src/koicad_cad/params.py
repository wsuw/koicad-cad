"""AST-based parameter extraction, validation, and literal rewriting."""

from __future__ import annotations

import ast
import math
from typing import Any

from pydantic import BaseModel

__all__ = [
    "ParamDef",
    "ParamValidationError",
    "extract_params",
    "rewrite_params",
    "validate_param_values",
]


class ParamValidationError(ValueError):
    """Raised when parameter override values are unknown or out of bounds."""


class ParamDef(BaseModel):
    name: str
    default: int | float
    min: int | float | None = None
    max: int | float | None = None
    step: int | float | None = None
    unit: str = "mm"
    desc: str = ""


def _is_param_call(node: ast.Call) -> bool:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == "param"
    if isinstance(func, ast.Attribute):
        return func.attr == "param"
    return False


def _extract_number(node: ast.AST) -> int | float | None:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            return None
        if isinstance(node.value, (int, float)):
            return node.value
        return None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        if isinstance(node.operand, ast.Constant) and not isinstance(node.operand.value, bool):
            val = node.operand.value
            if isinstance(val, (int, float)):
                return -val if isinstance(node.op, ast.USub) else +val
    return None


def _extract_string(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _iter_param_calls(tree: ast.AST) -> list[tuple[ParamDef, ast.AST]]:
    """Return ``(ParamDef, default_value_ast_node)`` for each valid ``param(...)`` call."""
    results: list[tuple[ParamDef, ast.AST]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not _is_param_call(node):
            continue

        kw_map: dict[str, ast.AST] = {
            kw.arg: kw.value for kw in node.keywords if kw.arg is not None
        }

        name_node = node.args[0] if len(node.args) >= 1 else kw_map.get("name")
        default_node = node.args[1] if len(node.args) >= 2 else kw_map.get("default")
        if name_node is None or default_node is None:
            continue

        name = _extract_string(name_node)
        default_val = _extract_number(default_node)
        if name is None or default_val is None:
            continue

        kwargs: dict[str, Any] = {"name": name, "default": default_val}
        for num_field in ("min", "max", "step"):
            if num_field in kw_map:
                num_val = _extract_number(kw_map[num_field])
                if num_val is not None:
                    kwargs[num_field] = num_val
        for str_field in ("unit", "desc"):
            if str_field in kw_map:
                str_val = _extract_string(kw_map[str_field])
                if str_val is not None:
                    kwargs[str_field] = str_val

        results.append((ParamDef(**kwargs), default_node))
    return results


def extract_params(source: str) -> list[ParamDef]:
    """Parse Python source and return all declared ``param(...)`` definitions in source order."""
    tree = ast.parse(source)
    entries = _iter_param_calls(tree)
    entries.sort(key=lambda item: (getattr(item[1], "lineno", 0), getattr(item[1], "col_offset", 0)))
    return [pdef for pdef, _ in entries]


def validate_param_values(
    defs: list[ParamDef],
    overrides: dict[str, float],
) -> dict[str, float]:
    """Validate override keys and ``[min, max]`` bounds against extracted ``ParamDef``s."""
    by_name = {d.name: d for d in defs}
    validated: dict[str, float] = {}
    for key, raw_val in overrides.items():
        if key not in by_name:
            raise ParamValidationError(f"Unknown parameter {key!r}")
        if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
            raise ParamValidationError(f"Parameter {key!r} must be numeric, got {type(raw_val).__name__}")
        if not math.isfinite(float(raw_val)):
            raise ParamValidationError(f"Parameter {key!r} must be finite, got {raw_val!r}")

        pdef = by_name[key]
        if pdef.min is not None and raw_val < pdef.min:
            raise ParamValidationError(
                f"Parameter {key!r} value {raw_val} is below minimum {pdef.min}"
            )
        if pdef.max is not None and raw_val > pdef.max:
            raise ParamValidationError(
                f"Parameter {key!r} value {raw_val} exceeds maximum {pdef.max}"
            )

        if isinstance(pdef.default, int) and not isinstance(pdef.default, bool):
            if isinstance(raw_val, float) and not raw_val.is_integer():
                raise ParamValidationError(
                    f"Integer parameter {key!r} cannot accept non-integer value {raw_val}"
                )
            validated[key] = int(raw_val)
        else:
            validated[key] = float(raw_val)

    return validated


def _line_byte_offsets(source_bytes: bytes) -> list[int]:
    """Compute the UTF-8 byte offset of the start of each 1-indexed line."""
    offsets = [0]
    for line in source_bytes.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def _format_literal(value: int | float, *, is_int: bool) -> str:
    if is_int:
        return repr(int(value))
    return repr(float(value))


def rewrite_params(source: str, overrides: dict[str, float]) -> str:
    """Rewrite default literals of overridden ``param(...)`` calls using AST UTF-8 byte spans."""
    if not overrides:
        return source

    tree = ast.parse(source)
    entries = _iter_param_calls(tree)
    defs = [pdef for pdef, _ in entries]
    validated = validate_param_values(defs, overrides)

    source_bytes = source.encode("utf-8")
    line_offsets = _line_byte_offsets(source_bytes)

    edits: list[tuple[int, int, bytes]] = []
    for pdef, default_node in entries:
        if pdef.name not in validated:
            continue
        lineno = default_node.lineno
        end_lineno = default_node.end_lineno
        col = default_node.col_offset
        end_col = default_node.end_col_offset
        if end_lineno is None or end_col is None:
            raise ValueError(f"Missing AST span for parameter {pdef.name!r}")

        start_byte = line_offsets[lineno - 1] + col
        end_byte = line_offsets[end_lineno - 1] + end_col
        is_int = isinstance(pdef.default, int) and not isinstance(pdef.default, bool)
        replacement = _format_literal(validated[pdef.name], is_int=is_int).encode("utf-8")
        edits.append((start_byte, end_byte, replacement))

    edits.sort(key=lambda e: e[0], reverse=True)
    buf = bytearray(source_bytes)
    for start_byte, end_byte, replacement in edits:
        buf[start_byte:end_byte] = replacement

    return buf.decode("utf-8")
