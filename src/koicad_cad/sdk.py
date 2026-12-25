"""KOICAD parametric B-Rep modeling SDK."""

from __future__ import annotations

import math
import re
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, TypeVar

from . import cots

__all__ = [
    "Assembly",
    "ModelDomain",
    "MountAnchor",
    "MountSpec",
    "PartSpec",
    "Profile2DSpec",
    "SocketFitMode",
    "SocketKind",
    "SocketSpec",
    "cots",
    "model",
    "override_params",
    "param",
]

ModelDomain = Literal["part", "furniture", "architecture", "stylized"]
MountAnchor = Literal["origin", "bottom_center"]
SocketKind = Literal[
    "cushion",
    "mattress",
    "pillow",
    "bolster",
    "cloth_cushion",
    "tufted_cushion",
    "cloth_pillow",
    "draped_blanket",
    "curtain",
    "subsurf_loft",
    "voxel_blend",
    "sdf_organic",
]
SocketFitMode = Literal["fit_stretch", "fit_uniform_bottom"]

_VALID_DOMAINS = frozenset({"part", "furniture", "architecture", "stylized"})
_VALID_SOCKET_KINDS = frozenset(
    {
        "cushion",
        "mattress",
        "pillow",
        "bolster",
        "cloth_cushion",
        "tufted_cushion",
        "cloth_pillow",
        "draped_blanket",
        "curtain",
        "subsurf_loft",
        "voxel_blend",
        "sdf_organic",
    }
)
_VALID_FIT_MODES = frozenset({"fit_stretch", "fit_uniform_bottom"})
_VALID_MOUNT_ANCHORS = frozenset({"origin", "bottom_center"})
_SNAKE_CASE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_VERSION_RE = re.compile(r"\Av\d{3,}\Z")

_F = TypeVar("_F", bound=Callable[..., Any])
_PARAM_OVERRIDE_TLS = threading.local()


@contextmanager
def override_params(values: Mapping[str, float | int] | None) -> Iterator[None]:
    """Temporarily override ``param(...)`` return values on the current thread."""
    prev = getattr(_PARAM_OVERRIDE_TLS, "overrides", None)
    _PARAM_OVERRIDE_TLS.overrides = None if values is None else dict(values)
    try:
        yield
    finally:
        _PARAM_OVERRIDE_TLS.overrides = prev


def _validate_snake_case(name: str, label: str = "name") -> str:
    if not isinstance(name, str) or not _SNAKE_CASE_RE.match(name):
        raise ValueError(f"Invalid {label} {name!r}: must be snake_case matching ^[a-z][a-z0-9_]*$")
    return name


def _validate_finite_vec3(value: Any, label: str) -> tuple[float, float, float]:
    if not isinstance(value, (tuple, list)) or len(value) != 3:
        raise ValueError(f"{label} must be a 3-tuple of finite floats")
    out: list[float] = []
    for elem in value:
        if isinstance(elem, bool) or not isinstance(elem, (int, float)):
            raise TypeError(f"{label} elements must be int or float, got {type(elem).__name__}")
        fval = float(elem)
        if not math.isfinite(fval):
            raise ValueError(f"{label} elements must be finite, got {elem!r}")
        out.append(fval)
    return (out[0], out[1], out[2])


def param(
    name: str,
    default: float | int,
    *,
    min: float | None = None,
    max: float | None = None,
    step: float | None = None,
    unit: str = "mm",
    desc: str = "",
) -> float | int:
    """Declare a parametric dimension; returns ``default`` or active thread-local override."""
    _validate_snake_case(name, "parameter name")
    if isinstance(default, bool) or not isinstance(default, (int, float)):
        raise TypeError(f"Parameter {name!r} default must be int or float, got {type(default).__name__}")
    overrides = getattr(_PARAM_OVERRIDE_TLS, "overrides", None)
    if overrides is not None and name in overrides:
        raw_val = overrides[name]
        if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
            raise TypeError(
                f"Parameter {name!r} override must be int or float, got {type(raw_val).__name__}"
            )
        fval = float(raw_val)
        if not math.isfinite(fval):
            raise ValueError(f"Parameter {name!r} override must be finite, got {raw_val!r}")
        if isinstance(default, int) and not isinstance(default, bool) and fval.is_integer():
            return int(fval)
        return fval
    if min is not None and default < min:
        raise ValueError(f"Parameter {name!r} default {default} is below min {min}")
    if max is not None and default > max:
        raise ValueError(f"Parameter {name!r} default {default} exceeds max {max}")
    return default


