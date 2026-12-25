"""AST whitelist validation, restricted builtins, and RLIMIT helpers for ``koicad_cad``."""

from __future__ import annotations

import ast
import builtins
import resource
from typing import Any, Protocol, runtime_checkable

__all__ = [
    "ALLOWED_IMPORTS",
    "ExecutionSandbox",
    "SandboxViolationError",
    "SubprocessSandbox",
    "make_restricted_builtins",
    "validate_script_ast",
]

ALLOWED_IMPORTS: frozenset[str] = frozenset(
    {
        "build123d",
        "koicad_cad",
        "koicad_sdk",
        "math",
        "itertools",
        "dataclasses",
        "typing",
        "enum",
    }
)

_FORBIDDEN_CALL_NAMES: frozenset[str] = frozenset(
    {
        "eval",
        "exec",
        "open",
        "compile",
        "__import__",
        "breakpoint",
        "input",
        "globals",
        "locals",
        "vars",
    }
)

_FORBIDDEN_IDENTIFIERS: frozenset[str] = frozenset(
    {
        "__builtins__",
        "__import__",
        "__loader__",
        "__spec__",
        "__subclasses__",
        "__globals__",
        "__code__",
        "__closure__",
    }
)

_FORBIDDEN_ATTRIBUTES: frozenset[str] = frozenset(
    {
        "gi_frame",
        "gi_code",
        "gi_yieldfrom",
        "cr_frame",
        "cr_code",
        "cr_await",
        "ag_frame",
        "ag_code",
        "ag_await",
        "f_back",
        "f_builtins",
        "f_globals",
        "f_locals",
        "f_code",
        "tb_frame",
        "tb_next",
        "func_globals",
        "func_code",
        "func_closure",
    }
)

_SAFE_BUILTIN_NAMES: tuple[str, ...] = (
    "abs",
    "all",
    "any",
    "bool",
    "bytes",
    "callable",
    "chr",
    "complex",
    "dict",
    "divmod",
    "enumerate",
    "filter",
    "float",
    "format",
    "frozenset",
    "hash",
    "hex",
    "int",
    "isinstance",
    "issubclass",
    "iter",
    "len",
    "list",
    "map",
    "max",
    "min",
    "next",
    "object",
    "oct",
    "ord",
    "pow",
    "print",
    "range",
    "repr",
    "reversed",
    "round",
    "set",
    "slice",
    "sorted",
    "str",
    "sum",
    "tuple",
    "type",
    "zip",
    "Exception",
    "ValueError",
    "TypeError",
    "KeyError",
    "IndexError",
    "RuntimeError",
    "ZeroDivisionError",
    "ArithmeticError",
    "AssertionError",
    "NotImplementedError",
    "StopIteration",
    "True",
    "False",
    "None",
    "__build_class__",
)


class SandboxViolationError(ValueError):
    """Raised when a user model script violates sandbox AST or runtime rules."""


def _root_module_name(module: str) -> str:
    return module.split(".", 1)[0]


def _root_attr_name(node: ast.AST) -> str | None:
    cur = node
    while isinstance(cur, ast.Attribute):
        cur = cur.value
    if isinstance(cur, ast.Name):
        return cur.id
    return None


def _check_top_level_bd_calls(
    nodes: list[ast.AST],
    bd_aliases: set[str],
    bd_direct_names: set[str],
) -> None:
    """Reject module-level build123d calls outside functions/classes."""
    stack: list[ast.AST] = list(nodes)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute):
                root = _root_attr_name(node.func)
                if root in bd_aliases or root == "bd":
                    raise SandboxViolationError(
                        f"Top-level build123d call '{ast.unparse(node.func)}' is forbidden; "
                        "place geometry construction inside a @model function"
                    )
            elif isinstance(node.func, ast.Name) and node.func.id in bd_direct_names:
                raise SandboxViolationError(
                    f"Top-level build123d call '{node.func.id}(...)' is forbidden; "
                    "place geometry construction inside a @model function"
                )
        stack.extend(ast.iter_child_nodes(node))


