"""Zero-bloat parametric Build123d B-Rep Text-to-CAD kernel."""

from ._version import __version__
from . import cots
from .docs import format_sdk_reference_markdown, get_sdk_reference
from .exporter import (
    build_script,
    export_assembly,
    export_bom,
    export_dxf,
    export_glb,
    export_step,
    export_stl,
)
from .inspector import (
    FloatingPartIssue,
    InspectionReport,
    InterferenceIssue,
    PartReport,
    inspect_assembly,
)
from .materials import (
    MATERIAL_TABLE,
    PBRMaterialSpec,
    apply_world_box_uv,
    get_pbr_material,
)
from .params import (
    ParamDef,
    ParamValidationError,
    extract_params,
    rewrite_params,
    validate_param_values,
)
from .runner import (
    BuiltAssembly,
    BuiltPart,
    BuiltProfile2D,
    CadExecutionError,
    execute_script,
)
from .sandbox import (
    ALLOWED_IMPORTS,
    ExecutionSandbox,
    SandboxViolationError,
    SubprocessSandbox,
    make_restricted_builtins,
    validate_script_ast,
)
from .sdk import (
    Assembly,
    ModelDomain,
    MountAnchor,
    MountSpec,
    PartSpec,
    Profile2DSpec,
    SocketFitMode,
    SocketKind,
    SocketSpec,
    model,
    override_params,
    param,
)

__all__ = [
    "__version__",
    "ALLOWED_IMPORTS",
    "Assembly",
    "BuiltAssembly",
    "BuiltPart",
    "BuiltProfile2D",
    "CadExecutionError",
    "ExecutionSandbox",
    "FloatingPartIssue",
    "InspectionReport",
    "InterferenceIssue",
    "MATERIAL_TABLE",
    "ModelDomain",
    "MountAnchor",
    "MountSpec",
    "PBRMaterialSpec",
    "ParamDef",
    "ParamValidationError",
    "PartReport",
    "PartSpec",
    "Profile2DSpec",
    "SandboxViolationError",
    "SocketFitMode",
    "SocketKind",
    "SocketSpec",
    "SubprocessSandbox",
    "apply_world_box_uv",
    "build_script",
    "cots",
    "execute_script",
    "export_assembly",
    "export_bom",
    "export_dxf",
    "export_glb",
    "export_step",
    "export_stl",
    "extract_params",
    "format_sdk_reference_markdown",
    "get_pbr_material",
    "get_sdk_reference",
    "inspect_assembly",
    "make_restricted_builtins",
    "model",
    "override_params",
    "param",
    "rewrite_params",
    "validate_param_values",
    "validate_script_ast",
]
