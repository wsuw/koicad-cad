"""Sandboxed Build123d model script execution returning typed B-Rep assemblies."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import time
from typing import Any

import build123d as bd

from .params import ParamDef, extract_params, validate_param_values
from .sandbox import ExecutionSandbox, SandboxViolationError, SubprocessSandbox
from .sdk import Assembly, MountSpec, SocketSpec, override_params

__all__ = [
    "BuiltAssembly",
    "BuiltPart",
    "BuiltProfile2D",
    "CadExecutionError",
    "execute_script",
]


class CadExecutionError(RuntimeError):
    """Raised when executing a Build123d model script fails."""


@dataclass(slots=True)
class BuiltPart:
    name: str
    shape: bd.Shape
    material: str
    color: str | None
    bbox_min: tuple[float, float, float]
    bbox_max: tuple[float, float, float]
    size_mm: tuple[float, float, float]
    center_mm: tuple[float, float, float]
    volume_mm3: float
    is_valid: bool


@dataclass(slots=True)
class BuiltProfile2D:
    name: str
    sketch: Any


@dataclass(slots=True)
class BuiltAssembly:
    model_name: str
    domain: str
    parts: list[BuiltPart]
    profiles_2d: list[BuiltProfile2D] = field(default_factory=list)
    sockets: list[SocketSpec] = field(default_factory=list)
    mounts: list[MountSpec] = field(default_factory=list)
    params_declared: list[ParamDef] = field(default_factory=list)
    params_used: dict[str, float | int] = field(default_factory=dict)
    build_ms: float = 0.0

    @property
    def overall_bbox(self) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        if not self.parts:
            return ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        min_x = min(p.bbox_min[0] for p in self.parts)
        min_y = min(p.bbox_min[1] for p in self.parts)
        min_z = min(p.bbox_min[2] for p in self.parts)
        max_x = max(p.bbox_max[0] for p in self.parts)
        max_y = max(p.bbox_max[1] for p in self.parts)
        max_z = max(p.bbox_max[2] for p in self.parts)
        return ((min_x, min_y, min_z), (max_x, max_y, max_z))


def _unwrap_shape(raw: Any, part_name: str) -> bd.Shape:
    if isinstance(raw, bd.Shape):
        return raw
    for attr in ("part", "solid", "wrapped"):
        cand = getattr(raw, attr, None)
        if isinstance(cand, bd.Shape):
            return cand
    raise CadExecutionError(
        f"Part {part_name!r} has unsupported geometry type {type(raw).__name__}; expected build123d.Shape"
    )


def _measure_part(name: str, raw_shape: Any, material: str, color: str | None) -> BuiltPart:
    shape = _unwrap_shape(raw_shape, name)
    bb = shape.bounding_box()
    bmin = (float(bb.min.X), float(bb.min.Y), float(bb.min.Z))
    bmax = (float(bb.max.X), float(bb.max.Y), float(bb.max.Z))
    size = (bmax[0] - bmin[0], bmax[1] - bmin[1], bmax[2] - bmin[2])
    center = (0.5 * (bmin[0] + bmax[0]), 0.5 * (bmin[1] + bmax[1]), 0.5 * (bmin[2] + bmax[2]))
    try:
        vol = float(shape.volume)
    except Exception:  # noqa: BLE001
        vol = 0.0
    try:
        valid = bool(shape.is_valid()) if callable(getattr(shape, "is_valid", None)) else bool(shape.is_valid)
    except Exception:  # noqa: BLE001
        valid = vol > 0.0
    return BuiltPart(
        name=name,
        shape=shape,
        material=material,
        color=color,
        bbox_min=bmin,
        bbox_max=bmax,
        size_mm=size,
        center_mm=center,
        volume_mm3=vol,
        is_valid=valid,
    )


def _locate_builder(namespace: dict[str, Any]) -> tuple[Any, str, str]:
    decorated: list[tuple[Any, dict[str, Any]]] = []
    for val in namespace.values():
        meta = getattr(val, "__koicad_model__", None)
        if callable(val) and isinstance(meta, dict):
            decorated.append((val, meta))
    if len(decorated) == 1:
        fn, meta = decorated[0]
        return fn, str(meta["name"]), str(meta["domain"])
    if len(decorated) > 1:
        names = [str(m["name"]) for _, m in decorated]
        raise CadExecutionError(f"Multiple @model functions found ({names}); expected exactly one")

    build_fn = namespace.get("build")
    if callable(build_fn):
        return build_fn, "model", "part"
    raise CadExecutionError(
        "No @model-decorated builder function or build() entrypoint found in script"
    )


def execute_script(
    source: str,
    *,
    params: Mapping[str, float | int] | None = None,
    sandbox: ExecutionSandbox | None = None,
) -> BuiltAssembly:
    """Validate and execute a Build123d script in the AST sandbox and return a ``BuiltAssembly``."""
    sb = sandbox if sandbox is not None else SubprocessSandbox()
    sb.validate(source)

    declared = extract_params(source)
    overrides: dict[str, float | int] = {}
    if params:
        overrides = validate_param_values(declared, {str(k): float(v) for k, v in params.items()})
    used: dict[str, float | int] = {d.name: d.default for d in declared}
    used.update(overrides)

    t0 = time.perf_counter()
    ns = sb.build_globals()
    try:
        code_obj = compile(source, "<koicad_cad_script>", "exec")
        with override_params(overrides if overrides else None):
            exec(code_obj, ns, ns)  # noqa: S102 — validated by AST whitelist + restricted builtins
            builder_fn, model_name, domain = _locate_builder(ns)
            result = builder_fn()
    except SandboxViolationError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise CadExecutionError(f"Model script execution failed: {exc}") from exc

    if isinstance(result, Assembly):
        asm = result
    elif isinstance(result, bd.Shape):
        asm = Assembly(model_name)
        asm.add_part(result, name="main_body")
    else:
        raise CadExecutionError(
            f"Builder function must return koicad_cad.Assembly or build123d.Shape, got {type(result).__name__}"
        )

    parts = [_measure_part(p.name, p.shape, p.material, p.color) for p in asm.parts]
    profiles = [BuiltProfile2D(name=pr.name, sketch=pr.sketch) for pr in asm.profiles_2d]
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    return BuiltAssembly(
        model_name=model_name,
        domain=domain,
        parts=parts,
        profiles_2d=profiles,
        sockets=list(asm.sockets),
        mounts=list(asm.mounts),
        params_declared=declared,
        params_used=used,
        build_ms=elapsed_ms,
    )