def model(*, name: str, domain: ModelDomain = "part") -> Callable[[_F], _F]:
    """Attach KOICAD model metadata to a builder function."""
    _validate_snake_case(name, "model name")
    if domain not in _VALID_DOMAINS:
        raise ValueError(f"Invalid domain {domain!r}: expected one of {sorted(_VALID_DOMAINS)}")

    def decorator(fn: _F) -> _F:
        setattr(fn, "__koicad_model__", {"name": name, "domain": domain})
        return fn

    return decorator


@dataclass(frozen=True, slots=True)
class PartSpec:
    name: str
    shape: Any
    material: str = "matte_steel"
    color: str | None = None


@dataclass(frozen=True, slots=True)
class Profile2DSpec:
    name: str
    sketch: Any


@dataclass(frozen=True, slots=True)
class SocketSpec:
    name: str
    box_min: tuple[float, float, float]
    box_max: tuple[float, float, float]
    kind: SocketKind
    material: str = "linen_beige"
    color: str | None = None
    fit_mode: SocketFitMode = "fit_stretch"
    options: dict[str, Any] = field(default_factory=dict)
    support_required: bool = True


@dataclass(frozen=True, slots=True)
class MountSpec:
    name: str
    project: str
    version: str = "latest"
    at: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rot_z: float = 0.0
    rot_xyz: tuple[float, float, float] | None = None
    params: dict[str, float | int] = field(default_factory=dict)
    anchor: MountAnchor = "origin"


