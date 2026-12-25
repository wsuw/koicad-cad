from __future__ import annotations

import json
from pathlib import Path

import pytest

from koicad_cad import (
    Assembly,
    SandboxViolationError,
    __version__,
    build_script,
    cots,
    execute_script,
    extract_params,
    format_sdk_reference_markdown,
    get_sdk_reference,
    inspect_assembly,
    rewrite_params,
    validate_script_ast,
)
from koicad_cad.cli import main as cli_main
from koicad_cad.mcp_server import tool_build, tool_docs, tool_extract_params, tool_validate


def test_sandbox_blocks_unsafe_code_and_top_level_bd() -> None:
    with pytest.raises(SandboxViolationError):
        validate_script_ast("import os\n")
    with pytest.raises(SandboxViolationError):
        validate_script_ast("import build123d as bd\nb = bd.Box(10, 10, 10)\n")
    with pytest.raises(SandboxViolationError):
        validate_script_ast("def f():\n    return eval('1+1')\n")


def test_sandbox_blocks_koicad_cad_submodule_and_attribute_escape() -> None:
    from koicad_cad.runner import CadExecutionError
    from koicad_cad.sandbox import make_restricted_builtins

    for bad_src in (
        "import koicad_cad.sandbox as sb\n",
        "from koicad_cad.sandbox import builtins\n",
        "import koicad_cad.cli as c\n",
        "from koicad_cad.cli import main\n",
        "import koicad_cad.exporter as ex\n",
        "import koicad_cad.runner as rn\n",
        "import koicad_cad.mcp_server as ms\n",
        "from koicad_cad import sandbox\n",
        "from koicad_cad import export_step\n",
        "from koicad_cad import execute_script\n",
        "from koicad_cad import *\n",
        "import koicad_sdk.params as p\n",
    ):
        with pytest.raises(SandboxViolationError):
            validate_script_ast(bad_src)

    restricted_import = make_restricted_builtins()["__import__"]
    for mod in ("koicad_cad.sandbox", "koicad_cad.cli", "koicad_cad.exporter", "koicad_cad.runner", "koicad_sdk.params"):
        with pytest.raises(SandboxViolationError):
            restricted_import(mod, {}, {}, (), 0)
    with pytest.raises(SandboxViolationError):
        restricted_import("koicad_cad", {}, {}, ("export_step",), 0)

    # Even with allowed `import koicad_cad as kc`, dangerous attributes must not exist on facade
    escape_script = """
import koicad_cad as kc

@kc.model(name="escape_attempt", domain="part")
def build():
    _ = kc.sandbox
    return kc.Assembly("escape_attempt")
"""
    with pytest.raises(CadExecutionError):
        execute_script(escape_script)

    escape_export_script = """
import koicad_cad as kc

@kc.model(name="escape_export", domain="part")
def build():
    _ = kc.export_step
    return kc.Assembly("escape_export")
"""
    with pytest.raises(CadExecutionError):
        execute_script(escape_export_script)

    # Legitimate modeling imports must keep working
    legit_script = """
import build123d as bd
import koicad_cad as kc
from koicad_cad import Assembly, model, param, cots
from koicad_cad.cots import iso_bolt

W = param("w", 40.0, min=10.0, max=100.0)

@model(name="safe_model", domain="part")
def build() -> Assembly:
    asm = kc.Assembly("safe_model")
    asm.add_part(bd.Pos(0, 0, 10) * bd.Box(W, 20, 20), name="block")
    asm.add_part(bd.Pos(0, 0, 20) * iso_bolt(6.0, 16.0), name="bolt")
    asm.add_part(bd.Pos(20, 0, 20) * cots.iso_nut(6.0), name="nut")
    return asm
"""
    built = execute_script(legit_script)
    assert len(built.parts) == 3


def test_mount_project_rejects_double_underscore_name() -> None:
    asm = Assembly("room")
    with pytest.raises(ValueError, match="__"):
        asm.mount_project(name="a__b", project="chair")