def validate_script_ast(source: str) -> None:
    """Validate a CAD model script against the AST security whitelist."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise SandboxViolationError(f"Syntax error in model script: {exc}") from exc

    bd_aliases: set[str] = set()
    bd_direct_names: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = _root_module_name(alias.name)
                if root not in ALLOWED_IMPORTS:
                    raise SandboxViolationError(
                        f"Import of {alias.name!r} is not allowed; permitted modules: {sorted(ALLOWED_IMPORTS)}"
                    )
                if root == "build123d":
                    bd_aliases.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level != 0 or not node.module:
                raise SandboxViolationError("Relative imports are not allowed in model scripts")
            root = _root_module_name(node.module)
            if root not in ALLOWED_IMPORTS:
                raise SandboxViolationError(
                    f"Import from {node.module!r} is not allowed; permitted modules: {sorted(ALLOWED_IMPORTS)}"
                )
            if root == "build123d":
                for alias in node.names:
                    if alias.name == "*":
                        raise SandboxViolationError("Wildcard import from 'build123d' is not allowed")
                    bd_direct_names.add(alias.asname or alias.name)
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") or node.attr in _FORBIDDEN_ATTRIBUTES:
                raise SandboxViolationError(f"Access to forbidden attribute {node.attr!r} is not allowed")
        elif isinstance(node, ast.Name):
            if node.id in _FORBIDDEN_IDENTIFIERS:
                raise SandboxViolationError(f"Reference to forbidden identifier {node.id!r} is not allowed")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_CALL_NAMES:
                raise SandboxViolationError(f"Call to forbidden builtin {node.func.id!r} is not allowed")

    _check_top_level_bd_calls(list(tree.body), bd_aliases, bd_direct_names)


def _restricted_import(
    name: str,
    globals_dict: dict[str, Any] | None = None,
    locals_dict: dict[str, Any] | None = None,
    fromlist: tuple[str, ...] = (),
    level: int = 0,
) -> Any:
    if level != 0:
        raise SandboxViolationError("Relative imports are not allowed")
    root = _root_module_name(name)
    if root not in ALLOWED_IMPORTS:
        raise SandboxViolationError(f"Runtime import of {name!r} is forbidden")
    return builtins.__import__(name, globals_dict, locals_dict, fromlist, level)


def make_restricted_builtins() -> dict[str, Any]:
    """Return a restricted ``__builtins__`` dict for executing validated model scripts."""
    safe: dict[str, Any] = {name: getattr(builtins, name) for name in _SAFE_BUILTIN_NAMES}
    safe["__import__"] = _restricted_import
    return safe


def _current_vmsize_bytes() -> int:
    """Return current process virtual address space size in bytes on Linux, or 0 if unavailable."""
    try:
        with open("/proc/self/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmSize:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        return int(parts[1]) * 1024
    except OSError:
        pass
    return 0


@runtime_checkable
class ExecutionSandbox(Protocol):
    """Protocol for validating and configuring sandboxed model script execution."""

    def validate(self, source: str) -> None: ...

    def build_globals(self) -> dict[str, Any]: ...

    def apply_resource_limits(self, *, memory_mb: int, cpu_seconds: int = 0) -> None: ...


class SubprocessSandbox:
    """Default execution sandbox using AST whitelist, restricted builtins, and POSIX RLIMITs."""

    def validate(self, source: str) -> None:
        validate_script_ast(source)

    def build_globals(self) -> dict[str, Any]:
        return {
            "__builtins__": make_restricted_builtins(),
            "__name__": "__koicad_user_model__",
        }

    def apply_resource_limits(self, *, memory_mb: int, cpu_seconds: int = 0) -> None:
        if memory_mb > 0:
            baseline_bytes = _current_vmsize_bytes()
            effective_as_bytes = baseline_bytes + int(memory_mb) * 1024 * 1024
            try:
                _, hard_as = resource.getrlimit(resource.RLIMIT_AS)
                if hard_as == resource.RLIM_INFINITY or effective_as_bytes <= hard_as:
                    resource.setrlimit(resource.RLIMIT_AS, (effective_as_bytes, hard_as))
            except (ValueError, OSError):
                pass

        if cpu_seconds > 0:
            try:
                _, hard_cpu = resource.getrlimit(resource.RLIMIT_CPU)
                usage = resource.getrusage(resource.RUSAGE_SELF)
                target_soft = int(usage.ru_utime + usage.ru_stime) + int(cpu_seconds)
                if hard_cpu != resource.RLIM_INFINITY:
                    target_soft = min(target_soft, hard_cpu)
                resource.setrlimit(resource.RLIMIT_CPU, (target_soft, hard_cpu))
            except (ValueError, OSError):
                pass