class Assembly:
    """Container for rigid B-Rep parts, 2D profiles, optional soft-goods sockets, and mounts."""

    def __init__(self, name: str) -> None:
        self.name: str = _validate_snake_case(name, "assembly name")
        self.parts: list[PartSpec] = []
        self.profiles_2d: list[Profile2DSpec] = []
        self.sockets: list[SocketSpec] = []
        self.mounts: list[MountSpec] = []
        self._names: set[str] = set()

    def _register_name(self, name: str) -> str:
        _validate_snake_case(name)
        if name in self._names:
            raise ValueError(f"Cannot add duplicate component name {name!r} to assembly {self.name!r}")
        self._names.add(name)
        return name

    def add_part(
        self,
        shape: Any,
        *,
        name: str,
        material: str = "matte_steel",
        color: str | None = None,
    ) -> Assembly:
        self._register_name(name)
        self.parts.append(PartSpec(name=name, shape=shape, material=material, color=color))
        return self

    def add_profile_2d(self, sketch: Any, *, name: str) -> Assembly:
        self._register_name(name)
        self.profiles_2d.append(Profile2DSpec(name=name, sketch=sketch))
        return self

    def add_socket(
        self,
        *,
        name: str,
        box_min: tuple[float, float, float],
        box_max: tuple[float, float, float],
        kind: SocketKind,
        material: str = "linen_beige",
        color: str | None = None,
        fit_mode: SocketFitMode = "fit_stretch",
        options: dict[str, Any] | None = None,
        support_required: bool | None = None,
    ) -> Assembly:
        if kind not in _VALID_SOCKET_KINDS:
            raise ValueError(f"Invalid socket kind {kind!r}: expected one of {sorted(_VALID_SOCKET_KINDS)}")
        if fit_mode not in _VALID_FIT_MODES:
            raise ValueError(f"Invalid fit_mode {fit_mode!r}: expected one of {sorted(_VALID_FIT_MODES)}")
        if len(box_min) != 3 or len(box_max) != 3:
            raise ValueError("box_min and box_max must be 3-tuples of floats")
        min_t = (float(box_min[0]), float(box_min[1]), float(box_min[2]))
        max_t = (float(box_max[0]), float(box_max[1]), float(box_max[2]))
        if not all(hi > lo for lo, hi in zip(min_t, max_t)):
            raise ValueError(
                f"Socket {name!r} requires box_max > box_min on every axis; got min={min_t}, max={max_t}"
            )
        resolved_support_required = (kind != "curtain") if support_required is None else bool(support_required)
        self._register_name(name)
        self.sockets.append(
            SocketSpec(
                name=name,
                box_min=min_t,
                box_max=max_t,
                kind=kind,
                material=material,
                color=color,
                fit_mode=fit_mode,
                options=dict(options) if options is not None else {},
                support_required=resolved_support_required,
            )
        )
        return self

    def mount_project(
        self,
        *,
        name: str,
        project: str,
        version: str = "latest",
        at: tuple[float, float, float] = (0.0, 0.0, 0.0),
        rot_z: float = 0.0,
        rot_xyz: tuple[float, float, float] | None = None,
        params: Mapping[str, float | int] | None = None,
        anchor: MountAnchor = "origin",
    ) -> Assembly:
        """Declaratively mount a committed version of another workspace project."""
        if isinstance(name, str) and "__" in name:
            raise ValueError(
                f"Invalid mount name {name!r}: double underscore '__' is reserved as sub-assembly hierarchy delimiter"
            )
        if not isinstance(project, str) or not project.strip():
            raise ValueError(f"Invalid mount project {project!r}: must be a non-empty string")
        project_clean = project.strip()

        if not isinstance(version, str) or (
            version != "latest" and not _VERSION_RE.match(version)
        ):
            raise ValueError(
                f"Invalid mount version {version!r}: expected 'latest' or '^v\\d{{3,}}$'"
            )

        at_t = _validate_finite_vec3(at, "at")

        if isinstance(rot_z, bool) or not isinstance(rot_z, (int, float)):
            raise TypeError(f"rot_z must be int or float, got {type(rot_z).__name__}")
        rot_z_f = float(rot_z)
        if not math.isfinite(rot_z_f):
            raise ValueError(f"rot_z must be finite, got {rot_z!r}")
        if rot_z_f == 0.0:
            rot_z_f = 0.0

        rot_xyz_t: tuple[float, float, float] | None = None
        if rot_xyz is not None:
            rot_xyz_t = _validate_finite_vec3(rot_xyz, "rot_xyz")
            if rot_z_f != 0.0:
                raise ValueError(
                    f"Mount {name!r} cannot specify both non-zero rot_z ({rot_z_f}) and rot_xyz"
                )

        if anchor not in _VALID_MOUNT_ANCHORS:
            raise ValueError(
                f"Invalid mount anchor {anchor!r}: expected one of {sorted(_VALID_MOUNT_ANCHORS)}"
            )

        clean_params: dict[str, float | int] = {}
        if params is not None:
            if not isinstance(params, Mapping):
                raise TypeError(
                    f"Mount params must be a mapping, got {type(params).__name__}"
                )
            for key, val in params.items():
                _validate_snake_case(key, "mount parameter name")
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    raise TypeError(
                        f"Mount parameter {key!r} must be int or float, got {type(val).__name__}"
                    )
                if not math.isfinite(float(val)):
                    raise ValueError(
                        f"Mount parameter {key!r} must be finite, got {val!r}"
                    )
                clean_params[key] = int(val) if isinstance(val, int) else float(val)

        self._register_name(name)
        self.mounts.append(
            MountSpec(
                name=name,
                project=project_clean,
                version=version,
                at=at_t,
                rot_z=rot_z_f,
                rot_xyz=rot_xyz_t,
                params=clean_params,
                anchor=anchor,
            )
        )
        return self