def test_params_extract_and_rewrite_roundtrip() -> None:
    src = (
        "import koicad_cad as kc\n"
        'W = kc.param("width", 100.0, min=40.0, max=200.0, unit="mm")\n'
        'N = kc.param("holes", 4, min=2, max=8, unit="count")\n'
    )
    defs = extract_params(src)
    assert [d.name for d in defs] == ["width", "holes"]
    rewritten = rewrite_params(src, {"width": 150.0, "holes": 6})
    defs2 = extract_params(rewritten)
    assert defs2[0].default == pytest.approx(150.0)
    assert defs2[1].default == 6


def test_cots_hardware_solids_valid() -> None:
    for solid in (
        cots.iso_bolt(6.0, 20.0),
        cots.iso_nut(6.0),
        cots.flat_washer(6.4, 12.0, 1.6),
        cots.cabinet_handle(140.0, 28.0, 12.0),
        cots.furniture_leg(150.0, 45.0, 28.0),
    ):
        assert solid.volume > 0.0


def test_inspector_detects_interference_and_floating_parts() -> None:
    bad_script = """
import build123d as bd
import koicad_cad as kc

@kc.model(name="defect_demo", domain="part")
def build() -> kc.Assembly:
    asm = kc.Assembly("defect_demo")
    asm.add_part(bd.Pos(0, 0, 10) * bd.Box(40, 40, 20), name="base_a")
    asm.add_part(bd.Pos(10, 0, 10) * bd.Box(40, 40, 20), name="overlap_b")
    asm.add_part(bd.Pos(0, 0, 80) * bd.Box(20, 20, 20), name="floating_c")
    return asm
"""
    built = execute_script(bad_script)
    report = inspect_assembly(built)
    assert report.passed is False
    assert len(report.interferences) == 1
    assert report.interferences[0].overlap_volume_mm3 > 1000.0
    assert [f.part_name for f in report.floating_parts] == ["floating_c"]


def test_build_export_all_formats_cli_and_mcp(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    examples_dir = Path(__file__).resolve().parent.parent / "examples"
    bracket_path = examples_dir / "01_l_bracket.py"
    source = bracket_path.read_text(encoding="utf-8")

    # Programmatic full pipeline + all 5 formats
    out_dir = tmp_path / "bracket_out"
    res = build_script(
        source,
        out_dir=out_dir,
        params={"width": 120.0, "thickness": 8.0},
        formats=("step", "glb", "stl", "dxf", "bom"),
        inspect=True,
    )
    assert res["ok"] is True
    assert res["inspection"]["passed"] is True
    assert res["inspection"]["overall_size_mm"][0] == pytest.approx(120.0, abs=0.1)
    for key in ("step", "glb", "stl", "dxf", "bom_json", "bom_csv"):
        p = Path(res["files"][key])
        assert p.is_file() and p.stat().st_size > 0

    # CLI check, params, doc, build
    assert cli_main(["check", str(bracket_path)]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    assert cli_main(["params", str(bracket_path)]) == 0
    pdefs = json.loads(capsys.readouterr().out)
    assert len(pdefs) == 5

    assert cli_main(["doc", "--format", "json"]) == 0
    doc_json = json.loads(capsys.readouterr().out)
    assert doc_json["version"] == __version__
    assert "koicad-cad" in format_sdk_reference_markdown(get_sdk_reference())

    # MCP tools
    assert "koicad-cad" in tool_docs("markdown")
    assert tool_validate(source)["valid"] is True
    assert tool_extract_params(source)["ok"] is True
    mcp_res = tool_build(source, str(tmp_path / "mcp_out"), params_json='{"width": 100}', formats="step,glb")
    assert mcp_res["ok"] is True


def test_all_examples_pass_strict_inspection() -> None:
    examples_dir = Path(__file__).resolve().parent.parent / "examples"
    scripts = sorted(examples_dir.glob("*.py"))
    assert len(scripts) == 3
    for script in scripts:
        res = build_script(script.read_text(encoding="utf-8"), out_dir=None, inspect=True)
        assert res["ok"] is True, f"{script.name} failed inspection: {res['inspection']}"
