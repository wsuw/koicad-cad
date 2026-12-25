from __future__ import annotations

import ast
from pathlib import Path

import koicad_cad

FORBIDDEN_ROOTS = {
    "koicad",
    "koicad_sdk",
    "koicad_sdf",
    "koicad_rig",
    "manifold3d",
    "fastapi",
    "starlette",
    "uvicorn",
    "google",
    "typer",
}

CAD_SRC_DIR = Path(koicad_cad.__file__).resolve().parent


def test_koicad_cad_package_exists() -> None:
    assert CAD_SRC_DIR.is_dir(), f"Missing standalone package directory: {CAD_SRC_DIR}"
    py_files = sorted(CAD_SRC_DIR.rglob("*.py"))
    assert py_files, f"Expected Python source files under {CAD_SRC_DIR}"


def test_koicad_cad_has_no_forbidden_imports() -> None:
    py_files = sorted(CAD_SRC_DIR.rglob("*.py"))
    violations: list[str] = []
    for path in py_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        rel = path.relative_to(CAD_SRC_DIR.parent)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".", 1)[0]
                    if root in FORBIDDEN_ROOTS:
                        violations.append(f"{rel}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    root = node.module.split(".", 1)[0]
                    if root in FORBIDDEN_ROOTS:
                        violations.append(f"{rel}:{node.lineno}: from {node.module} import ...")
    assert not violations, "Isolation violations in koicad_cad:\n" + "\n".join(violations)
